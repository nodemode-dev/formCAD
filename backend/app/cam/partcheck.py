"""Compares the toolpath of an operation made from a found hole or pocket with the finished part."""
import time

import numpy as np

from app.cam.limits import CamError

DEPTH = 0.05
SECONDS = 15.0
MAX_POINTS = 40000
UNKNOWN = "This toolpath could not be compared with the finished part. Simulate it before you machine."


def wanted(op) -> bool:
    return (op.get("geometry") or {}).get("frame") == "wcs"


def tool_points(moves, step, tol, limit):
    from app.cam3d.segments import Segments, from_moves

    seg = Segments()
    from_moves(seg, moves, 0, arc_tol=tol, limit=limit)
    if not seg.count:
        return np.zeros((0, 3))
    a = seg.arrays()
    ln = np.linalg.norm(a["p1"][:, :2] - a["p0"][:, :2], axis=1)
    if ln.sum() / step > 4 * MAX_POINTS:
        raise CamError(UNKNOWN)
    n = np.maximum(np.ceil(ln / step).astype(np.int64), 1)
    sid = np.repeat(np.arange(seg.count), n)
    t = (np.arange(len(sid)) - np.repeat(np.cumsum(n) - n, n) + 1.0) / n[sid]
    p = np.concatenate([a["p0"], a["p0"][sid] + (a["p1"] - a["p0"])[sid] * t[:, None]])
    key = np.round(p[:, :2] / 0.01).astype(np.int64)
    order = np.lexsort((p[:, 2], key[:, 1], key[:, 0]))
    key, p = key[order], p[order]
    first = np.ones(len(p), dtype=bool)
    first[1:] = (key[1:] != key[:-1]).any(axis=1)
    p = p[first]
    if len(p) > MAX_POINTS:
        raise CamError(UNKNOWN)
    return p


def part_cut(tris, moves, tool, limit=2_000_000, check=None):
    """The deepest cut into the part as (depth, x, y, z), or None. The cutter is taken a little thin, by as much as the facets of the part can stand off a round wall."""
    from app.cam3d import dropcutter
    from app.cam3d.cutters import Cutter
    from app.cam3d.surface import Surface

    radius = float(tool.diameter) / 2.0
    p = tool_points(moves, radius / 2.0, 0.01, limit)
    p = p[p[:, 2] < float(tris[:, :, 2].max()) - DEPTH]
    if not len(p):
        return None
    size = float(np.linalg.norm(np.ptp(tris.reshape(-1, 3), axis=0)))
    reach = float(np.ptp(p[:, :2], axis=0).max()) + 2.0 * radius
    slack = min(0.02 + min(0.0008 * size, 0.02 * reach), 0.3 * radius)
    cu = Cutter.from_tool(tool)
    depth = DEPTH if cu.kind == "flat" else DEPTH + slack
    if cu.kind == "bull":
        cu = Cutter("bull", 2.0 * (radius - slack), min(cu.r, radius - slack))
    elif cu.kind == "cone":
        cu.R, cu.hc = radius - slack, (radius - slack - cu.rt) / cu.tan
    else:
        cu = Cutter(cu.kind, 2.0 * (radius - slack))
    lo, hi = tris.min(axis=1), tris.max(axis=1)
    a, b = p.min(axis=0) - radius, p.max(axis=0) + radius
    near = tris[(hi[:, 2] > p[:, 2].min() + depth) & (hi[:, 0] >= a[0]) & (lo[:, 0] <= b[0]) & (hi[:, 1] >= a[1]) & (lo[:, 1] <= b[1])]
    if not len(near):
        return None
    started = time.monotonic()

    def cancel():
        if check:
            check()
        if time.monotonic() - started > SECONDS:
            raise CamError(UNKNOWN)

    over = dropcutter.drop(Surface(near), cu, p[:, :2], cancel) - p[:, 2]
    over = np.where(np.isfinite(over), over, -1.0)
    i = int(np.argmax(over))
    return (float(over[i]), *(float(v) for v in p[i])) if over[i] > depth else None


def warning(tris, moves, tool, limit=2_000_000, check=None) -> str:
    if tris is None:
        return UNKNOWN
    try:
        hit = part_cut(tris, moves, tool, limit, check)
    except ValueError:
        return UNKNOWN
    if hit is None:
        return ""
    return "This toolpath cuts into the finished part: up to %.3g mm of it is removed near X%.3f Y%.3f. Check the operation before you machine." % hit[:3]
