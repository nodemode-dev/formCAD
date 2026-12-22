import json
import math

import numpy as np

from app.display import flatten
from app.text import linepattern as LP

KINDS = ("line", "circle", "arc", "ellipse", "lwpolyline", "polyline3d", "spline", "helix", "mline")
MAX_REPEATS = 2000
_encode = json.JSONEncoder(separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode


def symbols_of(ctx, name):
    cache = ctx.__dict__.setdefault("symbol_cache", {})
    key = str(name).casefold()
    if key in cache:
        return cache[key]
    rec = ctx.d.table_get("linetypes", name)
    out = None
    if rec is not None and any(LP.is_symbol(e) for e in rec.get("elements", ())):
        at = 0.0
        found = []
        for e in rec["elements"]:
            if LP.is_symbol(e):
                strokes, tris, box = drawn(ctx, e)
                if strokes or tris is not None:
                    found.append((at, e, strokes, tris, box))
            else:
                at += abs(float(e.get("length", 0.0) or 0.0))
        if found and at > 0:
            out = (found, at)
    cache[key] = out
    return out


def drawn(ctx, e):
    from app.display import shapes
    from app.text import single

    size = float(e.get("scale", 1.0) or 1.0)
    if "shape" in e:
        from app.doc import underlays as U

        strokes = [s * size for s in LP.shape_strokes(e, U.folder_of(ctx.doc)) if len(s) >= 2]
        pts = np.vstack(strokes) if strokes else np.zeros((1, 2))
        return strokes, None, (pts.min(axis=0), pts.max(axis=0))
    rec, fs = shapes.fontset(ctx, e.get("style") or "Standard")
    fixed = float(rec.get("height") or 0.0)
    laid = single.layout(fs, str(e["text"]), size * fixed if fixed else size, float(rec.get("width_factor", 1.0) or 1.0), float(rec.get("oblique", 0.0) or 0.0), bool(rec.get("backwards")), bool(rec.get("upside_down")), 0, 0, (0.0, 0.0), None, 0.0, True)
    strokes, tris = [], []
    for p in laid.prims:
        a = np.array(p["pts"], dtype=float).reshape(-1, 2)
        if p["t"] == "tri":
            tris.append(a)
        elif len(a) >= 2:
            strokes.append(np.vstack([a, a[:1]]) if p.get("closed") else a)
    box = (np.array([0.0, 0.0]), np.array([laid.width, laid.height]))
    return strokes, np.vstack(tris) if tris else None, box


def runs(g):
    t = g["type"]
    if t == "line":
        return [[g["p1"], g["p2"]]]
    if t == "circle":
        return [flatten.arc_pts(g["c"][0], g["c"][1], g["r"], 0.0, 2 * math.pi)]
    if t == "arc":
        return [flatten.arc_pts(g["c"][0], g["c"][1], g["r"], g["a0"], flatten.ccw(g["a0"], g["a1"]) or 2 * math.pi)]
    if t == "ellipse":
        return [flatten.ellipse_pts(g["c"], g["major"], g["ratio"], g["a0"], g["a1"])]
    if t == "poly":
        pts = flatten.poly_pts(g["verts"], g["closed"])
        return [list(pts) + [pts[0]] if g["closed"] and pts else pts]
    if t == "spline":
        from app.output.build import spline_points

        return [spline_points(g, 0.0).tolist()]
    return []


def prims(ctx, g, lt) -> list:
    if not lt:
        return []
    if g["type"] == "compound":
        out = []
        for part in g["parts"]:
            out.extend(prims(ctx, part, part.get("lt", lt)))
        return out
    got = symbols_of(ctx, lt["name"])
    if got is None:
        return []
    found, length = got
    k = float(lt["scale"])
    out = []
    for run in runs(g):
        p = np.asarray(run, dtype=float)
        if len(p) < 2:
            continue
        p = p[:, :2]
        d = np.diff(p, axis=0)
        seg = np.hypot(d[:, 0], d[:, 1])
        cum = np.concatenate([[0.0], np.cumsum(seg)])
        if cum[-1] <= 0 or cum[-1] / (length * k) > MAX_REPEATS:
            continue
        fills = []
        for at, e, strokes, tris, box in found:
            where = np.arange(at * k, cum[-1] + 1e-9 * cum[-1], length * k)
            if not len(where):
                continue
            i = np.clip(np.searchsorted(cum, where, side="right") - 1, 0, len(seg) - 1)
            step = np.where(seg[i] > 0, seg[i], 1.0)
            u = d[i] / step[:, None]
            base = p[i] + u * (where - cum[i])[:, None]
            base = base + u * (e.get("x", 0.0) * k) + np.column_stack([-u[:, 1], u[:, 0]]) * (e.get("y", 0.0) * k)
            turn = np.full(len(where), math.radians(float(e.get("rotation", 0.0))))
            if not e.get("absolute"):
                turn = turn + np.arctan2(u[:, 1], u[:, 0])
            c, s = np.cos(turn), np.sin(turn)
            if e.get("upright"):
                flip = (c < -1e-9) | ((np.abs(c) <= 1e-9) & (s < 0))
                mid = (box[0] + box[1]) * k
                base = np.where(flip[:, None], base + np.column_stack([c * mid[0] - s * mid[1], s * mid[0] + c * mid[1]]), base)
                c, s = np.where(flip, -c, c), np.where(flip, -s, s)
            for a, solid in [(q, False) for q in strokes] + ([(tris, True)] if tris is not None else []):
                q = a * k
                x = q[None, :, 0] * c[:, None] - q[None, :, 1] * s[:, None] + base[:, 0:1]
                y = q[None, :, 0] * s[:, None] + q[None, :, 1] * c[:, None] + base[:, 1:2]
                flat = np.stack([x, y], axis=2).round(6)
                if solid:
                    fills.append(flat.ravel())
                else:
                    out.extend({"t": "pl", "pts": row.ravel().tolist(), "closed": False, "solid": True} for row in flat)
        if fills:
            out.append({"t": "tri", "pts": np.concatenate(fills).tolist()})
    return out


def line_hook(e, ctx, entry):
    lt = ctx.props(e).lt
    if lt is None or symbols_of(ctx, lt["name"]) is None:
        return entry
    made = prims(ctx, {"type": "line", "p1": [float(e.start[0]), float(e.start[1])], "p2": [float(e.end[0]), float(e.end[1])]}, lt)
    if made:
        body = ",".join(_encode(p) for p in made)
        entry.js = entry.js.replace('"prims":[]', '"prims":[%s]' % body, 1) if '"prims":[]' in entry.js else entry.js.replace('"prims":[', '"prims":[%s,' % body, 1)
    return entry
