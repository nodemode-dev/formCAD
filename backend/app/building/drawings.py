import hashlib
import math
import threading
from collections import OrderedDict

import manifold3d as mf
import numpy as np
import pyclipper

from app.building import hlr
from app.building import model as M
from app.building import ramps, rooms, walls
from app.building import solids as S
from app.building import shopview, steelhold
from app.building.hlr import hide

CUT_KINDS = ("wall", "column", "curtain", "freeform", "object", "roof", "slab", "stair", "railing", "beam", "dormer", "ceiling", "ramp")
SKIP =("space", "mass", "opening")
RENOVATION = ("all", "existing", "proposed")
_CACHE: "OrderedDict[str, dict]" = OrderedDict()
_GUARD = threading.RLock()


class DrawingError(ValueError):
    pass


def signature(h: dict) -> str:
    return hashlib.sha256(S.pack([h.get(k) for k in ("storeys", "grids", "elements", "options", "objects", "types", "zones")])).hexdigest()[:24]


def shapes_of(h: dict) -> S.Shapes:
    sig = signature(h)
    with _GUARD:
        hit = _CACHE.get(sig)
        if hit is None:
            hit = _CACHE[sig] = S.Shapes(h)
            while len(_CACHE) > 4:
                _CACHE.popitem(last=False)
        else:
            _CACHE.move_to_end(sig)
    return hit


def solids(h: dict) -> dict:
    sh = shapes_of(h)
    if not hasattr(sh, "drawn"):
        got = {}
        for e in h["elements"].values():
            if M.visible(h, e) and e["kind"] not in SKIP:
                s = sh.solid(e)
                if not isinstance(s, tuple) and not s.is_empty():
                    got[e["id"]] = s
        sh.drawn = got
    return sh.drawn


def reach(h: dict, e: dict) -> tuple | None:
    z = M.base_z(h, e)
    k = e["kind"]
    if k in ("wall", "column") and not e.get("attach") and not e.get("cuts"):
        return z, M.top_z(h, e, e["height"])
    if k == "slab":
        return z - e["thickness"], z
    if k == "ceiling":
        return z + e["height"], z + e["height"] + e["thickness"]
    if k == "curtain":
        return z - 100.0, z + e["height"] + 100.0
    return None


def shown(e: dict, renovation: str) -> bool:
    st = e.get("status", "new")
    if renovation == "existing":
        return st in ("existing", "demolish")
    if renovation == "proposed":
        return st != "demolish"
    return True


def away(e: dict, opts: dict) -> bool:
    """Whether a view leaves out the category that an element of another program's model had there."""
    gone = opts.get("without")
    return bool(gone) and ((e.get("psets") or {}).get("Element") or {}).get("Category") in gone


def _polys(cs) -> list:
    return [[[float(x), float(y)] for x, y in ring] for ring in cs.to_polygons() if len(ring) >= 3]


def _view_item(t, eid: str, layer: str) -> dict | None:
    if isinstance(t, tuple):
        return hlr.item(t[1], t[2], eid, layer)
    if t.is_empty():
        return None
    m = t.to_mesh64()
    return hlr.item(np.asarray(m.vert_properties)[:, :3], m.tri_verts, eid, layer)


def _detail(scale: float, want: str) -> str:
    if want in ("coarse", "medium", "fine"):
        return want
    return "coarse" if scale >= 200 else "medium" if scale >= 100 else "fine"


def _cut_prims(e: dict, polys: list, detail: str, layer: str = "A-CUT") -> list:
    out = []
    if not polys:
        return out
    hatchable = e["kind"] in ("wall", "column", "slab", "roof", "beam")
    if hatchable:
        if detail == "coarse":
            out.append({"k": "h", "L": layer + "-PATT", "e": e["id"], "loops": polys, "solid": True})
        else:
            out.append({"k": "h", "L": layer + "-PATT", "e": e["id"], "loops": polys, "solid": False, "pattern": hatch_of(e.get("material"))})
    for r in polys:
        out.append({"k": "pg", "L": layer, "e": e["id"], "pts": r})
    return out


FINE = 100.0


def _merge(rings: list) -> list:
    paths = [[(int(round(p[0] * FINE)), int(round(p[1] * FINE))) for p in r] for r in rings]
    grown = pyclipper.PyclipperOffset(10.0)
    grown.AddPaths(hlr.union(paths), pyclipper.JT_MITER, pyclipper.ET_CLOSEDPOLYGON)
    back = pyclipper.PyclipperOffset(10.0)
    back.AddPaths(grown.Execute(0.5 * FINE), pyclipper.JT_MITER, pyclipper.ET_CLOSEDPOLYGON)
    return [[[x / FINE, y / FINE] for x, y in p] for p in pyclipper.CleanPolygons(back.Execute(-0.5 * FINE), 0.2 * FINE) if len(p) >= 3]


def _wall_cuts(h: dict, sh, cut: list, detail: str) -> list:
    groups: dict = {}
    for e, polys in cut:
        look = (e.get("status"),) if detail == "fine" else (e.get("status"), bool(e.get("external")), str(e.get("material")))
        groups.setdefault(look, (e, []))[1].extend(polys)
    out = []
    if detail == "fine":
        rows: dict = {}
        for e, polys in cut:
            layers = e.get("layers") or []
            if len(layers) < 2:
                rows.setdefault((e.get("status"), bool(e.get("external")), str(e.get("material")), ""), (e, str(e.get("material")), []))[2].extend(polys)
                continue
            whole = mf.CrossSection([[tuple(p) for p in r] for r in polys])
            for lay, rings in zip(layers, sh.joins[e["id"]]["layers"]):
                got = _polys(mf.CrossSection([[tuple(p) for p in r] for r in rings]) ^ whole) if rings else []
                rows.setdefault((e.get("status"), bool(e.get("external")), str(e.get("material")), lay["material"]), (e, lay["material"], []))[2].extend(got)
        for e, mat, rings in rows.values():
            rings = _merge(rings)
            if not rings:
                continue
            out.append({"k": "h", "L": "A-CUT-PATT", "e": e["id"], "loops": rings, "solid": False, "pattern": hatch_of(mat)})
            out += [{"k": "pg", "L": "A-CUT-LAYR", "e": e["id"], "pts": r} for r in rings]
    for e, rings in groups.values():
        rings = _merge(rings)
        if detail != "fine":
            out += _cut_prims(e, rings, detail)
        else:
            out += [{"k": "pg", "L": "A-CUT", "e": e["id"], "pts": r} for r in rings]
    return out


def hatch_of(material: str) -> str:
    m = str(material or "").lower()
    if "insul" in m or "wool" in m or "eps" in m or "pir" in m or "fibre" in m:
        return "NET"
    if "brick" in m or "block" in m:
        return "ANSI31"
    if "concrete" in m or "screed" in m:
        return "AR-CONC"
    if "steel" in m or "metal" in m or "alumin" in m:
        return "ANSI32"
    if "timber" in m or "wood" in m:
        return "ANSI33"
    if "plaster" in m or "render" in m or "gypsum" in m:
        return "DOTS"
    return "ANSI31"


def _along(host: dict, at: float, width: float = 0.0) -> tuple:
    c, d, n, _ = walls.frame_at(host, at, width)
    return np.asarray(c), np.asarray(d), np.asarray(n)


def _opening_symbols(h: dict, o: dict, scale: float, zc: float) -> list:
    host = h["elements"].get(o["host"])
    if not host:
        return []
    z0 = M.base_z(h, host) + o["sill"]
    if not (z0 < zc < z0 + o["height"]):
        return []
    c, d, n = _along(host, o["at"], o["width"])
    w, t = o["width"], host["thickness"]
    out = []
    if o["kind"] == "door":
        if o.get("side") == "right":
            n = -n
        two = o.get("leaves") == 2
        leaf = w / 2.0 if two else w
        if o.get("swing") == "none":
            for off in (-t / 2.0, 0.0, t / 2.0):
                p0, p1 = c - d * w / 2.0 + n * off, c + d * w / 2.0 + n * off
                out.append({"k": "pl", "L": "A-DOOR", "e": o["id"], "pts": [[float(p0[0]), float(p0[1])], [float(p1[0]), float(p1[1])]]})
        for sgn in () if o.get("swing") == "none" else (1.0, -1.0) if two else (1.0 if o.get("swing", "left") == "left" else -1.0,):
            hp = c - d * w / 2.0 * sgn + n * (t / 2.0)
            tip = hp + n * leaf
            out.append({"k": "pl", "L": "A-DOOR", "e": o["id"], "pts": [[float(hp[0]), float(hp[1])], [float(tip[0]), float(tip[1])]]})
            a0, a1 = math.atan2(d[1] * sgn, d[0] * sgn), math.atan2(n[1], n[0])
            if (d[0] * n[1] - d[1] * n[0]) * sgn < 0:
                a0, a1 = a1, a0
            out.append({"k": "a", "L": "A-DOOR", "e": o["id"], "c": [float(hp[0]), float(hp[1])], "r": float(leaf), "a0": a0, "a1": a1})
    else:
        for off in (-t / 2.0, -15.0, 15.0, t / 2.0):
            p0, p1 = c - d * w / 2.0 + n * off, c + d * w / 2.0 + n * off
            out.append({"k": "pl", "L": "A-GLAZ", "e": o["id"], "pts": [[float(p0[0]), float(p0[1])], [float(p1[0]), float(p1[1])]]})
    tag = c - n * (t / 2.0 + 5.0 * scale)
    out.append({"k": "t", "L": "A-TAGS", "e": o["id"], "p": [float(tag[0]), float(tag[1])], "s": o["id"], "h": 2.0, "al": "mc", "box": True})
    return out


def _centroid(ring: list) -> list:
    a = cx = cy = 0.0
    for i in range(len(ring)):
        x0, y0 = ring[i]
        x1, y1 = ring[(i + 1) % len(ring)]
        c = x0 * y1 - x1 * y0
        a += c
        cx += (x0 + x1) * c
        cy += (y0 + y1) * c
    if abs(a) < 1e-9:
        return [sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring)]
    return [cx / (3.0 * a), cy / (3.0 * a)]


def _bbox(prims: list, scale: float | None = None) -> list | None:
    xs, ys = [], []
    for p in prims:
        if scale and p["k"] == "t":
            k = 1.0 if p.get("paper") else scale
            w = len(str(p["s"])) * p.get("h", 2.5) * 0.9 * k
            hh = p.get("h", 2.5) * k
            al = p.get("al", "bl")
            x0 = p["p"][0] - (w / 2 if al[1] == "c" else w if al[1] == "r" else 0.0)
            y0 = p["p"][1] - (hh / 2 if al[0] == "m" else hh if al[0] == "t" else 0.0)
            if abs(p.get("rot", 0.0)) > 45:
                xs += [p["p"][0] - hh, p["p"][0] + hh]
                ys += [p["p"][1] - w / 2, p["p"][1] + w / 2]
            else:
                xs += [x0, x0 + w]
                ys += [y0, y0 + hh]
        if p["k"] in ("c", "a"):
            xs += [p["c"][0] - p["r"], p["c"][0] + p["r"]]
            ys += [p["c"][1] - p["r"], p["c"][1] + p["r"]]
        for q in p.get("pts") or []:
            xs.append(q[0])
            ys.append(q[1])
        for lo in p.get("loops") or []:
            for q in lo:
                xs.append(q[0])
                ys.append(q[1])
    if not xs:
        return None
    return [min(xs), min(ys), max(xs), max(ys)]


def _dim(p0, p1, off_dir, dist, scale, layer="A-DIMS", text=None) -> list:
    p0, p1, od = np.asarray(p0, float), np.asarray(p1, float), np.asarray(off_dir, float)
    a, b = p0 + od * dist, p1 + od * dist
    L = float(np.linalg.norm(p1 - p0))
    if L < 1.0:
        return []
    u = (p1 - p0) / L
    tick = (u + od) / math.sqrt(2.0) * 1.5 * scale
    out = [{"k": "pl", "L": layer, "e": "", "pts": [a.tolist(), b.tolist()]}]
    for q, base in ((a, p0), (b, p1)):
        out.append({"k": "pl", "L": layer, "e": "", "pts": [(base + od * 2.0 * scale).tolist(), (q + od * 1.5 * scale).tolist()]})
        out.append({"k": "pl", "L": layer, "e": "", "pts": [(q - tick).tolist(), (q + tick).tolist()]})
    ang = math.degrees(math.atan2(u[1], u[0]))
    if ang > 90.5 or ang < -89.5:
        ang = ang - 180.0 if ang > 0 else ang + 180.0
    mid = (a + b) / 2.0 + np.array([-math.sin(math.radians(ang)), math.cos(math.radians(ang))]) * 0.9 * scale
    out.append({"k": "t", "L": layer, "e": "", "p": mid.tolist(), "s": text or "%d" % round(L), "h": 2.0, "al": "bc", "rot": ang})
    return out


def _grid_prims(h: dict, box: list, scale: float, past: float = 12.0) -> list:
    out = []
    r = 4.0 * scale
    ext = past * scale
    for g in h["grids"]:
        if g["axis"] == "free":
            from app.building import authoring

            pts = authoring.geom(g)
            out.append({"k": "pl", "L": "A-GRID", "e": "", "pts": pts})
            for c in (pts[0], pts[-1]) if g.get("kind") != "arc" else (pts[-1],):
                out.append({"k": "c", "L": "A-GRID-IDEN", "e": "", "c": c, "r": r})
                out.append({"k": "t", "L": "A-GRID-IDEN", "e": "", "p": c, "s": g["name"], "h": 3.0, "al": "mc"})
            continue
        if g["axis"] == "x":
            y0, y1 = max(box[1], g["start"]) - ext, min(box[3], g["end"]) + ext
            a, b = [g["offset"], y0], [g["offset"], y1]
            ends = [[g["offset"], y0 - r], [g["offset"], y1 + r]]
        else:
            x0, x1 = max(box[0], g["start"]) - ext, min(box[2], g["end"]) + ext
            a, b = [x0, g["offset"]], [x1, g["offset"]]
            ends = [[x0 - r, g["offset"]], [x1 + r, g["offset"]]]
        out.append({"k": "pl", "L": "A-GRID", "e": "", "pts": [a, b]})
        for c in ends:
            out.append({"k": "c", "L": "A-GRID-IDEN", "e": "", "c": c, "r": r})
            out.append({"k": "t", "L": "A-GRID-IDEN", "e": "", "p": c, "s": g["name"], "h": 3.0, "al": "mc"})
    return out


def _grid_dims(h: dict, box: list, scale: float) -> list:
    out = []
    xs = sorted({g["offset"] for g in h["grids"] if g["axis"] == "x"})
    ys = sorted({g["offset"] for g in h["grids"] if g["axis"] == "y"})
    for a, b in zip(xs, xs[1:]):
        out += _dim([a, box[3]], [b, box[3]], [0, 1], 8.0 * scale, scale)
    for a, b in zip(ys, ys[1:]):
        out += _dim([box[0], a], [box[0], b], [-1, 0], 8.0 * scale, scale)
    return out


def _tiles(e: dict) -> list:
    ring = e["outline"]
    t = float(e["tile"])
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    cx, cy = (min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0
    lines = []
    for lo, hi, mid, along in ((min(xs), max(xs), cx, 0), (min(ys), max(ys), cy, 1)):
        n = int((hi - lo) / t / 2.0) + 1
        for k in range(-n, n + 1):
            v = mid + k * t
            if lo < v < hi:
                lines.append(hlr.ints([(v, min(ys)), (v, max(ys))] if along == 0 else [(min(xs), v), (max(xs), v)]))
    return [{"k": "pl", "L": "A-CLNG", "e": e["id"], "pts": hlr.floats(p)} for p in hlr.clip_open(lines, [hlr.ints(ring)], pyclipper.CT_INTERSECTION)]


def _hole_marks(o: dict) -> list:
    ring = o["outline"]
    out = [{"k": "pg", "L": "A-HOLE", "e": o["id"], "pts": [list(p) for p in ring]}]
    if len(ring) == 4:
        out += [{"k": "pl", "L": "A-HOLE", "e": o["id"], "pts": [list(ring[0]), list(ring[2])]}, {"k": "pl", "L": "A-HOLE", "e": o["id"], "pts": [list(ring[1]), list(ring[3])]}]
    return out


CARRYING = (("wall", "column", "curtain"), ("slab", "beam", "freeform"))


def _overall(rows: list) -> list | None:
    for kinds in CARRYING:
        got = [b for k, b in rows if k in kinds]
        if got:
            return [min(b[0] for b in got), min(b[1] for b in got), max(b[3] for b in got), max(b[4] for b in got)]
    return None


def plan(h: dict, storey: str, scale: float, opts: dict, markers: list | None = None) -> list:
    st = M.storey(h, storey)
    zc = st["elevation"] + float(opts.get("cut", 1200.0))
    detail = _detail(scale, opts.get("detail", "auto"))
    reno = opts.get("renovation", "all")
    sh = shapes_of(h)
    gone = set(opts.get("hide") or [])
    up = opts.get("look") == "up"
    cut, below, over, prims, joined, solidly = [], [], [], [], [], []
    for eid, e in h["elements"].items():
        if e["kind"] in M.HOSTED or e["kind"] in SKIP or e["kind"] in gone or away(e, opts) or not M.visible(h, e) or not shown(e, reno):
            continue
        own = e["storey"] == storey
        r = reach(h, e)
        if r and not own and not r[0] < zc < r[1]:
            continue
        s = sh.solid(e)
        b = sh.box(e)
        if b is None:
            continue
        lo, hi = b[2], b[5]
        if (own or lo < zc < hi) and (reno != "all" or e.get("status") != "demolish"):
            solidly.append((e["kind"], b))
        raw = isinstance(s, tuple)
        layer_tag = "A-DEMO" if e.get("status") == "demolish" and reno == "all" else None
        look = layer_tag or ("A-STAIR" if e["kind"] in ("stair", "ramp") else "A-FURN" if e["kind"] == "object" else "A-BEYOND")
        if lo < zc < hi and e["kind"] in CUT_KINDS and not raw:
            polys = _polys(s.slice(zc))
            if layer_tag:
                prims += [{"k": "pg", "L": layer_tag, "e": eid, "pts": r} for r in polys]
            elif e["kind"] == "wall":
                joined.append((e, polys))
            else:
                prims += _cut_prims(e, polys, detail)
            cut += polys
            if (e["kind"] == "stair" or own) and e["kind"] != "wall":
                part = s.trim_by_plane([0.0, 0.0, 1.0], zc).mirror([0.0, 0.0, 1.0]) if up else s.trim_by_plane([0.0, 0.0, -1.0], -zc)
                it = _view_item(part, eid, look)
                if it:
                    below.append(it)
        elif lo < zc < hi and raw and e["kind"] in CUT_KINDS:
            lines, v, t = hlr.split(np.asarray(s[1], float) * (1.0, 1.0, -1.0 if up else 1.0), s[2], -zc if up else zc)
            prims += [{"k": "pl", "L": layer_tag or "A-CUT", "e": eid, "pts": [list(q) for q in r]} for r in lines]
            it = hlr.item(v, t, eid, look) if own and len(t) else None
            if it:
                below.append(it)
        elif own and (lo >= zc if up else hi <= zc):
            it = _view_item((s[0], np.asarray(s[1], float) * (1.0, 1.0, -1.0), np.asarray(s[2])[:, ::-1]) if up and raw else s.mirror([0.0, 0.0, 1.0]) if up else s, eid, look)
            if it:
                below.append(it)
            if up and e["kind"] == "ceiling" and e.get("tile"):
                prims += _tiles(e)
        elif lo >= zc and own and not up and not raw and e["kind"] in ("beam", "slab", "roof", "dormer"):
            for r in _polys(s.project()):
                over.append({"k": "pg", "L": "A-OVHD", "e": eid, "pts": r})
    prims += _wall_cuts(h, sh, joined, detail)
    prims += hide(below, cut)
    prims += over
    for o in h["elements"].values():
        if o["kind"] == "opening" and o["storey"] == storey and o.get("outline") and "opening" not in gone and M.visible(h, o) and not up:
            prims += _hole_marks(o)
    tags = opts.get("tags", True)
    for e in h["elements"].values():
        if e["kind"] in gone or away(e, opts):
            continue
        if e["kind"] in M.HOSTED and e["storey"] == storey and M.visible(h, e) and shown(e, reno):
            got = _opening_symbols(h, e, scale, zc)
            prims += got if tags else [p for p in got if p["L"] != "A-TAGS"]
        if e["kind"] == "ramp" and e["storey"] == storey and M.visible(h, e) and shown(e, reno) and not up:
            prims += ramps.plan(h, e, scale)
        if e["kind"] == "separator" and e["storey"] == storey and M.visible(h, e) and shown(e, reno):
            prims.append({"k": "pl", "L": "A-OVHD", "e": e["id"], "pts": [e["start"], e["end"]]})
        if e["kind"] == "stair" and e["storey"] == storey and M.visible(h, e) and not up:
            a = math.radians(e["direction"])
            p0 = np.asarray(e["start"], float)
            p1 = p0 + np.array([math.cos(a), math.sin(a)]) * min(e["going"] * (e["risers"] - 1), 0.8 * e["going"] * e["risers"])
            prims.append({"k": "pl", "L": "A-STAIR", "e": e["id"], "pts": [p0.tolist(), p1.tolist()], "arrow": True})
            prims.append({"k": "t", "L": "A-STAIR", "e": e["id"], "p": (p0 - np.array([math.cos(a), math.sin(a)]) * 3.0 * scale).tolist(), "s": "UP", "h": 2.0, "al": "mc"})
        if e["kind"] == "space" and e["storey"] == storey and M.visible(h, e):
            c = _centroid(e["outline"])
            m = rooms.measure(h, e)
            prims.append({"k": "t", "L": "A-AREA-IDEN", "e": e["id"], "p": [c[0], c[1] + 2.2 * scale], "s": e["name"], "h": 3.0, "al": "mc"})
            prims.append({"k": "t", "L": "A-AREA-IDEN", "e": e["id"], "p": [c[0], c[1] - 1.5 * scale], "s": ("%s  " % e["number"] if e.get("number") else "") + "%.2f m2" % m["area_m2"], "h": 2.0, "al": "mc"})
    box = _bbox(prims)
    if box is None:
        raise DrawingError("Storey %s has nothing to draw at the cut height." % st["name"])
    if opts.get("dims", True):
        if h["grids"]:
            prims += _grid_dims(h, box, scale)
        x0, y0, x1, y1 = _overall(solidly) or box
        prims += _dim([x0, y0], [x1, y0], [0, -1], 13.0 * scale + y0 - min(box[1], y0), scale)
        prims += _dim([x0, y0], [x0, y1], [-1, 0], (16.0 if h["grids"] else 10.0) * scale + x0 - min(box[0], x0), scale)
    if h["grids"] and opts.get("grids", True):
        prims += _grid_prims(h, box, scale, 24.0 if opts.get("dims", True) else 12.0)
    for mk in spread(markers or [], box, scale):
        prims += _marker(mk, scale)
    return prims


def _frame(u: np.ndarray, p0: np.ndarray) -> np.ndarray:
    return np.array([[u[0], u[1], 0.0, -(u[0] * p0[0] + u[1] * p0[1])],
                     [0.0, 0.0, 1.0, 0.0],
                     [u[1], -u[0], 0.0, -(u[1] * p0[0] - u[0] * p0[1])]], float)


def model_box(h: dict) -> list:
    sol = solids(h)
    if not sol:
        raise DrawingError("The building has no elements to draw.")
    b = np.array([s.bounding_box() for s in sol.values()])
    return [float(b[:, 0].min()), float(b[:, 1].min()), float(b[:, 2].min()), float(b[:, 3].max()), float(b[:, 4].max()), float(b[:, 5].max())]


def elevation_line(h: dict, side: str) -> tuple:
    box = model_box(h)
    c = np.array([(box[0] + box[3]) / 2.0, (box[1] + box[4]) / 2.0])
    R = math.hypot(box[3] - box[0], box[4] - box[1]) / 2.0 + 2000.0
    d = {"north": np.array([0.0, -1.0]), "south": np.array([0.0, 1.0]), "east": np.array([-1.0, 0.0]), "west": np.array([1.0, 0.0])}.get(side)
    if d is None:
        raise DrawingError("An elevation looks from north, south, east or west.")
    u = np.array([d[1], -d[0]])
    p = c - d * R
    return p - u * R, p + u * R, 2.0 * R + 1000.0


def _rebar_tags(h: dict, F: np.ndarray, L: float, depth: float, scale: float, reno: str) -> list:
    out = []
    for e in sorted(h["elements"].values(), key=lambda x: x["id"]):
        if e["kind"] != "rebar" or not shown(e, reno):
            continue
        hits, along = [], []
        for bar in e["bars"]:
            q = [F[:, :3] @ np.asarray(p, float) + F[:, 3] for p in bar]
            for a, b in zip(q, q[1:]):
                if (a[2] < 0.0) != (b[2] < 0.0):
                    t = a[2] / (a[2] - b[2])
                    x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
                    if -1.0 <= x <= L + 1.0:
                        hits.append((x, y))
                elif 0.0 <= a[2] <= depth and 0.0 <= b[2] <= depth and abs(a[2] - b[2]) < 1.0 and not along:
                    along.append(((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0))
        r = e["diameter"] / 2.0
        for x, y in hits:
            out.append({"k": "c", "L": "S-REBAR", "e": e["id"], "c": [x, y], "r": r})
            out.append({"k": "h", "L": "S-REBAR", "e": e["id"], "loops": [[[x + r * math.cos(k * math.pi / 4), y + r * math.sin(k * math.pi / 4)] for k in range(8)]], "solid": True})
        at = hits[0] if hits else (along[0] if along else None)
        if at is None:
            continue
        mark = e.get("mark") or e["id"]
        n = len(hits) if hits else len(e["bars"])
        tip = [at[0] + 12.0 * scale, at[1] + 10.0 * scale]
        out.append({"k": "pl", "L": "S-REBAR-TAG", "e": e["id"], "pts": [list(at), tip, [tip[0] + 18.0 * scale, tip[1]]]})
        out.append({"k": "t", "L": "S-REBAR-TAG", "e": e["id"], "p": [tip[0] + 1.0 * scale, tip[1] + 0.8 * scale], "s": "%d H%g %s" % (n, e["diameter"], mark), "h": 2.2, "al": "bl"})
    return out


def _section_layers(h: dict, sh, e: dict, F: np.ndarray, polys: list) -> list:
    layers = e.get("layers") or []
    if len(layers) < 2 or not polys or e["kind"] not in ("wall", "slab", "ceiling"):
        return []
    whole = mf.CrossSection([[tuple(p) for p in r] for r in polys])
    out = []
    z = M.base_z(h, e) + (e["height"] + e["thickness"] if e["kind"] == "ceiling" else 0.0)
    for i, lay in enumerate(layers):
        if e["kind"] == "wall":
            rings = sh.joins[e["id"]]["layers"][i]
            if not rings:
                continue
            b = sh.box(e)
            band = mf.CrossSection([[tuple(p) for p in r] for r in rings]).extrude(b[5] - b[2] + 2.0).translate([0.0, 0.0, b[2] - 1.0]).transform(F).slice(0.0)
        else:
            band = mf.CrossSection([[(-1e7, z - lay["thickness"]), (1e7, z - lay["thickness"]), (1e7, z), (-1e7, z)]])
            z -= lay["thickness"]
        got = _polys(band ^ whole)
        if got:
            out.append({"k": "h", "L": "A-CUT-PATT", "e": e["id"], "loops": got, "solid": False, "pattern": hatch_of(lay["material"])})
            out += [{"k": "pg", "L": "A-CUT-LAYR", "e": e["id"], "pts": r} for r in got]
    return out


def section(h: dict, p0, p1, depth: float, scale: float, opts: dict, cut: bool = True) -> list:
    p0, p1 = np.asarray(p0, float), np.asarray(p1, float)
    L = float(np.linalg.norm(p1 - p0))
    if L < 10.0:
        raise DrawingError("A section line is at least 10 mm long.")
    u = (p1 - p0) / L
    F = _frame(u, p0)
    detail = _detail(scale, opts.get("detail", "auto"))
    reno = opts.get("renovation", "all")
    cuts, items, prims = [], [], []
    sh = shapes_of(h)
    gone = set(opts.get("hide") or [])
    for eid, e in h["elements"].items():
        if e["kind"] in SKIP or e["kind"] in gone or away(e, opts) or not M.visible(h, e) or not shown(e, reno):
            continue
        b = sh.box(e)
        if b is None:
            continue
        flat = [(x - p0[0], y - p0[1]) for x in (b[0], b[3]) for y in (b[1], b[4])]
        along, across = [q[0] * u[0] + q[1] * u[1] for q in flat], [q[0] * u[1] - q[1] * u[0] for q in flat]
        if min(along) > L + 1.0 or max(along) < -1.0 or min(across) > 0.0 or max(across) < -float(depth):
            continue
        s = sh.solid(e)
        layer = "A-DEMO" if e.get("status") == "demolish" and reno == "all" else "A-BEYOND"
        if isinstance(s, tuple):
            v, t = np.asarray(s[1], float) @ F[:, :3].T + F[:, 3], s[2]
            if not len(v):
                continue
            if v[:, 2].max() > 0.0 and e["kind"] != "rebar":
                lines, v, t = hlr.split(v, t, 0.0)
                if cut and e["kind"] not in M.HOSTED:
                    prims += [{"k": "pl", "L": "A-DEMO" if layer == "A-DEMO" else "A-CUT", "e": eid, "pts": [list(q) for q in r]} for r in lines]
            if len(t) and v[t][:, :, 2].max() <= 1e-6:
                it = hlr.item(v, t, eid, layer)
                items += [it] if it else []
            continue
        t = s.transform(F)
        bb = t.bounding_box()
        if bb[0] > L + 1.0 or bb[3] < -1.0:
            continue
        if cut and bb[2] < 0.0 < bb[5] and e["kind"] not in M.HOSTED:
            polys = _polys(t.slice(0.0))
            rows = _section_layers(h, sh, e, F, polys) if detail == "fine" and layer != "A-DEMO" else []
            if layer == "A-DEMO":
                prims += [{"k": "pg", "L": "A-DEMO", "e": eid, "pts": r} for r in polys]
            elif rows:
                prims += rows + [{"k": "pg", "L": "A-CUT", "e": eid, "pts": r} for r in polys]
            else:
                prims += _cut_prims(e, polys, "coarse" if detail != "fine" else "medium")
            cuts += polys
        part = t.trim_by_plane([0.0, 0.0, -1.0], 0.0).trim_by_plane([0.0, 0.0, 1.0], -float(depth))
        it = _view_item(part, eid, layer)
        if it:
            items.append(it)
    prims += hide(items, cuts)
    box = _bbox(prims)
    if cut:
        prims += _rebar_tags(h, np.asarray(F, float), L, float(depth), scale, reno)
    if box is None:
        raise DrawingError("The section line crosses nothing within its depth.")
    pad = 8.0 * scale
    prims.append({"k": "pl", "L": "A-GRND", "e": "", "pts": [[box[0] - pad, 0.0], [box[2] + pad, 0.0]]})
    for s in h["storeys"]:
        y = s["elevation"]
        prims.append({"k": "pl", "L": "A-LEVL", "e": "", "pts": [[box[0] - pad, y], [box[2] + 2.0 * pad, y]]})
        prims.append({"k": "t", "L": "A-LEVL", "e": "", "p": [box[2] + 2.2 * pad, y + 0.8 * scale], "s": "%s  %+.3f" % (s["name"], y / 1000.0), "h": 2.0, "al": "bl"})
    return prims


def axon(h: dict, scale: float, opts: dict) -> list:
    az = math.radians(float(opts.get("azimuth", 225.0)))
    el = math.radians(float(opts.get("altitude", 30.0)))
    d = np.array([-math.cos(el) * math.cos(az), -math.cos(el) * math.sin(az), -math.sin(el)])
    z = -d
    x = np.cross([0.0, 0.0, 1.0], z)
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    if y[2] < 0:
        x, y = -x, -y
    F = np.array([[*x, 0.0], [*y, 0.0], [*z, 0.0]], float)
    reno = opts.get("renovation", "all")
    items = []
    sh = shapes_of(h)
    gone = set(opts.get("hide") or [])
    for eid, e in h["elements"].items():
        if e["kind"] in SKIP or e["kind"] in gone or away(e, opts) or not M.visible(h, e) or not shown(e, reno):
            continue
        s = sh.solid(e)
        it = hlr.item(np.asarray(s[1], float) @ F[:, :3].T, s[2], eid, "A-BEYOND") if isinstance(s, tuple) else _view_item(s.transform(F), eid, "A-BEYOND")
        if it:
            items.append(it)
    if not items:
        raise DrawingError("The building has no elements to draw.")
    return hide(items)


def _bubble(c: list, label: str, sheet: str, scale: float, layer: str) -> list:
    if not sheet:
        return [{"k": "t", "L": layer, "e": "", "p": list(c), "s": label, "h": 3.0, "al": "mc"}]
    return [{"k": "t", "L": layer, "e": "", "p": [c[0], c[1] + 1.9 * scale], "s": label, "h": 2.5, "al": "mc"}, {"k": "pl", "L": layer, "e": "", "pts": [[c[0] - 5.0 * scale, c[1]], [c[0] + 5.0 * scale, c[1]]]},
            {"k": "t", "L": layer, "e": "", "p": [c[0], c[1] - 1.9 * scale], "s": sheet, "h": min(2.0, 9.5 / max(len(sheet), 1)), "al": "mc"}]


def mark_spot(mk: dict, box: list, scale: float) -> list:
    if mk.get("mark"):
        return list(mk["mark"])
    mid = [(mk["p0"][i] + mk["p1"][i]) / 2.0 for i in (0, 1)]
    return [min(max(mid[0], box[0] - 14.0 * scale), box[2] + 14.0 * scale), min(max(mid[1], box[1] - 14.0 * scale), box[3] + 14.0 * scale)]


def _mark_axes(mk: dict) -> tuple:
    p0, p1 = np.asarray(mk["p0"], float), np.asarray(mk["p1"], float)
    u = (p1 - p0) / (np.linalg.norm(p1 - p0) or 1.0)
    return p0, p1, u, np.array([-u[1], u[0]])


def spread(marks: list, box: list, scale: float) -> list:
    r = 5.0 * scale
    taken, out = [], []

    def free(c) -> bool:
        return all(float(np.linalg.norm(c - q)) >= 3.2 * r for q in taken)

    def clear(c) -> bool:
        return all(abs(c[i] - box[i]) > 1.5 * r or not box[1 - i] < c[1 - i] < box[3 - i] for i in (0, 1))

    for mk in marks:
        if mk["type"] != "section":
            continue
        p0, p1, u, d = _mark_axes(mk)
        reach = []
        for q, s in ((p0, -1.0), (p1, 1.0)):
            spot = lambda k: q + u * s * (4.0 * scale + r + 2.4 * r * k)
            k = next((k for k in range(12) if free(spot(k) + d * 0.55 * r) and clear(spot(k))), 0)
            reach.append(4.0 * scale + 2.4 * r * k)
            taken += [q + u * s * (reach[-1] + r) + d * 0.55 * r, *(q + u * s * k for k in np.arange(-10.0 * scale, reach[-1], r))]
        out.append({**mk, "reach": reach})
    for mk in sorted((m for m in marks if m["type"] != "section"), key=lambda m: not m.get("mark")):
        _p0, _p1, u, d = _mark_axes(mk)
        c = np.array(mark_spot(mk, box, scale))
        if not mk.get("mark"):
            c = next((q for k in range(24) for q in [c + u * (0.8 * r * ((k + 1) // 2) * (1.0 if k % 2 else -1.0))] if free(q + d * 0.55 * r)), c)
        taken.append(c + d * 0.55 * r)
        out.append({**mk, "spot": [float(c[0]), float(c[1])]})
    return out


def _marker(mk: dict, scale: float) -> list:
    out = []
    r = 5.0 * scale
    p0, p1, u, d = _mark_axes(mk)
    if mk["type"] == "section":
        a, b = p0 - u * mk["reach"][0], p1 + u * mk["reach"][1]
        stub = min(10.0 * scale, float(np.linalg.norm(p1 - p0)) / 2.0)
        out += [{"k": "pl", "L": "A-SECT-MARK", "e": "", "pts": [a.tolist(), (p0 + u * stub).tolist()]}, {"k": "pl", "L": "A-SECT-MARK", "e": "", "pts": [(p1 - u * stub).tolist(), b.tolist()]}]
        for q, s in ((a, -1.0), (b, 1.0)):
            c = q + u * s * r
            out.append({"k": "c", "L": "A-SECT-MARK", "e": "", "c": c.tolist(), "r": r})
            out += _bubble(c.tolist(), mk["label"], mk.get("sheet", ""), scale, "A-SECT-MARK")
            tri = [(c + d * r * 2.1).tolist(), (c + d * r - u * r * 0.8).tolist(), (c + d * r + u * r * 0.8).tolist()]
            out.append({"k": "h", "L": "A-SECT-MARK", "e": "", "loops": [tri], "solid": True})
    else:
        c = np.array(mk["spot"])
        out.append({"k": "c", "L": "A-ELEV-MARK", "e": "", "c": c.tolist(), "r": r})
        out += _bubble(c.tolist(), mk["label"], mk.get("sheet", ""), scale, "A-ELEV-MARK")
        tri = [(c + d * r * 2.1).tolist(), (c + d * r - u * r * 0.8).tolist(), (c + d * r + u * r * 0.8).tolist()]
        out.append({"k": "h", "L": "A-ELEV-MARK", "e": "", "loops": [tri], "solid": True})
    return out


@steelhold.steady
def member(h: dict, eid: str, scale: float) -> list:
    prims, spots, L, bands = _member(h, eid, scale)
    return shopview.squeeze(prims, spots, L, scale, bands)


def _member(h: dict, eid: str, scale: float) -> tuple:
    from app.building import steel

    e = h["elements"].get(eid)
    if e is None or e["kind"] not in ("column", "beam"):
        raise DrawingError("A shop drawing shows a column or a beam.")
    from app.building import detailing

    p = e["profile"]
    a, b = steel.axis(h, e)
    ca, cb = detailing.cut_axis(h, e)
    trim0 = float(np.dot(ca - a, steel.frame(h, e)[1]))
    L = float(np.linalg.norm(cb - ca))
    d, w = p["d"], p["w"]
    prims = []
    gap = 25.0 * scale
    from app.building import nc1, steelmarks

    cuts = e.get("cuts") or []
    like = {**p, "kind": "i"}
    ends = nc1.skew(like, cuts)
    web = nc1._slanted(nc1._web_loop(L, d, cuts), L, ends, face_z=w / 2.0)
    prims.append({"k": "pg", "L": "A-CUT", "e": eid, "pts": [list(q) for q in nc1.traced(web)[:-1]]})
    shaped = p["kind"] in ("i", "channel")
    if shaped:
        for fl, y in (("bottom", p["tf"]), ("top", d - p["tf"])):
            own = {c["end"]: c["length"] for c in cuts if c["type"] == "cope" and c["flange"] == fl}
            x0, x1 = (ends[i][0] + ends[i][1] * y + ends[i][2] * w / 2.0 for i in (0, 1))
            prims.append({"k": "pl", "L": "A-BEYOND", "e": eid, "pts": [[max(x0, own.get("start", 0.0)), y], [L + min(x1, -own.get("end", 0.0)), y]]})
    drilled: dict = {"web": [], "top": [], "bottom": []}
    for hole in steel.holes(h).get(eid, []):
        x, y, face = steel.local_hole(h, e, hole)
        up = float(np.dot(np.asarray(hole["at"], float) - a, steel.frame(h, e)[3]))
        drilled["web" if face not in ("o", "u") else "top" if up > 0.0 else "bottom"].append((x - trim0, y, hole["d"]))
    both = bool(drilled["bottom"]) or any(c["type"] in ("cope", "notch") and c.get("flange") == "bottom" for c in cuts)
    y0 = -gap - w
    views = [("web", 0.0, d)]
    for fl in ("top", "bottom") if both else ("top",):
        loop = nc1._flange_loop(L, w, p.get("t") or p["tw"], cuts, fl) if p["kind"] == "i" or p["kind"] == "rect" and p.get("t") else [(0.0, 0.0), (L, 0.0), (L, w), (0.0, w), (0.0, 0.0)]
        loop = nc1._slanted(loop, L, ends, d if fl == "top" else 0.0)
        prims.append({"k": "pg", "L": "A-CUT", "e": eid, "pts": [[q[0], y0 + w - q[1]] for q in loop[:-1]]})
        if p["kind"] == "i":
            for y in (y0 + w / 2.0 - p["tw"] / 2.0, y0 + w / 2.0 + p["tw"] / 2.0):
                prims.append({"k": "pl", "L": "A-OVHD", "e": eid, "pts": [[0, y], [L, y]]})
        elif p["kind"] == "channel":
            prims.append({"k": "pl", "L": "A-OVHD", "e": eid, "pts": [[0, y0 + p["tw"]], [L, y0 + p["tw"]]]})
        if both:
            prims.append({"k": "t", "L": "A-AREA-IDEN", "e": eid, "p": [L + 4.0 * scale, y0 + w / 2.0], "s": "Top flange" if fl == "top" else "Bottom flange, seen from above", "h": 2.5, "al": "ml"})
        views.append((fl, y0, w))
        y0 -= gap + w
    for name, base, high in views:
        spots = drilled[name]
        prims += [{"k": "c", "L": "A-DOOR", "e": eid, "c": [x, base + y], "r": q / 2.0} for x, y, q in spots]
        for vals, size, at, way in ((sorted({round(q[0], 1) for q in spots}), L, lambda v, b=base: [v, b], [0, -1]), (sorted({round(q[1], 1) for q in spots}), high, lambda v, b=base: [0.0, b + v], [-1, 0])):
            prims += shopview.chain(_dim, vals, size, at, way, 8.0, scale)
    for c in cuts:
        if c["type"] != "cope":
            continue
        x, y = 0.0 if c["end"] == "start" else L, d if c["flange"] == "top" else 0.0
        sx, sy = 1.0 if c["end"] == "start" else -1.0, 1.0 if c["flange"] == "top" else -1.0
        prims += _dim([min(x, x + sx * c["length"]), y], [max(x, x + sx * c["length"]), y], [0, sy], 4.0 * scale, scale)
        prims += _dim([x, min(y, y - sy * c["depth"])], [x, max(y, y - sy * c["depth"])], [-sx, 0], 4.0 * scale, scale)
    for c in cuts:
        if c["type"] == "angle":
            words = ["%g deg on the web" % abs(c["web"])] * bool(c["web"]) + ["%g deg on the flange" % abs(c["flange_angle"])] * bool(c["flange_angle"])
            prims.append({"k": "t", "L": "A-DIMS", "e": eid, "p": [0.0 if c["end"] == "start" else L, d + 2.0 * scale], "s": "cut " + ", ".join(words), "h": 2.5, "al": "bl" if c["end"] == "start" else "br"})
    prims += _dim([0, d], [L, d], [0, 1], 12.0 * scale, scale, text="%d" % round(L))
    prims += _dim([L, 0], [L, d], [1, 0], 8.0 * scale, scale, text="%g" % round(d, 1))
    prims += _dim([L, -gap - w], [L, -gap], [1, 0], 8.0 * scale, scale, text="%g" % round(w, 1)) if not both else []
    mass = round((steel.record(p.get("name")).get("mass") or steel.area(steel.full(p)) * 1e-6 * steel.DENSITY) * L / 1000.0, 1)
    N = steelmarks.numbers(h)
    like = next(([q["name"] for q in g["where"]] for g in N["parts"] if any(q["name"] == eid for q in g["where"])), [eid])
    name = "%s, %d off (%s)" % (N["of"].get(eid, eid), len(like), ", ".join(like[:6]) + (", ..." if len(like) > 6 else "")) if N["numbered"] or len(like) > 1 else eid
    count: dict = {}
    for where in ("web", "top", "bottom"):
        for _x, _y, q in drilled[where]:
            count[(where, q)] = count.get((where, q), 0) + 1
    holes = ", ".join("%d x d%g in the %s" % (n, q, "web" if where == "web" else where + " flange") for (where, q), n in count.items())
    prims.append({"k": "t", "L": "A-AREA-IDEN", "e": eid, "p": [0, d + 26.0 * scale], "s": "%s  %s  L=%d  %s  %.1f kg  %d holes" % (name, p.get("name") or p["kind"], round(L), e.get("grade", "S355"), mass, sum(count.values())), "h": 3.5, "al": "bl"})
    if holes:
        prims.append({"k": "t", "L": "A-AREA-IDEN", "e": eid, "p": [0, d + 20.0 * scale], "s": "Holes: " + holes, "h": 2.5, "al": "bl"})
    spots = [q[0] for v in drilled.values() for q in v] + [x for c in cuts if c["type"] in ("cope", "notch") for x in ([c["length"]] if c["end"] == "start" else [L - c["length"]])]
    spots += [x for i, x0 in ((0, 0.0), (1, L)) for x in (x0 + ends[i][0], x0 + ends[i][0] + ends[i][1] * d, x0 + ends[i][0] + ends[i][2] * w, x0 + ends[i][0] + ends[i][1] * d + ends[i][2] * w)]
    return prims, spots, L, [(base, base + high) for _n, base, high in views]


def _weld_symbol(at: list, a: float, both: bool, scale: float, eid: str, level: float, back: bool, times: int) -> list:
    """An arrow to the weld and its symbol on a line at the given height, to the left when there is no room on the right."""
    x, y = at
    k = 7.0 * scale
    x0 = x - 3.2 * k if back else x + k
    line = [[x, y], [x0 + 2.4 * k, level], [x0, level]] if back else [[x, y], [x0, level], [x0 + 2.4 * k, level]]
    out = [{"k": "pl", "L": "A-DIMS", "e": eid, "pts": line}]
    m = x0 + 1.3 * k
    out.append({"k": "pg", "L": "A-DIMS", "e": eid, "pts": [[m, level], [m + 0.45 * k, level], [m, level - 0.45 * k]]})
    if both:
        out.append({"k": "pg", "L": "A-DIMS", "e": eid, "pts": [[m, level], [m + 0.45 * k, level], [m, level + 0.45 * k]]})
    out.append({"k": "t", "L": "A-DIMS", "e": eid, "p": [m - 0.1 * k, level + 0.08 * k], "s": "z%g%s" % (a, " (%dx)" % times if times > 1 else ""), "h": 2.0, "al": "br"})
    return out


def _weld_symbols(rows: list, L: float, d: float, scale: float) -> list:
    """Welds that sit at one place and are alike share a symbol; the next one that would stand on it goes a line higher."""
    groups: list = []
    for at, a, both, eid in sorted(rows, key=lambda q: q[0][0]):
        g = next((g for g in groups if g["a"] == a and g["both"] == both and abs(g["at"][0] - at[0]) < 8.0 * scale), None)
        if g:
            g["n"] += 1
        else:
            groups.append({"at": at, "a": a, "both": both, "e": eid, "n": 1})
    out, taken = [], []
    for g in groups:
        x = g["at"][0]
        back = x + 25.0 * scale > L
        span = (x - 23.0 * scale, x) if back else (x, x + 24.0 * scale)
        row = next(k for k in range(len(groups) + 1) if not any(t == k and lo < span[1] and span[0] < hi for t, lo, hi in taken))
        taken.append((row, *span))
        out += _weld_symbol(g["at"], g["a"], g["both"], scale, g["e"], d + (4.0 + 5.5 * row) * scale, back, g["n"])
    return out


@steelhold.steady
def assembly(h: dict, eid: str, scale: float) -> list:
    from app.building import detailing, steel

    e = h["elements"].get(eid)
    if e is None or e["kind"] not in ("column", "beam"):
        raise DrawingError("An assembly drawing shows a column or a beam with its parts.")
    prims, spots, _length, bands = _member(h, eid, scale)
    a, t, side, up = steel.frame(h, e)
    ca, _ = detailing.cut_axis(h, e)
    d = e["profile"]["d"]

    def proj(q) -> list:
        q = np.asarray(q, float)
        return [float(np.dot(q - ca, t)), float(np.dot(q - a, up)) + d / 2.0]
    from app.building import steelmarks, strength

    N = steelmarks.numbers(h)
    called = lambda pl: "%s (%s)" % (N["of"][pl["name"]], pl["name"]) if N["of"].get(pl["name"], pl["name"]) != pl["name"] else pl["name"]
    parts_list, ratios, welded, welds, tags, heights = [], [], [], [], [], []
    bolts: dict = {}
    length = float(np.linalg.norm(detailing.cut_axis(h, e)[1] - ca))
    for cid, P in sorted(detailing.all_parts(h).items()):
        cn = h["elements"][cid]
        if eid not in cn["members"]:
            continue
        top = strength.worst(h, cn)
        if top:
            ratios.append("%s %s: %d%% (%s)%s" % (cid, detailing.LABELS[cn["type"]], round(top["utilisation"] * 100.0), top["check"], "" if top["ok"] else "  FAILS"))
        for pl in P["plates"]:
            if pl["on"] != eid:
                continue
            if pl.get("fold"):
                flat = "%s  PL%g x %d x %d folded  %s  %.1f kg" % (called(pl), pl["t"], round(pl["w"]), round(pl["h"]), pl["grade"], detailing.plate_mass(pl))
                parts_list.append(flat)
                pl = {**pl, **{k: pl["fold"]["legs"][0][k] for k in ("c", "u", "v", "n", "w", "h")}}
            loop =pl["outline"][:-1] if pl["outline"] else [(-pl["w"] / 2.0, -pl["h"] / 2.0), (pl["w"] / 2.0, -pl["h"] / 2.0), (pl["w"] / 2.0, pl["h"] / 2.0), (-pl["w"] / 2.0, pl["h"] / 2.0)]
            pts, top = [], []
            for x, y in loop:
                for z in (-pl["t"] / 2.0, pl["t"] / 2.0):
                    q = pl["c"] + pl["u"] * x + pl["v"] * y + pl["n"] * z
                    pts.append(proj(q))
                    top.append(float(np.dot(q - a, side)) - 25.0 * scale - e["profile"]["w"] / 2.0)
            xs_, ys_ = [q[0] for q in pts], [q[1] for q in pts]
            for vs in (ys_, top):
                prims.append({"k": "pg", "L": "A-BEYOND", "e": cid, "pts": [[min(xs_), min(vs)], [max(xs_), min(vs)], [max(xs_), max(vs)], [min(xs_), max(vs)]]})
            far = max(xs_) + 14.0 * scale > length
            spot, name = [min(xs_) - 1.5 * scale if far else max(xs_) + 1.5 * scale, min(ys_) - 1.0 * scale], N["of"].get(pl["name"], pl["name"])
            if (name, round(spot[0], -1), round(spot[1], -1)) not in tags:
                while any(abs(spot[0] - x) < 12.0 * scale and abs(spot[1] - y) < 3.0 * scale for _n, x, y in tags):
                    spot[1] -= 3.5 * scale
                tags.append((name, round(spot[0], -1), round(spot[1], -1)))
                prims.append({"k": "t", "L": "A-AREA-IDEN", "e": cid, "p": spot, "s": name, "h": 2.5, "al": "tr" if far else "tl"})
            welded.append(float(np.dot(pl["c"] - ca, t)))
            if not pl.get("fold"):
                parts_list.append("%s  PL%g x %d x %d  %s  %.1f kg" % (called(pl), pl["t"], round(pl["w"]), round(pl["h"]), pl["grade"], detailing.plate_mass(pl)))
            spots += [min(xs_), max(xs_)]
            along, foot_at = welded[-1], min(ys_)
            if 1.0 < along < length - 1.0:
                parts_list[-1] += "  x %g  y %g" % (round(along, 1), round(foot_at, 1) + 0.0)
                x = max(xs_) if far else min(xs_)
                if foot_at > 4.0 * scale and (round(x), round(foot_at)) not in heights:
                    heights.append((round(x), round(foot_at)))
                    prims += _dim([x, 0.0], [x, foot_at], [1 if far else -1, 0], 5.0 * scale, scale, text="%g" % round(foot_at, 1))
        for wd in P["welds"]:
            if wd["on"] != eid:
                continue
            welds.append((proj(wd["pts"][len(wd["pts"]) // 2]), wd["a"], wd["both"], cid))
        for b in detailing.bolt_list(h, cn):
            k = (b["size"], b["grade"], b["length"], b["anchor"])
            bolts[k] = bolts.get(k, 0) + b["count"]
    prims += _weld_symbols(welds, length, d, scale)
    spots += [x for at, *_r in welds for x in ((at[0] - 24.0 * scale, at[0]) if at[0] + 25.0 * scale > length else (at[0], at[0] + 24.0 * scale))]
    foot = min([q[1] for r in prims for q in r.get("pts") or []] + [0.0])
    for i, x in enumerate(sorted({round(x, 1) for x in welded if 1.0 < x < length - 1.0})):
        prims += _dim([0.0, foot], [x, foot], [0, -1], (4.0 + 5.0 * i) * scale, scale)
    low = min([q[1] for r in prims for q in r.get("pts") or []] + [0.0])
    y = min(low - 6.0 * scale, -(e["profile"]["w"] + 60.0 * scale))
    whole = next((g for g in N["assemblies"] if eid in g["ids"]), None)
    lines = (["Assembly %s, %d off" % (whole["mark"], whole["count"])] if whole else []) + (["Parts (x to the middle of the part, y to its lower edge)"] + parts_list if parts_list else []) + ["Bolts"] + ["%d x %s x %g %s%s" % (n, k[0], k[2], k[1], " anchor" if k[3] else "") for k, n in sorted(bolts.items())]
    if ratios:
        lines += ["Connection checks"] + ratios
    for i, s in enumerate(lines):
        prims.append({"k": "t", "L": "A-AREA-IDEN", "e": eid, "p": [0.0, y - i * 6.0 * scale], "s": s, "h": 2.8 if i and s not in ("Bolts", "Connection checks") else 3.2, "al": "tl"})
    return shopview.squeeze(prims, spots, length, scale, bands)


def _steel_lines(h: dict, posts: list, box: list, scale: float) -> list:
    """The grid with its bubbles and the distances between its lines; a frame without a grid is measured between its columns."""
    out = list(_grid_prims(h, [box[0] - 6.0 * scale, box[1], box[2], box[3] + 6.0 * scale], scale))
    for k, name in ((0, "x"), (1, "y")):
        at = sorted({g["offset"] for g in h["grids"] if g["axis"] == name}) or sorted({round(p[k], 1) for p in posts})
        spots = [at[0]] if at else []
        for v in at[1:]:
            if v - spots[-1] >= 1.0:
                spots.append(v)
        edge = box[3] if k == 0 else box[0]
        put = (lambda v: [v, edge]) if k == 0 else (lambda v: [edge, v])
        way = [0, 1] if k == 0 else [-1, 0]
        for a, b in zip(spots, spots[1:]):
            out += _dim(put(a), put(b), way, 5.0 * scale, scale)
        if len(spots) > 2:
            out += _dim(put(spots[0]), put(spots[-1]), way, 10.0 * scale, scale)
    return out


@steelhold.steady
def arrangement(h: dict, storey: str, scale: float) -> list:
    from app.building import detailing, steel, steelmarks, strength

    M.storey(h, storey)
    called = steelmarks.numbers(h)["assembly_of"]
    prims = []
    built: dict = {}
    posts: list = []
    abbrev = {"bent": "BE", "endplate": "EP", "baseplate": "BP", "fin": "FP", "moment": "MP", "clip": "CA", "cap": "CP", "splice": "SP", "gusset": "GP"}
    for e in sorted(h["elements"].values(), key=lambda x: x["id"]):
        if e["storey"] != storey or not M.visible(h, e) or e["kind"] not in ("column", "beam") or not e["profile"].get("name"):
            continue
        p = e["profile"]
        a, t, side, up = steel.frame(h, e)
        group = (e.get("fab") or {}).get("assembly")
        if group:
            built.setdefault(group, []).extend([e["at"]] if e["kind"] == "column" else [e["start"], e["end"]])
        if e["kind"] == "column":
            c = np.asarray(e["at"], float)
            s2, u2 = side[:2] * p["w"] / 2.0, up[:2] * p["d"] / 2.0
            prims.append({"k": "pg", "L": "A-CUT", "e": e["id"], "pts": [(c - s2 - u2).tolist(), (c + s2 - u2).tolist(), (c + s2 + u2).tolist(), (c - s2 + u2).tolist()]})
            if group:
                continue
            posts.append(e["at"])
            prims.append({"k": "t", "L": "A-AREA-IDEN", "e": e["id"], "p": (c + 4.8 * scale).tolist(), "s": "%s %s" % (called.get(e["id"], e["id"]), p["name"]), "h": 2.5, "al": "bl"})
            continue
        ca, cb = detailing.cut_axis(h, e)
        hs = side[:2] * p["w"] / 2.0
        for sg in (-1.0, 1.0):
            prims.append({"k": "pl", "L": "A-BEYOND", "e": e["id"], "pts": [(ca[:2] + hs * sg).tolist(), (cb[:2] + hs * sg).tolist()]})
        if group:
            continue
        mid = (ca[:2] + cb[:2]) / 2.0
        ang = math.degrees(math.atan2(t[1], t[0]))
        if ang > 90.0 or ang <= -90.0:
            ang += 180.0
        prims.append({"k": "t", "L": "A-AREA-IDEN", "e": e["id"], "p": (mid + side[:2] * (p["w"] / 2.0 + 40.0)).tolist(), "s": "%s %s" % (called.get(e["id"], e["id"]), p["name"]), "h": 2.5, "al": "bc", "rot": ang})
    for mark, pts in sorted(built.items()):
        q = np.asarray(pts, float)
        prims.append({"k": "t", "L": "A-AREA-IDEN", "e": "", "p": [float(q[:, 0].mean()), float(q[:, 1].max()) + 3.0 * scale], "s": mark, "h": 2.5, "al": "bc"})
    for cid, P in sorted(detailing.all_parts(h).items()):
        cn = h["elements"][cid]
        if cn["storey"] != storey or not P["plates"] + P["angles"]:
            continue
        pts = [pl["c"] for pl in P["plates"]] + [an["heel"] for an in P["angles"]]
        c = np.mean(np.asarray(pts, float), axis=0)
        r = 4.0 * scale
        held = h["elements"].get(cn["members"][1]) if len(cn["members"]) > 1 else None
        if held and held["kind"] == "beam":
            ha, hb = (np.asarray(v, float)[:2] for v in steel.axis(h, held))
            way = (hb - ha) if np.linalg.norm(ha - c[:2]) < np.linalg.norm(hb - c[:2]) else (ha - hb)
            c[:2] += way / (np.linalg.norm(way) or 1.0) * r * 1.4
        prims.append({"k": "c", "L": "A-DIMS", "e": cid, "c": c[:2].tolist(), "r": r})
        prims.append({"k": "t", "L": "A-DIMS", "e": cid, "p": c[:2].tolist(), "s": abbrev.get(cn["type"], "C"), "h": 2.0, "al": "mc"})
        top = strength.worst(h, cn)
        if top:
            prims.append({"k": "t", "L": "A-DIMS", "e": cid, "p": (c[:2] + [0.0, -r - 1.0 * scale]).tolist(), "s": "%d%%%s" % (round(top["utilisation"] * 100.0), "" if top["ok"] else " !"), "h": 2.0, "al": "tc"})
    box = _bbox(prims)
    return prims + _steel_lines(h, posts, box, scale) if box else prims


SCHEDULES = {
    "door": (("Mark", 18), ("Storey", 26), ("Wall", 16), ("Width", 18), ("Height", 18), ("Swing", 16), ("Status", 22)),
    "window": (("Mark", 18), ("Storey", 26), ("Wall", 16), ("Width", 18), ("Height", 18), ("Sill", 16), ("Status", 22)),
    "space": (("Number", 18), ("Name", 40), ("Storey", 26), ("Area m2", 22), ("Perimeter m", 28), ("Volume m3", 26)),
}


def schedule(h: dict, kind: str) -> dict:
    if kind not in SCHEDULES:
        raise DrawingError("A schedule lists doors, windows or spaces.")
    names = {s["id"]: s["name"] for s in h["storeys"]}
    rows = []
    for e in sorted(h["elements"].values(), key=lambda x: (x["storey"], x["id"])):
        if e["kind"] != kind or not M.visible(h, e):
            continue
        if kind == "space":
            m = rooms.measure(h, e)
            rows.append([e.get("number") or e["id"], e["name"], names.get(e["storey"], e["storey"]), "%.2f" % m["area_m2"], "%.2f" % m["perimeter_m"], "%.2f" % m["volume_m3"]])
        else:
            last = e.get("swing", "") if kind == "door" else "%d" % round(e["sill"])
            rows.append([e["id"], names.get(e["storey"], e["storey"]), e["host"], "%d" % round(e["width"]), "%d" % round(e["height"]), last, e.get("status", "new")])
    return {"columns": [c for c, _ in SCHEDULES[kind]], "widths": [w for _, w in SCHEDULES[kind]], "rows": rows}
