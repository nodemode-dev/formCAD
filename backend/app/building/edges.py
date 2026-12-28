"""Outlines that follow walls: each edge of a floor, ceiling, roof or opening may be tied to one side of a wall."""
import math

import pyclipper

from app.building import model as M
from app.building import holding, rooms, walls

KINDS = ("slab", "ceiling", "roof", "opening")
SIDES = ("outer", "middle", "inner")
CURTAIN = 150.0
SHORT = 500.0
Q = 1000.0


def thick(w: dict) -> float:
    return float(w.get("thickness") or CURTAIN)


def _curved(w: dict) -> bool:
    return abs(float(w.get("bulge") or 0.0)) > 1e-9


def keep(h: dict, raw: dict, e: dict) -> None:
    rows = raw.get("bound")
    if not rows or not e.get("outline") or len(rows) != len(e["outline"]):
        return
    out = []
    for r in rows:
        w = h["elements"].get(str((r or {}).get("w") or "")) if isinstance(r, dict) else None
        if w is None or w["kind"] not in ("wall", "curtain"):
            out.append(None)
            continue
        rec = {"w": w["id"], "d": -1 if r.get("d") == -1 else 1, "o": M.num(r.get("o", 0.0), "distance from the wall")}
        if r.get("c") in (0, 1):
            rec["c"] = int(r["c"])
        else:
            rec["f"] = max(-1, min(1, int(M.num(r.get("f", 0), "side", -1, 1))))
        out.append(rec)
    if any(out):
        e["bound"] = out


def _path(w: dict, r: dict) -> list:
    if "c" in r:
        p, d, n = walls.at(w, walls.length(w) if r["c"] else 0.0)
        s = r["o"] * (1.0 if r["c"] else -1.0)
        t = thick(w) / 2.0
        mid = (p[0] + d[0] * s, p[1] + d[1] * s)
        pts = [(mid[0] - n[0] * t, mid[1] - n[1] * t), (mid[0] + n[0] * t, mid[1] + n[1] * t)]
    else:
        pts = walls._side(walls._Wall({**w, "thickness": thick(w)}), r["f"] * thick(w) / 2.0 + r["o"])
    return pts if r["d"] > 0 else pts[::-1]


def _cross(p, u, q, v):
    den = u[0] * v[1] - u[1] * v[0]
    if abs(den) < 0.01:
        return None
    s = ((q[0] - p[0]) * v[1] - (q[1] - p[1]) * v[0]) / den
    return p[0] + u[0] * s, p[1] + u[1] * s


def _trim(path: list, q, v) -> list | None:
    """The path up to where it meets a line, found from its end."""
    for i in range(len(path) - 1, 0, -1):
        a, b = path[i - 1], path[i]
        hit = _cross(a, walls._unit(a, b), q, v)
        if hit is None:
            continue
        s = ((hit[0] - a[0]) * (b[0] - a[0]) + (hit[1] - a[1]) * (b[1] - a[1])) / (math.dist(a, b) ** 2 or 1.0)
        if (s >= -1e-9 or len(path) == 2) and (s <= 1.0 + 1e-9 or i == len(path) - 1):
            return [*path[:i], hit]
    return None


def _runs(rows: list) -> list:
    out = []
    for i, (p, q, r) in enumerate(rows):
        if out and r and out[-1]["r"] == r:
            out[-1]["pts"].append(q)
        else:
            out.append({"r": r, "pts": [p, q], "i": i})
    if len(out) > 1 and out[0]["r"] and out[0]["r"] == out[-1]["r"]:
        out[-1]["pts"] += out[0]["pts"][1:]
        out.pop(0)
    return out


def rebuild(h: dict, rows: list) -> tuple | None:
    """A closed outline from edges (from, to, tie): tied edges lie on their walls, free edges keep their line."""
    way = 1.0 if M.area([p for p, _, _ in rows]) > 0 else -1.0
    runs = _runs(rows)
    for x in runs:
        x["path"] = [tuple(p) for p in (_path(h["elements"][x["r"]["w"]], x["r"]) if x["r"] else x["pts"])]
    if len(runs) < 2:
        return None
    steps: dict = {}
    for k, a in enumerate(runs):
        b = runs[(k + 1) % len(runs)]
        if not a["r"] and not b["r"]:
            continue
        pa, pb = a["path"], b["path"]
        u, v = walls._unit(pa[-2], pa[-1]), walls._unit(pb[0], pb[1])
        one = _trim(pa, pb[0], v)
        two = _trim(pb[::-1], pa[-1], u)
        if one and two and abs(u[0] * v[1] - u[1] * v[0]) >= 0.02:
            a["path"] = one
            b["path"] = [one[-1], *two[::-1][1:]] if len(two) > 1 else pb
            continue
        gap = (pb[0][0] - pa[-1][0]) * -u[1] + (pb[0][1] - pa[-1][1]) * u[0]
        at = pa[-1] if a["r"] else (pa[-1][0] - u[1] * gap, pa[-1][1] + u[0] * gap)
        if abs(gap) < 0.5:
            a["path"], b["path"] = [*pa[:-1], at], [at, *pb[1:]]
        else:
            c = pb[0] if b["r"] else (pa[-1][0] - u[1] * gap, pa[-1][1] + u[0] * gap)
            b["path"] = [c, *pb[1:]]
            steps[k] = (pa[-1], c)
    edges = []
    for k, x in enumerate(runs):
        edges += [(p, q, x["r"], x["i"]) for p, q in zip(x["path"], x["path"][1:])]
        if k in steps:
            edges.append((*steps[k], None, x["i"]))
    edges = [e for e in edges if math.dist(e[0], e[1]) > 0.05]
    ring = [[round(p[0], 4), round(p[1], 4)] for p, _, _, _ in edges]
    if len(ring) < 3 or M.area(ring) * way < 1.0 or not _simple(ring):
        return None
    return ring, [r for _, _, r, _ in edges], [i for _, _, _, i in edges]


def _simple(ring: list) -> bool:
    got = pyclipper.SimplifyPolygon([(int(round(p[0] * Q)), int(round(p[1] * Q))) for p in ring], pyclipper.PFT_NONZERO)
    got = [p for p in got if abs(pyclipper.Area(p)) > 1.0 * Q * Q]
    return len(got) == 1 and abs(abs(pyclipper.Area(got[0])) / Q / Q - abs(M.area(ring))) < max(50.0, abs(M.area(ring)) * 1e-6)


def _rows(e: dict) -> list:
    o = e["outline"]
    return [(o[i], o[(i + 1) % len(o)], r) for i, r in enumerate(e["bound"])]


def _put(h: dict, e: dict, got: tuple) -> None:
    ring, bound, src = got
    raw = {**e, "outline": ring, "bound": bound}
    if e["kind"] == "roof":
        if e.get("edges"):
            old = [*e["edges"], *[None] * len(e["outline"])]
            raw["edges"] = [old[i] if r == e["bound"][i] else None for r, i in zip(bound, src)]
        raw["edge"] = src.index(e["edge"]) if e.get("edge") in src else 0
    M.renew(h, e["id"], raw)


def settle(h: dict, e: dict) -> bool:
    try:
        got = rebuild(h, _rows(e))
        if got is None:
            raise M.BuildingError("")
        _put(h, e, got)
        return True
    except M.BuildingError:
        holding.say(h, "The %s could not follow its walls and stays as it was." % holding.name_of(e))
        return False


def _carried(h: dict, e: dict) -> list:
    """The walls under the eaves of a pitched roof as (id, top above the storey, what the slope falls from the outer face to the edge of the roof)."""
    if e["kind"] != "roof" or e["roof"] == "flat" or not e.get("bound"):
        return []
    from app.building import shapes

    n = len(e["outline"])
    sl = shapes.slopes(e) if e["roof"] in ("hip", "gable") else [float(e["slope"]) if i == e.get("edge", 0) % n else None for i in range(n)]
    ccw = M.area(e["outline"]) > 0
    floor = M.storey(h, e["storey"])["elevation"]
    out = []
    for r, s in zip(e["bound"], sl):
        w = h["elements"].get(r["w"]) if r and "f" in r and s is not None else None
        if w is None or (w.get("attach") or {}).get("top"):
            continue
        way = -r["d"] if ccw else r["d"]
        past = r["o"] * way - thick(w) * (1 - r["f"] * way) / 2.0
        out.append((w["id"], M.base_z(h, w) + M.tall(h, w) - floor, max(0.0, past) * math.tan(math.radians(s))))
    return out


def rests(h: dict, e: dict) -> float | None:
    """The offset at which a pitched roof lies on the walls under its eaves; None when it follows none."""
    return max((top - fall for _w, top, fall in _carried(h, e)), default=None)


def _lower(h: dict, e: dict, was: dict, before: dict) -> None:
    """Keeps a roof on its walls when its slope or their height changed: one that lay on them lies on them again, any other keeps its distance."""
    if abs(float(was.get("offset") or 0.0) - float(e.get("offset") or 0.0)) > 1e-6 or was["storey"] != e["storey"] or was.get("roof") != e.get("roof"):
        return
    old, new = rests(before, was), rests(h, e)
    if old is None or new is None or abs(old - new) < 1e-6:
        return
    if abs(old - float(was.get("offset") or 0.0)) > 1.0:
        falls = [max((fall for _w, _top, fall in _carried(x, y)), default=0.0) for x, y in ((before, was), (h, e))]
        new = float(was.get("offset") or 0.0) + falls[0] - falls[1]
    M.renew(h, e["id"], {**e, "offset": new})


def _sig(w: dict) -> list:
    return [w["kind"], w["start"], w["end"], float(w.get("bulge") or 0.0), thick(w)]


def follow(old: dict, h: dict) -> list:
    """Brings every tied outline to its walls when one of them changed."""
    was = (old or {}).get("elements") or {}
    fresh: dict = {}
    done = []

    def moved(i: str) -> bool:
        if i not in fresh:
            fresh[i] = i in was and _sig(was[i]) != _sig(h["elements"][i])
        return fresh[i]

    for e in [x for x in h["elements"].values() if x.get("bound")]:
        if any(r and r["w"] not in h["elements"] for r in e["bound"]):
            left = [r if r and r["w"] in h["elements"] else None for r in e["bound"]]
            e = h["elements"][e["id"]] = {**e, "bound": left}
            if not any(left):
                del e["bound"]
                continue
        if any(r and moved(r["w"]) for r in e["bound"]) and settle(h, e):
            done.append(e["id"])
        if e["kind"] == "roof" and (was.get(e["id"]) or {}).get("bound"):
            _lower(h, h["elements"][e["id"]], was[e["id"]], old)
    return done


def _on(p, q, w: dict, reach: float) -> tuple | None:
    """How an edge lies along a wall: (side offset, from, to) in distances along the wall."""
    if _curved(w):
        m = ((p[0] + q[0]) / 2.0, (p[1] + q[1]) / 2.0)
        got = [walls.nearest(w, x) for x in (p, m, q)]
        off = [g[0] * g[2] for g in got]
        if max(off) - min(off) > max(8.0, math.dist(p, q) * 0.06) or abs(got[2][1] - got[0][1]) < math.dist(p, q) * 0.5:
            return None
        mid = (off[0] + off[2]) / 2.0
        return (mid, got[0][1], got[2][1]) if abs(mid) <= thick(w) / 2.0 + reach else None
    a, u = w["start"], walls._unit(w["start"], w["end"])
    lat = [(x[0] - a[0]) * -u[1] + (x[1] - a[1]) * u[0] for x in (p, q)]
    if abs(lat[0] - lat[1]) > 1.0 or abs(lat[0]) > thick(w) / 2.0 + reach:
        return None
    lon = [(x[0] - a[0]) * u[0] + (x[1] - a[1]) * u[1] for x in (p, q)]
    L = math.dist(w["start"], w["end"])
    if min(max(lon), L) - max(min(lon), 0.0) < min(1.0, abs(lon[1] - lon[0]) * 0.5):
        return None
    return (lat[0] + lat[1]) / 2.0, lon[0], lon[1]


def _tie(w: dict, off: float, way: int) -> dict:
    t = thick(w) / 2.0
    f = 0 if abs(off) < 0.6 else 1 if off > 0 else -1
    if f and abs(off) < t - 1.0:
        f = 0
    o = off - f * t
    return {"w": w["id"], "f": f, "o": 0.0 if abs(o) < 0.6 or _curved(w) and abs(o) < 8.0 else round(o, 4), "d": way}


def _cap(p, q, w: dict) -> dict | None:
    if _curved(w) or abs(math.dist(p, q) - thick(w)) > 2.0:
        return None
    a, u = w["start"], walls._unit(w["start"], w["end"])
    lon = [(x[0] - a[0]) * u[0] + (x[1] - a[1]) * u[1] for x in (p, q)]
    lat = [(x[0] - a[0]) * -u[1] + (x[1] - a[1]) * u[0] for x in (p, q)]
    L = math.dist(w["start"], w["end"])
    if abs(lon[0] - lon[1]) > 1.0 or abs(lat[0] + lat[1]) > 2.0:
        return None
    for c, s in ((0, 0.0), (1, L)):
        if abs(lon[0] - s) < 1.0:
            return {"w": w["id"], "c": c, "o": 0.0, "d": 1 if lat[1] > lat[0] else -1}
    return None


def tie(ring: list, found: list, reach: float = 1.0) -> list:
    """The edges of a ring as (from, to, tie); an edge along several walls is cut where one ends and the next begins."""
    out = []
    for i, p in enumerate(ring):
        q = ring[(i + 1) % len(ring)]
        L = math.dist(p, q)
        if L < 1e-6:
            continue
        hits = []
        for w in found:
            on = _on(p, q, w, reach)
            if on is None:
                continue
            way = 1 if on[2] > on[1] else -1
            W = walls.length(w)
            lo, hi = ((0.0 - on[1]) * way, (W - on[1]) * way) if not _curved(w) else (0.0, L)
            lo, hi = min(lo, hi), max(lo, hi)
            hits.append((max(lo, 0.0), min(hi, L), abs(abs(on[0]) - thick(w) / 2.0), _tie(w, on[0], way)))
        if not hits:
            out.append((p, q, next((c for c in (_cap(p, q, w) for w in found) if c), None)))
            continue
        near = min(x[2] for x in hits) + 1.0
        hits = sorted((x for x in hits if x[2] <= near), key=lambda x: (x[0], -x[1]))
        line = [hits[0]]
        for x in hits[1:]:
            if x[1] > line[-1][1] + 1.0:
                line.append(x)
        at = lambda s: [p[0] + (q[0] - p[0]) * s / L, p[1] + (q[1] - p[1]) * s / L]  # noqa: E731
        s0 = 0.0
        for k, x in enumerate(line):
            s1 = L if k == len(line) - 1 else min(L, max(s0, (x[1] + line[k + 1][0]) / 2.0))
            if s1 - s0 > 1e-6:
                out.append((at(s0), at(s1) if s1 < L else q, x[3]))
            s0 = s1
    return out


def _place(rows: list, side: str, overhang: float) -> list:
    ccw = M.area([p for p, _, _ in rows]) > 0
    if side != "native":
        faces: dict = {}
        for _, _, r in rows:
            if r and "f" in r:
                faces.setdefault(r["w"], set()).add(r["f"])
        both = {w for w, f in faces.items() if {-1, 1} <= f}
        rows = [x for x in rows if not (x[2] and (x[2]["w"] in both or "c" in x[2]))]
    out = []
    for p, q, r in rows:
        if r and "f" in r:
            s = -r["d"] if ccw else r["d"]
            if side != "native":
                r = {**r, "f": {"outer": s, "middle": 0, "inner": -s}[side], "o": 0.0}
            r = {**r, "o": r["o"] + s * overhang}
        out.append((p, q, r))
    return out


def _walls(h: dict, storey: str) -> list:
    return [w for w in h["elements"].values() if w["storey"] == storey and w["kind"] in ("wall", "curtain") and M.visible(h, w)]


def _around(h: dict, found: list) -> list:
    part = {**h, "elements": {w["id"]: w for w in found}}
    rings = rooms.bounds(part, found[0]["storey"])
    shut = rooms.closed(rings)
    outer = [p for p in shut if pyclipper.Area(p) > 0 and any(pyclipper.Area(q) < 0 and pyclipper.PointInPolygon(q[0], p) == 1 for q in shut)]
    outer = [p for p in outer if not any(q is not p and pyclipper.PointInPolygon(p[0], q) == 1 for q in outer)]
    out = []
    for p in outer:
        back = max(rooms.grow([p], -rooms.GAP) or [[]], key=lambda r: abs(pyclipper.Area(r)) if r else 0.0)
        ring = [[x / Q, y / Q] for x, y in pyclipper.CleanPolygon(back, 1.0 * Q)] if back else []
        if len(ring) >= 3:
            out.append(ring)
    return out


def _standing(h: dict, rows: list) -> list:
    """Walls that end inside a room, so that the room lies on both of their faces."""
    sides: dict = {}
    for _p, _q, r in rows:
        if r and r.get("f"):
            sides.setdefault(r["w"], set()).add(r["f"])
    return [h["elements"][w] for w, s in sides.items() if len(s) == 2]


def _smoothed(ring: list, width: float) -> list:
    """The outline of a room without the slits that walls ending inside it leave."""
    way = 1.0 if M.area(ring) > 0 else -1.0
    path = [(int(round(p[0] * Q)), int(round(p[1] * Q))) for p in (ring if way > 0 else ring[::-1])]
    big = max(rooms.grow(rooms.grow([path], width / 2.0 + 1.0), -width / 2.0 - 1.0) or [[]], key=lambda p: abs(pyclipper.Area(p)) if p else 0.0)
    out = [[x / Q, y / Q] for x, y in pyclipper.CleanPolygon(big, 1.0 * Q)] if big else []
    if len(out) < 3:
        return ring
    return out if (M.area(out) > 0) == (way > 0) else out[::-1]


def _told(h: dict, standing: list, found: list) -> None:
    """Says which wall ends shortly before another one, so that a room runs on where a corner was meant."""
    for w in standing:
        if _curved(w):
            continue
        for end, other in (("start", "end"), ("end", "start")):
            u = walls._unit(w[other], w[end])
            tip = (w[end][0] + u[0], w[end][1] + u[1])
            gap = min((walls.nearest(o, tip)[0] - thick(o) / 2.0 + 1.0 for o in found if o["id"] != w["id"]), default=0.0)
            if 2.0 < gap < SHORT:
                holding.say(h, "%s ends %d mm before the next wall. The outline runs on through the gap; make the wall longer to close the room." % (w["id"], round(gap)))


def _eaves(h: dict, rows: list, found: list, raw: dict, over: float) -> float:
    """How high a roof begins so that it lies on the walls under it: at the highest of them, and lower by what the slope falls over the overhang."""
    ring, tied = [p for p, _q, _r in rows], {r["w"] for _p, _q, r in rows if r}
    mine = [w for w in found if w["id"] in tied or rooms._inside(walls.at(w, walls.length(w) / 2.0)[0], ring)] or found
    top = max(M.base_z(h, w) + M.tall(h, w) for w in mine) - M.storey(h, raw["storey"])["elevation"]
    if str(raw.get("roof") or "flat") == "flat" or over <= 0:
        return top
    return top - over * math.tan(math.radians(M.num(raw.get("slope", 30), "slope", 0, 75)))


def from_walls(h: dict, raw: dict) -> list:
    """Floors, ceilings or roofs from walls: one room around a point, the walls named, or every closed ring of the storey."""
    raw = dict(raw)
    kind = str(raw.get("kind") or "slab")
    if kind not in ("slab", "ceiling", "roof"):
        raise M.BuildingError("Made from walls are floors, ceilings and roofs.")
    at, ids = raw.pop("at", None), [str(i) for i in raw.pop("walls", None) or []]
    side = str(raw.pop("side", "") or ("inner" if kind == "ceiling" else "outer"))
    if side not in SIDES:
        raise M.BuildingError("The edge lies on the outer face, the middle or the inner face of the walls.")
    over = M.num(raw.pop("overhang", 0.0) or 0.0, "overhang", -5000.0, 10000.0)
    base = M.storey(h, raw.pop("walls_on", None) or (M.get(h, ids[0])["storey"] if ids else raw.get("storey") or h["storeys"][0]["id"]))["id"]
    raw.setdefault("storey", base)
    holes: list = []
    if at is not None:
        found = _walls(h, base)
        p = M.pt(at, "at")
        room = next((r for r in rooms.detect(h, base) if rooms._inside(p, r["outline"]) and not any(rooms._inside(p, q) for q in r.get("holes") or [])), None)
        if room is None:
            raise M.BuildingError("The walls around that point do not close. Click inside a room.")
        rings = [room["outline"]]
        holes = (room.get("holes") or []) if side == "inner" and not over else []
    else:
        found = [M.get(h, i) for i in ids] if ids else _walls(h, base)
        found = [w for w in found if w["kind"] in ("wall", "curtain")]
        if any(w["storey"] != base for w in found):
            raise M.BuildingError("Pick walls of one storey.")
        rings = _around(h, found) if found else []
        if not rings:
            raise M.BuildingError("These walls do not close a ring." if ids else "No walls on this storey close a ring.")
    free = kind == "roof" and raw.get("offset") is None
    made = []
    for ring in rings:
        rows = tie(ring, found)
        native = "inner" if at is not None else "outer"
        if native == "inner":
            standing = _standing(h, rows)
            _told(h, standing, found)
            if standing and (side != native or over):
                ring = _smoothed(ring, max(thick(w) for w in standing))
                rows = tie(ring, found)
        got = rebuild(h, _place(rows, "native" if side == native else side, over))
        if got is None or (native == "inner" and side != native and over >= 0 and rooms._shared(rooms._paths({"outline": ring}), rooms._paths({"outline": got[0]})) < 0.995 * abs(M.area(ring))):
            raise M.BuildingError("No outline can be made from these walls.")
        e = M.add(h, {**raw, **({"offset": _eaves(h, rows, found, raw, over)} if free else {}), "outline": got[0], "bound": got[1]})
        under = _carried(h, e) if free else []
        if under:
            e = M.renew(h, e["id"], {**e, "offset": rests(h, e)})
            low = min(under, key=lambda x: x[1])
            gap = max(x[1] for x in under) - low[1]
            if gap > 1.0:
                holding.say(h, "The walls under the eaves are not equally high. The roof lies on the highest one; %s ends %d mm lower." % (low[0], round(gap)))
        made.append(e["id"])
        for q in holes:
            cut = rebuild(h, tie(q, found))
            M.add(h, {"kind": "opening", "host": e["id"], "outline": cut[0] if cut else q, "bound": cut[1] if cut else None})
    return made


def along(h: dict, ring: list, storey: str) -> tuple | None:
    """An outline that lies on walls, with its ties."""
    return rebuild(h, tie(ring, _walls(h, storey)))


def attach(h: dict, ids: list, reach: float = 1.0) -> dict:
    """Ties the edges of drawn outlines to the walls they lie along."""
    out = {}
    for i in ids:
        e = M.get(h, str(i))
        if e["kind"] not in KINDS or not e.get("outline"):
            raise M.BuildingError("Floors, ceilings, roofs and openings follow walls.")
        reach = M.num(reach, "reach", 0.0, 5000.0)
        z = M.base_z(h, e)
        levels = sorted({s["id"] for s in h["storeys"]}, key=lambda s: (s != e["storey"], abs(M.storey(h, s)["elevation"] - z)))
        best = None
        for s in levels[:3]:
            rows = tie(e["outline"], _walls(h, s), reach)
            n = sum(1 for r in rows if r[2])
            if n and (best is None or n > best[0]):
                best = (n, rows)
            if best:
                break
        got = rebuild(h, best[1]) if best else None
        if got is None:
            raise M.BuildingError("No edge of the %s lies along a wall." % holding.name_of(e))
        src = [next((k for k, p in enumerate(e["outline"]) if math.dist(p, row[0]) < 1e-6), 0) for row in best[1]]
        raw = {**e, "outline": got[0], "bound": got[1]}
        if e["kind"] == "roof":
            old = [*(e.get("edges") or []), *[None] * len(e["outline"])]
            raw["edges"] = [old[src[k]] for k in got[2]]
            raw["edge"] = next((n for n, k in enumerate(got[2]) if src[k] == e.get("edge", 0)), 0)
        e = M.renew(h, e["id"], raw)
        out[e["id"]] = sum(1 for r in e["bound"] if r)
    return {"edges": out}


def free(h: dict, ids: list) -> list:
    out = []
    for i in ids:
        e = M.get(h, str(i))
        if e.pop("bound", None):
            out.append(e["id"])
    return out


def shift(h: dict, eid: str, side: str = "", overhang=0.0) -> dict:
    """Puts every tied edge on the outer face, the middle or the inner face, plus a distance outwards."""
    e = M.get(h, eid)
    if not e.get("bound"):
        raise M.BuildingError("The %s does not follow walls." % holding.name_of(e))
    if side and side not in SIDES:
        raise M.BuildingError("The edge lies on the outer face, the middle or the inner face of the walls.")
    over = M.num(overhang or 0.0, "overhang", -5000.0, 10000.0)
    ccw = M.area(e["outline"]) > 0
    rows = []
    for p, q, r in _rows(e):
        if r and "f" in r:
            s = -r["d"] if ccw else r["d"]
            f = {"outer": s, "middle": 0, "inner": -s}[side] if side else r["f"]
            r = {**r, "f": f, "o": s * over}
        rows.append((p, q, r))
    got = rebuild(h, rows)
    if got is None:
        raise M.BuildingError("The outline would cross itself.")
    _put(h, {**e, "bound": [r for _, _, r in rows]}, got)
    return M.get(h, eid)


def state(e: dict) -> dict:
    """What a list or a panel says about the ties of an outline."""
    rows = [r for r in e.get("bound") or [] if r]
    ccw = M.area(e["outline"]) > 0
    ways = set()
    for r in rows:
        if "f" in r:
            s = -r["d"] if ccw else r["d"]
            ways.add(({s: "outer", 0: "middle", -s: "inner"}[r["f"]], round(r["o"] * s, 1)))
    one = next(iter(ways)) if len(ways) == 1 else ("", None)
    return {"edges": len(e["outline"]), "tied": len(rows), "side": one[0], "overhang": one[1], "walls": sorted({r["w"] for r in rows})}


def edited(old: dict, outline: list) -> list:
    """The ties that survive an outline typed or dragged by hand: those of edges that kept their line."""
    out = []
    for i, p in enumerate(outline):
        q = outline[(i + 1) % len(outline)]
        L = math.dist(p, q) or 1.0
        u = ((q[0] - p[0]) / L, (q[1] - p[1]) / L)
        hit = None
        for a, b, r in _rows(old):
            if not r or any(abs((x[0] - p[0]) * -u[1] + (x[1] - p[1]) * u[0]) > 0.5 for x in (a, b)):
                continue
            s = sorted(((x[0] - p[0]) * u[0] + (x[1] - p[1]) * u[1]) for x in (a, b))
            if min(s[1], L) - max(s[0], 0.0) > 0.5:
                same = (b[0] - a[0]) * u[0] + (b[1] - a[1]) * u[1] > 0
                hit = r if same else {**r, "d": -r["d"]}
                break
        out.append(hit)
    return out


def pulled(h: dict, e: dict, i: int, outline: list) -> list:
    """The ties after one edge was pulled: that edge keeps its wall at the new distance."""
    out = list(e["bound"])
    r = out[i]
    if r and "f" in r and not _curved(h["elements"][r["w"]]):
        w = h["elements"][r["w"]]
        u = walls._unit(w["start"], w["end"])
        off = (outline[i][0] - w["start"][0]) * -u[1] + (outline[i][1] - w["start"][1]) * u[0]
        out[i] = {**r, "o": round(off - r["f"] * thick(w) / 2.0, 4)}
    else:
        out[i] = None
    return out


def turned(h: dict, wid: str) -> None:
    """A wall that swapped its ends has its sides swapped too; what is tied to it stays where it is."""
    for e in h["elements"].values():
        if any(r and r["w"] == wid for r in e.get("bound") or []):
            e["bound"] = [r if not r or r["w"] != wid else {**r, "d": -r["d"], **({"c": 1 - r["c"]} if "c" in r else {"f": -r["f"], "o": -r["o"]})} for r in e["bound"]]


def parted(h: dict, wid: str, new: str, at: tuple, u: tuple) -> None:
    """A wall was split: the edges along it are split at the same place."""
    for e in h["elements"].values():
        if not any(r and r["w"] == wid for r in e.get("bound") or []):
            continue
        ring, bound, slopes = [], [], []
        old = [*(e.get("edges") or []), *[None] * len(e["outline"])]
        for i, (p, q, r) in enumerate(_rows(e)):
            s = [(x[0] - at[0]) * u[0] + (x[1] - at[1]) * u[1] for x in (p, q)]
            mine = r and r["w"] == wid
            ring.append(p)
            slopes.append(old[i])
            if not mine:
                bound.append(r)
            elif max(s) <= 0.5 and r.get("c") != 1:
                bound.append(r)
            elif min(s) >= -0.5 or r.get("c") == 1:
                bound.append({**r, "w": new})
            else:
                k = s[0] / (s[0] - s[1])
                ring.append([p[0] + (q[0] - p[0]) * k, p[1] + (q[1] - p[1]) * k])
                slopes.append(old[i])
                bound += [{**r, "w": wid if s[0] < 0 else new}, {**r, "w": new if s[0] < 0 else wid}]
        e["outline"], e["bound"] = ring, bound
        if e.get("edges"):
            e["edges"] = slopes
