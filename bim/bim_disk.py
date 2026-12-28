"""A round bar along a path of straight lines and arcs (IfcSweptDiskSolid), such as a bent reinforcing bar, without a geometry kernel."""

import math

import numpy as np

from bim_solids import Unfit, arc

SMOOTH = 1e-3


def _unit(v):
    size = float(np.linalg.norm(v))
    if size < 1e-12:
        raise Unfit("a path without a direction")
    return v / size


def straight(points) -> list:
    p = np.asarray(points, np.float64)
    if p.ndim != 2 or p.shape[1] != 3 or len(p) < 2:
        raise Unfit("a flat path")
    p = p[np.concatenate([[True], np.linalg.norm(np.diff(p, axis=0), axis=1) > 1e-9])]
    if len(p) < 2:
        raise Unfit("a path without a direction")
    return [(np.stack([a, b]), np.stack([_unit(b - a)] * 2)) for a, b in zip(p, p[1:])]


def bend(M, radius: float, start: float, sweep: float, bar: float, mm: float) -> tuple:
    """An arc about the origin of M as points and the directions there. It is as fine as the outside of the bar needs."""
    r = radius + bar
    ring = arc(r, start, sweep, mm) / r
    way = np.stack([-ring[:, 1], ring[:, 0]], axis=1) * math.copysign(1.0, sweep)
    X = M[:3, :2].T
    return ring @ X * radius + M[:3, 3], way @ X


def turned(piece: tuple) -> tuple:
    return piece[0][::-1], -piece[1][::-1]


def sweep(pieces: list, radius: float, mm: float) -> tuple:
    """Corners and triangles of a bar of this radius along the pieces, which follow each other without a kink."""
    points, ways = [pieces[0][0][0]], [pieces[0][1][0]]
    size = max(float(np.abs(p).max()) for p, _w in pieces)
    for p, w in pieces:
        if np.abs(p[0] - points[-1]).max() > 1e-6 * max(size, 1.0):
            raise Unfit("a path with a gap")
        if float(np.linalg.norm(w[0] - ways[-1])) > SMOOTH:
            raise Unfit("a path with a kink")
        points.extend(p[1:])
        ways.extend(w[1:])
    P, W = np.asarray(points), np.asarray(ways)
    if len(P) > 2 and np.linalg.norm(P[0] - P[-1]) < 2.0 * radius:
        raise Unfit("a closed path")
    side = np.zeros(3)
    side[int(np.argmin(np.abs(W[0])))] = 1.0
    side = _unit(side - W[0] * float(side @ W[0]))
    ring = arc(radius, 0.0, 2.0 * math.pi, mm)[:-1]
    n, k = len(ring), len(P)
    N = np.empty((k, 3))
    for i in range(k):
        side = _unit(side - W[i] * float(side @ W[i]))
        N[i] = side
    B = np.cross(W, N)
    V = (P[:, None] + ring[None, :, :1] * N[:, None] + ring[None, :, 1:] * B[:, None]).reshape(-1, 3)
    i = np.arange(n)
    j = np.roll(i, -1)
    at = (np.arange(k - 1) * n)[:, None]
    wall = [(at + c).reshape(-1) for c in (i, j, j + n, i, j + n, i + n)]
    fan = np.arange(1, n - 1)
    zero = np.zeros(n - 2, np.int64)
    last = (k - 1) * n
    T = np.concatenate([np.stack(wall[:3], axis=1), np.stack(wall[3:], axis=1), np.stack([zero, fan + 1, fan], axis=1), np.stack([zero, fan, fan + 1], axis=1) + last])
    return V, T
