import heapq
import math

import manifold3d as mf
import numpy as np

from app.building import model as M
from app.building import solids
from app.building import walls as W
from app.systems import bodies
from app.systems.store import SystemsError

BLOCK = ("column", "beam", "slab", "roof", "stair", "wall", "curtain", "connection", "object", "freeform", "rebar", "door", "window")
FRAME = ("column", "beam", "slab", "roof", "stair", "connection", "rebar", "door", "window")
MAX_CELLS = 1_500_000


def _structural(e: dict) -> bool:
    if e["kind"] in FRAME:
        return True
    return e["kind"] == "wall" and (bool(e.get("load_bearing")) or bool((e.get("psets") or {}).get("Pset_WallCommon", {}).get("LoadBearing")))


def obstacles(h: dict, S: dict, skip: set, zone, walls: str = "cross") -> tuple:
    sh = solids.Shapes(h)
    lo, hi = zone
    hard, soft = [], []
    for e in h["elements"].values():
        if e["kind"] not in BLOCK or not M.visible(h, e):
            continue
        b = sh.box(e)
        if b is None or any(b[i + 3] < lo[i] or b[i] > hi[i] for i in range(3)):
            continue
        s = sh.solid(e)
        if isinstance(s, tuple):
            s = mf.Manifold.cube([b[i + 3] - b[i] for i in range(3)]).translate(b[:3])
        if s is None or s.is_empty():
            continue
        if walls == "cross" and e["kind"] in ("wall", "curtain", "object") and not _structural(e):
            if e["kind"] != "object":
                soft.append((e["id"], s))
                continue
        hard.append((e["id"], s))
    for ident, _sys, _cls, s in bodies.solids(S):
        if ident in skip or s.is_empty():
            continue
        hard.append((ident, s))
    for e in S["equipment"].values():
        if e["id"] not in skip:
            hard.append((e["id"], bodies.gear(e)))
    return hard, soft


def _axis(lo: float, hi: float, step: float, keep: list) -> np.ndarray:
    keep = sorted(set(round(k, 3) for k in keep))
    grid = [lo + i * step for i in range(int((hi - lo) / step) + 1)]
    return np.array(sorted([g for g in grid if all(abs(g - k) > step * 0.4 for k in keep)] + keep))


def _paint(solid_list: list, xs, ys, zs, rx: float, rz: float) -> np.ndarray:
    out = np.zeros((len(xs), len(ys), len(zs)), bool)
    for _i, s in solid_list:
        b = s.bounding_box()
        zi = [k for k, z in enumerate(zs) if b[2] - rz < z < b[5] + rz]
        ix = np.nonzero((xs > b[0] - rx) & (xs < b[3] + rx))[0]
        iy = np.nonzero((ys > b[1] - rx) & (ys < b[4] + rx))[0]
        if not len(ix) or not len(iy):
            continue
        made: dict = {}
        for k in zi:
            z0, z1 = max(zs[k] - rz, b[2]), min(zs[k] + rz, b[5])
            if z1 - z0 < 1e-3:
                continue
            key = (round(z0, 1), round(z1, 1))
            if key not in made:
                cut = s if z0 <= b[2] + 1e-6 and z1 >= b[5] - 1e-6 else s.trim_by_plane((0, 0, 1), z0).trim_by_plane((0, 0, -1), -z1)
                shape = cut.project().offset(rx - 1e-3, mf.JoinType.Miter, 2.0)
                made[key] = _raster(shape.to_polygons(), xs[ix], ys[iy])
            out[np.ix_(ix, iy, [k])] |= made[key][:, :, None]
    return out


def _raster(polys: list, xs, ys) -> np.ndarray:
    X, Y = np.meshgrid(xs, ys, indexing="ij")
    inside = np.zeros(X.shape, bool)
    for ring in polys:
        ring = np.asarray(ring)
        for (x1, y1), (x0, y0) in zip(ring, np.roll(ring, 1, axis=0)):
            if y1 == y0:
                continue
            inside ^= ((y1 > Y) != (y0 > Y)) & (X < (x0 - x1) * (Y - y1) / (y0 - y1) + x1)
    return inside


def find(h: dict, S: dict, a: list, b: list, shape: dict, opts: dict | None = None) -> dict:
    o = opts or {}
    clear = float(o.get("clearance") if o.get("clearance") is not None else 50.0)
    step = max(50.0, min(float(o.get("step") or 200.0), 1000.0))
    walls = "avoid" if o.get("walls") == "avoid" else "cross"
    hx, hz = bodies.half(shape)
    rx, rz = max(hx, hz if bodies.is_rect(shape) else hx) + clear, max(hx, hz) + clear
    if bodies.is_rect(shape):
        rz = hz + clear
    a, b = [float(c) for c in a], [float(c) for c in b]
    if math.dist(a, b) < 1.0:
        raise SystemsError("Pick two different points to route between.")
    pad = float(o.get("reach") or 4000.0)
    zlo = float(o["low"]) if o.get("low") not in (None, "") else min(a[2], b[2])
    zhi = float(o["high"]) if o.get("high") not in (None, "") else max(a[2], b[2]) + float(o.get("lift") or 600.0)
    lo = [min(a[0], b[0]) - pad, min(a[1], b[1]) - pad, min(zlo, a[2], b[2])]
    hi = [max(a[0], b[0]) + pad, max(a[1], b[1]) + pad, max(zhi, a[2], b[2])]
    skip = {e["id"] for e in S["equipment"].values() for p in (a, b) if all(abs(p[i] - e["at"][i]) <= e["size"][i] / 2.0 + 100.0 for i in (0, 1)) and e["at"][2] - 100.0 <= p[2] <= e["at"][2] + e["size"][2] + 100.0}
    skip |= set(o.get("skip") or [])
    zone = ([c - rx - 100.0 for c in lo], [c + rx + 100.0 for c in hi])
    hard, soft = obstacles(h, S, skip, zone, walls)
    zstep = max(50.0, min(step, 100.0))
    while True:
        xs, ys, zs = _axis(lo[0], hi[0], step, [a[0], b[0]]), _axis(lo[1], hi[1], step, [a[1], b[1]]), _axis(lo[2], hi[2], zstep, [a[2], b[2]])
        if len(xs) * len(ys) * len(zs) <= MAX_CELLS:
            break
        step, zstep = step * 1.25, zstep * 1.25
    solid = _paint(hard, xs, ys, zs, rx, rz)
    cost = _paint(soft, xs, ys, zs, rx, rz)
    s = tuple(int(np.argmin(np.abs(ax - v))) for ax, v in zip((xs, ys, zs), a))
    g = tuple(int(np.argmin(np.abs(ax - v))) for ax, v in zip((xs, ys, zs), b))
    for n, p in ((s, "start"), (g, "end")):
        if solid[n]:
            raise SystemsError("The %s of the route is too close to structure for that size; move it or make the run smaller." % p)
    path = _search(solid, cost, (xs, ys, zs), s, g, float(o.get("bend") or 1500.0), float(o.get("wall_cost") or 3000.0))
    if path is None:
        raise SystemsError("No way through was found; allow more height, a smaller size or less clearance.")
    pts = [[float(xs[i]), float(ys[j]), float(zs[k])] for i, j, k in path]
    out = [pts[0]]
    for i in range(1, len(pts) - 1):
        u, v = np.subtract(pts[i], out[-1]), np.subtract(pts[i + 1], pts[i])
        if np.linalg.norm(np.cross(u, v)) > 1e-6 * np.linalg.norm(u) * np.linalg.norm(v):
            out.append(pts[i])
    out.append(pts[-1])
    trial = {**shape, "id": "?", "path": out}
    through = check(trial, S, hard, soft)
    return {"path": out, "length_m": round(sum(math.dist(p, q) for p, q in zip(out, out[1:])) / 1000.0, 3), "bends": len(out) - 2, "walls": [w["with"] for w in through["walls"]], "clashes": through["clashes"], "cells": int(solid.size), "avoided": len(hard)}


def _search(solid, soft, axes, s, g, bend: float, wall: float):
    xs, ys, zs = axes
    nx, ny, nz = solid.shape
    G = (xs[g[0]], ys[g[1]], zs[g[2]])
    heap = [(0.0, 0.0, s, -1)]
    best = {(s, -1): 0.0}
    back: dict = {}
    moves = ((0, 1), (0, -1), (1, 1), (1, -1), (2, 1), (2, -1))

    def guess(n) -> float:
        d = [abs(xs[n[0]] - G[0]), abs(ys[n[1]] - G[1]), abs(zs[n[2]] - G[2])]
        return sum(d) + bend * max(0, sum(1 for x in d if x > 1e-6) - 1)

    while heap:
        _f, c, n, came = heapq.heappop(heap)
        if c > best.get((n, came), 1e18) + 1e-9:
            continue
        if n == g:
            out = [n]
            key = (n, came)
            while key in back:
                key = back[key]
                out.append(key[0])
            return out[::-1]
        for m, (ax, sg) in enumerate(moves):
            if came >= 0 and moves[came] == (ax, -sg):
                continue
            q = list(n)
            q[ax] += sg
            if not (0 <= q[ax] < (nx, ny, nz)[ax]):
                continue
            q = tuple(q)
            if solid[q]:
                continue
            d = abs(axes[ax][q[ax]] - axes[ax][n[ax]])
            t = c + d + (bend if came >= 0 and came != m else 0.0)
            if soft[q]:
                t += d * 2.0 + (wall if not soft[n] else 0.0)
            if t < best.get((q, m), 1e18) - 1e-9:
                best[(q, m)] = t
                back[(q, m)] = (n, came)
                heapq.heappush(heap, (t + guess(q), t, q, m))
    return None


def shape_of(S: dict, r: dict):
    body, fits = bodies.run_parts(S, r, {})
    for s in fits.values():
        body = body + s
    return body


def check(r: dict, S: dict, hard: list, soft: list) -> dict:
    body = shape_of(S, r)
    box = body.bounding_box()
    out = {"clashes": [], "walls": []}
    for which, rows in (("clashes", hard), ("walls", soft)):
        for ident, s in rows:
            b = s.bounding_box()
            if any(b[i + 3] <= box[i] or b[i] >= box[i + 3] for i in range(3)):
                continue
            v = (body ^ s).volume()
            if v > 1000.0:
                out[which].append({"with": ident, "volume_l": round(v / 1e6, 3)})
    return out


def clashes(h: dict, S: dict, sys_id: str = "") -> dict:
    big = ([-1e12] * 3, [1e12] * 3)
    sh_hard, sh_soft = obstacles(h, {"systems": {}, "runs": {}, "equipment": {}}, set(), big)
    parts = [(i, s, body, body.bounding_box()) for i, s, _c, body in bodies.solids(S) if not body.is_empty()]
    parts += [(e["id"], e["system"], bodies.gear(e), bodies.gear(e).bounding_box()) for e in S["equipment"].values()]
    near = {}
    from app.systems import network

    for sid in S["systems"]:
        net = network.Net(S, sid)
        for nd in net.nodes:
            ids = {net.edges[k]["run"] for k in nd["legs"]} | ({nd["gear"]} if nd["gear"] else set())
            for i in ids:
                near.setdefault(i, set()).update(ids)
    out = {"structure": [], "walls": [], "services": []}

    def hit(b, c) -> bool:
        return all(b[i + 3] > c[i] and b[i] < c[i + 3] for i in range(3))

    for ident, sid, body, box in parts:
        if sys_id and sid != sys_id:
            continue
        for which, rows in (("structure", sh_hard), ("walls", sh_soft)):
            for eid, s in rows:
                if hit(box, s.bounding_box()):
                    v = (body ^ s).volume()
                    if v > 1000.0:
                        out[which].append({"a": ident, "b": eid, "volume_l": round(v / 1e6, 3)})

    def base(i: str) -> set:
        return {p.split("-")[0].split(".")[0] for p in i.split("+")}

    for i, (ia, sa, ba, xa) in enumerate(parts):
        for ib, sb, bb, xb in parts[i + 1:]:
            if sys_id and sys_id not in (sa, sb) or not hit(xa, xb):
                continue
            A, B = base(ia), base(ib)
            if A & B or any(B & near.get(x, set()) for x in A):
                continue
            v = (ba ^ bb).volume()
            if v > 1000.0:
                out["services"].append({"a": ia, "b": ib, "volume_l": round(v / 1e6, 3)})
    return out


def holes(h: dict, S: dict, sys_id: str = "", clear: float = 50.0) -> list:
    sh = solids.Shapes(h)
    made = []
    for r in S["runs"].values():
        if sys_id and r["system"] != sys_id:
            continue
        a, b = bodies.half(r)
        for p, q in zip(r["path"], r["path"][1:]):
            seg = np.subtract(q, p)
            level = abs(seg[2]) < 0.05 * np.linalg.norm(seg)
            for e in list(h["elements"].values()):
                if e["kind"] not in (("wall",) if level else ("slab", "ceiling")) or not M.visible(h, e):
                    continue
                body = bodies.bar(r, p, q, bodies.frames([p, q])[0])
                s = sh.solid(e)
                if s is None or not all(body.bounding_box()[i + 3] > s.bounding_box()[i] and body.bounding_box()[i] < s.bounding_box()[i + 3] for i in range(3)):
                    continue
                cut = body ^ s
                if cut.volume() < 1000.0:
                    continue
                box = cut.bounding_box()
                c = [(box[i] + box[i + 3]) / 2.0 for i in range(3)]
                if level:
                    base = M.base_z(h, e)
                    wide, tall = 2.0 * (a + clear), 2.0 * (b + clear)
                    raw = {"kind": "opening", "host": e["id"], "at": W.nearest(e, (c[0], c[1]))[1], "width": wide, "height": tall, "sill": max(0.0, c[2] - base - tall / 2.0), "name": "Opening for %s" % r["id"]}
                else:
                    x0, y0, x1, y1 = box[0] - clear, box[1] - clear, box[3] + clear, box[4] + clear
                    raw = {"kind": "opening", "host": e["id"], "outline": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], "name": "Opening for %s" % r["id"]}
                try:
                    made.append(M.add(h, raw)["id"])
                except M.BuildingError:
                    continue
    return made
