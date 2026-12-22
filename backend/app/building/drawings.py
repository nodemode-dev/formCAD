import hashlib
import json
import math
from collections import OrderedDict

import manifold3d as mf
import numpy as np
import pyclipper

from app.building import geometry as G
from app.building import model as M
from app.building import rooms

Q = 10.0
CREASE = math.cos(math.radians(20.0))
CUT_KINDS = ("wall", "column", "curtain", "freeform", "object", "roof", "slab", "stair", "railing", "beam")
SKIP = ("space", "mass")
RENOVATION = ("all", "existing", "proposed")
_CACHE: "OrderedDict[str, dict]" = OrderedDict()


class DrawingError(ValueError):
    pass


def signature(h: dict) -> str:
    return hashlib.sha256(json.dumps({k: h.get(k) for k in ("storeys", "grids", "elements", "options", "objects")}, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:24]


def solids(h: dict) -> dict:
    sig = signature(h)
    hit = _CACHE.get(sig)
    if hit is not None:
        _CACHE.move_to_end(sig)
        return hit
    hosted = {}
    for e in h["elements"].values():
        if e["kind"] in M.HOSTED and M.visible(h, e):
            hosted.setdefault(e["host"], []).append(e)
    ext = G._ends(h)
    out = {}
    for e in h["elements"].values():
        if not M.visible(h, e) or e["kind"] in SKIP:
            continue
        s = G.element_solid(h, e, ext, hosted)
        if isinstance(s, tuple) or s.is_empty():
            continue
        out[e["id"]] = s
    _CACHE[sig] = out
    while len(_CACHE) > 4:
        _CACHE.popitem(last=False)
    return out


def shown(e: dict, renovation: str) -> bool:
    st = e.get("status", "new")
    if renovation == "existing":
        return st in ("existing", "demolish")
    if renovation == "proposed":
        return st != "demolish"
    return True


def _ints(ring) -> list:
    return [(int(round(p[0] * Q)), int(round(p[1] * Q))) for p in ring]


def _floats(path) -> list:
    return [[p[0] / Q, p[1] / Q] for p in path]


def _polys(cs) -> list:
    return [[[float(x), float(y)] for x, y in ring] for ring in cs.to_polygons() if len(ring) >= 3]


def _edges(t) -> list:
    mesh = t.to_mesh()
    v = np.asarray(mesh.vert_properties, np.float64)[:, :3]
    f = np.asarray(mesh.tri_verts, np.int64)
    if not len(f):
        return []
    n = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    ln = np.linalg.norm(n, axis=1)
    ok = ln > 1e-12
    n[ok] /= ln[ok, None]
    front = n[:, 2] > 1e-6
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    owner = np.concatenate([np.arange(len(f))] * 3)
    key = np.sort(e, axis=1)
    order = np.lexsort((key[:, 1], key[:, 0]))
    key, owner = key[order], owner[order]
    out = []
    i = 0
    m = len(key)
    while i < m:
        j = i + 1
        while j < m and key[j, 0] == key[i, 0] and key[j, 1] == key[i, 1]:
            j += 1
        fs = owner[i:j]
        if len(fs) == 1:
            keep = bool(front[fs[0]])
        else:
            a, b = fs[0], fs[1]
            keep = bool(front[a] != front[b]) or (bool(front[a] or front[b]) and float(np.dot(n[a], n[b])) < CREASE)
        if keep:
            p, q = v[key[i, 0]], v[key[i, 1]]
            out.append([[float(p[0]), float(p[1])], [float(q[0]), float(q[1])]])
        i = j
    return out


def _chain(segs: list) -> list:
    ends = {}
    for i, s in enumerate(segs):
        for k in (0, 1):
            ends.setdefault((round(s[k][0], 3), round(s[k][1], 3)), []).append((i, k))
    used = [False] * len(segs)
    out = []
    for i, s in enumerate(segs):
        if used[i]:
            continue
        used[i] = True
        path = [s[0], s[1]]
        for side in (1, 0):
            while True:
                tip = path[-1] if side == 1 else path[0]
                nxt = None
                for j, k in ends.get((round(tip[0], 3), round(tip[1], 3)), []):
                    if not used[j]:
                        nxt = (j, k)
                        break
                if nxt is None:
                    break
                j, k = nxt
                used[j] = True
                other = segs[j][1 - k]
                if side == 1:
                    path.append(other)
                else:
                    path.insert(0, other)
        out.append(path)
    return out


def _union(paths: list) -> list:
    if not paths:
        return []
    pc = pyclipper.Pyclipper()
    pc.AddPaths(paths, pyclipper.PT_SUBJECT, True)
    return pc.Execute(pyclipper.CT_UNION, pyclipper.PFT_NONZERO, pyclipper.PFT_NONZERO)


def _clip_open(paths: list, polys: list, mode) -> list:
    if not paths:
        return []
    if not polys:
        return paths if mode == pyclipper.CT_DIFFERENCE else []
    pc = pyclipper.Pyclipper()
    good = [p for p in paths if len(p) >= 2 and len(set(p)) >= 2]
    if not good:
        return []
    pc.AddPaths(good, pyclipper.PT_SUBJECT, False)
    pc.AddPaths(polys, pyclipper.PT_CLIP, True)
    tree = pc.Execute2(mode, pyclipper.PFT_NONZERO, pyclipper.PFT_NONZERO)
    return pyclipper.OpenPathsFromPolyTree(tree)


def hide(items: list, occluders: list | None = None) -> list:
    occ = _union([_ints(r) for r in (occluders or [])])
    out = []
    for it in sorted(items, key=lambda x: -x["near"]):
        paths = [_ints(p) for p in _chain(it["segs"])]
        kept = _clip_open(paths, occ, pyclipper.CT_DIFFERENCE)
        for p in kept:
            if len(p) >= 2:
                out.append({"k": "pl", "L": it["L"], "e": it["e"], "pts": _floats(p)})
        if it["sil"]:
            occ = _union(occ + [_ints(r) for r in it["sil"]])
    return out


def _view_item(t, eid: str, layer: str) -> dict | None:
    if t.is_empty():
        return None
    segs = _edges(t)
    if not segs:
        return None
    return {"near": float(t.bounding_box()[5]), "e": eid, "L": layer, "segs": segs, "sil": _polys(t.project())}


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
            mat = str(e.get("material", "")).lower()
            pattern = "AR-CONC" if "concrete" in mat else "ANSI32" if "steel" in mat else "ANSI31"
            out.append({"k": "h", "L": layer + "-PATT", "e": e["id"], "loops": polys, "solid": False, "pattern": pattern})
    for r in polys:
        out.append({"k": "pg", "L": layer, "e": e["id"], "pts": r})
    return out


def _offset_line(pts: list, o: float) -> list:
    out = []
    n = len(pts)
    for i in range(n):
        a = pts[max(i - 1, 0)]
        b = pts[min(i + 1, n - 1)]
        d = np.asarray(b, float) - np.asarray(a, float)
        L = float(np.linalg.norm(d)) or 1.0
        nn = np.array([-d[1], d[0]]) / L
        p = np.asarray(pts[i], float) + nn * o
        out.append([float(p[0]), float(p[1])])
    return out


def _meet(a0, da, b0, db):
    den = da[0] * db[1] - da[1] * db[0]
    if abs(den) < 1e-9:
        return None
    s = ((b0[0] - a0[0]) * db[1] - (b0[1] - a0[1]) * db[0]) / den
    return a0 + da * s


def _junction_area(h: dict, e: dict, clip: list) -> list:
    pts = [np.asarray(p, float) for p in G.axis_points(e)]
    big = 4.0 * (e["thickness"] + sum(float(np.linalg.norm(b - a)) for a, b in zip(pts, pts[1:])) + 1000.0)
    for end in (0, 1):
        c = pts[0] if end == 0 else pts[-1]
        da = (pts[1] - pts[0]) if end == 0 else (pts[-2] - pts[-1])
        da = da / (np.linalg.norm(da) or 1.0)
        for o in h["elements"].values():
            if o is e or o["kind"] != "wall" or o["storey"] != e["storey"] or not M.visible(h, o):
                continue
            op = [np.asarray(p, float) for p in G.axis_points(o)]
            reach = max(o["thickness"], e["thickness"]) * 0.51
            if np.linalg.norm(op[0] - c) < reach or np.linalg.norm(op[-1] - c) < reach:
                db = (op[1] - op[0]) if np.linalg.norm(op[0] - c) < reach else (op[-2] - op[-1])
                db = db / (np.linalg.norm(db) or 1.0)
                if abs(da[0] * db[1] - da[1] * db[0]) < 1e-6:
                    continue
                na, nb = np.array([-da[1], da[0]]), np.array([-db[1], db[0]])
                ta, tb = e["thickness"] / 2.0, o["thickness"] / 2.0
                best = None
                for sb in (1.0, -1.0):
                    p1 = _meet(c + na * ta, da, c + nb * tb * sb, db)
                    p2 = _meet(c - na * ta, da, c - nb * tb * sb, db)
                    if p1 is None or p2 is None or np.linalg.norm(p2 - p1) < 1e-9:
                        continue
                    mm = (p2 - p1) / np.linalg.norm(p2 - p1)
                    sn = np.array([-mm[1], mm[0]])
                    if (sn @ da) * (sn @ db) >= 0:
                        continue
                    cost = float(np.linalg.norm(p1 - c) + np.linalg.norm(p2 - c))
                    if best is None or cost < best[0]:
                        best = (cost, p1, p2)
                if best is None:
                    continue
                m = best[2] - best[1]
                m = m / (np.linalg.norm(m) or 1.0)
                side = np.array([-m[1], m[0]])
                if side @ da < 0:
                    side = -side
                q = best[1]
                half = [q - m * big, q + m * big, q + m * big + side * big, q - m * big + side * big]
                pc = pyclipper.Pyclipper()
                pc.AddPaths(clip, pyclipper.PT_SUBJECT, True)
                pc.AddPath(_ints(half), pyclipper.PT_CLIP, True)
                clip = pc.Execute(pyclipper.CT_INTERSECTION, pyclipper.PFT_NONZERO, pyclipper.PFT_NONZERO)
                continue
            for s, t in zip(op, op[1:]):
                seg = t - s
                L2 = float(seg @ seg)
                if L2 < 1e-9:
                    continue
                u = float((c - s) @ seg) / L2
                if 0.0 <= u <= 1.0 and np.linalg.norm(s + u * seg - c) < reach:
                    band = G._band(op, o["thickness"])
                    pc = pyclipper.Pyclipper()
                    pc.AddPaths(clip, pyclipper.PT_SUBJECT, True)
                    pc.AddPath(_ints(band), pyclipper.PT_CLIP, True)
                    clip = pc.Execute(pyclipper.CT_DIFFERENCE, pyclipper.PFT_NONZERO, pyclipper.PFT_NONZERO)
                    break
    return clip


def _layer_lines(e: dict, polys: list, plan_xy=True, h: dict | None = None) -> list:
    if e["kind"] != "wall" or len(e.get("layers") or []) < 2:
        return []
    axis = [[float(p[0]), float(p[1])] for p in G.axis_points(e)]
    t = e["thickness"]
    acc = -t / 2.0
    out = []
    clip = _union([_ints(r) for r in polys])
    if h is not None and clip:
        clip = _junction_area(h, e, clip)
    for lay in e["layers"][:-1]:
        acc += lay["thickness"]
        line = _offset_line(axis, acc)
        long = [line[0], *line[1:]]
        d0 = np.asarray(long[1]) - np.asarray(long[0])
        d1 = np.asarray(long[-1]) - np.asarray(long[-2])
        n0, n1 = float(np.linalg.norm(d0)) or 1.0, float(np.linalg.norm(d1)) or 1.0
        long[0] = list(np.asarray(long[0]) - d0 / n0 * t)
        long[-1] = list(np.asarray(long[-1]) + d1 / n1 * t)
        for p in _clip_open([_ints(long)], clip, pyclipper.CT_INTERSECTION):
            out.append({"k": "pl", "L": "A-CUT-LAYR", "e": e["id"], "pts": _floats(p)})
    return out


def _along(host: dict, at: float) -> tuple:
    a, b = np.asarray(host["start"], float), np.asarray(host["end"], float)
    d = (b - a) / (np.linalg.norm(b - a) or 1.0)
    return a + d * at, d, np.array([-d[1], d[0]])


def _opening_symbols(h: dict, o: dict, scale: float, zc: float) -> list:
    host = h["elements"].get(o["host"])
    if not host:
        return []
    z0 = M.base_z(h, host) + o["sill"]
    if not (z0 < zc < z0 + o["height"]):
        return []
    c, d, n = _along(host, o["at"])
    w, t = o["width"], host["thickness"]
    out = []
    if o["kind"] == "door":
        sgn = 1.0 if o.get("swing", "left") == "left" else -1.0
        hinge = c - d * w / 2.0 * sgn
        shut = c + d * w / 2.0 * sgn
        side = n * (t / 2.0)
        hp = hinge + side
        tip = hp + n * w
        out.append({"k": "pl", "L": "A-DOOR", "e": o["id"], "pts": [[float(hp[0]), float(hp[1])], [float(tip[0]), float(tip[1])]]})
        a0 = math.atan2((shut + side - hp)[1], (shut + side - hp)[0])
        a1 = math.atan2(n[1], n[0])
        if sgn < 0:
            a0, a1 = a1, a0
        out.append({"k": "a", "L": "A-DOOR", "e": o["id"], "c": [float(hp[0]), float(hp[1])], "r": float(w), "a0": a0, "a1": a1})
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
    mid = (a + b) / 2.0 + od * 1.2 * scale
    ang = math.degrees(math.atan2(u[1], u[0]))
    if ang > 90.5 or ang < -89.5:
        ang = ang - 180.0 if ang > 0 else ang + 180.0
    out.append({"k": "t", "L": layer, "e": "", "p": mid.tolist(), "s": text or "%d" % round(L), "h": 2.0, "al": "bc", "rot": ang})
    return out


def _grid_prims(h: dict, box: list, scale: float) -> list:
    out = []
    r = 4.0 * scale
    ext = 12.0 * scale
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


def plan(h: dict, storey: str, scale: float, opts: dict, markers: list | None = None) -> list:
    st = M.storey(h, storey)
    zc = st["elevation"] + float(opts.get("cut", 1200.0))
    detail = _detail(scale, opts.get("detail", "auto"))
    reno = opts.get("renovation", "all")
    sol = solids(h)
    cut, below, over, prims = [], [], [], []
    for eid, s in sol.items():
        e = h["elements"][eid]
        if e["kind"] in M.HOSTED or not shown(e, reno):
            continue
        lo, hi = s.bounding_box()[2], s.bounding_box()[5]
        layer_tag = "A-DEMO" if e.get("status") == "demolish" and reno == "all" else None
        if lo < zc < hi and e["kind"] in CUT_KINDS:
            polys = _polys(s.slice(zc))
            if layer_tag:
                prims += [{"k": "pg", "L": layer_tag, "e": eid, "pts": r} for r in polys]
            else:
                prims += _cut_prims(e, polys, detail)
                if detail == "fine":
                    prims += _layer_lines(e, polys, h=h)
            cut += polys
            if e["kind"] == "stair" or e["storey"] == storey:
                part = s.trim_by_plane([0.0, 0.0, -1.0], -zc)
                it = _view_item(part, eid, layer_tag or ("A-STAIR" if e["kind"] == "stair" else "A-BEYOND"))
                if it:
                    below.append(it)
        elif hi <= zc and e["storey"] == storey:
            it = _view_item(s, eid, layer_tag or ("A-STAIR" if e["kind"] == "stair" else "A-FURN" if e["kind"] == "object" else "A-BEYOND"))
            if it:
                below.append(it)
        elif lo >= zc and e["storey"] == storey and e["kind"] in ("beam", "slab", "roof"):
            for r in _polys(s.project()):
                over.append({"k": "pg", "L": "A-OVHD", "e": eid, "pts": r})
    prims += hide(below, cut)
    prims += over
    for e in h["elements"].values():
        if e["kind"] in M.HOSTED and e["storey"] == storey and M.visible(h, e) and shown(e, reno):
            prims += _opening_symbols(h, e, scale, zc)
        if e["kind"] == "stair" and e["storey"] == storey and M.visible(h, e):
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
        prims += _dim([box[0], box[1]], [box[2], box[1]], [0, -1], 10.0 * scale, scale)
        prims += _dim([box[0], box[1]], [box[0], box[3]], [-1, 0], 18.0 * scale, scale)
    if h["grids"] and opts.get("grids", True):
        prims += _grid_prims(h, box, scale)
    for mk in markers or []:
        prims += _marker(mk, box, scale)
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
    for eid, s in solids(h).items():
        e = h["elements"][eid]
        if not shown(e, reno):
            continue
        t = s.transform(F)
        bb = t.bounding_box()
        if bb[0] > L + 1.0 or bb[3] < -1.0:
            continue
        layer = "A-DEMO" if e.get("status") == "demolish" and reno == "all" else "A-BEYOND"
        if cut and bb[2] < 0.0 < bb[5] and e["kind"] not in M.HOSTED:
            polys = _polys(t.slice(0.0))
            prims += _cut_prims(e, polys, "coarse" if detail != "fine" else "medium") if layer != "A-DEMO" else [{"k": "pg", "L": "A-DEMO", "e": eid, "pts": r} for r in polys]
            cuts += polys
        part = t.trim_by_plane([0.0, 0.0, -1.0], 0.0).trim_by_plane([0.0, 0.0, 1.0], -float(depth))
        it = _view_item(part, eid, layer)
        if it:
            items.append(it)
    prims += hide(items, cuts)
    if cut:
        prims += _rebar_tags(h, np.asarray(F, float), L, float(depth), scale, reno)
    box = _bbox(prims)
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
    for eid, s in solids(h).items():
        e = h["elements"][eid]
        if not shown(e, reno):
            continue
        it = _view_item(s.transform(F), eid, "A-BEYOND")
        if it:
            items.append(it)
    if not items:
        raise DrawingError("The building has no elements to draw.")
    return hide(items)


def _marker(mk: dict, box: list, scale: float) -> list:
    out = []
    r = 5.0 * scale
    p0, p1 = np.asarray(mk["p0"], float), np.asarray(mk["p1"], float)
    u = (p1 - p0) / (np.linalg.norm(p1 - p0) or 1.0)
    d = np.array([-u[1], u[0]])
    if mk["type"] == "section":
        a, b = p0 - u * 4.0 * scale, p1 + u * 4.0 * scale
        out.append({"k": "pl", "L": "A-SECT-MARK", "e": "", "pts": [a.tolist(), b.tolist()]})
        for q, s in ((a, -1.0), (b, 1.0)):
            c = q + u * s * r
            out.append({"k": "c", "L": "A-SECT-MARK", "e": "", "c": c.tolist(), "r": r})
            out.append({"k": "t", "L": "A-SECT-MARK", "e": "", "p": c.tolist(), "s": mk["label"], "h": 3.0, "al": "mc"})
            tri = [(c + d * r * 2.1).tolist(), (c + d * r - u * r * 0.8).tolist(), (c + d * r + u * r * 0.8).tolist()]
            out.append({"k": "h", "L": "A-SECT-MARK", "e": "", "loops": [tri], "solid": True})
    else:
        mid = (p0 + p1) / 2.0
        cx = min(max(mid[0], box[0] - 60.0 * scale), box[2] + 60.0 * scale)
        cy = min(max(mid[1], box[1] - 60.0 * scale), box[3] + 60.0 * scale)
        c = np.array([cx, cy])
        out.append({"k": "c", "L": "A-ELEV-MARK", "e": "", "c": c.tolist(), "r": r})
        out.append({"k": "t", "L": "A-ELEV-MARK", "e": "", "p": c.tolist(), "s": mk["label"], "h": 3.0, "al": "mc"})
        tri = [(c + d * r * 2.1).tolist(), (c + d * r - u * r * 0.8).tolist(), (c + d * r + u * r * 0.8).tolist()]
        out.append({"k": "h", "L": "A-ELEV-MARK", "e": "", "loops": [tri], "solid": True})
    return out


def member(h: dict, eid: str, scale: float) -> list:
    from app.building import steel

    e = h["elements"].get(eid)
    if e is None or e["kind"] not in ("column", "beam"):
        raise DrawingError("A shop drawing shows a column or a beam.")
    from app.building import detailing

    p = e["profile"]
    a, b = steel.axis(h, e)
    ca, cb = detailing.cut_axis(h, e)
    trim0 = float(np.linalg.norm(ca - a))
    L = float(np.linalg.norm(cb - ca))
    d, w = p["d"], p["w"]
    prims = []
    gap = 25.0 * scale
    from app.building import nc1

    prims.append({"k": "pg", "L": "A-CUT", "e": eid, "pts": [list(q) for q in nc1._web_loop(L, d, e.get("cuts") or [])[:-1]]})
    if p["kind"] == "i":
        for y in (p["tf"], d - p["tf"]):
            prims.append({"k": "pl", "L": "A-BEYOND", "e": eid, "pts": [[0, y], [L, y]]})
    y0 = -gap - w
    prims.append({"k": "pg", "L": "A-CUT", "e": eid, "pts": [[0, y0], [L, y0], [L, y0 + w], [0, y0 + w]]})
    if p["kind"] == "i":
        for y in (y0 + w / 2.0 - p["tw"] / 2.0, y0 + w / 2.0 + p["tw"] / 2.0):
            prims.append({"k": "pl", "L": "A-OVHD", "e": eid, "pts": [[0, y], [L, y]]})
    xs = []
    for hole in steel.holes(h).get(eid, []):
        x, y, face = steel.local_hole(h, e, hole)
        x -= trim0
        r = hole["d"] / 2.0
        if face in ("o", "u"):
            prims.append({"k": "c", "L": "A-DOOR", "e": eid, "c": [x, y0 + y], "r": r})
        else:
            prims.append({"k": "c", "L": "A-DOOR", "e": eid, "c": [x, y], "r": r})
        xs.append(round(x, 1))
    marks = sorted(set(xs))
    chain = [0.0] + marks + [L]
    for p0, p1 in zip(chain, chain[1:]):
        if p1 - p0 > 0.5:
            prims += _dim([p0, y0], [p1, y0], [0, -1], 8.0 * scale, scale)
    prims += _dim([0, d], [L, d], [0, 1], 10.0 * scale, scale, text="%d" % round(L))
    cat = steel.catalogue().get(p.get("name", ""), {})
    mass = round(cat.get("mass", steel.area({**p, "r": 0.0}) * 1e-6 * steel.DENSITY) * L / 1000.0, 1)
    prims.append({"k": "t", "L": "A-AREA-IDEN", "e": eid, "p": [0, d + 22.0 * scale], "s": "%s  %s  L=%d  %s  %.1f kg  %d holes" % (eid, p.get("name") or p["kind"], round(L), e.get("grade", "S355"), mass, len(xs)), "h": 3.5, "al": "bl"})
    return prims


def _weld_symbol(at: list, a: float, both: bool, scale: float, eid: str) -> list:
    x, y = at
    k = 7.0 * scale
    ref = [x + k, y + k]
    out = [{"k": "pl", "L": "A-DIMS", "e": eid, "pts": [[x, y], ref, [ref[0] + 2.2 * k, ref[1]]]}]
    tri = [[ref[0] + 0.5 * k, ref[1]], [ref[0] + 1.0 * k, ref[1]], [ref[0] + 0.5 * k, ref[1] - 0.5 * k]]
    out.append({"k": "pg", "L": "A-DIMS", "e": eid, "pts": tri})
    if both:
        out.append({"k": "pg", "L": "A-DIMS", "e": eid, "pts": [[ref[0] + 0.5 * k, ref[1]], [ref[0] + 1.0 * k, ref[1]], [ref[0] + 0.5 * k, ref[1] + 0.5 * k]]})
    out.append({"k": "t", "L": "A-DIMS", "e": eid, "p": [ref[0] - 0.1 * k, ref[1] - 0.15 * k], "s": "a%g" % a, "h": 2.5, "al": "tr"})
    return out


def assembly(h: dict, eid: str, scale: float) -> list:
    from app.building import detailing, steel

    e = h["elements"].get(eid)
    if e is None or e["kind"] not in ("column", "beam"):
        raise DrawingError("An assembly drawing shows a column or a beam with its parts.")
    prims = member(h, eid, scale)
    a, t, side, up = steel.frame(h, e)
    ca, _ = detailing.cut_axis(h, e)
    d = e["profile"]["d"]

    def proj(q) -> list:
        q = np.asarray(q, float)
        return [float(np.dot(q - ca, t)), float(np.dot(q - a, up)) + d / 2.0]
    from app.building import strength

    parts_list, ratios = [], []
    bolts: dict = {}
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
                flat = "%s  PL%g x %d x %d folded  %s  %.1f kg" % (pl["name"], pl["t"], round(pl["w"]), round(pl["h"]), pl["grade"], detailing.plate_mass(pl))
                parts_list.append(flat)
                pl = {**pl, **{k: pl["fold"]["legs"][0][k] for k in ("c", "u", "v", "n", "w", "h")}}
            loop =pl["outline"][:-1] if pl["outline"] else [(-pl["w"] / 2.0, -pl["h"] / 2.0), (pl["w"] / 2.0, -pl["h"] / 2.0), (pl["w"] / 2.0, pl["h"] / 2.0), (-pl["w"] / 2.0, pl["h"] / 2.0)]
            pts = []
            for x, y in loop:
                for z in (-pl["t"] / 2.0, pl["t"] / 2.0):
                    pts.append(proj(pl["c"] + pl["u"] * x + pl["v"] * y + pl["n"] * z))
            xs_, ys_ = [q[0] for q in pts], [q[1] for q in pts]
            prims.append({"k": "pg", "L": "A-BEYOND", "e": cid, "pts": [[min(xs_), min(ys_)], [max(xs_), min(ys_)], [max(xs_), max(ys_)], [min(xs_), max(ys_)]]})
            prims.append({"k": "t", "L": "A-AREA-IDEN", "e": cid, "p": [max(xs_) + 2.0 * scale, max(ys_)], "s": pl["name"], "h": 2.5, "al": "bl"})
            if not pl.get("fold"):
                parts_list.append("%s  PL%g x %d x %d  %s  %.1f kg" % (pl["name"], pl["t"], round(pl["w"]), round(pl["h"]), pl["grade"], detailing.plate_mass(pl)))
        for wd in P["welds"]:
            if wd["on"] != eid:
                continue
            mid = wd["pts"][len(wd["pts"]) // 2]
            prims += _weld_symbol(proj(mid), wd["a"], wd["both"], scale, cid)
        for b in detailing.bolt_list(h, cn):
            k = (b["size"], b["grade"], b["length"], b["anchor"])
            bolts[k] = bolts.get(k, 0) + b["count"]
    y = -(e["profile"]["w"] + 60.0 * scale)
    lines = (["Parts"] + parts_list if parts_list else []) + ["Bolts"] + ["%d x %s x %g %s%s" % (n, k[0], k[2], k[1], " anchor" if k[3] else "") for k, n in sorted(bolts.items())]
    if ratios:
        lines += ["Connection checks"] + ratios
    for i, s in enumerate(lines):
        prims.append({"k": "t", "L": "A-AREA-IDEN", "e": eid, "p": [0.0, y - i * 6.0 * scale], "s": s, "h": 2.8 if i and s not in ("Bolts", "Connection checks") else 3.2, "al": "tl"})
    return prims


def arrangement(h: dict, storey: str, scale: float) -> list:
    from app.building import detailing, steel, strength

    M.storey(h, storey)
    prims = []
    built: dict = {}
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
            prims.append({"k": "t", "L": "A-AREA-IDEN", "e": e["id"], "p": (c + np.array([p["w"], p["d"]]) * 0.6).tolist(), "s": "%s %s" % (e["id"], p["name"]), "h": 2.5, "al": "bl"})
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
        prims.append({"k": "t", "L": "A-AREA-IDEN", "e": e["id"], "p": (mid + side[:2] * (p["w"] / 2.0 + 40.0)).tolist(), "s": "%s %s" % (e["id"], p["name"]), "h": 2.5, "al": "bc", "rot": ang})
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
    return prims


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
