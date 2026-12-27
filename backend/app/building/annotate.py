import math

import numpy as np
import pyclipper

from app.building import drawings as D
from app.building import hlr, rooms, shapes, walls
from app.building import model as M

NOTES = ("dim", "angle", "text", "tag", "level", "line")
TAGS = ("mark", "type", "name", "number", "keynote", "fire", "area", "size", "material")
FLAT = ("plan",)
UPRIGHT = ("section", "elevation")
FILLS = ("", "room", "department", "occupancy", "floor", "zone")
PALETTE = (41, 81, 131, 171, 21, 61, 101, 151, 191, 231, 31, 71, 111, 141, 201, 241)


class NoteError(ValueError):
    pass


def line_of(h: dict, v: dict) -> tuple:
    if v["type"] == "elevation" and not v.get("p0"):
        p0, p1, depth = D.elevation_line(h, v["side"])
        return [float(p0[0]), float(p0[1])], [float(p1[0]), float(p1[1])], depth
    return v["p0"], v["p1"], v.get("depth", 20000.0)


def projector(h: dict, v: dict):
    if v["type"] in FLAT:
        return lambda p: (p[0], p[1])
    p0, p1, _ = line_of(h, v)
    L = math.dist(p0, p1)
    u = ((p1[0] - p0[0]) / L, (p1[1] - p0[1]) / L)
    return lambda p: ((p[0] - p0[0]) * u[0] + (p[1] - p0[1]) * u[1], p[2])


def _face(w: dict, side: int) -> tuple:
    a, b = w["start"], w["end"]
    u = walls._unit(a, b)
    o = w["thickness"] / 2.0 * side
    return (a[0] - u[1] * o, a[1] + u[0] * o), u


def _span(h: dict, e: dict) -> tuple:
    z = M.base_z(h, e)
    k = e["kind"]
    if k in ("wall", "column", "space", "curtain", "mass"):
        return z, M.top_z(h, e, e["height"])
    if k == "slab":
        return z - e["thickness"], z
    if k == "ceiling":
        return z + e["height"], z + e["height"] + e["thickness"]
    if k in ("stair", "ramp"):
        return z, z + e["rise"]
    return z, z


def spot(h: dict, ref: dict) -> tuple | None:
    t = ref.get("t")
    if t == "free":
        return tuple(ref["p"])
    if t == "grid":
        a, b = (next((g for g in h["grids"] if g["id"] == ref.get(k)), None) for k in ("g", "g2"))
        if a is None or (ref.get("g2") and b is None):
            return None
        if b is not None:
            try:
                p = M.grid_point(h, a["name"], b["name"])
            except M.BuildingError:
                return None
            return p[0], p[1], 0.0
        from app.building import authoring

        q = authoring.geom(a)
        u = walls._unit(q[0], q[-1])
        return q[0][0] + u[0] * ref.get("d", 0.0), q[0][1] + u[1] * ref.get("d", 0.0), 0.0
    if t == "corner":
        a, b = h["elements"].get(ref["a"][0]), h["elements"].get(ref["b"][0])
        if a is None or b is None:
            return None
        p, u = _face(a, ref["a"][1])
        q, w = _face(b, ref["b"][1])
        hit = walls._meet(p, u, q, w)
        if hit is None:
            return None
        return hit[0], hit[1], _span(h, a)[ref.get("z", 0)]
    e = h["elements"].get(ref.get("e") or "")
    if e is None:
        return None
    if t == "face":
        L = walls.length(e)
        s = ref["d"] if ref.get("end", 0) == 0 else L - ref["d"]
        if abs(e.get("bulge") or 0.0) < 1e-9:
            u = walls._unit(e["start"], e["end"])
            c, n = (e["start"][0] + u[0] * s, e["start"][1] + u[1] * s), (-u[1], u[0])
        else:
            c, _, n = walls.at(e, min(max(s, 0.0), L))
        o = e["thickness"] / 2.0 * ref.get("s", 0)
        return c[0] + n[0] * o, c[1] + n[1] * o, _span(h, e)[ref.get("z", 0)]
    if t == "jamb":
        host = h["elements"].get(e.get("host") or "")
        if host is None:
            return None
        c, d, n, _ = walls.frame_at(host, e["at"], e["width"])
        x, o = e["width"] / 2.0 * ref.get("x", 0), host["thickness"] / 2.0 * ref.get("s", 0)
        z = M.base_z(h, host) + e["sill"] + (e["height"] if ref.get("z") else 0.0)
        return c[0] + d[0] * x + n[0] * o, c[1] + d[1] * x + n[1] * o, z
    if t == "vert":
        ring = e.get("outline") or ([e["start"], e["end"]] if e.get("start") and e.get("end") else [])
        if e["kind"] == "roof" and ref["i"] >= 1000:
            tops = _ridge(e)
            if ref["i"] - 1000 >= len(tops):
                return None
            p = tops[ref["i"] - 1000]
            return p[0], p[1], M.base_z(h, e) + p[2] + (shapes._lift(e) if ref.get("z") else 0.0)
        if ref["i"] >= len(ring):
            return None
        return ring[ref["i"]][0], ring[ref["i"]][1], _span(h, e)[ref.get("z", 0)]
    if t == "at":
        p = e.get("at")
        if not isinstance(p, (list, tuple)):
            return None
        dx, dy = 0.0, 0.0
        if e["kind"] == "column":
            a = math.radians(e.get("rotation", 0.0))
            x, y = e["profile"]["w"] / 2.0 * ref.get("x", 0), e["profile"]["d"] / 2.0 * ref.get("y", 0)
            dx, dy = x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)
        return p[0] + dx, p[1] + dy, _span(h, e)[ref.get("z", 0)]
    if t == "mid":
        return middle(h, e)
    return None


def _ridge(e: dict) -> list:
    seen, out = set(), []
    for _, f in shapes.faces(e) or []:
        for p in f:
            k = (round(p[0]), round(p[1]))
            if p[2] > 1.0 and k not in seen:
                seen.add(k)
                out.append(p)
    return sorted(out)


def middle(h: dict, e: dict) -> tuple:
    z0, z1 = _span(h, e)
    z = (z0 + z1) / 2.0
    if e["kind"] == "wall":
        c, _, _ = walls.at(e, walls.length(e) / 2.0)
        return c[0], c[1], z
    if e["kind"] in M.HOSTED or (e["kind"] == "opening" and e.get("width")):
        host = h["elements"][e["host"]]
        c, _, _, _ = walls.frame_at(host, e["at"], e["width"])
        return c[0], c[1], M.base_z(h, host) + e["sill"] + e["height"] / 2.0
    if e.get("outline"):
        c = rooms.seed(e["outline"], e.get("holes"))
        return c[0], c[1], z
    if isinstance(e.get("at"), (list, tuple)):
        return e["at"][0], e["at"][1], z
    if e.get("start") and e.get("end"):
        return (e["start"][0] + e["end"][0]) / 2.0, (e["start"][1] + e["end"][1]) / 2.0, M.base_z(h, e) + e.get("z", 0.0)
    if e.get("start"):
        return e["start"][0], e["start"][1], z
    path = e.get("path") or [[0.0, 0.0]]
    return path[0][0], path[0][1], z


def _wall_points(h: dict, here: list) -> list:
    sh = D.shapes_of(h)
    out = []
    for w in here:
        near = [o for o in here if o is not w and abs(o.get("bulge") or 0.0) < 1e-9]
        straight = abs(w.get("bulge") or 0.0) < 1e-9
        L = walls.length(w)
        for ring in (sh.joins.get(w["id"]) or {"rings": []})["rings"]:
            for p in ring:
                if not straight:
                    continue
                u = walls._unit(w["start"], w["end"])
                off = (p[0] - w["start"][0]) * -u[1] + (p[1] - w["start"][1]) * u[0]
                s = 1 if off > w["thickness"] / 2.0 - 0.5 else -1 if off < 0.5 - w["thickness"] / 2.0 else 0
                if not s:
                    continue
                along = (p[0] - w["start"][0]) * u[0] + (p[1] - w["start"][1]) * u[1]
                ref = None
                for o in near:
                    ou = walls._unit(o["start"], o["end"])
                    oo = (p[0] - o["start"][0]) * -ou[1] + (p[1] - o["start"][1]) * ou[0]
                    at = (p[0] - o["start"][0]) * ou[0] + (p[1] - o["start"][1]) * ou[1]
                    if abs(abs(oo) - o["thickness"] / 2.0) < 0.5 and abs(u[0] * ou[1] - u[1] * ou[0]) > 0.02 and -o["thickness"] - 1.0 < at < math.dist(o["start"], o["end"]) + o["thickness"] + 1.0:
                        ref = {"t": "corner", "a": [w["id"], s], "b": [o["id"], 1 if oo > 0 else -1]}
                        break
                if ref is None:
                    if w["thickness"] < along < L - w["thickness"]:
                        continue
                    end = 0 if along < L / 2.0 else 1
                    ref = {"t": "face", "e": w["id"], "s": s, "end": end, "d": along if end == 0 else L - along}
                out.append((ref, "wall corner"))
        for end in (0, 1):
            out.append(({"t": "face", "e": w["id"], "s": 0, "end": end, "d": 0.0}, "wall axis"))
    return out


def points(h: dict, v: dict) -> list:
    key = "pts:%s" % ([v.get(k) for k in ("type", "storey", "side", "p0", "p1", "depth")],)
    sh = D.shapes_of(h)
    cache = sh.__dict__.setdefault("snaps", {})
    if key in cache:
        return cache[key]
    flat = v["type"] in FLAT
    els = [e for e in h["elements"].values() if M.visible(h, e) and (not flat or e["storey"] == v["storey"])]
    got = []
    floors: dict = {}
    for w in els:
        if w["kind"] == "wall":
            floors.setdefault(w["storey"], []).append(w)
    for group in floors.values():
        got += _wall_points(h, group)
    for e in els:
        k = e["kind"]
        if k in M.HOSTED or (k == "opening" and e.get("width")):
            got += [({"t": "jamb", "e": e["id"], "x": x, "s": s}, "jamb") for x in (-1, 1) for s in (-1, 1)] + [({"t": "jamb", "e": e["id"], "x": 0, "s": 0}, "opening centre")]
        elif k == "column":
            got += [({"t": "at", "e": e["id"], "x": x, "y": y}, "column corner" if x else "column centre") for x, y in ((0, 0), (-1, -1), (1, -1), (1, 1), (-1, 1))]
        elif k in ("slab", "roof", "ceiling", "space", "beam", "curtain", "opening"):
            n = len(e.get("outline") or [0, 0])
            if k != "space" or flat:
                got += [({"t": "vert", "e": e["id"], "i": i}, "%s corner" % k) for i in range(n)]
            if k == "roof" and not flat:
                got += [({"t": "vert", "e": e["id"], "i": 1000 + i}, "roof ridge") for i in range(len(_ridge(e)))]
        elif k == "object":
            got.append(({"t": "at", "e": e["id"]}, "object"))
    if flat:
        gs = h["grids"]
        for i, a in enumerate(gs):
            for b in gs[i + 1:]:
                got.append(({"t": "grid", "g": a["id"], "g2": b["id"]}, "grid crossing"))
    to = projector(h, v)
    out = []
    p0, p1, depth = (None, None, 0.0) if flat else line_of(h, v)
    for ref, label in got:
        for z in (0,) if flat else (0, 1):
            r = ref if flat else {**ref, "z": z}
            q = spot(h, r)
            if q is None:
                continue
            if not flat:
                L = math.dist(p0, p1)
                n = (-(p1[1] - p0[1]) / L, (p1[0] - p0[0]) / L)
                away = (q[0] - p0[0]) * n[0] + (q[1] - p0[1]) * n[1]
                if not -50.0 <= away <= depth:
                    continue
            c = to(q)
            out.append((c[0], c[1], r, label))
    arr = (np.array([[o[0], o[1]] for o in out]) if out else np.zeros((0, 2)), out)
    cache[key] = arr
    return arr


def snap(h: dict, v: dict, p, tol: float) -> dict:
    arr, rows = points(h, v)
    if len(rows):
        d = np.hypot(arr[:, 0] - p[0], arr[:, 1] - p[1])
        i = int(np.argmin(d))
        if d[i] <= tol:
            return {"p": [rows[i][0], rows[i][1]], "ref": rows[i][2], "label": rows[i][3]}
    if v["type"] in FLAT:
        best = None
        for w in h["elements"].values():
            if w["kind"] != "wall" or w["storey"] != v["storey"] or not M.visible(h, w):
                continue
            d, s, side = walls.nearest(w, p)
            for o in (-1, 0, 1):
                gap = abs(d * side - w["thickness"] / 2.0 * o)
                if gap <= tol * 0.7 and (best is None or gap < best[0]):
                    L = walls.length(w)
                    end = 0 if s < L / 2.0 else 1
                    best = (gap, {"t": "face", "e": w["id"], "s": o, "end": end, "d": s if end == 0 else L - s}, "wall face" if o else "wall axis")
        for g in h["grids"]:
            if g.get("kind") == "arc":
                continue
            from app.building import authoring

            q = authoring.geom(g)
            u = walls._unit(q[0], q[-1])
            gap = abs((p[0] - q[0][0]) * -u[1] + (p[1] - q[0][1]) * u[0])
            if gap <= tol * 0.7 and (best is None or gap < best[0]):
                best = (gap, {"t": "grid", "g": g["id"], "d": (p[0] - q[0][0]) * u[0] + (p[1] - q[0][1]) * u[1]}, "grid line")
        if best:
            q = spot(h, best[1])
            return {"p": [q[0], q[1]], "ref": best[1], "label": best[2]}
    else:
        for s in h["storeys"]:
            if abs(p[1] - s["elevation"]) <= tol:
                return {"p": [p[0], s["elevation"]], "ref": {"t": "storey", "l": s["id"], "x": p[0]}, "label": s["name"]}
    return {"p": [p[0], p[1]], "ref": {"t": "view", "p": [p[0], p[1]]}, "label": ""}


def place(h: dict, v: dict, ref: dict) -> tuple | None:
    if ref.get("t") == "view":
        return tuple(ref["p"])
    if ref.get("t") == "storey":
        s = next((s for s in h["storeys"] if s["id"] == ref["l"]), None)
        return None if s is None else (ref["x"], s["elevation"])
    q = spot(h, ref)
    return None if q is None else projector(h, v)(q)


def _reanchor(d, h: dict, change) -> None:
    from app.building import plandims

    plandims.turned(h, change)
    raw = d.header.get("SHEETS")
    if not isinstance(raw, dict) or not any(v.get("notes") for v in (raw.get("views") or {}).values()):
        return
    S = M.clone(raw)
    for v in S["views"].values():
        for n in v.get("notes") or []:
            if n.get("refs"):
                n["refs"] = [change(r) for r in n["refs"]]
            if n.get("to"):
                n["to"] = change(n["to"])
    if S != raw:
        d.set_header("SHEETS", S)


def turned(d, h: dict, ids: list) -> None:
    """Dimensions keep their places on walls that swapped their sides."""
    def change(r: dict) -> dict:
        t = r.get("t")
        if t == "face" and r.get("e") in ids:
            return {**r, "s": -r.get("s", 0), "end": 1 - r.get("end", 0)}
        if t == "jamb" and (h["elements"].get(r.get("e")) or {}).get("host") in ids:
            return {**r, "x": -r.get("x", 0), "s": -r.get("s", 0)}
        if t == "corner":
            return {**r, **{k: [r[k][0], -r[k][1]] for k in ("a", "b") if r[k][0] in ids}}
        return r

    _reanchor(d, h, change)


def parted(d, h: dict, one: str, two: str) -> None:
    """Dimensions on the far part of a split wall belong to the new wall."""
    a = h["elements"][one]
    L = walls.length(a)

    def change(r: dict) -> dict:
        t = r.get("t")
        if t == "face" and r.get("e") == one:
            if r.get("end", 0):
                far = walls.length(h["elements"][two])
                return {**r, "e": two} if r["d"] <= far else {**r, "d": r["d"] - far}
            return {**r, "e": two, "d": r["d"] - L} if r["d"] > L else r
        if t == "corner" and one in (r["a"][0], r["b"][0]):
            p = spot(h, r)
            if p and walls.nearest(h["elements"][two], p)[0] < walls.nearest(a, p)[0] - 1.0:
                return {**r, **{k: [two, r[k][1]] for k in ("a", "b") if r[k][0] == one}}
        return r

    _reanchor(d, h, change)


def _ref(raw) -> dict:
    if not isinstance(raw, dict) or raw.get("t") not in ("free", "view", "storey", "grid", "corner", "face", "jamb", "vert", "at", "mid"):
        raise NoteError("A point of a note comes from snap.")
    out = {}
    for k, val in raw.items():
        if k in ("t", "e", "g", "g2", "l"):
            out[k] = str(val)[:40]
        elif k in ("a", "b"):
            out[k] = [str(val[0])[:40], 1 if int(val[1]) > 0 else -1]
        elif k == "p":
            out[k] = [float(c) for c in val[:3]]
        elif k in ("s", "x", "y", "z", "i", "end"):
            out[k] = float(val) if raw["t"] == "storey" else int(val)
        elif k == "d":
            out[k] = float(val)
    return out


def normal(h: dict, v: dict, raw: dict, old: dict | None = None) -> dict:
    r = {**(old or {}), **{k: x for k, x in raw.items() if x is not None}}
    t = str(r.get("type") or "")
    if t not in NOTES:
        raise NoteError("A note is one of %s." % ", ".join(NOTES))
    if v["type"] not in (*FLAT, *UPRIGHT, "axon"):
        raise NoteError("Notes go on plans, sections, elevations and 3D views.")
    n = {"type": t}
    if t in ("dim", "angle"):
        n["refs"] = [_ref(x) for x in r.get("refs") or []]
        if len(n["refs"]) < (3 if t == "angle" else 2) or len(n["refs"]) > 60:
            raise NoteError("A dimension has two points or more, an angle three.")
        got = [place(h, v, x) for x in n["refs"]]
        if any(q is None for q in got):
            if not old:
                raise NoteError("One of the points is gone.")
            n["last"] = old.get("last") or []
        else:
            n["last"] = [[round(q[0], 3), round(q[1], 3)] for q in got]
        if t == "dim":
            d = r.get("dir")
            if d not in ("h", "v", "a"):
                a, b = n["last"][0], n["last"][-1]
                d = "h" if abs(a[1] - b[1]) < 1.0 else "v" if abs(a[0] - b[0]) < 1.0 else "a"
            n["dir"] = d
            u, m = _axes(d, n["last"])
            if r.get("at") is not None and (raw.get("at") is not None or old is None):
                n["off"] = round((float(r["at"][0]) - n["last"][0][0]) * m[0] + (float(r["at"][1]) - n["last"][0][1]) * m[1], 3)
            else:
                n["off"] = float(r.get("off", 1000.0))
        else:
            n["r"] = float(r.get("r") or (math.dist(raw["at"], n["last"][1]) if raw.get("at") else 1000.0))
        if r.get("s"):
            n["s"] = str(r["s"])[:60]
        return n
    if t == "line":
        n["refs"] = [_ref(x) for x in r.get("refs") or []]
        if len(n["refs"]) < 2 or len(n["refs"]) > 400:
            raise NoteError("A line has two points or more.")
        n["dashed"], n["closed"] = bool(r.get("dashed")), bool(r.get("closed"))
        n["fill"] = str(r.get("fill") or "")[:20]
        return n
    to = r.get("to")
    if t == "tag":
        eid = str(r.get("e") or (to or {}).get("e") or "")
        e = h["elements"].get(eid)
        if e is None:
            raise NoteError("A tag names an element.")
        n["e"] = eid
        n["what"] = str(r.get("what") or "mark")
        if n["what"] not in TAGS:
            raise NoteError("A tag shows %s." % ", ".join(TAGS))
        to = {"t": "mid", "e": eid}
    n["to"] = _ref(to or {"t": "view", "p": list(r.get("p") or [0.0, 0.0])})
    base = place(h, v, n["to"]) or (r.get("last") or [0.0, 0.0])
    n["last"] = [round(base[0], 3), round(base[1], 3)]
    p = raw.get("p")
    n["d"] = [round(float(p[0]) - base[0], 3), round(float(p[1]) - base[1], 3)] if p is not None else [float(x) for x in r.get("d") or [0.0, 0.0]]
    n["leader"] = bool(r.get("leader", t == "tag" and math.hypot(*n["d"]) > 1.0))
    if t == "text":
        n["s"] = str(r.get("s") or "").strip()[:2000]
        if not n["s"]:
            raise NoteError("Write the note's text.")
        n["h"] = M.num(r.get("h", 2.5), "text height", 1.0, 50.0)
    return n


def _axes(d: str, pts: list) -> tuple:
    if d == "h":
        return (1.0, 0.0), (0.0, 1.0)
    if d == "v":
        return (0.0, 1.0), (-1.0, 0.0)
    a, b = pts[0], pts[-1]
    L = math.dist(a, b) or 1.0
    u = ((b[0] - a[0]) / L, (b[1] - a[1]) / L)
    return u, (-u[1], u[0])


def label(h: dict, S: dict, e: dict, what: str) -> str:
    t = (h.get("types") or {}).get(e.get("type") or "") or {}
    if what == "type":
        return t.get("name") or str(e.get("material") or e["kind"].capitalize())
    if what == "name":
        return e.get("name") or e["id"]
    if what == "number":
        return e.get("number") or e["id"]
    if what == "keynote":
        return e.get("keynote") or t.get("keynote") or "?"
    if what == "fire":
        return t.get("fire") or "?"
    if what == "area":
        return "%.2f m2" % (rooms.measure(h, e)["area_m2"] if e.get("outline") and e.get("height") else abs(M.area(e.get("outline") or [[0, 0], [0, 0], [0, 0]])) / 1e6)
    if what == "size":
        return "%g x %g" % (e["width"], e["height"]) if "width" in e and "height" in e else "%g" % e.get("thickness", 0.0)
    if what == "material":
        return str(e.get("material") or "")
    return e.get("number") or e["id"]


def pieces(h: dict, v: dict, n: dict) -> list:
    """What draws one dimension of a plan."""
    got = [place(h, v, r) for r in n["refs"]]
    last = n.get("last") or []
    pts = [q if q is not None else tuple(last[i]) if i < len(last) else None for i, q in enumerate(got)]
    if any(q is None for q in pts):
        return []
    return _chain(pts, n, float(v["scale"]), "A-ANNO-LOST" if any(q is None for q in got) else "A-DIMS")


def _from_plan(h: dict, v: dict) -> list:
    """The dimensions drawn in the plan of a storey show on every sheet view of it, unless the view leaves dimensions out."""
    if v["type"] not in FLAT or not v.get("dims", True):
        return []
    out = [p for n in ((h.get("plan") or {}).get("notes") or {}).get(v.get("storey")) or [] for p in pieces(h, v, n)]
    return clip(out, v["crop"], float(v["scale"]), False) if out and v.get("crop") else out


def prims(h: dict, S: dict, v: dict) -> list:
    out = _from_plan(h, v)
    s = float(v["scale"])
    for n in v.get("notes") or []:
        if n["type"] in ("dim", "angle", "line"):
            got = [place(h, v, r) for r in n["refs"]]
            lost = any(q is None for q in got)
            pts = [q if q is not None else tuple(n["last"][i]) if i < len(n.get("last") or []) else None for i, q in enumerate(got)]
            if any(q is None for q in pts):
                continue
            layer = "A-ANNO-LOST" if lost else "A-DIMS"
            if n["type"] == "line":
                out.append({"k": "pg" if n.get("closed") else "pl", "L": "A-DETL-DASH" if n.get("dashed") else "A-DETL", "e": "", "pts": [list(q) for q in pts], "n": n["id"]})
                if n.get("closed") and n.get("fill"):
                    out.append({"k": "h", "L": "A-DETL-PATT", "e": "", "loops": [[list(q) for q in pts]], "solid": n["fill"] == "SOLID", "pattern": n["fill"], "n": n["id"]})
                continue
            if n["type"] == "angle":
                got = _angle(pts, n, s, layer)
            else:
                got = _chain(pts, n, s, layer)
            out += [{**g, "n": n["id"]} for g in got]
            continue
        base = place(h, v, n["to"])
        lost = base is None
        base = base or tuple(n["last"])
        p = (base[0] + n["d"][0], base[1] + n["d"][1])
        layer = "A-ANNO-LOST" if lost else "A-ANNO-NOTE" if n["type"] == "text" else "A-TAGS"
        if n["type"] == "level":
            r = 1.6 * s
            z = base[1] if v["type"] in UPRIGHT else (spot(h, n["to"]) or (0, 0, 0))[2]
            out += [{"k": "h", "L": layer, "e": "", "n": n["id"], "loops": [[[p[0], p[1]], [p[0] - r, p[1] + r], [p[0] + r, p[1] + r]]], "solid": True},
                    {"k": "t", "L": layer, "e": "", "n": n["id"], "p": [p[0] + 2.2 * s, p[1] + 0.6 * s], "s": "%+.3f" % (z / 1000.0), "h": 2.0, "al": "bl"}]
            if n["leader"]:
                out.append({"k": "pl", "L": layer, "e": "", "n": n["id"], "pts": [list(base), list(p)]})
            continue
        if n["type"] == "tag":
            e = h["elements"].get(n["e"])
            txt = label(h, S, e, n["what"]) if e else "?"
            out.append({"k": "t", "L": layer, "e": n["e"], "n": n["id"], "p": list(p), "s": txt, "h": 2.0, "al": "mc", "box": True})
            half = (len(txt) * 2.0 * 0.75 + 2.0) / 2.0 * s
            tall = 2.0 * s
        else:
            rows = n["s"].split("\n")
            for i, row in enumerate(rows):
                out.append({"k": "t", "L": layer, "e": "", "n": n["id"], "p": [p[0], p[1] - i * n["h"] * 1.6 * s], "s": row, "h": n["h"], "al": "bl"})
            half, tall = 0.0, 0.0
        if n["leader"] and math.dist(p, base) > 3.0 * s:
            dx, dy = base[0] - p[0], base[1] - p[1]
            k = min(half / abs(dx) if abs(dx) > 1e-9 else 9e9, tall / abs(dy) if abs(dy) > 1e-9 else 9e9, 1.0) if half else 0.0
            a = [p[0] + dx * k - (1.0 * s if not half else 0.0), p[1] + dy * k + (n.get("h", 0.0) * 0.4 * s if not half else 0.0)]
            out.append({"k": "pl", "L": layer, "e": "", "n": n["id"], "pts": [a, list(base)], "arrow": True})
    return out


def _chain(pts: list, n: dict, s: float, layer: str) -> list:
    u, m = _axes(n["dir"], pts)
    key = lambda q: q[0] * u[0] + q[1] * u[1]
    order = sorted(pts, key=key)
    level = pts[0][0] * m[0] + pts[0][1] * m[1] + n["off"]
    out = []
    feet = []
    for q in order:
        k = level - (q[0] * m[0] + q[1] * m[1])
        f = (q[0] + m[0] * k, q[1] + m[1] * k)
        if feet and math.dist(f, feet[-1][0]) < 0.5:
            continue
        feet.append((f, q, k))
    for f, q, k in feet:
        sg = 1.0 if k >= 0 else -1.0
        if abs(k) > 3.0 * s:
            out.append({"k": "pl", "L": layer, "e": "", "pts": [[q[0] + m[0] * sg * 1.5 * s, q[1] + m[1] * sg * 1.5 * s], [f[0] + m[0] * sg * 1.5 * s, f[1] + m[1] * sg * 1.5 * s]]})
        t = ((u[0] + m[0]) * 1.06 * s, (u[1] + m[1]) * 1.06 * s)
        out.append({"k": "pl", "L": layer, "e": "", "pts": [[f[0] - t[0], f[1] - t[1]], [f[0] + t[0], f[1] + t[1]]]})
    if len(feet) < 2:
        return out
    a, b = feet[0][0], feet[-1][0]
    out.append({"k": "pl", "L": layer, "e": "", "pts": [[a[0] - u[0] * 1.5 * s, a[1] - u[1] * 1.5 * s], [b[0] + u[0] * 1.5 * s, b[1] + u[1] * 1.5 * s]]})
    ang = math.degrees(math.atan2(u[1], u[0]))
    up = m
    if ang > 90.5 or ang < -89.5:
        ang += -180.0 if ang > 0 else 180.0
        up = (-m[0], -m[1])
    if n["dir"] == "v":
        ang, up = 90.0, (-1.0, 0.0)
    for (p, _, _), (q, _, _) in zip(feet, feet[1:]):
        L = math.dist(p, q)
        out.append({"k": "t", "L": layer, "e": "", "p": [(p[0] + q[0]) / 2.0 + up[0] * 0.8 * s, (p[1] + q[1]) / 2.0 + up[1] * 0.8 * s], "s": n.get("s") if n.get("s") and len(feet) == 2 else "%d" % round(L), "h": 2.0, "al": "bc", "rot": ang})
    return out


def _angle(pts: list, n: dict, s: float, layer: str) -> list:
    c = pts[1]
    a0, a1 = (math.atan2(q[1] - c[1], q[0] - c[0]) for q in (pts[0], pts[2]))
    if (a1 - a0) % (2.0 * math.pi) > math.pi:
        a0, a1 = a1, a0
    turn = (a1 - a0) % (2.0 * math.pi)
    r = n["r"]
    mid = a0 + turn / 2.0
    out = [{"k": "a", "L": layer, "e": "", "c": list(c), "r": r, "a0": a0, "a1": a0 + turn}, {"k": "t", "L": layer, "e": "", "p": [c[0] + (r + 2.5 * s) * math.cos(mid), c[1] + (r + 2.5 * s) * math.sin(mid)], "s": n.get("s") or "%.1f\u00b0" % math.degrees(turn), "h": 2.0, "al": "mc"}]
    for a in (a0, a0 + turn):
        out.append({"k": "pl", "L": layer, "e": "", "pts": [list(c), [c[0] + (r + 1.5 * s) * math.cos(a), c[1] + (r + 1.5 * s) * math.sin(a)]]})
    return out


def row_of(h: dict, v: dict, p0, p1) -> list:
    if v["type"] not in FLAT:
        raise NoteError("Dimension a row of walls on a plan.")
    L = math.dist(p0, p1)
    if L < 1.0:
        raise NoteError("Draw a line across the walls to dimension.")
    u = ((p1[0] - p0[0]) / L, (p1[1] - p0[1]) / L)
    hits = []
    for w in h["elements"].values():
        if w["kind"] != "wall" or w["storey"] != v["storey"] or not M.visible(h, w) or abs(w.get("bulge") or 0.0) > 1e-9:
            continue
        wl = walls.length(w)
        d = walls._unit(w["start"], w["end"])
        if abs(u[0] * d[1] - u[1] * d[0]) < 0.5:
            continue
        for s in (-1, 1):
            q, _ = _face(w, s)
            hit = walls._meet(p0, u, q, d)
            if hit is None:
                continue
            k = (hit[0] - p0[0]) * u[0] + (hit[1] - p0[1]) * u[1]
            a = (hit[0] - w["start"][0]) * d[0] + (hit[1] - w["start"][1]) * d[1]
            if -1.0 <= k <= L + 1.0 and -1.0 <= a <= wl + 1.0:
                end = 0 if a < wl / 2.0 else 1
                hits.append((k, {"t": "face", "e": w["id"], "s": s, "end": end, "d": a if end == 0 else wl - a}))
    hits.sort(key=lambda x: x[0])
    if len(hits) < 2:
        raise NoteError("The line crosses fewer than two wall faces.")
    return [r for _, r in hits]


def clip(prims_: list, box: list, scale: float, frame: bool = True) -> list:
    x0, y0, x1, y1 = box
    ring = [hlr.ints([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])]
    out = []
    for p in prims_:
        if p.get("paper"):
            out.append(p)
            continue
        if p["k"] in ("pl", "pg"):
            pts = p["pts"] + ([p["pts"][0]] if p["k"] == "pg" else [])
            if all(x0 <= q[0] <= x1 and y0 <= q[1] <= y1 for q in pts):
                out.append(p)
                continue
            out += [{**p, "k": "pl", "pts": hlr.floats(q)} for q in hlr.clip_open([hlr.ints(pts)], ring, pyclipper.CT_INTERSECTION)]
        elif p["k"] == "h":
            pc = pyclipper.Pyclipper()
            try:
                pc.AddPaths([hlr.ints(q) for q in p["loops"]], pyclipper.PT_SUBJECT, True)
            except pyclipper.ClipperException:
                continue
            pc.AddPaths(ring, pyclipper.PT_CLIP, True)
            got = pc.Execute(pyclipper.CT_INTERSECTION, pyclipper.PFT_EVENODD, pyclipper.PFT_NONZERO)
            if got:
                out.append({**p, "loops": [hlr.floats(q) for q in got]})
        else:
            c = p.get("p") or p.get("c")
            if x0 <= c[0] <= x1 and y0 <= c[1] <= y1:
                out.append(p)
    if frame:
        out.append({"k": "pg", "L": "A-ANNO-CROP", "e": "", "pts": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]})
    return out


def fill_key(h: dict, e: dict, by: str, kind: str = "") -> str:
    from app.building import zones

    if by == "zone":
        z = zones.of(h, e["id"], kind)
        return z[0]["name"] if z else ""
    if by == "floor":
        return (e.get("finishes") or {}).get("floor", "")
    if by == "room":
        return e.get("name") or ""
    return e.get(by) or ""


def fills(h: dict, storeys, by: str) -> dict:
    keys = sorted({fill_key(h, e, by) for e in h["elements"].values() if e["kind"] == "space" and M.visible(h, e) and (not storeys or e["storey"] in storeys)} - {""})
    named = {z["name"]: z["color"] for z in (h.get("zones") or {}).values() if z.get("color")} if by == "zone" else {}
    return {k: named.get(k) or PALETTE[i % len(PALETTE)] for i, k in enumerate(keys)}


def area_fill(h: dict, v: dict) -> list:
    by = v.get("fill") or ""
    if not by:
        return []
    colours = fills(h, None, by)
    out = []
    for e in h["elements"].values():
        if e["kind"] == "space" and e["storey"] == v["storey"] and M.visible(h, e):
            k = fill_key(h, e, by)
            if k in colours:
                out.append({"k": "h", "L": "A-AREA-PATT", "e": e["id"], "loops": [e["outline"], *(e.get("holes") or [])], "solid": True, "color": colours[k]})
    return out


def legend(h: dict, S: dict, v: dict) -> list:
    of = v["of"]
    rows = []
    if of in ("room", "department", "occupancy", "floor", "zone"):
        cols = fills(h, None, of)
        area = {k: 0.0 for k in cols}
        for e in h["elements"].values():
            if e["kind"] == "space" and M.visible(h, e):
                k = fill_key(h, e, of)
                if k in area:
                    area[k] += rooms.measure(h, e)["area_m2"]
        head = ["", {"room": "Room", "department": "Department", "occupancy": "Occupancy", "floor": "Floor finish", "zone": "Zone"}[of], "Area m2"]
        widths = [14.0, 60.0, 24.0]
        rows = [[("fill", c), k, "%.2f" % area[k]] for k, c in cols.items()]
    elif of == "keynote":
        used = {}
        for e in h["elements"].values():
            k = label(h, S, e, "keynote")
            if k != "?":
                used[k] = (S.get("keynotes") or {}).get(k, "")
        head, widths = ["Keynote", "Description"], [24.0, 110.0]
        rows = [[k, t] for k, t in sorted(used.items())]
    else:
        from app.perform import constructions as C

        n: dict = {}
        for e in h["elements"].values():
            if e.get("type") and e["kind"] == of:
                n[e["type"]] = n.get(e["type"], 0) + 1
        types = sorted((t for t in h["types"].values() if t["kind"] == of and t["id"] in n), key=lambda t: t["name"])
        if of in ("wall", "slab", "roof", "ceiling"):
            head, widths = ["Section", "Type", "Build-up", "mm", "U", "Fire"], [30.0, 46.0, 86.0, 14.0, 14.0, 22.0]
            rows = [[("layers", t), t["name"], " + ".join("%s %g" % (l["material"], l["thickness"]) for l in t.get("layers") or [{"material": t["material"], "thickness": t["thickness"]}]), "%g" % t["thickness"],
                     "%.2f" % (t.get("u_value") or C.u_of_layers(t.get("layers") or [{"material": t["material"], "thickness": t["thickness"]}], of)), t.get("fire", "")] for t in types]
        else:
            head, widths = ["Type", "Size", "Material", "U", "Fire", "No."], [56.0, 34.0, 34.0, 14.0, 22.0, 12.0]
            rows = [[t["name"], "%g x %g" % (t["width"], t["height"]) if "width" in t and "height" in t else (t.get("profile") or {}).get("name") or "", t.get("material", ""), "%.2f" % t["u_value"] if t.get("u_value") else "", t.get("fire", ""), str(n[t["id"]])] for t in types]
    if not rows:
        rows = [["", "Nothing to list", *[""] * (len(head) - 2)]]
    rh = 9.0 if of in ("wall", "slab", "roof", "ceiling") else 6.0
    return _table(head, widths, rows, rh)


def _table(head: list, widths: list, rows: list, rh: float) -> list:
    W, H = sum(widths), rh * (len(rows) + 1)
    P = {"L": "A-ANNO-TABL", "e": "", "paper": True}
    out = [{"k": "pg", **P, "pts": [[0, 0], [W, 0], [W, H], [0, H]]}]
    out += [{"k": "pl", **P, "pts": [[0, H - i * rh], [W, H - i * rh]]} for i in range(1, len(rows) + 1)]
    x = 0.0
    for w in widths[:-1]:
        x += w
        out.append({"k": "pl", **P, "pts": [[x, 0], [x, H]]})
    for i, r in enumerate([head, *rows]):
        x, y = 0.0, H - (i + 0.5) * rh
        for w, c in zip(widths, r):
            if isinstance(c, tuple) and c[0] == "fill":
                out.append({"k": "h", **P, "loops": [[[x + 1.5, y - rh * 0.32], [x + w - 1.5, y - rh * 0.32], [x + w - 1.5, y + rh * 0.32], [x + 1.5, y + rh * 0.32]]], "solid": True, "color": c[1]})
            elif isinstance(c, tuple):
                t = c[1]
                ls = t.get("layers") or [{"material": t["material"], "thickness": t["thickness"]}]
                k = (w - 4.0) / sum(l["thickness"] for l in ls)
                at = x + 2.0
                for l in ls:
                    d = l["thickness"] * k
                    ring = [[at, y - rh * 0.36], [at + d, y - rh * 0.36], [at + d, y + rh * 0.36], [at, y + rh * 0.36]]
                    if d > 0.6:
                        out.append({"k": "h", **P, "loops": [ring], "solid": False, "pattern": D.hatch_of(l["material"])})
                    out.append({"k": "pg", **P, "pts": ring})
                    at += d
            else:
                room = max(4, int((w - 2.0) / 1.75))
                txt = str(c)
                size = 2.5 if i == 0 else 2.0
                if len(txt) > room:
                    size = max(1.2, size * room / len(txt))
                    txt = txt[:int(room * 2.0 / size) + 4]
                out.append({"k": "t", **P, "p": [x + 1.5, y], "s": txt, "h": size, "al": "ml"})
            x += w
    return out
