import math

from app.building import model as M
from app.building import walls as W
from app.perform import envelope as EV

TOL = 50.0


class PerformError(ValueError):
    pass


def _area(ring: list) -> float:
    return sum(ring[i][0] * ring[(i + 1) % len(ring)][1] - ring[(i + 1) % len(ring)][0] * ring[i][1] for i in range(len(ring))) / 2.0


def _ccw(ring: list) -> list:
    r = [list(map(float, p[:2])) for p in ring]
    return r if _area(r) > 0 else list(reversed(r))


def _inside(p, ring) -> bool:
    x, y = p
    c = False
    n = len(ring)
    for i in range(n):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / ((y2 - y1) or 1e-12) + x1:
            c = not c
    return c


def _on_segment(p, a, b, tol=TOL) -> float | None:
    ax, ay = a
    bx, by = b
    L = math.dist(a, b)
    if L < 1e-9:
        return None
    t = ((p[0] - ax) * (bx - ax) + (p[1] - ay) * (by - ay)) / (L * L)
    if t < -tol / L or t > 1 + tol / L:
        return None
    qx, qy = ax + (bx - ax) * t, ay + (by - ay) * t
    return t * L if math.dist(p, (qx, qy)) <= tol else None


def zones(h: dict) -> list:
    out = []
    storeys = {s["id"]: s for s in h["storeys"]}
    spaces = [e for e in h["elements"].values() if e["kind"] == "space" and M.visible(h, e)]
    if spaces:
        for e in spaces:
            out.append({"id": e["id"], "name": e["name"] or e["id"], "storey": e["storey"], "outline": _ccw(e["outline"]), "z0": M.base_z(h, e), "height": float(e["height"])})
    else:
        elev = sorted(s["elevation"] for s in h["storeys"])
        for e in h["elements"].values():
            if e["kind"] == "slab" and M.visible(h, e):
                s = storeys[e["storey"]]
                z0 = M.base_z(h, e)
                nxt = [v for v in elev if v > s["elevation"] + 1.0]
                height = (nxt[0] - s["elevation"]) if nxt else float(s["height"])
                out.append({"id": "Z" + e["id"], "name": "%s %s" % (s["name"], e["name"] or e["id"]), "storey": e["storey"], "outline": _ccw(e["outline"]), "z0": z0, "height": height})
    if not out:
        raise PerformError("Add spaces, or slabs on each storey, so the building has zones to analyse.")
    return out


def _wall_for(h: dict, a, b, z0: float, z1: float) -> dict | None:
    best = None
    for e in h["elements"].values():
        if e["kind"] != "wall" or not M.visible(h, e):
            continue
        base = M.base_z(h, e)
        if min(z1, base + e["height"]) - max(z0, base) < 100.0:
            continue
        if e.get("bulge"):
            if best is None and all(W.nearest(e, p)[0] <= TOL + e["thickness"] for p in (a, b)):
                best = e
            continue
        sa, sb = _on_segment(a, e["start"], e["end"], TOL + e["thickness"]), _on_segment(b, e["start"], e["end"], TOL + e["thickness"])
        if sa is not None and sb is not None:
            if best is None or e.get("external") and not best.get("external"):
                best = e
    return best


def model(h: dict, own: dict | None = None) -> dict:
    zs = zones(h)
    cons = EV.Constructions(h, own or {})
    surfaces = []
    ground = min(s["elevation"] for s in h["storeys"])

    def pair(first: dict, other: dict, mirror: list, kind: str) -> None:
        n = len(surfaces)
        surfaces.append({**first, "pair": n + 1})
        surfaces.append({**first, "type": kind, "zone": other["id"], "other": first["zone"], "poly": mirror, "openings": [], "pair": n, "back": True})

    def strip(a, b, z0: float, z1: float) -> list:
        return [[a[0], a[1], z1], [a[0], a[1], z0], [b[0], b[1], z0], [b[0], b[1], z1]]

    for z in zs:
        ring, z0, z1 = z["outline"], z["z0"], z["z0"] + z["height"]
        n = len(ring)
        runs = []
        for i in range(n):
            a, b = ring[i], ring[(i + 1) % n]
            L = math.dist(a, b)
            if L < 1.0:
                continue
            u = ((b[0] - a[0]) / L, (b[1] - a[1]) / L)
            for t0, t1, other, off in EV.spans(a, b, z, [o for o in zs if o is not z]):
                p, q = [a[0] + u[0] * t0, a[1] + u[1] * t0], [a[0] + u[0] * t1, a[1] + u[1] * t1]
                if other is None:
                    runs.append((p, q, z0, z1))
                    continue
                lo, hi = max(z0, other["z0"]), min(z1, other["z0"] + other["height"])
                if lo - z0 > 100.0:
                    runs.append((p, q, z0, lo))
                if z1 - hi > 100.0:
                    runs.append((p, q, hi, z1))
                if z["id"] > other["id"]:
                    continue
                wall = _wall_for(h, p, q, lo, hi)
                side = [[c[0] + u[1] * off, c[1] - u[0] * off] for c in (q, p)]
                pair({"type": "InteriorWall", "zone": z["id"], "other": other["id"], "poly": strip(p, q, lo, hi), "wall": wall["id"] if wall else None, "openings": [], "con": cons.pick("InteriorWall", wall)}, other, strip(*side, lo, hi), "InteriorWall")
        for a, b, z0, z1 in runs:
            wall = _wall_for(h, a, b, z0, z1)
            kind = "UndergroundWall" if z1 <= ground + 1.0 else "ExteriorWall"
            s = {"type": kind, "zone": z["id"], "other": None, "poly": strip(a, b, z0, z1), "wall": wall["id"] if wall else None, "openings": [], "con": cons.pick(kind, wall)}
            if wall and kind == "ExteriorWall":
                L = math.dist(a, b)
                for o in h["elements"].values():
                    if o["kind"] not in ("window", "door") or o.get("host") != wall["id"] or not M.visible(h, o):
                        continue
                    c = W.frame_at(wall, float(o["at"]), float(o["width"]))[0][:2]
                    t = _on_segment(c, a, b, TOL + wall["thickness"])
                    if t is None:
                        continue
                    lo, hi = max(t - o["width"] / 2.0, 1.0), min(t + o["width"] / 2.0, L - 1.0)
                    zb = max(z0 + 1.0, M.base_z(h, wall) + o["sill"])
                    zt = min(zb + o["height"], z1 - 1.0)
                    if hi - lo < 10 or zt - zb < 10:
                        continue
                    ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
                    p = lambda d: (a[0] + ux * d, a[1] + uy * d)
                    s["openings"].append({"id": o["id"], "type": "FixedWindow" if o["kind"] == "window" else "NonSlidingDoor",
                                          "poly": [[*p(lo), zt], [*p(lo), zb], [*p(hi), zb], [*p(hi), zt]], "width": hi - lo, "height": zt - zb, "glazing": EV.glazing(h, o)})
            surfaces.append(s)
        z0, z1 = z["z0"], z["z0"] + z["height"]
        up, down = EV.section(ring), EV.section(ring)
        for o in zs:
            if o is z:
                continue
            if -1.0 <= o["z0"] - z1 <= EV.GAP:
                both = up ^ EV.section(o["outline"])
                for part in EV.pieces(both):
                    slab = EV.cover(h, ("slab",), _spot(part), o["z0"], EV.GAP)
                    pair({"type": "Ceiling", "zone": z["id"], "other": o["id"], "poly": [[p[0], p[1], z1] for p in part], "wall": None, "openings": [], "con": cons.pick("Ceiling", slab)}, o, [[p[0], p[1], o["z0"]] for p in reversed(part)], "InteriorFloor")
                up = up - EV.section(o["outline"])
            if -1.0 <= z0 - (o["z0"] + o["height"]) <= EV.GAP:
                down = down - EV.section(o["outline"])
        up, down = EV.broad(up), EV.broad(down)
        for part in EV.pieces(up):
            over = EV.cover(h, ("roof", "slab"), _spot(part), z1, 1500.0)
            surfaces.append({"type": "Roof", "zone": z["id"], "other": None, "poly": [[p[0], p[1], z1] for p in part], "openings": [], "con": cons.pick("Roof", over)})
        for part in EV.pieces(down):
            kind = "SlabOnGrade" if z0 <= ground + 1.0 else "RaisedFloor"
            surfaces.append({"type": kind, "zone": z["id"], "other": None, "poly": [[p[0], p[1], z0] for p in reversed(part)], "openings": [], "con": cons.pick(kind, EV.cover(h, ("slab",), _spot(part), z0, 600.0))})
    for z in zs:
        z["area"] = abs(_area(z["outline"]))
        z["volume"] = z["area"] * z["height"]
    for s in surfaces:
        s["area"] = poly_area(s["poly"]) / 1e6
        s["u"] = EV.u_of(cons.all[s["con"]], s["type"])
    return {"zones": zs, "surfaces": surfaces, "ground": ground, "constructions": cons.all}


def _spot(ring: list) -> tuple:
    c = _centroid(ring)
    if _inside(c, ring):
        return c
    for i in range(len(ring)):
        a, b, d = ring[i - 1], ring[i], ring[(i + 1) % len(ring)]
        q = ((a[0] + 4.0 * b[0] + d[0]) / 6.0, (a[1] + 4.0 * b[1] + d[1]) / 6.0)
        if _inside(q, ring):
            return q
    return c


def _centroid(ring: list) -> tuple:
    return (sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring))


def poly_area(poly: list) -> float:
    nx = ny = nz = 0.0
    n = len(poly)
    for i in range(n):
        x1, y1, z1 = poly[i]
        x2, y2, z2 = poly[(i + 1) % n]
        nx += (y1 - y2) * (z1 + z2)
        ny += (z1 - z2) * (x1 + x2)
        nz += (x1 - x2) * (y1 + y2)
    return math.sqrt(nx * nx + ny * ny + nz * nz) / 2.0
