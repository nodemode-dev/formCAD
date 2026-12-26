"""Straight extrusions with openings and flat cuts, worked out from their outlines. Everything is built on shared corners, so
a cut body is as closed as the uncut one. Lengths are in the unit of the file; `mm` is that unit in millimetres."""

import math

import numpy as np
import shapely
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.polygon import orient

SNAP = 1e-4
TOUCH = 0.01
DEFLECTION = 0.5
STEP = 0.25


class Unfit(Exception):
    """This shape is for the geometry kernel."""


class Across(Unfit):
    pass


def arc(radius: float, start: float, sweep: float, mm: float) -> np.ndarray:
    """Corners along a circle about zero, both ends included, as fine as the geometry kernel makes them."""
    r = radius * mm
    if r <= 0:
        raise Unfit("an empty arc")
    step = min(STEP, 2.0 * math.acos(max(-1.0, 1.0 - DEFLECTION / r)) if r > DEFLECTION else STEP)
    n = max(1, math.ceil(abs(sweep) / step - 1e-9))
    a = start + sweep * np.arange(n + 1) / n
    return radius * np.stack([np.cos(a), np.sin(a)], axis=1)


def through(a, b, c, mm: float) -> np.ndarray:
    """The arc from a over b to c."""
    ax, ay, bx, by = b[0] - a[0], b[1] - a[1], c[0] - a[0], c[1] - a[1]
    d = 2.0 * (ax * by - ay * bx)
    if abs(d) < 1e-12 * max(1e-30, ax * ax + ay * ay + bx * bx + by * by):
        return np.array([a, c], float)
    ux = (by * (ax * ax + ay * ay) - ay * (bx * bx + by * by)) / d
    uy = (ax * (bx * bx + by * by) - bx * (ax * ax + ay * ay)) / d
    r = math.hypot(ux, uy)
    first = math.atan2(-uy, -ux)
    last = math.atan2(c[1] - a[1] - uy, c[0] - a[0] - ux)
    sweep = (last - first) % (2.0 * math.pi)
    if d < 0:
        sweep -= 2.0 * math.pi
    out = arc(r, first, sweep, mm) + (a[0] + ux, a[1] + uy)
    out[0], out[-1] = a, c
    return out


class Prism:
    """An outline pushed along a direction. `rings` lie in the xy plane of `frame`, the outer one first; `push` is the way in
    that frame; `bends` are the arcs among the corners."""

    __slots__ = ("rings", "frame", "push", "bends", "name")

    def __init__(self, rings, frame, push, bends=()):
        self.rings, self.frame, self.push, self.bends = rings, frame, push, bends
        self.name = None

    def moved(self, M) -> "Prism":
        return Prism(self.rings, M @ self.frame, self.push, self.bends)

    def key(self, mm: float) -> bytes:
        q = 1e5 * mm
        if self.name is None:
            self.name = b"|".join(np.round(r * q).tobytes() for r in self.rings) + np.round(self.push * q).tobytes()
        F = self.frame.copy()
        F[:3, 3] *= mm
        return self.name + np.round(F * 1e5).tobytes()

    def ways(self) -> list:
        """The directions along which this body is a straight extrusion, each with its outline and its reach."""
        F = self.frame[:3, :3]
        if abs(np.linalg.norm(F, axis=0) - 1.0).max() > 1e-6 or abs(F.T @ F - np.eye(3)).max() > 1e-6:
            raise Unfit("a stretched opening")
        size = float(np.linalg.norm(self.push))
        if abs(self.push[0]) + abs(self.push[1]) > 1e-9 * size:
            raise Unfit("a slanted extrusion")
        h = float(self.push[2])
        lift = (min(0.0, h), max(0.0, h))
        out = [(F[:, 2], self.rings, lift, None)]
        r = self.rings[0]
        if len(self.rings) == 1 and len(r) == 4 and not self.bends:
            a, b = r[1] - r[0], r[3] - r[0]
            la, lb = math.hypot(*a), math.hypot(*b)
            if abs(a @ b) < 1e-7 * la * lb and np.abs(r[2] - r[1] - b).max() < 1e-7 * (la + lb):
                for side, length, other in ((a / la, la, b), (b / lb, lb, a)):
                    base = np.array([r[0][0], r[0][1], 0.0])
                    o, up = np.array([other[0], other[1], 0.0]), np.array([0.0, 0.0, h])
                    ring = np.stack([base, base + o, base + o + up, base + up])
                    out.append((F @ np.array([side[0], side[1], 0.0]), None, (0.0, length), (ring, base)))
        return out


def _frame(u) -> np.ndarray:
    e = np.cross(u, (0.0, 0.0, 1.0) if abs(u[2]) < 0.9 else (1.0, 0.0, 0.0))
    e /= np.linalg.norm(e)
    return np.stack([e, np.cross(u, e), u])


def _along(body: Prism, u, B):
    """The body as (outer ring, holes, arcs, low, high) in the frame B whose third axis is u, or None."""
    for way, rings, lift, other in body.ways():
        s = float(way @ u)
        if abs(abs(s) - 1.0) > 1e-9:
            continue
        F, o = body.frame[:3, :3], body.frame[:3, 3]
        flat = lambda p: (np.concatenate([p, np.zeros((len(p), 1))], axis=1) @ F.T + o) @ B.T
        if other is None:
            made = [flat(r) for r in rings]
            bends = [flat(r)[:, :2] for r in body.bends]
        else:
            made, bends = [(other[0] @ F.T + o) @ B.T], []
        z = float(made[0][0][2])
        lo, hi = (z + lift[0], z + lift[1]) if s > 0 else (z - lift[1], z - lift[0])
        return [m[:, :2] for m in made], bends, lo, hi
    return None


def _area(rings, step):
    p = Polygon(rings[0], rings[1:])
    if not p.is_valid:
        raise Unfit("an outline that crosses itself")
    return shapely.set_precision(p, step)


def _parts(shape) -> list:
    if shape.is_empty:
        return []
    if isinstance(shape, Polygon):
        return [shape]
    return [g for g in shape.geoms if isinstance(g, Polygon) and not g.is_empty]


def cut(body: Prism, tools: list, mm: float):
    """Corners and triangles of an extrusion less some others, or None when none of them touches it."""
    try:
        return _cut(body, tools, mm)
    except Across:
        pass
    # Walls with slanted ends: a box around the outline takes the openings, then its ends are cut off.
    outline = Polygon(body.rings[0])
    if len(body.rings) > 1 or body.bends or abs(outline.convex_hull.area - outline.area) > 1e-9 * outline.area:
        raise Unfit("an opening across the extrusion")
    F = body.frame[:3, :3]
    for tool in tools:
        u = F.T @ tool.ways()[0][0]
        if abs(u[2]) > 1e-9:
            continue
        side = np.array([[u[1], -u[0]], [u[0], u[1]]])
        q = body.rings[0] @ side.T
        lo, hi = q.min(axis=0), q.max(axis=0)
        box = np.array([lo, [hi[0], lo[1]], hi, [lo[0], hi[1]]]) @ side
        found = _cut(Prism([box], body.frame, body.push), tools, mm)
        if found is None:
            return None
        ring = body.rings[0]
        for a, b in zip(ring, np.roll(ring, -1, axis=0)):
            n = np.array([b[1] - a[1], a[0] - b[0]]) / math.hypot(*(b - a))
            found = beneath(*found, F @ [*a, 0.0] + body.frame[:3, 3], F @ [*n, 0.0], mm)
            if found is None:
                raise Unfit("nothing is left")
        return found
    raise Unfit("an opening across the extrusion")


def _cut(body: Prism, tools: list, mm: float):
    step, near = SNAP / mm, TOUCH / mm
    best = None
    tried: list = []
    for source in [body, *tools]:
        for u, *_rest in source.ways():
            if any(abs(abs(float(u @ v)) - 1.0) < 1e-9 for v in tried):
                continue
            tried.append(u)
            B = _frame(u)
            host = _along(body, u, B)
            if host is None:
                continue
            seen = [_along(t, u, B) for t in tools]
            if any(s is None for s in seen):
                continue
            levels = {host[2], host[3]}
            for _r, _b, lo, hi in seen:
                levels |= {z for z in (lo, hi) if host[2] + near < z < host[3] - near}
            if best is None or len(levels) < len(best[2]):
                best = (B, host, sorted(levels), seen)
        if best is not None and len(best[2]) == 2:
            break
    if best is None:
        raise Across("an opening across the extrusion")
    B, host, levels, seen = best
    whole = _area(host[0], step)
    tight = [levels[0]]
    for z in levels[1:-1]:
        if z - tight[-1] > near:
            tight.append(z)
    levels = [*tight, levels[-1]]
    if len(levels) > 24:
        raise Unfit("many cuts at different heights")
    holes = []
    for rings, bends, lo, hi in seen:
        if hi <= levels[0] + near or lo >= levels[-1] - near:
            continue
        p = _area(rings, step)
        if whole.disjoint(p) or shapely.area(shapely.intersection(whole, p)) < near * near:
            continue
        if bends:
            inner = whole.buffer(-near)
            if not all(inner.contains(shapely.LineString(b)) for b in bends):
                raise Unfit("a round opening at an edge")
        if host[1] and any(shapely.LineString(b).distance(p) < near for b in host[1]):
            raise Unfit("an opening in a round side")
        holes.append((p, lo, hi, bool(bends)))
    if not holes:
        return None
    for i, (p, lo, hi, round_) in enumerate(holes):
        for q, lo2, hi2, too in holes[:i]:
            if (round_ or too) and lo < hi2 and lo2 < hi and p.distance(q) < near:
                raise Unfit("round openings that meet")
    floors = []
    for lo, hi in zip(levels, levels[1:]):
        mid = (lo + hi) / 2.0
        here = [p for p, a, b, _r in holes if a < mid < b]
        left = shapely.difference(whole, shapely.union_all(here, grid_size=step) if len(here) > 1 else here[0], grid_size=step) if here else whole
        floors.append(_parts(left))
    if not any(floors):
        raise Unfit("nothing is left")
    V, T = _stack(floors, levels, step)
    size = sum(p.area * (b - a) for f, a, b in zip(floors, levels, levels[1:]) for p in f)
    if not closed(T) or abs(_volume(V, T) - size) > 1e-6 * size:
        raise Unfit("a cut that did not close")
    return V @ B, T


def _volume(V, T) -> float:
    p = V[T] - V[0]
    return float(np.einsum("ij,ij->i", p[:, 0], np.cross(p[:, 1], p[:, 2])).sum()) / 6.0


def closed(T) -> bool:
    n = int(T.max()) + 1
    a, b = T.reshape(-1).astype(np.int64), T[:, [1, 2, 0]].reshape(-1).astype(np.int64)
    return np.array_equal(np.sort(a * n + b), np.sort(b * n + a))


def _rings(p: Polygon) -> list:
    p = orient(p)
    return [np.asarray(r.coords)[:-1] for r in (p.exterior, *p.interiors)]


def triangles(p: Polygon) -> np.ndarray:
    """The triangles of a flat shape as points, turning left."""
    got = shapely.get_coordinates(shapely.constrained_delaunay_triangles(p)).reshape(-1, 4, 2)[:, :3]
    a, b = got[:, 1] - got[:, 0], got[:, 2] - got[:, 0]
    turn = a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0] < 0
    got[turn] = got[turn][:, ::-1]
    return got


def _noded(ring, points, step) -> np.ndarray:
    """The ring with every point that lies on one of its sides among its corners."""
    if not len(points):
        return ring
    out = []
    for a, b in zip(ring, np.roll(ring, -1, axis=0)):
        out.append(a)
        d = b - a
        size = math.hypot(*d)
        t = (points - a) @ d / (size * size)
        off = np.abs((points[:, 0] - a[0]) * d[1] - (points[:, 1] - a[1]) * d[0]) / size
        on = np.flatnonzero((t * size > step) & ((1.0 - t) * size > step) & (off <= 2.0 * step))
        out.extend(points[i] for i in on[np.argsort(t[on])])
    return np.asarray(out)


def _stack(floors, levels, step):
    caps = []
    for k in range(len(levels)):
        under = MultiPolygon(floors[k - 1]) if k and floors[k - 1] else None
        over = MultiPolygon(floors[k]) if k < len(floors) and floors[k] else None
        if under is None or over is None:
            caps.append((_parts(under) if under is not None else [], _parts(over) if over is not None else []))
        else:
            caps.append((_parts(shapely.difference(under, over, grid_size=step)), _parts(shapely.difference(over, under, grid_size=step))))
    walls = [[r for p in f for r in _rings(p)] for f in floors]
    lids = [([_rings(p) for p in top], [_rings(p) for p in base]) for top, base in caps]
    if len(floors) > 1:
        points = np.unique(np.concatenate([*(r for w in walls for r in w), *(r for pair in lids for side in pair for p in side for r in p)]), axis=0)
        walls = [[_noded(r, points, step) for r in w] for w in walls]
        lids = [tuple([[_noded(r, points, step) for r in p] for p in side] for side in pair) for pair in lids]
    faces = []
    for w, lo, hi in zip(walls, levels, levels[1:]):
        for r in w:
            q = np.roll(r, -1, axis=0)
            a, b, c, d = (np.concatenate([p, np.full((len(p), 1), z)], axis=1) for p, z in ((r, lo), (q, lo), (q, hi), (r, hi)))
            faces += [np.stack([a, b, c], axis=1), np.stack([a, c, d], axis=1)]
    for (top, base), z in zip(lids, levels):
        for side, turn in ((top, 1), (base, -1)):
            for p in side:
                t = triangles(Polygon(p[0], p[1:]))[:, ::turn]
                faces.append(np.concatenate([t, np.full((len(t), 3, 1), z)], axis=2))
    P = np.concatenate(faces).reshape(-1, 3)
    marks = np.round(P / (step / 4.0)).astype(np.int64)
    _u, first, seat = np.unique(marks, axis=0, return_index=True, return_inverse=True)
    T = seat.reshape(-1, 3)
    return P[first], T[(T[:, 0] != T[:, 1]) & (T[:, 1] != T[:, 2]) & (T[:, 2] != T[:, 0])]


def beneath(V, T, at, n, mm: float):
    """The part of a closed body on the side of a plane that n looks away from; None when nothing is left."""
    near = TOUCH / mm / 10.0
    h = (V - at) @ n
    h[np.abs(h) < near] = 0.0
    if (h <= 0).all():
        return V, T
    if (h >= 0).all():
        return None
    side = np.sign(h[T]).astype(int)
    whole = T[(side <= 0).all(axis=1) & ~(side == 0).all(axis=1)]
    split = T[(side > 0).any(axis=1) & (side < 0).any(axis=1)]
    new: dict = {}
    corners = []
    count = len(V)

    def cross(i, j):
        key = (i, j) if i < j else (j, i)
        k = new.get(key)
        if k is None:
            k = new[key] = count + len(corners)
            a, b = key
            corners.append(V[a] + (V[b] - V[a]) * (h[a] / (h[a] - h[b])))
        return k

    made = []
    for tri in split.tolist():
        ring = []
        for i, j in zip(tri, (tri[1], tri[2], tri[0])):
            if h[i] <= 0:
                ring.append(i)
            if h[i] * h[j] < 0:
                ring.append(cross(i, j))
        made += [(ring[0], ring[k], ring[k + 1]) for k in range(1, len(ring) - 1)]
    T = np.concatenate([whole, np.asarray(made, np.int64).reshape(-1, 3)])
    V = np.concatenate([V, np.asarray(corners).reshape(-1, 3)])
    a, b = T.reshape(-1), T[:, [1, 2, 0]].reshape(-1)
    edges = set(zip(a.tolist(), b.tolist()))
    rim = [(q, p) for p, q in edges if (q, p) not in edges]
    if not rim:
        raise Unfit("a cut along an edge")
    follow = dict(rim)
    if len(follow) != len(rim):
        raise Unfit("a cut that meets itself")
    B = _frame(n)
    flat = V @ B.T
    loops = []
    while follow:
        start, at_ = follow.popitem()
        ring = [start]
        while at_ != start:
            ring.append(at_)
            if at_ not in follow:
                raise Unfit("a cut that did not close")
            at_ = follow.pop(at_)
        loops.append(ring)
    where = {tuple(flat[i][:2]): i for r in loops for i in r}
    shape = shapely.Polygon()
    for r in sorted((Polygon(flat[r][:, :2]) for r in loops), key=lambda p: -p.area):
        shape = shape.symmetric_difference(r)
    if not shape.is_valid:
        raise Unfit("a cut that crosses itself")
    lid = []
    for p in _parts(shape):
        for t in triangles(p):
            try:
                lid.append([where[tuple(c)] for c in t])
            except KeyError:
                raise Unfit("a cut that crosses itself")
    T = np.concatenate([T, np.asarray(lid, np.int64).reshape(-1, 3)])
    used, seat = np.unique(T, return_inverse=True)
    V, T = V[used], seat.reshape(-1, 3)
    if not closed(T):
        raise Unfit("a cut that did not close")
    return V, T


def prism_of(V, T, mm: float) -> Prism:
    """A closed skin of flat faces as a straight extrusion, when it is one."""
    near = SNAP / mm
    a, b, c = V[T[:, 0]], V[T[:, 1]], V[T[:, 2]]
    n = np.cross(b - a, c - a)
    size = np.linalg.norm(n, axis=1)
    if not len(T) or size.min() <= 0 or not closed(T):
        raise Unfit("an opening that is no extrusion")
    n = n / size[:, None]
    seen: list = []
    for u in n:
        if any(abs(abs(float(u @ s)) - 1.0) < 1e-9 for s in seen):
            continue
        seen.append(u)
        if len(seen) > 12:
            break
        h = V @ u
        lo, hi = float(h.min()), float(h.max())
        low = h < (lo + hi) / 2.0
        if hi - lo < near or np.where(low, h - lo, hi - h).max() > near:
            continue
        lean = np.abs(n @ u)
        if not ((lean < 1e-6) | (lean > 1.0 - 1e-9)).all():
            continue
        cap = T[low[T].all(axis=1)]
        edges = {(p, q) for t in cap.tolist() for p, q in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0]))}
        rim = {q: p for p, q in edges if (q, p) not in edges}
        start = next(iter(rim))
        ring, at = [start], rim[start]
        while at != start and len(ring) <= len(rim):
            ring.append(at)
            at = rim[at]
        if len(ring) != len(rim):
            continue
        B = _frame(u)
        p = (V[ring] @ B.T)[:, :2]
        d, e = p - np.roll(p, 1, axis=0), np.roll(p, -1, axis=0) - p
        p = p[np.abs(d[:, 0] * e[:, 1] - d[:, 1] * e[:, 0]) > 1e-9 * np.linalg.norm(d, axis=1) * np.linalg.norm(e, axis=1)]
        frame = np.eye(4)
        frame[:3, :3], frame[:3, 3] = B.T, u * lo
        body = Prism([p], frame, np.array([0.0, 0.0, hi - lo]))
        if abs(Polygon(p).area * (hi - lo) - abs(_volume(V, T))) <= 1e-6 * Polygon(p).area * (hi - lo):
            return body
    raise Unfit("an opening that is no extrusion")
