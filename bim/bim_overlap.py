import numpy as np

CELLS = 24
SHELL = 4000
BLOCK = 512


class Shape:
    __slots__ = ("guid", "v", "t", "lo", "hi", "_hull", "_axes", "_shut")

    def __init__(self, guid, verts, faces):
        self.guid = guid
        self.v = np.array(verts, dtype=np.float64).reshape(-1, 3)
        self.t = np.array(faces, dtype=np.int64).reshape(-1, 3)
        a, b, c = (self.v[self.t[:, k]] - self.v[0] for k in range(3))
        if np.einsum("ij,ij->", a, np.cross(b, c)) < 0.0:
            self.t = self.t[:, ::-1]
        self.lo, self.hi = self.v.min(axis=0), self.v.max(axis=0)
        self._hull = self._axes = self._shut = None

    def corners(self):
        return self.v[self.t[:, 0]], self.v[self.t[:, 1]], self.v[self.t[:, 2]]

    def normals(self):
        a, b, c = self.corners()
        n = np.cross(b - a, c - a)
        size = np.linalg.norm(n, axis=1)
        keep = size > 1e-12
        return n[keep] / size[keep, None], a[keep], size[keep]

    @property
    def hull(self):
        """Unit normals and edge directions of a convex body, else False."""
        if self._hull is None:
            self._hull = False
            if 4 <= len(self.t) <= SHELL:
                n, at, _s = self.normals()
                sides, first, which = np.unique(np.round(n, 6), axis=0, return_index=True, return_inverse=True)
                if 4 <= len(sides) <= 200:
                    reach = ((self.v - self.v[0]) @ n[first].T).max(axis=0)
                    level = np.full(len(sides), np.inf)
                    np.minimum.at(level, which.reshape(-1), np.einsum("ij,ij->i", n, at - self.v[0]))
                    slack = max(1e-5, float((self.hi - self.lo).max()) * 1e-6)
                    if (reach <= level + slack).all():
                        a, b, c = self.corners()
                        e = np.concatenate([b - a, c - b, a - c])
                        e = e / np.maximum(np.linalg.norm(e, axis=1), 1e-12)[:, None]
                        e *= np.where(e[np.arange(len(e)), np.abs(e).argmax(axis=1)] < 0, -1.0, 1.0)[:, None]
                        self._hull = (self.half(n[first]), np.unique(np.round(e, 6), axis=0))
        return self._hull

    @staticmethod
    def half(n):
        n = n * np.where(n[np.arange(len(n)), np.abs(n).argmax(axis=1)] < 0, -1.0, 1.0)[:, None]
        return np.unique(np.round(n, 6), axis=0)

    @property
    def axes(self):
        """Three directions at right angles that most of the surface follows."""
        if self._axes is None:
            n, _at, size = self.normals()
            if not len(n):
                self._axes = np.eye(3)
                return self._axes
            n = n * np.where(n[np.arange(len(n)), np.abs(n).argmax(axis=1)] < 0, -1.0, 1.0)[:, None]
            kinds, which = np.unique(np.round(n, 4), axis=0, return_inverse=True)
            weight = np.bincount(which.reshape(-1), weights=size)
            x = kinds[weight.argmax()]
            x = x / np.linalg.norm(x)
            side = np.abs(kinds @ x) < 1e-3
            y = kinds[side][weight[side].argmax()] if side.any() else np.eye(3)[np.abs(x).argmin()]
            y = y - x * (y @ x)
            y = y / np.linalg.norm(y)
            self._axes = np.stack([x, y, np.cross(x, y)])
        return self._axes

    @property
    def shut(self):
        if self._shut is None:
            _u, seat = np.unique(np.round(self.v, 6), axis=0, return_inverse=True)
            t = seat.reshape(-1)[self.t]
            e = np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]])
            e = e[e[:, 0] != e[:, 1]]
            top = int(t.max()) + 1 if len(t) else 1
            keys = e.min(axis=1) * top + e.max(axis=1)
            way = np.where(e[:, 0] < e[:, 1], 1, -1)
            _k, back = np.unique(keys, return_inverse=True)
            self._shut = not np.bincount(back.reshape(-1), weights=way).any()
        return self._shut


def boxes(shapes_a: list, shapes_b: list, eps: float) -> list:
    """Pairs whose boxes share more than eps in every direction."""
    if not shapes_a or not shapes_b:
        return []
    order = sorted(range(len(shapes_b)), key=lambda i: shapes_b[i].lo[0])
    lo = np.stack([shapes_b[i].lo for i in order]) + eps
    hi = np.stack([shapes_b[i].hi for i in order]) - eps
    widest = float((hi - lo)[:, 0].max())
    out = []
    for i, a in enumerate(shapes_a):
        first = int(np.searchsorted(lo[:, 0], a.lo[0] - max(widest, 0.0)))
        last = int(np.searchsorted(lo[:, 0], a.hi[0]))
        if first >= last:
            continue
        hit = ((lo[first:last] < a.hi) & (hi[first:last] > a.lo)).all(axis=1)
        out.extend((i, order[first + int(j)]) for j in np.flatnonzero(hit))
    return out


def spans(v, axes):
    p = v @ axes.T
    return p.min(axis=0), p.max(axis=0)


def convex_depth(a: Shape, b: Shape) -> float:
    """How far two convex bodies reach into each other; zero or less when a plane fits between them."""
    na, ea = a.hull
    nb, eb = b.hull
    n = np.concatenate([na, nb])
    a0, a1 = spans(a.v, n)
    b0, b1 = spans(b.v, n)
    deep = float(np.minimum(a1 - b0, b1 - a0).min())
    if deep <= 0.0:
        return deep
    if len(ea) * len(eb) > 4096:
        return deep
    x = np.cross(ea[:, None, :], eb[None, :, :]).reshape(-1, 3)
    size = np.linalg.norm(x, axis=1)
    x = x[size > 1e-6] / size[size > 1e-6, None]
    if len(x):
        a0, a1 = spans(a.v, x)
        b0, b1 = spans(b.v, x)
        deep = min(deep, float(np.minimum(a1 - b0, b1 - a0).min()))
    return deep


def inside_runs(tri, pts, axis: int):
    """For each point the stretches of its line along an axis that lie inside a closed mesh."""
    u, w = (axis + 1) % 3, (axis + 2) % 3
    a, b, c = tri[:, 0], tri[:, 1], tri[:, 2]
    ab, ac = b - a, c - a
    area = ab[:, u] * ac[:, w] - ab[:, w] * ac[:, u]
    keep = np.abs(area) > 1e-14
    a, ab, ac, area = a[keep], ab[keep], ac[keep], area[keep]
    out = []
    for at in range(0, len(pts), BLOCK):
        q = pts[at:at + BLOCK]
        du = q[:, None, u] - a[None, :, u]
        dw = q[:, None, w] - a[None, :, w]
        s = (du * ac[None, :, w] - dw * ac[None, :, u]) / area
        r = (dw * ab[None, :, u] - du * ab[None, :, w]) / area
        rows, cols = np.nonzero((s >= 0.0) & (r >= 0.0) & (s + r <= 1.0))
        t = a[cols, axis] + s[rows, cols] * ab[cols, axis] + r[rows, cols] * ac[cols, axis]
        way = np.where(area[cols] < 0.0, 1, -1)
        cuts = np.searchsorted(rows, np.arange(len(q) + 1))
        for i in range(len(q)):
            tt, ww = t[cuts[i]:cuts[i + 1]], way[cuts[i]:cuts[i + 1]]
            seq = np.lexsort((-ww, tt))
            level = np.cumsum(ww[seq])
            tt = tt[seq]
            if not len(level) or level[-1] != 0:
                out.append([])
                continue
            on = np.flatnonzero((level > 0) & (np.concatenate([[0], level[:-1]]) <= 0))
            off = np.flatnonzero((level <= 0) & (np.concatenate([[0], level[:-1]]) > 0))
            out.append([(float(tt[x]), float(tt[y])) for x, y in zip(on, off)])
    return out


def longest(one: list, two: list) -> tuple:
    best = (0.0, 0.0)
    for a0, a1 in one:
        for b0, b1 in two:
            x, y = max(a0, b0), min(a1, b1)
            if y - x > best[1] - best[0]:
                best = (x, y)
    return best


def middles(values, lo: float, hi: float, eps: float, part: float):
    v = np.unique(values[(values > lo) & (values < hi)])
    v = np.concatenate([[lo], v, [hi]])
    wide = np.diff(v) > eps
    mid = (v[:-1] + np.diff(v) * part)[wide]
    if len(mid) > CELLS:
        mid = mid[np.linspace(0, len(mid) - 1, CELLS).round().astype(int)]
    return mid


def cells(a: Shape, b: Shape, eps: float):
    """A place inside both bodies, found between the levels where their faces lie."""
    if not a.shut or not b.shut or max(len(a.t), len(b.t)) > SHELL:
        return None
    frame = (a if len(a.t) <= len(b.t) else b).axes
    va, vb = a.v @ frame.T, b.v @ frame.T
    lo = np.maximum(va.min(axis=0), vb.min(axis=0))
    hi = np.minimum(va.max(axis=0), vb.max(axis=0))
    if (hi - lo <= eps).any():
        return None
    every = np.concatenate([va, vb])
    x = middles(every[:, 0], lo[0], hi[0], eps, 0.4871)
    y = middles(every[:, 1], lo[1], hi[1], eps, 0.5063)
    if not len(x) or not len(y):
        return None
    pts = np.stack([np.repeat(x, len(y)), np.tile(y, len(x)), np.zeros(len(x) * len(y))], axis=1)
    ta, tb = va[a.t], vb[b.t]
    ra, rb = inside_runs(ta, pts, 2), inside_runs(tb, pts, 2)
    best = None
    for p, one, two in zip(pts, ra, rb):
        z0, z1 = longest(one, two)
        if z1 - z0 <= eps or (best is not None and z1 - z0 <= best[0]):
            continue
        q = np.array([p[0], p[1], z0 + (z1 - z0) * 0.4719])
        deep = z1 - z0
        for axis in (0, 1):
            s0, s1 = longest(inside_runs(ta, q[None], axis)[0], inside_runs(tb, q[None], axis)[0])
            deep = min(deep, s1 - s0)
        if deep > eps and (best is None or deep > best[0]):
            best = (deep, frame.T @ q)
    return best


def find(shapes_a: list, shapes_b: list, eps: float, skip, limit: int) -> list:
    """Overlapping pairs: (guid, guid, depth, point), in metres."""
    out = []
    seen = set()
    for i, j in boxes(shapes_a, shapes_b, eps):
        a, b = shapes_a[i], shapes_b[j]
        if a.guid == b.guid or skip(a.guid, b.guid) or (b.guid, a.guid) in seen:
            continue
        seen.add((a.guid, b.guid))
        if a.hull and b.hull:
            deep = convex_depth(a, b)
            if deep <= eps:
                continue
            got = (deep, (np.maximum(a.lo, b.lo) + np.minimum(a.hi, b.hi)) / 2.0)
        else:
            got = cells(a, b, eps)
            if got is None:
                continue
        out.append((a.guid, b.guid, got[0], got[1]))
        if len(out) >= limit:
            break
    return out
