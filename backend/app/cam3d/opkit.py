import math

import numpy as np
import pyclipper

from app.cam import geom, limits
from app.cam import toolpath as T
from app.cam.limits import CamError
from app.cam.ops import common
from app.cam3d import paths3d
from app.cam3d.cutters import Cutter
from app.cam3d.surface import Surface


def model_surface(ctx):
    tris = ctx.triangles()
    limits.need(len(tris), "triangles", "Model")
    return Surface(tris)


LIFT = 1e-3


def flats(surf, least: float = 0.0) -> list:
    """The heights of the flat faces that look up, highest first, where they add up to at least this area."""
    up = surf.n[:, 2] > 1.0 - 1e-9
    if not up.any():
        return []
    t = surf.t[up]
    a, b = t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]
    size = 0.5 * np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0])
    held: dict = {}
    for z, s in zip(np.round(t[:, 0, 2], 5).tolist(), size.tolist()):
        held[z] = held.get(z, 0.0) + s
    return sorted((z for z, s in held.items() if s >= least), reverse=True)


def off_flats(zs, faces, stl: float) -> list:
    """A level at which the tool would graze a flat face lies a hair above it, so that the face does not block it."""
    if not faces:
        return list(zs)
    f = np.asarray(faces)
    out = []
    for z in zs:
        near = f[np.abs(f + stl - z) < LIFT]
        out.append(float(near.max()) + stl + LIFT if len(near) else z)
    return out


def with_flats(zs, faces, leave: float, top: float, bottom: float, stl: float) -> list:
    """The levels and, for every flat face on the way down, one that leaves just the stock to leave on it."""
    zs = off_flats(zs, faces, stl)
    for f in faces:
        z = f + leave + LIFT
        if bottom - 1e-9 <= z < top - LIFT and not any(-LIFT < have - z < 0.02 for have in zs):
            zs.append(z)
    return sorted(set(zs), reverse=True)


class KeptFloors:
    """The flat faces whose stock to leave a level would cut into. The tool stays off them there and goes on beside them, step by step."""

    def __init__(self, surf, faces, leave: float, radius: float):
        self.surf, self.faces, self.leave, self.radius = surf, faces, leave, radius
        self.n, self.rings, self.off = 0, [], []

    def at(self, z: float) -> tuple:
        """Their outlines at a level and where the middle of the tool must not go. The levels are asked for from the top down."""
        n = sum(z < f + self.leave - 1e-9 for f in self.faces)
        if n > self.n:
            t = self.surf.t[(self.surf.n[:, 2] > 1.0 - 1e-9) & np.isin(np.round(self.surf.t[:, 0, 2], 5), self.faces[self.n:n])]
            self.rings = geom.boolean("union", self.rings + t[:, :, :2].tolist(), [], pyclipper.PFT_NONZERO)
            self.off = geom.offset(self.rings, self.radius)
            self.n = n
        return self.rings, self.off


def cutter_of(ctx) -> Cutter:
    try:
        return Cutter.from_tool(ctx.tool)
    except ValueError as err:
        raise CamError(str(err))


def region_rings(ctx):
    g = ctx.op.get("geometry") or {}
    if not g:
        return None
    return ctx.region().rings


def model_bounds(surf, margin: float):
    return (float(surf.bmin[0] - margin), float(surf.bmin[1] - margin), float(surf.bmax[0] + margin), float(surf.bmax[1] + margin))


def clamp_bottom(ctx, surf):
    b = ctx.h.bottom
    return float(surf.bmin[2]) if b is None else float(b)


def cancel_of(ctx):
    return ctx.check


def link_paths(surf, cu, stl, passes, bottom, max_gap, spacing):
    n = len(passes)
    samples = []
    spans = []
    for k in range(n - 1):
        a = passes[k][-1]
        b = passes[k + 1][0]
        d = float(np.hypot(b[0] - a[0], b[1] - a[1]))
        if d > max_gap:
            spans.append(None)
            continue
        m = max(int(math.ceil(d / spacing)), 2)
        t = np.linspace(0.0, 1.0, m + 1)
        xy = np.stack([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t], axis=1)
        spans.append((len(samples), m + 1))
        samples.append(xy)
    if not samples:
        return [None] * max(n - 1, 0)
    xy = np.concatenate(samples)
    z = paths3d.drop_points(surf, cu, stl, xy)
    out = []
    pos = 0
    for k, sp in enumerate(spans):
        if sp is None:
            out.append(None)
            continue
        cnt = sp[1]
        zz = z[pos:pos + cnt]
        pts = xy[pos:pos + cnt]
        pos += cnt
        if not np.isfinite(zz).all():
            out.append(None)
            continue
        zz = np.maximum(zz, bottom)
        out.append(np.column_stack([pts, zz]))
    return out


def emit_passes(ctx, f, passes, surf, cu, stl, bottom, link_gap, spacing, closed=None):
    h = ctx.h
    moves = common.start_moves(ctx, f)
    pen = common.Pen(ctx, moves)
    links = link_paths(surf, cu, stl, passes, bottom, link_gap, spacing)
    for k, p in enumerate(passes):
        ctx.check()
        a = p[0]
        lk = links[k - 1] if k > 0 else None
        if lk is not None and pen.pos is not None:
            for q in lk[1:]:
                pen.feed(float(q[0]), float(q[1]), float(q[2]), f["vf_cut"], "link")
        else:
            pen.over(float(a[0]), float(a[1]), max(h.retract, float(a[2]) + 1.0))
            if abs(pen.pos[2] - a[2]) > 1e-9:
                pen.feed(float(a[0]), float(a[1]), float(a[2]), f["vf_plunge"], "plunge")
        for q in p[1:]:
            pen.feed(float(q[0]), float(q[1]), float(q[2]), f["vf_cut"], "cut")
        if k % 20 == 0:
            ctx.progress((k + 1) / len(passes))
    pen.finish()
    return moves


def order_nearest(items, key_pts, start=None):
    left = list(range(len(items)))
    out = []
    cur = start
    while left:
        if cur is None:
            i = left[0]
        else:
            best, i = 1e30, left[0]
            for j in left:
                p = key_pts(items[j])
                d = (p[0] - cur[0]) ** 2 + (p[1] - cur[1]) ** 2
                if d < best:
                    best, i = d, j
        left.remove(i)
        out.append(items[i])
        cur = key_pts(items[i], True)
    return out
