"""The shape segments of a JT file: triangles, lines and points."""

import zlib

import numpy as np

from app.interchange.jt import packets as P
from app.interchange.jt import topology
from app.interchange.jt.box import Cursor, JtError

TRIANGLES = "10dd10ab-2ac8-11d1-9b6b-0080c7bb5997"
POLYGONS = "10dd109f-2ac8-11d1-9b6b-0080c7bb5997"
LINES = "10dd10a1-2ac8-11d1-9b6b-0080c7bb5997"
POINTS = "98134716-0011-0818-1998-080009835d5a"
NOTHING = "3e637aed-2a89-41f8-a9fd-553737039682"
MAX_RAW = 512 * 1024 * 1024


class Shape:
    """kind is mesh, lines or points. The polygons are triangles as numbers into the points, with the group of each."""

    def __init__(self, kind, points):
        self.kind = kind
        self.points = points
        self.triangles = np.zeros((0, 3), dtype=np.int64)
        self.groups = np.zeros(0, dtype=np.int64)
        self.runs = []
        self.polygons = 0


def quantizer(c):
    low, high = c.f32(), c.f32()
    bits = c.u8()
    if bits > 32 or not (np.isfinite(low) and np.isfinite(high)):
        raise JtError("The range of a mesh is damaged.")
    return low, high, bits


def spread(codes, q):
    low, high, bits = q
    top = (1 << bits) - 1
    return (codes & 0xFFFFFFFF).astype(np.float64) * ((high - low) / top) + low


def coordinates(c):
    """The points of a version 9 or 10 mesh."""
    n, parts = c.i32(), c.u8()
    if parts != 3 or not 0 <= n <= P.MAX_VALUES:
        raise JtError("The points of a mesh are damaged.")
    qs = [quantizer(c) for _ in range(3)]
    out, sums = [], []
    for q in qs:
        if q[2]:
            v = P.undo(P.two(c), P.LAG1) & 0xFFFFFFFF
            sums.append(v)
            v = spread(v, q)
        else:
            if c.major < 10:
                e, m = P.undo(P.two(c), P.LAG1), P.undo(P.two(c), P.LAG1)
                if len(e) != len(m):
                    raise JtError("The points of a mesh are damaged.")
                v = ((e << 23) | m) & 0xFFFFFFFF
            else:
                v = P.undo(P.two(c), P.LAG1) & 0xFFFFFFFF
            sums.append(v)
            with np.errstate(invalid="ignore"):
                v = v.astype(np.uint32).view(np.float32).astype(np.float64)
        if len(v) != n:
            raise JtError("The points of a mesh are damaged.")
        out.append(v)
    c.u32()
    return np.stack(out, axis=1) if n else np.zeros((0, 3))


def walked(c):
    """A mesh of version 9 or 10, written as a walk over its triangles."""
    degrees = [P.two(c).tolist() for _ in range(8)]
    valences, groups = P.two(c), P.two(c)
    flags = P.undo(P.two(c), P.LAG1)
    masks = [P.two(c) & 0xFFFFFFFF for _ in range(8)]
    last = masks[7]
    if c.major < 10:
        a, b = P.two(c), P.two(c)
        if len(a) == len(last) and len(b) == len(last):
            last = [int(x) & 0x3FFFFFFF | (int(y) & 0x3FFFFFFF) << 30 | (int(z) & 0xF) << 60 for x, y, z in zip(last, a, b)]
    else:
        a = P.two(c)
        if len(a) == len(last):
            last = [int(x) | (int(y) & 0xFFFFFFFF) << 32 for x, y in zip(last, a)]
    masks = [m.tolist() for m in masks[:7]] + [[int(x) for x in last]]
    n = c.count(4)
    long = list(c.many("I", n))
    splits, places = P.undo(P.two(c), P.LAG1), P.two(c)
    c.u32()
    found, n_points, _ = topology.polygons(degrees, valences.tolist(), groups.tolist(), flags.tolist(), masks, long, splits.tolist(), places.tolist())
    c.u64()
    c.raw(4)
    if c.i32() != n_points:
        raise JtError("The points of a mesh do not fit its triangles.")
    c.i32()
    s = Shape("mesh", coordinates(c) if n_points else np.zeros((0, 3)))
    if len(s.points) != n_points:
        raise JtError("The points of a mesh do not fit its triangles.")
    cut(s, [f[0] for f in found], [f[2] for f in found])
    return s


def cut(s, rows, groups):
    """Polygons into triangles."""
    s.polygons = len(rows)
    if all(len(r) == 3 for r in rows):
        s.triangles = np.array(rows, dtype=np.int64).reshape(-1, 3)
        s.groups = np.array(groups, dtype=np.int64)
        return
    from app.interchange.sketchup.bring import cut_up, flat

    out, gs = [], []
    for r, g in zip(rows, groups):
        if len(r) == 3:
            tris = [r]
        else:
            q = s.points[r]
            axes = flat(q, [list(range(len(r)))])
            got = cut_up(np.stack([q @ axes[0], q @ axes[1]], axis=1).ravel().tolist(), [list(range(len(r)))]) if axes is not None and len(r) > 4 else None
            tris = [[r[i] for i in t] for t in got] if got else [[r[0], r[i], r[i + 1]] for i in range(1, len(r) - 1)]
        out += tris
        gs += [g] * len(tris)
    s.triangles = np.array(out, dtype=np.int64).reshape(-1, 3)
    s.groups = np.array(gs, dtype=np.int64)


def listed(c, kind):
    """Lines and points of version 9 and 10: lists of primitives over a list of records."""
    c.many("I", 3)
    groups = P.undo(P.two(c), P.LAG1)
    starts, order = P.undo(P.two(c), P.LAG1), P.undo(P.two(c), P.LAG1)
    want = c.u32()
    if P.hashed([groups, starts, order]) != want:
        raise JtError("The lines of a shape are damaged.")
    c.u64()
    c.raw(4)
    n = c.i32()
    if n <= 0:
        return Shape(kind, np.zeros((0, 3)))
    times = P.two(c)
    c.u32()
    pts = coordinates(c)
    if len(times) != len(pts) or np.any(times < 0) or int(times.sum()) != n:
        raise JtError("The points of a shape are damaged.")
    s = Shape(kind, np.repeat(pts, times, axis=0))
    if len(order) and (order.min() < 0 or order.max() >= n):
        raise JtError("The lines of a shape are damaged.")
    s.runs = runs_of(starts, order)
    return s


def runs_of(starts, order):
    if len(starts) and (starts.min() < 0 or starts.max() > len(order) or np.any(np.diff(starts) < 0)):
        raise JtError("The lines of a shape are damaged.")
    return [order[a:b].tolist() for a, b in zip(starts[:-1].tolist(), starts[1:].tolist())]


def raw_records(c, normals, texture, colour):
    """Version 8, not rounded: the records packed as they stand in memory."""
    size, packed = c.i32(), c.i32()
    if not 0 <= size <= MAX_RAW:
        raise JtError("The points of a mesh are damaged.")
    if packed > 0:
        try:
            data = zlib.decompressobj().decompress(bytes(c.raw(packed)), size + 1)
        except zlib.error as err:
            raise JtError("The points of a mesh are damaged (%s)." % err)
    else:
        data = bytes(c.raw(-packed or size))
    width = (2 if texture else 0) + (3 if colour else 0) + (3 if normals else 0) + 3
    a = np.frombuffer(data[:len(data) - len(data) % (4 * width)], dtype=c.e + "f4").reshape(-1, width)
    with np.errstate(invalid="ignore"):
        return a[:, -3:].astype(np.float64)


def rounded_records(c, normals, texture, colour):
    """Version 8, rounded to a number of bits: each part packed for itself."""
    qs = [quantizer(c) for _ in range(3)]
    n = c.i32()
    if not 0 <= n <= P.MAX_VALUES:
        raise JtError("The points of a mesh are damaged.")
    cols = [spread(P.undo(P.one(c), P.LAG1), q) for q in qs]
    if any(len(x) != n for x in cols):
        raise JtError("The points of a mesh are damaged.")
    if normals:
        c.u8()
        c.i32()
        for _ in range(4):
            P.one(c)
    if texture:
        for _ in range(2):
            quantizer(c)
        c.i32()
        for _ in range(2):
            P.one(c)
    if colour:
        for _ in range(4):
            quantizer(c)
        c.i32()
        for _ in range(4):
            P.one(c)
    return np.stack(cols, axis=1)


def early(c, kind):
    """A shape of version 8: strips of triangles, lines or points over a list of records."""
    c.i16()
    normals, texture, colour = c.u8(), c.u8(), c.u8()
    bits = c.u8()
    c.raw(3)
    starts = P.undo(P.one(c), P.STRIDE1)
    if bits == 0:
        pts, order = raw_records(c, normals, texture, colour), None
    else:
        pts = rounded_records(c, normals, texture, colour)
        order = P.undo(P.one(c), P.STRIP)
    if order is None:
        order = np.arange(len(pts), dtype=np.int64)
    if len(order) and (order.min() < 0 or order.max() >= len(pts)):
        raise JtError("The triangles of a mesh do not fit its points.")
    s = Shape(kind, pts)
    s.runs = runs_of(starts, order)
    if kind == "mesh":
        strips(s, starts, order)
        s.runs = []
    return s


def strips(s, starts, order):
    if not len(starts):
        return
    n = len(order)
    at = np.arange(max(n - 2, 0), dtype=np.int64)
    if not len(at):
        return
    strip = np.searchsorted(starts, at, side="right") - 1
    inside = (strip >= 0) & (strip < len(starts) - 1)
    at, strip = at[inside], strip[inside]
    keep = at + 2 < starts[strip + 1]
    at, strip = at[keep], strip[keep]
    odd = (at - starts[strip]) % 2 == 1
    t = np.stack([order[at], order[at + 1], order[at + 2]], axis=1)
    t[odd] = t[odd][:, [1, 0, 2]]
    s.polygons = len(t)
    s.triangles = t
    s.groups = np.zeros(len(t), dtype=np.int64)


def read(box, guid):
    """The shape of a segment, or None for one without points of its own."""
    c = box.segment(guid)
    n = c.i32()
    if n < 17 or n > c.left():
        raise JtError("A shape is longer than its segment.")
    end = c.i + n
    kind = c.guid()
    c = Cursor(bytes(c.b[:end]), c.major, c.e, c.i)
    if kind == NOTHING:
        return None
    what = {TRIANGLES: "mesh", POLYGONS: "mesh", LINES: "lines", POINTS: "points"}.get(kind)
    if what is None:
        raise JtError("A shape is of a kind that is not read.")
    c.u8()
    if box.major == 8:
        c.i16()
        c.i32()
        c.raw(4)
        c.i16()
        return sound(early(c, what))
    c.i32()
    c.version()
    c.version()
    c.u64()
    if box.major >= 10:
        c.i32()
        c.guid()
        c.u8()
        c.i32()
    c.version()
    c.u32()
    c.version()
    return sound(walked(c) if what == "mesh" else listed(c, what))


def sound(s):
    if len(s.points) and not float(np.abs(s.points).max()) < 1e12:
        raise JtError("The points of a mesh are damaged.")
    return s
