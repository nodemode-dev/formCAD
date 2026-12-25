"""Exact distance, contact and overlap between the triangle bodies of building elements, in millimetres."""

import manifold3d
import numpy as np

LEAF = 32
SMALL = 4096
CHUNK = 120_000
FLAT = 1e-9
NEXT = np.array([1, 2, 0])


class Body:
    __slots__ = ("guid", "cls", "ident", "v", "t", "lo", "hi", "_tri", "_box", "_leaf", "_shut", "_solid", "_loose")

    def __init__(self, guid, v, t, cls="", ident=0):
        self.guid, self.cls, self.ident = guid, cls, ident
        v, t = np.asarray(v, np.float64), np.asarray(t, np.int64)
        tri = v[t]
        size = np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1)
        self.v, self.t = v, t[size > FLAT] if len(t) else t
        held = v[np.unique(self.t)] if len(self.t) else v
        self.lo, self.hi = held.min(axis=0), held.max(axis=0)
        self._tri = self._box = self._leaf = self._shut = self._solid = self._loose = None

    @property
    def tri(self):
        if self._tri is None:
            self._tri = self.v[self.t]
        return self._tri

    @property
    def box(self):
        if self._box is None:
            self._box = (self.tri.min(axis=1), self.tri.max(axis=1))
        return self._box

    @property
    def leaves(self):
        """Triangles in small neighbouring groups: their order, where each group starts, and its box."""
        if self._leaf is None:
            mid = self.tri.mean(axis=1)
            todo, done = [np.arange(len(self.t))], []
            while todo:
                rows = todo.pop()
                if len(rows) <= LEAF:
                    done.append(rows)
                    continue
                at = mid[rows]
                axis = int((at.max(axis=0) - at.min(axis=0)).argmax())
                half = len(rows) // 2
                cut = np.argpartition(at[:, axis], half)
                todo += [rows[cut[:half]], rows[cut[half:]]]
            order = np.concatenate(done)
            start = np.concatenate([[0], np.cumsum([len(d) for d in done])])
            lo, hi = self.box
            self._leaf = (order, start, np.minimum.reduceat(lo[order], start[:-1]), np.maximum.reduceat(hi[order], start[:-1]))
        return self._leaf

    def _seats(self):
        _u, seat = np.unique(np.round(self.v - self.lo, 3), axis=0, return_inverse=True)
        return seat.reshape(-1)

    @property
    def shut(self) -> bool:
        """True when the triangles enclose a space: each edge is walked as often one way as the other."""
        if self._shut is None:
            t = self._seats()[self.t]
            a, b = t.reshape(-1), t[:, NEXT].reshape(-1)
            keep = a != b
            a, b = a[keep], b[keep]
            _k, back = np.unique(np.minimum(a, b) * (int(t.max()) + 1) + np.maximum(a, b), return_inverse=True)
            self._shut = len(self.t) > 3 and not np.bincount(back.reshape(-1), weights=np.where(a < b, 1, -1)).any()
        return self._shut

    @property
    def loose(self):
        """One corner of every separate piece."""
        if self._loose is None:
            from scipy.sparse import coo_matrix
            from scipy.sparse.csgraph import connected_components

            seat = self._seats()
            t = seat[self.t]
            n = int(seat.max()) + 1
            a, b = t.reshape(-1), t[:, NEXT].reshape(-1)
            _n, mark = connected_components(coo_matrix((np.ones(len(a), np.int8), (a, b)), shape=(n, n)), directed=False)
            _u, first = np.unique(mark[a], return_index=True)
            self._loose = self.v[self.t.reshape(-1)[first]]
        return self._loose

    @property
    def solid(self):
        """The body as a solid about its own corner, or False when its surface does not close."""
        if self._solid is None:
            self._solid = False
            if self.shut:
                used, t = np.unique(self.t, return_inverse=True)
                t = t.reshape(-1, 3).astype(np.uint64)
                for way in (t, t[:, ::-1]):
                    mesh = manifold3d.Mesh64(self.v[used] - self.lo, way)
                    mesh.merge()
                    got = manifold3d.Manifold(mesh)
                    if got.status() != manifold3d.Error.NoError:
                        break
                    if got.volume() > 0.0:
                        self._solid = got
                        break
        return self._solid


def read(arrays: dict) -> list:
    """The bodies of a geometry file of the BIM worker."""
    v, t = np.asarray(arrays["verts"], np.float64), np.asarray(arrays["tris"], np.int64)
    ts = [*np.asarray(arrays["tstart"]).tolist(), len(t)]
    vs = [*np.asarray(arrays["vstart"]).tolist(), len(v)]
    ids = np.asarray(arrays["ids"]).tolist()
    out = []
    for i, (g, c) in enumerate(zip(np.asarray(arrays["guids"]).tolist(), np.asarray(arrays["classes"]).tolist())):
        if ts[i + 1] > ts[i]:
            body = Body(str(g), v[vs[i]:vs[i + 1]], t[ts[i]:ts[i + 1]] - vs[i], str(c), int(ids[i]))
            if len(body.t):
                out.append(body)
    return out


def dot(a, b):
    return np.einsum("...i,...i->...", a, b)


def _segments(p, d, q, e):
    """Nearest points of the segments p + s d and q + t e: s and t from 0 to 1."""
    r = p - q
    a, c, f, g, b = dot(d, d), dot(e, e), dot(e, r), dot(d, r), dot(d, e)
    det = a * c - b * b
    flat = det <= 1e-12 * a * c
    s = np.where(flat, 0.0, np.clip((b * f - g * c) / np.where(flat, 1.0, det), 0.0, 1.0))
    t = (b * s + f) / np.where(c > 0, c, 1.0)
    low, high = t < 0.0, t > 1.0
    a1 = np.where(a > 0, a, 1.0)
    s = np.where(low, np.clip(-g / a1, 0.0, 1.0), np.where(high, np.clip((b - g) / a1, 0.0, 1.0), s))
    return s, np.clip(t, 0.0, 1.0)


def triangles(P, Q):
    """Exact distance of each triangle of P to the same one of Q, with the nearest points. Zero where they cross."""
    n = len(P)
    rows = np.arange(n)
    dp, dq = P[:, NEXT] - P, Q[:, NEXT] - Q
    p, d = np.repeat(P, 3, axis=1), np.repeat(dp, 3, axis=1)
    q, e = np.tile(Q, (1, 3, 1)), np.tile(dq, (1, 3, 1))
    s, t = _segments(p, d, q, e)
    x, y = p + s[..., None] * d, q + t[..., None] * e
    far = dot(x - y, x - y)
    k = far.argmin(axis=1)
    best, A, B = far[rows, k], x[rows, k], y[rows, k]
    for one, two, edge, swap in ((P, Q, dp, False), (Q, P, dq, True)):
        u, w = two[:, 1] - two[:, 0], two[:, 2] - two[:, 0]
        m = np.cross(u, w)
        mm = dot(m, m)
        r = one - two[:, None, 0]
        h = dot(r, m[:, None])
        over = dot(edge, m[:, None])
        for at, off in ((h * 0.0, h), (np.divide(-h, over, out=np.full_like(h, -1.0), where=np.abs(over) > 0.0), None)):
            z = r + at[..., None] * edge if off is None else r
            j = dot(np.cross(z, w[:, None]), m[:, None])
            i = dot(np.cross(u[:, None], z), m[:, None])
            tol = 1e-12 * mm[:, None]
            in_ = (j >= -tol) & (i >= -tol) & (i + j <= mm[:, None] + tol) & (at >= 0.0) & (at <= 1.0)
            size = np.where(in_, 0.0 if off is None else off * off / mm[:, None], np.inf)
            k = size.argmin(axis=1)
            got = size[rows, k]
            hit = got < best
            if not hit.any():
                continue
            a = two[:, 0] + z[rows, k]
            foot = a if off is None else a - (off[rows, k] / mm)[:, None] * m
            best = np.where(hit, got, best)
            A = np.where(hit[:, None], foot if swap else a, A)
            B = np.where(hit[:, None], a if swap else foot, B)
    return np.sqrt(best), A, B


def _apart(lo, hi, lo2, hi2):
    g = np.maximum(np.maximum(lo - hi2, lo2 - hi), 0.0)
    return np.sqrt(dot(g, g))


def _product(ra, rb):
    return np.repeat(ra, len(rb)), np.tile(rb, len(ra))


def _best(at, d, A, B, held):
    if not len(d):
        return held
    k = d.min()
    if held is not None and held[0] <= k:
        return held
    same = d <= k + 1e-7
    mid = (A[same] + B[same]) / 2.0
    j = int(np.linalg.norm(mid - mid.mean(axis=0), axis=1).argmin())
    return float(k), A[same][j] + at, B[same][j] + at


def nearest(a: Body, b: Body, reach: float = np.inf):
    """(distance, point on a, point on b) of the two surfaces, or None when they are farther apart than reach."""
    oa, sa, la, ha = a.leaves
    ob, sb, lb, hb = b.leaves
    at = a.lo
    rows = []
    step = max(1, 2_000_000 // max(1, len(lb)))
    for i in range(0, len(la), step):
        g = _apart(la[i:i + step, None], ha[i:i + step, None], lb[None], hb[None])
        x, y = np.nonzero(g <= reach)
        rows.append((g[x, y], x + i, y))
    far = np.concatenate([r[0] for r in rows])
    ia, ib = np.concatenate([r[1] for r in rows]), np.concatenate([r[2] for r in rows])
    order = np.argsort(far, kind="stable")
    held, k, many = None, 0, 8
    (alo, ahi), (blo, bhi) = a.box, b.box
    while k < len(order):
        limit = held[0] if held is not None else reach
        part = order[k:k + many]
        part = part[far[part] <= limit]
        if not len(part):
            break
        k, many = k + many, min(many * 2, 256)
        pairs = [_product(oa[sa[i]:sa[i + 1]], ob[sb[j]:sb[j + 1]]) for i, j in zip(ia[part], ib[part])]
        x, y = np.concatenate([p[0] for p in pairs]), np.concatenate([p[1] for p in pairs])
        gap = _apart(alo[x], ahi[x], blo[y], bhi[y])
        keep = gap <= limit
        x, y, gap = x[keep], y[keep], gap[keep]
        if len(x) > 1024:
            first = np.argpartition(gap, 256)[:256]
            held = _best(at, *triangles(a.tri[x[first]] - at, b.tri[y[first]] - at), held)
            if held[0] < limit:
                keep = gap <= held[0]
                x, y = x[keep], y[keep]
        for i in range(0, len(x), CHUNK):
            held = _best(at, *triangles(a.tri[x[i:i + CHUNK]] - at, b.tri[y[i:i + CHUNK]] - at), held)
        if held is not None and held[0] <= 0.0:
            break
    return held if held is not None and held[0] <= reach else None


def nearest_many(pairs: list, reach: float) -> list:
    """nearest() for many pairs; small bodies are worked out together."""
    out: list = [None] * len(pairs)
    todo, size = [], 0

    def flush():
        nonlocal todo, size
        if not todo:
            return
        P = np.concatenate([a.tri[x] - a.lo for _i, a, _b, x, _y in todo])
        Q = np.concatenate([b.tri[y] - a.lo for _i, a, b, _x, y in todo])
        d, A, B = triangles(P, Q)
        at = 0
        for i, a, _b, x, _y in todo:
            z = at + len(x)
            got = _best(a.lo, d[at:z], A[at:z], B[at:z], None)
            out[i] = got if got is not None and got[0] <= reach else None
            at = z
        todo, size = [], 0

    for i, (a, b) in enumerate(pairs):
        (alo, ahi), (blo, bhi) = a.box, b.box
        near_a = np.flatnonzero(((alo <= b.hi + reach) & (ahi >= b.lo - reach)).all(axis=1))
        near_b = np.flatnonzero(((blo <= a.hi + reach) & (bhi >= a.lo - reach)).all(axis=1))
        if not len(near_a) or not len(near_b):
            continue
        if len(near_a) * len(near_b) > SMALL:
            out[i] = nearest(a, b, reach)
            continue
        x, y = _product(near_a, near_b)
        keep = _apart(alo[x], ahi[x], blo[y], bhi[y]) <= reach
        x, y = x[keep], y[keep]
        if len(x):
            todo.append((i, a, b, x, y))
            size += len(x)
            if size > CHUNK:
                flush()
    flush()
    return out


def holds(outer: Body, points) -> bool:
    """True when one of the points lies inside a closed body: the triangles then fill the whole view around it."""
    if not outer.shut:
        return False
    for p in points:
        if (p < outer.lo).any() or (p > outer.hi).any():
            continue
        r = outer.tri - p
        a, b, c = r[:, 0], r[:, 1], r[:, 2]
        x, y, z = (np.linalg.norm(k, axis=1) for k in (a, b, c))
        up = dot(a, np.cross(b, c))
        down = x * y * z + dot(a, b) * z + dot(b, c) * x + dot(c, a) * y
        if abs(float(np.arctan2(up, down).sum())) > np.pi:
            return True
    return False


def _width(solid) -> float:
    """The smallest width of a convex body."""
    m = solid.to_mesh64()
    v = np.asarray(m.vert_properties, np.float64)[:, :3]
    t = np.asarray(m.tri_verts, np.int64)
    if not len(t):
        return 0.0
    tri = v[t]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    e = (tri[:, NEXT] - tri).reshape(-1, 3)
    dirs = _ways(n, 400)
    out = _least(v, dirs)
    e = _ways(e, 48)
    x = np.cross(e[:, None], e[None]).reshape(-1, 3)
    x = _ways(x[np.linalg.norm(x, axis=1) > 1e-3], 4000)
    return min(out, _least(v, x)) if len(x) else out


def _ways(n, most):
    size = np.linalg.norm(n, axis=1)
    n, size = n[size > 1e-12], size[size > 1e-12]
    n = n / size[:, None]
    if not len(n):
        return n
    n = n * np.where(n[np.arange(len(n)), np.abs(n).argmax(axis=1)] < 0, -1.0, 1.0)[:, None]
    u, back = np.unique(np.round(n, 5), axis=0, return_inverse=True)
    if len(u) > most:
        weight = np.bincount(back.reshape(-1), weights=size)
        u = u[np.argsort(-weight)[:most]]
    return u / np.linalg.norm(u, axis=1)[:, None]


def _least(v, dirs) -> float:
    p = v @ dirs.T
    return 0.0 if not len(dirs) else float((p.max(axis=0) - p.min(axis=0)).min())


def _crossing(a: Body, b: Body, tol: float):
    """Overlap of bodies whose surfaces do not close: how far edges reach through the other's faces."""
    at = np.maximum(a.lo, b.lo)
    lo, hi = at - 1e-6, np.minimum(a.hi, b.hi) + 1e-6
    ta, tb = (x.tri[((x.box[0] <= hi) & (x.box[1] >= lo)).all(axis=1)] - at for x in (a, b))
    pts, deep = [], 0.0
    for one, two, host in ((ta, tb, b), (tb, ta, a)):
        if not len(one) or not len(two):
            return None
        rim = np.where(host.hi - host.lo > 4.0 * tol, tol, -1e-6)
        low, high = host.lo + rim - at, host.hi - rim - at
        for i in range(0, len(one), max(1, CHUNK // len(two))):
            part = one[i:i + max(1, CHUNK // len(two))]
            x, y = _product(np.arange(len(part)), np.arange(len(two)))
            P, Q = part[x], two[y]
            u, w = Q[:, 1] - Q[:, 0], Q[:, 2] - Q[:, 0]
            m = np.cross(u, w)
            size = np.linalg.norm(m, axis=1)
            m = m / size[:, None]
            r = P - Q[:, None, 0]
            h = dot(r, m[:, None])
            g = h[:, NEXT]
            cut = h * g < 0.0
            s = np.divide(h, h - g, out=np.zeros_like(h), where=cut)
            z = r + s[..., None] * (P[:, NEXT] - P)
            j = dot(np.cross(z, w[:, None]), m[:, None]) / size[:, None]
            k = dot(np.cross(u[:, None], z), m[:, None]) / size[:, None]
            hit = cut & (j >= 0.0) & (k >= 0.0) & (j + k <= 1.0)
            w = Q[:, None, 0] + z
            hit &= (((w >= low) & (w <= high)) | (np.abs(m[:, None]) > 0.7)).all(axis=2)
            if hit.any():
                pts.append(w[hit])
                deep = max(deep, float(np.minimum(np.abs(h), np.abs(g))[hit].max()))
    if not pts:
        return None
    p = np.concatenate(pts)
    hull = manifold3d.Manifold.hull_points(np.unique(np.round(p, 6), axis=0))
    wide = _width(hull) if not hull.is_empty() else 0.0
    span = float(np.linalg.norm(p.max(axis=0) - p.min(axis=0)))
    return wide if wide > 0.01 * span else min(deep, span), (p.max(axis=0) + p.min(axis=0)) / 2.0 + at


def overlap(a: Body, b: Body, tol: float):
    """(depth, point) of the space two bodies share when it is thicker than tol, else None. The depth is the smallest
    width of that space: the thickness of a skin shared by two walls, the diameter of a pipe through a slab."""
    shared = np.minimum(a.hi, b.hi) - np.maximum(a.lo, b.lo)
    if (shared < 0.0).any() or ((shared <= tol).any() and a.shut and b.shut):
        return None
    if a.solid and b.solid:
        both = a.solid.translate((a.lo - b.lo).tolist()) ^ b.solid
        if both.is_empty():
            return None
        best = None
        for part in both.decompose():
            volume, skin = part.volume(), part.surface_area()
            if volume <= 0.0 or skin <= 0.0:
                continue
            hull = part.hull()
            deep = _width(hull)
            thick = deep if hull.volume() - volume <= 1e-3 * hull.volume() else min(deep, 3.0 * volume / skin)
            if thick > tol and (best is None or deep > best[0]):
                box = np.array(part.bounding_box())
                best = (deep, (box[:3] + box[3:]) / 2.0 + b.lo)
        return best
    got = _crossing(a, b, tol)
    if got is None:
        for one, two in ((a, b), (b, a)):
            if holds(two, one.loose):
                hull = manifold3d.Manifold.hull_points(one.v - one.lo)
                got = (_width(hull) if not hull.is_empty() else 0.0, (one.lo + one.hi) / 2.0)
                break
    return got if got is not None and got[0] > tol else None


def neighbours(A: list, B: list, reach: float, same: bool = False) -> list:
    """Index pairs whose boxes come within reach of each other (or, below zero, share more than that)."""
    if not A or not B:
        return []
    order = np.argsort([b.lo[0] for b in B], kind="stable")
    lo, hi = np.stack([B[i].lo for i in order]) - reach, np.stack([B[i].hi for i in order]) + reach
    top = np.maximum.accumulate(hi[:, 0])
    out = []
    for i, a in enumerate(A):
        first, last = int(np.searchsorted(top, a.lo[0], "left")), int(np.searchsorted(lo[:, 0], a.hi[0], "right"))
        if first >= last:
            continue
        hit = ((lo[first:last] <= a.hi) & (hi[first:last] >= a.lo)).all(axis=1)
        out += [(i, int(order[first + j])) for j in np.flatnonzero(hit)]
    if same:
        seen, once = set(), []
        for i, j in out:
            key = frozenset((A[i].guid, B[j].guid))
            if len(key) == 2 and key not in seen:
                seen.add(key)
                once.append((i, j))
        return once
    return out
