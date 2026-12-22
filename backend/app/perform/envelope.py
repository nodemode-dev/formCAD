import math

import manifold3d as mf

from app.building import model as M
from app.perform import constructions as C

GAP = 1200.0
SKIN = 800.0
FLIPPED = ("InteriorFloor", "SlabOnGrade", "RaisedFloor")
PART = {"ExteriorWall": "wall", "UndergroundWall": "wall", "InteriorWall": "wall", "Roof": "roof", "Ceiling": "slab", "InteriorFloor": "slab", "SlabOnGrade": "slab", "RaisedFloor": "slab"}


def default(surface: str) -> dict:
    name, mats = C.CONSTRUCTIONS[surface]
    return {"name": name, "rows": [{**C.MATERIALS[m]} for m in mats], "from": "default"}


def of_layers(name: str, layers: list, origin: str) -> dict:
    return {"name": name, "rows": [C.data_of(l) for l in layers], "from": origin}


def of_element(h: dict, e: dict | None) -> dict | None:
    if e is None:
        return None
    t = (h.get("types") or {}).get(e.get("type") or "")
    rows = e.get("layers") or (t or {}).get("layers")
    if not rows:
        return None
    name = t["name"] if t and "layers" not in (e.get("own") or []) else "%s %s" % (e["kind"].capitalize(), e["id"])
    return of_layers(name, rows, (t or e)["id"])


def u_of(con: dict, surface: str) -> float:
    return 1.0 / (C.FILMS.get(surface, 0.17) + sum(r["thickness"] / r["k"] for r in con["rows"]))


def glazing(h: dict, o: dict) -> dict:
    t = (h.get("types") or {}).get(o.get("type") or "") or {}
    door = o["kind"] == "door"
    base = {"name": "Door", "u": 1.0 / (0.17 + 0.05 / 0.13), "shgc": 0.0, "vt": 0.0} if door else dict(C.GLAZING)
    if t.get("u_value"):
        base.update(name=t["name"], u=float(t["u_value"]), shgc=float(t.get("shgc", base["shgc"])), vt=float(t.get("vt", base["vt"])))
    return base


class Constructions:
    def __init__(self, h: dict, own: dict):
        self.h, self.own = h, own or {}
        self.all: dict = {}

    def add(self, con: dict) -> str:
        for k, v in self.all.items():
            if v["rows"] == con["rows"]:
                return k
        k = "c%d" % (len(self.all) + 1)
        names = {v["name"].lower() for v in self.all.values()}
        name, n = con["name"], 2
        while name.lower() in names:
            name = "%s %d" % (con["name"], n)
            n += 1
        self.all[k] = {**con, "name": name}
        return k

    def pick(self, surface: str, e: dict | None) -> str:
        given = self.own.get(surface)
        if given and given.get("layers"):
            return self.add(of_layers(given.get("name") or surface, given["layers"], "project"))
        return self.add(of_element(self.h, e) or default(surface))


def spans(a, b, z: dict, others: list) -> list:
    n = math.dist(a, b)
    u = ((b[0] - a[0]) / n, (b[1] - a[1]) / n)
    found = []
    for o in others:
        if min(z["z0"] + z["height"], o["z0"] + o["height"]) - max(z["z0"], o["z0"]) < 100.0:
            continue
        ring = o["outline"]
        for i in range(len(ring)):
            c, d = ring[i], ring[(i + 1) % len(ring)]
            m = math.dist(c, d)
            if m < 1.0 or ((d[0] - c[0]) * u[0] + (d[1] - c[1]) * u[1]) / m > -0.996:
                continue
            off = (c[0] - a[0]) * u[1] - (c[1] - a[1]) * u[0]
            if not -60.0 <= off <= SKIN:
                continue
            t0, t1 = sorted(((d[0] - a[0]) * u[0] + (d[1] - a[1]) * u[1], (c[0] - a[0]) * u[0] + (c[1] - a[1]) * u[1]))
            t0, t1 = max(t0, 0.0), min(t1, n)
            if t1 - t0 > 50.0:
                found.append((off, t0, t1, o))
    found.sort(key=lambda f: f[0])
    free, out = [(0.0, n)], []
    for off, t0, t1, o in found:
        rest = []
        for f0, f1 in free:
            lo, hi = max(f0, t0), min(f1, t1)
            if hi - lo > 50.0:
                out.append((lo, hi, o, off))
                rest += [(f0, lo), (hi, f1)]
            else:
                rest.append((f0, f1))
        free = [f for f in rest if f[1] - f[0] > 1.0]
    return out + [(f0, f1, None, 0.0) for f0, f1 in free]


def section(ring: list):
    return mf.CrossSection([[(p[0], p[1]) for p in ring]], mf.FillRule.NonZero)


def broad(cs, least: float = 300.0):
    core = cs.offset(-least / 2.0, mf.JoinType.Miter)
    return cs ^ core.offset(least / 2.0 + 1.0, mf.JoinType.Miter) if not core.is_empty() else core


def pieces(cs) -> list:
    out = []
    for part in cs.decompose():
        polys = part.to_polygons()
        if part.area() < 1e4:
            continue
        if len(polys) == 1:
            out.append([[float(x), float(y)] for x, y in polys[0]])
            continue
        hole = min(polys, key=lambda p: abs(M.area(p.tolist())))
        x = float(sum(p[0] for p in hole) / len(hole))
        b = part.bounds()
        half = mf.CrossSection.square((x - b[0] + 10.0, b[3] - b[1] + 20.0)).translate((b[0] - 10.0, b[1] - 10.0))
        out += pieces(part ^ half) + pieces(part - half)
    return out


def cover(h: dict, kinds: tuple, p, z: float, reach: float) -> dict | None:
    from app.building import shapes

    best = None
    for e in h["elements"].values():
        if e["kind"] not in kinds or not M.visible(h, e) or not e.get("outline") or not shapes.inside(p, e["outline"]):
            continue
        d = abs(M.base_z(h, e) - z)
        if d <= reach and (best is None or d < best[0]):
            best = (d, e)
    return best[1] if best else None


def balance(tm: dict, out_temp: float, zones: dict, changes: float = 0.3, ground: float = 10.0) -> dict:
    ids = [z["id"] for z in tm["zones"]]
    row = {i: n for n, i in enumerate(ids)}
    import numpy as np

    n = len(ids)
    A, rhs = np.zeros((n, n)), np.zeros(n)
    loss = {i: {"outside": 0.0, "ground": 0.0, "air": 0.0} for i in ids}
    pairs: dict = {}
    for s in tm["surfaces"]:
        i = row[s["zone"]]
        area = max(0.0, s["area"] - sum(o["width"] * o["height"] for o in s["openings"]) / 1e6)
        ua = area * s["u"] + sum(o["width"] * o["height"] / 1e6 * o["glazing"]["u"] for o in s["openings"])
        if s["other"]:
            A[i, i] += ua
            A[i, row[s["other"]]] -= ua
            pairs[(s["zone"], s["other"])] = pairs.get((s["zone"], s["other"]), 0.0) + ua
            continue
        where = "ground" if s["type"] in ("SlabOnGrade", "UndergroundWall") else "outside"
        t = ground if where == "ground" else out_temp
        A[i, i] += ua
        rhs[i] += ua * t
        loss[s["zone"]][where] += ua
    for z in tm["zones"]:
        i = row[z["id"]]
        v = 0.34 * changes * z["volume"] / 1e9
        A[i, i] += v
        rhs[i] += v * out_temp
        loss[z["id"]]["air"] = v
    held = {i: zones[i] for i in ids if zones.get(i) is not None}
    T = np.zeros(n)
    for i, t in held.items():
        T[row[i]] = t
    free = [row[i] for i in ids if i not in held]
    fixed = [row[i] for i in held]
    if free:
        T[free] = np.linalg.solve(A[np.ix_(free, free)], rhs[free] - A[np.ix_(free, fixed)] @ T[fixed]) if fixed else np.linalg.solve(A, rhs)[free]
    need = A @ T - rhs
    out = []
    for z in tm["zones"]:
        i = row[z["id"]]
        cross = sum(ua * (T[i] - T[row[b]]) for (a, b), ua in pairs.items() if a == z["id"])
        out.append({"id": z["id"], "name": z["name"], "temperature": round(float(T[i]), 2), "heat_w": round(float(need[i]), 1), "through_outside_w": round(loss[z["id"]]["outside"] * (T[i] - out_temp), 1), "through_ground_w": round(loss[z["id"]]["ground"] * (T[i] - ground), 1), "air_w": round(loss[z["id"]]["air"] * (T[i] - out_temp), 1), "to_neighbours_w": round(float(cross), 1)})
    return {"outside": out_temp, "zones": out, "heat_w": round(sum(max(0.0, r["heat_w"]) for r in out), 1)}
