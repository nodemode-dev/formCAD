"""Cutting a part that is larger than the bed into pieces that fit, with holes for loose pins that line the pieces up."""

import math

import manifold3d as mf
import numpy as np

from app.additive import arrange
from app.additive.jobs import QUIET, AdditiveError
from app.meshes.section import frame

MAX_PIECES = 64
TRIES = 60
CLEAR = 1.2
AXES = ("x", "y", "z")


def spans(size, bed, max_height: float) -> list:
    room = [bed[0] - 2 * arrange.MARGIN - 0.5, bed[1] - 2 * arrange.MARGIN - 0.5, float(max_height)]
    if min(room) <= 1.0:
        raise AdditiveError("The bed is too small to split for.")
    counts = [max(1, int(math.ceil(size[k] / room[k] - 1e-9))) for k in range(3)]
    turned = [max(1, int(math.ceil(size[0] / room[1] - 1e-9))), max(1, int(math.ceil(size[1] / room[0] - 1e-9))), counts[2]]
    return turned if np.prod(turned) < np.prod(counts) else counts


def planes_for(lo, hi, counts) -> list:
    out = []
    for k, n in enumerate(counts):
        for i in range(1, n):
            out.append((k, float(lo[k] + (hi[k] - lo[k]) * i / n)))
    return out


def spots(solid, axis: int, at: float, radius: float, depth: float, want: int = 2) -> list:
    """Middles on the cut where a hole of that radius and depth stays inside the material on both sides."""
    normal = np.eye(3)[axis]
    x, y, n = frame(normal)
    base = normal * at
    rot = np.stack([x, y, n])
    local = solid.transform(np.column_stack([rot, -rot @ base]))
    chosen = []
    for island in local.slice(1e-4).decompose():
        inside = island.offset(-(radius + CLEAR), mf.JoinType.Round)
        if inside.is_empty():
            continue
        x0, y0, x1, y1 = inside.bounds()
        step = max(max(x1 - x0, y1 - y0) / 14.0, 0.5)
        gx, gy = np.meshgrid(np.arange(x0 + step / 7, x1, step), np.arange(y0 + step / 7, y1, step))
        grid = np.stack([gx.ravel(), gy.ravel()], axis=1)
        rim = [np.asarray(p).mean(axis=0)[None] for p in inside.to_polygons()] + [np.asarray(p) for p in inside.to_polygons()]
        pts = np.concatenate([grid, *rim])
        pts = pts[holds(inside, pts)]
        if not len(pts):
            continue
        middle = pts.mean(axis=0)
        mine = []
        far = np.linalg.norm(pts - middle, axis=1)
        for _try in range(TRIES):
            if len(mine) >= want or not len(pts) or far.max() < 0:
                break
            k = int(far.argmax())
            p = pts[k]
            if mine and min(np.linalg.norm(p - q) for q in mine) < 4.0 * radius:
                break
            probe = mf.Manifold.cylinder(2.0 * depth + 2.0 * CLEAR, radius + CLEAR * 0.9, radius + CLEAR * 0.9, 24, True).translate((p[0], p[1], 0.0))
            if (probe - local).volume() < 1e-6 * probe.volume():
                mine.append(p)
                far = np.min([np.linalg.norm(pts - q, axis=1) for q in mine], axis=0)
            else:
                far[np.linalg.norm(pts - p, axis=1) < step * 0.75] = -1.0
        chosen += [(rot.T @ np.array([p[0], p[1], 0.0])) + base for p in mine]
    return chosen


def holds(section, pts: np.ndarray) -> np.ndarray:
    """Even-odd test of points against the outlines of a cross-section, points on the rim included."""
    out = np.zeros(len(pts), dtype=bool)
    near = np.zeros(len(pts), dtype=bool)
    for poly in section.to_polygons():
        a = np.asarray(poly, dtype=np.float64)
        b = np.roll(a, -1, axis=0)
        for (x0, y0), (x1, y1) in zip(a, b):
            if y0 != y1:
                hit = ((pts[:, 1] < y0) != (pts[:, 1] < y1)) & (pts[:, 0] < (x1 - x0) * (pts[:, 1] - y0) / (y1 - y0) + x0)
                out ^= hit
            e = np.array([x1 - x0, y1 - y0])
            t = np.clip(((pts - (x0, y0)) @ e) / max(float(e @ e), 1e-30), 0.0, 1.0)
            near |= np.linalg.norm(pts - (np.array([x0, y0]) + t[:, None] * e), axis=1) < 1e-6
    return out | near


def lying(axis: int, solid):
    """A cylinder along z, turned to the axis."""
    return solid if axis == 2 else solid.rotate((0.0, 90.0, 0.0)) if axis == 0 else solid.rotate((-90.0, 0.0, 0.0))


def split(solid, planes: list, pins: bool, pin_d: float, depth: float, gap: float, act=QUIET) -> dict:
    if not planes:
        raise AdditiveError("The part fits as it is; there is nothing to split.")
    n = np.prod([1 + sum(1 for k, _a in planes if k == axis) for axis in range(3)])
    if n > MAX_PIECES:
        raise AdditiveError("That makes %d pieces; the most is %d. Use a larger bed." % (n, MAX_PIECES))
    if pins and not (1.0 <= pin_d <= 50.0 and 1.0 <= depth <= 100.0 and 0.0 <= gap <= 2.0):
        raise AdditiveError("Pins are 1 to 50 mm thick, 1 to 100 mm deep on each side, with a gap up to 2 mm.")
    whole = solid.volume()
    holes, bare = [], []
    if pins:
        others = {k: [a for q, a in planes if q == k] for k in range(3)}
        for i, (axis, at) in enumerate(planes):
            act.step("pins", 0.1 + 0.4 * i / len(planes))
            # A hole may not cross another cut, so each cut looks for room on the part without a strip along the others.
            body = solid
            for k in range(3):
                for a in others[k]:
                    if k != axis:
                        e = np.eye(3)[k]
                        far = solid.trim_by_plane(tuple(e), a + pin_d / 2 + gap + CLEAR)
                        near = solid.trim_by_plane(tuple(-e), -(a - pin_d / 2 - gap - CLEAR))
                        body = body ^ (far + near)
            found = spots(body, axis, at, pin_d / 2 + gap, depth) if not body.is_empty() else []
            if not found:
                bare.append("%s %.4g" % (AXES[axis], at))
            for p in found:
                holes.append(lying(axis, mf.Manifold.cylinder(2 * depth, pin_d / 2 + gap, pin_d / 2 + gap, 48, True)).translate(tuple(float(c) for c in p)))
    drilled = solid - mf.Manifold.batch_boolean(holes, mf.OpType.Add) if holes else solid
    pieces = [drilled]
    for i, (axis, at) in enumerate(planes):
        act.step("cut", 0.5 + 0.4 * i / len(planes))
        nxt = []
        for p in pieces:
            for half in p.split_by_plane(tuple(np.eye(3)[axis]), at):
                if not half.is_empty() and half.volume() > 1e-6 * whole:
                    nxt.append(half)
        pieces = nxt
    loose = [q for p in pieces for q in p.decompose() if q.volume() > 1e-6 * whole]
    if len(loose) > MAX_PIECES:
        raise AdditiveError("That makes %d pieces; the most is %d." % (len(loose), MAX_PIECES))
    length = 2 * depth - 1.0 if depth > 2.0 else 2 * depth * 0.8
    chamfer = min(0.5, pin_d / 8)
    pin = None
    if holes:
        r = pin_d / 2
        pin = mf.Manifold.revolve(mf.CrossSection([[(0, 0), (r - chamfer, 0), (r, chamfer), (r, length - chamfer), (r - chamfer, length), (0, length)]]), 48)
    return {"pieces": loose, "pin": pin, "pins": len(holes), "bare": bare, "volume": whole, "drilled": drilled.volume()}
