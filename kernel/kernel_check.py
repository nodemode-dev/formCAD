"""Whether a shape is valid, without the slow way through faces that have thousands of edges.

The library's own check compares every edge of a face with every other and searches lists while it does so. For flat faces of
lines and arcs the same facts are proven here by sorting. What cannot be proven here is given to the library, so this module
alone never calls a shape invalid."""

import math

import numpy as np
from OCP.BRep import BRep_Builder, BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.GeomAbs import GeomAbs_Circle, GeomAbs_Line, GeomAbs_Plane
from OCP.TopAbs import TopAbs_COMPOUND, TopAbs_EDGE, TopAbs_FACE, TopAbs_FORWARD, TopAbs_REVERSED, TopAbs_SHELL, TopAbs_SOLID, TopAbs_WIRE
from OCP.TopExp import TopExp, TopExp_Explorer
from OCP.TopoDS import TopoDS, TopoDS_Compound, TopoDS_Iterator
from OCP.collections import IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher as ShapeMap

MANY = 300
NEAR = 2e-6
FOLD = 1e-4
CHUNK = 2_000_000
MAX_PAIRS = 400_000_000
KEEP = 4

_known: list = []


class Unsure(Exception):
    pass


def explore(shape, kind):
    ex = TopExp_Explorer(shape, kind)
    while ex.More():
        yield ex.Current()
        ex.Next()


def kids(shape):
    it = TopoDS_Iterator(shape)
    while it.More():
        yield it.Value()
        it.Next()


def edge_count(face) -> int:
    m = ShapeMap()
    TopExp.MapShapes_s(face, TopAbs_EDGE, m)
    return m.Extent()


def bundle(shapes):
    out = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(out)
    for s in shapes:
        builder.Add(out, s)
    return out


class Loops:
    """The edges of one flat face in its own plane: lines as start and end, arcs with centre, radius, first angle and sweep."""

    def __init__(self, face):
        flat = TopoDS.Face(face.Oriented(TopAbs_FORWARD))
        surface = BRepAdaptor_Surface(flat, False)
        if surface.GetType() != GeomAbs_Plane:
            raise Unsure
        pos = surface.Plane().Position()
        o, x, y = pos.Location(), pos.XDirection(), pos.YDirection()
        o, x, y = np.array([o.X(), o.Y(), o.Z()]), np.array([x.X(), x.Y(), x.Z()]), np.array([y.X(), y.Y(), y.Z()])
        verts, rows, ends, wires, spots, uvs = ShapeMap(), [], [], [], [], []
        for at, wire in enumerate(explore(flat, TopAbs_WIRE)):
            for shape in kids(wire):
                edge = TopoDS.Edge(shape)
                if BRep_Tool.Degenerated_s(edge) or edge.Orientation() not in (TopAbs_FORWARD, TopAbs_REVERSED):
                    raise Unsure
                first, last = TopExp.FirstVertex_s(edge, True), TopExp.LastVertex_s(edge, True)
                if first.IsNull() or last.IsNull():
                    raise Unsure
                ends.append((verts.Add(first), verts.Add(last)))
                wires.append(at)
                curve = BRepAdaptor_Curve(edge)
                t0, t1 = curve.FirstParameter(), curve.LastParameter()
                trace = BRep_Tool.CurveOnSurface_s(edge, flat, t0, t1)
                if trace is None:
                    raise Unsure
                tm = (t0 + t1) / 2.0
                for t in (t0, tm, t1):
                    p, q = curve.Value(t), trace.Value(t)
                    spots.append((p.X(), p.Y(), p.Z()))
                    uvs.append((q.X(), q.Y()))
                kind = curve.GetType()
                back = edge.Orientation() == TopAbs_REVERSED
                if kind == GeomAbs_Line:
                    rows.append((back, 0, 0, 0, 0.0, 0.0))
                elif kind == GeomAbs_Circle:
                    c = curve.Circle()
                    m = c.Location()
                    rows.append((back, m.X(), m.Y(), m.Z(), c.Radius(), t1 - t0))
                else:
                    raise Unsure
        rows = np.array(rows, float)
        spots = np.array(spots) - o
        if np.abs(spots @ np.cross(x, y)).max() > NEAR / 2:
            raise Unsure
        flat2 = np.stack([spots @ x, spots @ y], 1)
        if np.abs(flat2 - np.array(uvs)).max() > NEAR / 2:
            raise Unsure
        p = flat2.reshape(-1, 3, 2)
        back = rows[:, 0] > 0
        self.a = np.where(back[:, None], p[:, 2], p[:, 0])
        self.b = np.where(back[:, None], p[:, 0], p[:, 2])
        self.mid = p[:, 1]
        self.r = rows[:, 4]
        self.arc = self.r > 0
        self.c = np.stack([(rows[:, 1:4] - o) @ x, (rows[:, 1:4] - o) @ y], 1)
        self.sweep = np.zeros(len(rows))
        n = self.arc
        ang = lambda q: np.arctan2(q[:, 1] - self.c[:, 1], q[:, 0] - self.c[:, 0])
        self.from_, half = ang(self.a), np.mod(ang(self.mid) - ang(self.a) + math.pi, 2 * math.pi) - math.pi
        size = rows[:, 5]
        if n.any():
            if not ((size[n] > 0) & (size[n] <= 2 * math.pi + 1e-9)).all():
                raise Unsure
            whole = np.abs(size - 2 * math.pi) < 1e-9
            sign = np.where(half >= 0, 1.0, -1.0)
            # The middle of a whole circle lies half a turn away and does not tell the direction; a point after a quarter does.
            for i in np.nonzero(n & whole)[0]:
                sign[i] = 0.0
            self.whole = n & whole
            self.sweep = np.where(n, sign * size, 0.0)
        else:
            self.whole = np.zeros(len(rows), bool)
        self.s, self.e = np.array(ends).T
        self.wire = np.array(wires)
        self.low, self.high = np.minimum(self.a, self.b), np.maximum(self.a, self.b)
        for turn in range(4):
            q = turn * math.pi / 2
            at = n & self.covers(np.arange(len(rows)), np.full(len(rows), q), 0.0)
            reach = self.c + self.r[:, None] * np.array([math.cos(q), math.sin(q)])
            self.low = np.where(at[:, None], np.minimum(self.low, reach), self.low)
            self.high = np.where(at[:, None], np.maximum(self.high, reach), self.high)
        self.circles_forward = self.directions(flat) if self.whole.any() else {}

    def directions(self, face) -> dict:
        out, i = {}, 0
        surface = BRepAdaptor_Surface(face, False)
        axis = surface.Plane().Position()
        x, y = axis.XDirection(), axis.YDirection()
        for wire in explore(face, TopAbs_WIRE):
            for shape in kids(wire):
                if self.whole[i]:
                    curve = BRepAdaptor_Curve(TopoDS.Edge(shape))
                    way = curve.Circle().Axis().Direction()
                    up = way.X() * (x.Y() * y.Z() - x.Z() * y.Y()) + way.Y() * (x.Z() * y.X() - x.X() * y.Z()) + way.Z() * (x.X() * y.Y() - x.Y() * y.X())
                    out[i] = 1.0 if (up > 0) == (shape.Orientation() != TopAbs_REVERSED) else -1.0
                i += 1
        return out

    def covers(self, i, angle, slack):
        """Whether arcs i pass through these angles, with a slack in length."""
        size, r = np.abs(self.sweep[i]), np.maximum(self.r[i], 1e-300)
        go = np.where(self.sweep[i] >= 0, 1.0, -1.0)
        turn = np.mod(go * (angle - self.from_[i]), 2 * math.pi)
        s = slack / r
        return self.whole[i] | (turn <= size + s) | (turn >= 2 * math.pi - s)


def pairs(low, high):
    """Pairs of boxes that touch, in blocks."""
    best = None
    for axis in (0, 1):
        order = np.argsort(low[:, axis], kind="stable")
        stop = np.searchsorted(low[order, axis], high[order, axis] + NEAR, side="right")
        count = np.maximum(stop - np.arange(len(order)) - 1, 0)
        if best is None or count.sum() < best[2].sum():
            best = (axis, order, count)
    axis, order, count = best
    if count.sum() > MAX_PAIRS:
        raise Unsure
    other = 1 - axis
    at = 0
    while at < len(order):
        total = np.cumsum(count[at:])
        n = max(1, int(np.searchsorted(total, CHUNK, side="right")))
        part = count[at:at + n]
        i = np.repeat(np.arange(at, at + n), part)
        k = i + 1 + (np.arange(len(i)) - np.repeat(np.cumsum(part) - part, part))
        i, k = order[i], order[k]
        near = (low[i, other] <= high[k, other] + NEAR) & (low[k, other] <= high[i, other] + NEAR)
        if near.any():
            yield i[near], k[near]
        at += n


def point_line(p, a, b):
    d = b - a
    t = np.clip(((p - a) * d).sum(1) / np.maximum((d * d).sum(1), 1e-300), 0.0, 1.0)
    return np.hypot(*(a + d * t[:, None] - p).T)


def cross(u, v):
    return u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]


def shared(f, i, k):
    """For every pair the vertices both have: none, one, or more than one."""
    n = (f.s[i] == f.s[k]).astype(int) + (f.s[i] == f.e[k]) + (f.e[i] == f.s[k]) + (f.e[i] == f.e[k])
    spot = np.where(((f.s[i] == f.s[k]) | (f.s[i] == f.e[k]))[:, None], f.a[i], f.b[i])
    return n, spot


def leaving(f, i, spot):
    """The direction in which edges i leave this end of theirs."""
    at_start = np.hypot(*(f.a[i] - spot).T) <= np.hypot(*(f.b[i] - spot).T)
    line = np.where(at_start[:, None], f.b[i] - f.a[i], f.a[i] - f.b[i])
    q = spot - f.c[i]
    go = np.where(at_start, 1.0, -1.0) * np.where(f.sweep[i] >= 0, 1.0, -1.0)
    arc = np.stack([-q[:, 1] * go, q[:, 0] * go], 1)
    d = np.where(f.arc[i][:, None], arc, line)
    return d / np.maximum(np.hypot(*d.T), 1e-300)[:, None]


def need(ok) -> None:
    if not (ok if isinstance(ok, bool) else np.all(ok)):
        raise Unsure


def clear_lines(f, i, k, n, spot) -> None:
    need(n < 2)
    one = n == 1
    apart = ~one
    if apart.any():
        a, b, c, d = f.a[i][apart], f.b[i][apart], f.a[k][apart], f.b[k][apart]
        ab, cd = b - a, d - c
        crossing = (cross(ab, c - a) * cross(ab, d - a) <= 0) & (cross(cd, a - c) * cross(cd, b - c) <= 0)
        need(~crossing)
        for p, q, r in ((a, c, d), (b, c, d), (c, a, b), (d, a, b)):
            need(point_line(p, q, r) > NEAR)


def clear_curved(f, i, k, n, spot) -> None:
    """Pairs with an arc at k. Every place where the two curves can meet must lie off one of them or at the vertex both have."""
    line = ~f.arc[i]
    for flag, meet in ((line, line_circle), (~line, circle_circle)):
        if not flag.any():
            continue
        ii, kk, nn, ss = i[flag], k[flag], n[flag], spot[flag]
        second = np.where(np.hypot(*(ss - f.a[ii]).T)[:, None] < NEAR, f.b[ii], f.a[ii])
        for p, may in meet(f, ii, kk):
            on = may & on_edge(f, ii, p) & on_edge(f, kk, p)
            home = (nn >= 1) & (np.hypot(*(p - ss).T) < 20 * NEAR)
            home |= (nn >= 2) & (np.hypot(*(p - second).T) < 20 * NEAR)
            need(~on | home)
        for one, two in ((ii, kk), (kk, ii)):
            for end, name in ((f.a[one], f.s[one]), (f.b[one], f.e[one])):
                own = (name == f.s[two]) | (name == f.e[two])
                need(own | (gap(f, two, end) > NEAR))


def on_edge(f, i, p):
    arc = f.arc[i]
    ang = np.arctan2(p[:, 1] - f.c[i][:, 1], p[:, 0] - f.c[i][:, 0])
    return np.where(arc, f.covers(i, ang, 2 * NEAR), point_line(p, f.a[i], f.b[i]) <= 2 * NEAR)


def gap(f, i, p):
    q = p - f.c[i]
    far = np.hypot(*q.T)
    near = np.minimum(np.hypot(*(p - f.a[i]).T), np.hypot(*(p - f.b[i]).T))
    ring = np.where(f.covers(i, np.arctan2(q[:, 1], q[:, 0]), 0.0), np.minimum(np.abs(far - f.r[i]), near), near)
    return np.where(f.arc[i], ring, point_line(p, f.a[i], f.b[i]))


def line_circle(f, i, k):
    a, d = f.a[i], f.b[i] - f.a[i]
    d = d / np.maximum(np.hypot(*d.T), 1e-300)[:, None]
    foot = a + d * (((f.c[k] - a) * d).sum(1))[:, None]
    h = np.hypot(*(foot - f.c[k]).T)
    r = f.r[k]
    may = h <= r + NEAR
    w = np.sqrt(np.maximum(r * r - h * h, 0.0))[:, None]
    return [(foot + d * w, may), (foot - d * w, may)]


def circle_circle(f, i, k):
    v = f.c[k] - f.c[i]
    d = np.hypot(*v.T)
    r, s = f.r[i], f.r[k]
    same = d <= 10 * NEAR
    if same.any():
        kind = np.abs(r[same] - s[same]) > 20 * NEAR
        if not kind.all():
            ii, kk = i[same][~kind], k[same][~kind]
            need(~f.whole[ii] & ~f.whole[kk])
            for one, two in ((ii, kk), (kk, ii)):
                half = f.from_[one] + f.sweep[one] / 2
                need(~f.covers(two, half, 0.0))
                for t, name in ((f.from_[one], f.s[one]), (f.from_[one] + f.sweep[one], f.e[one])):
                    need((name == f.s[two]) | (name == f.e[two]) | ~f.covers(two, t, NEAR))
    may = ~same & (d <= r + s + NEAR) & (d >= np.abs(r - s) - NEAR)
    dd = np.maximum(d, 1e-300)
    along = (d * d + r * r - s * s) / (2 * dd)
    w = np.sqrt(np.maximum(r * r - along * along, 0.0))
    u = v / dd[:, None]
    foot = f.c[i] + u * along[:, None]
    side = np.stack([-u[:, 1], u[:, 0]], 1) * w[:, None]
    return [(foot + side, may), (foot - side, may)]


def inside(f, edges, points):
    """Whether points lie inside the loop of these edges: inside the polygon of the chords, turned by every arc segment they lie in."""
    odd = np.zeros(len(points), bool)
    size = max(1, 4_000_000 // max(1, len(edges)))
    a, b = f.a[edges], f.b[edges]
    arcs = edges[f.arc[edges]]
    for at in range(0, len(points), size):
        p = points[at:at + size]
        px, py = p[:, None, 0], p[:, None, 1]
        over = (a[None, :, 1] > py) != (b[None, :, 1] > py)
        dy = b[None, :, 1] - a[None, :, 1]
        cut = a[None, :, 0] + (py - a[None, :, 1]) * (b[None, :, 0] - a[None, :, 0]) / np.where(dy == 0, 1.0, dy)
        hits = (over & (cut > px)).sum(1)
        if len(arcs):
            ca, cb, cc, cr, sw = f.a[arcs], f.b[arcs], f.c[arcs], f.r[arcs], f.sweep[arcs]
            within = np.hypot(px - cc[None, :, 0], py - cc[None, :, 1]) < cr[None]
            side = (cb[:, 0] - ca[:, 0])[None] * (py - ca[None, :, 1]) - (cb[:, 1] - ca[:, 1])[None] * (px - ca[None, :, 0])
            bulged = np.where(sw[None] > 0, side < 0, side > 0) | f.whole[arcs][None]
            hits += (within & bulged).sum(1)
        odd[at:at + size] = hits % 2 == 1
    return odd


def face_is_sound(face) -> None:
    f = Loops(face)
    count = f.wire.max() + 1
    # Every vertex of a loop is entered once and left once, and one walk goes through all of its edges.
    n = max(f.s.max(), f.e.max()) + 1
    need(np.bincount(f.s, minlength=n) == np.bincount(f.e, minlength=n))
    need(np.bincount(f.s, minlength=n) <= 1)
    follow = np.zeros(n, int)
    follow[f.s] = np.arange(len(f.s))
    after = follow[f.e].tolist()
    first = {}
    for i, w in enumerate(f.wire.tolist()):
        first.setdefault(w, i)
    lengths = np.bincount(f.wire)
    for w, start in first.items():
        at, steps = after[start], 1
        while at != start and steps <= lengths[w]:
            at, steps = after[at], steps + 1
        need(steps == lengths[w])
    need(np.where(f.arc, np.abs(f.sweep) * f.r + f.whole, np.hypot(*(f.b - f.a).T)) > NEAR)
    for i, k in pairs(f.low, f.high):
        n_, spot = shared(f, i, k)
        touch = n_ > 0
        if touch.any():
            need((leaving(f, i[touch], spot[touch]) * leaving(f, k[touch], spot[touch])).sum(1) < math.cos(FOLD))
        both = n_ > 1
        if both.any():
            ii, kk = i[both], k[both]
            far = np.where(np.hypot(*(spot[both] - f.a[ii]).T)[:, None] < NEAR, f.b[ii], f.a[ii])
            need((leaving(f, ii, far) * leaving(f, kk, far)).sum(1) < math.cos(FOLD))
        turned = f.arc[i] & ~f.arc[k]
        i, k = np.where(turned, k, i), np.where(turned, i, k)
        flat = ~f.arc[k]
        if flat.any():
            clear_lines(f, i[flat], k[flat], n_[flat], spot[flat])
        if (~flat).any():
            clear_curved(f, i[~flat], k[~flat], n_[~flat], spot[~flat])
    area = (f.a[:, 0] * f.b[:, 1] - f.b[:, 0] * f.a[:, 1]) / 2 + f.r**2 / 2 * (f.sweep - np.sin(f.sweep))
    for i, way in f.circles_forward.items():
        area[i] = way * math.pi * f.r[i] ** 2
    area = np.bincount(f.wire, weights=area)
    outer = np.nonzero(area > NEAR)[0]
    need(len(outer) == 1)
    need(np.delete(area, outer) < -NEAR * NEAR)
    if count == 1:
        return
    order = np.argsort(f.wire, kind="stable")
    cuts = np.split(order, np.cumsum(lengths)[:-1])
    start = np.array([first[w] for w in range(count)])
    holes = np.delete(np.arange(count), outer)
    need(inside(f, cuts[outer[0]], f.a[start[holes]]))
    low = np.stack([np.minimum.reduceat(f.low[order, x], np.r_[0, np.cumsum(lengths)[:-1]]) for x in (0, 1)], 1)
    high = np.stack([np.maximum.reduceat(f.high[order, x], np.r_[0, np.cumsum(lengths)[:-1]]) for x in (0, 1)], 1)
    for i, k in pairs(low[holes], high[holes]):
        for one, two in ((holes[i], holes[k]), (holes[k], holes[i])):
            held = ((low[one] >= low[two]) & (high[one] <= high[two])).all(1)
            for w, p in zip(two[held], f.a[start[one[held]]]):
                need(~inside(f, cuts[w], p[None]))


def shell_is_sound(shell) -> None:
    edges, faces = ShapeMap(), ShapeMap()
    fore, rear, group = {}, {}, []

    def root(i):
        while group[i] != i:
            group[i] = group[group[i]]
            i = group[i]
        return i

    for at, face in enumerate(kids(shell)):
        need(faces.Add(face) == at + 1)
        group.append(at)
        for edge in explore(face, TopAbs_EDGE):
            way = edge.Orientation()
            need(way in (TopAbs_FORWARD, TopAbs_REVERSED))
            i = edges.Add(edge)
            side = fore if way == TopAbs_FORWARD else rear
            need(i not in side)
            side[i] = at
            mate = (rear if side is fore else fore).get(i)
            if mate is not None:
                group[root(at)] = root(mate)
    need(fore.keys() == rear.keys())
    need(all(root(i) == root(0) for i in range(len(group))))


def prove(shape, many) -> None:
    """Raises Unsure unless the shape is a valid solid, or a bundle of them."""
    solids = [shape] if shape.ShapeType() == TopAbs_SOLID else list(kids(shape)) if shape.ShapeType() == TopAbs_COMPOUND else []
    need(bool(solids) and all(s.ShapeType() == TopAbs_SOLID for s in solids))
    for solid in solids:
        shells = list(kids(solid))
        need(len(shells) == 1 and shells[0].ShapeType() == TopAbs_SHELL)
        shell_is_sound(shells[0])
        volume = GProp_GProps()
        BRepGProp.VolumeProperties_s(solid, volume)
        need(volume.Mass() > 0)
    done, light, seen = ShapeMap(), [], ShapeMap()
    for face in explore(shape, TopAbs_FACE):
        if done.Contains(face):
            continue
        done.Add(face)
        if not any(face.IsPartner(m) for m in many):
            light.append(face)
            TopExp.MapShapes_s(face, TopAbs_EDGE, seen)
    for face in many:
        face_is_sound(face)
        own = ShapeMap()
        TopExp.MapShapes_s(face, TopAbs_EDGE, own)
        light += [own.FindKey(i) for i in range(1, own.Extent() + 1) if not seen.Contains(own.FindKey(i))]
    if light:
        need(BRepCheck_Analyzer(bundle(light)).IsValid())


def is_valid(shape) -> bool:
    for held, answer in _known:
        if held.IsPartner(shape):
            return answer
    faces = ShapeMap()
    TopExp.MapShapes_s(shape, TopAbs_FACE, faces)
    answer = None
    if faces.Extent() < 200_000:
        many = [f for f in (faces.FindKey(i) for i in range(1, faces.Extent() + 1)) if edge_count(f) > MANY]
        if many:
            try:
                prove(shape, [TopoDS.Face(f) for f in many])
                answer = True
            except (Unsure, RuntimeError, ValueError, FloatingPointError):
                answer = None
        heavy = bool(many)
    else:
        heavy = True
    if answer is None:
        answer = bool(BRepCheck_Analyzer(shape).IsValid())
    if heavy:
        _known.insert(0, (shape, answer))
        del _known[KEEP:]
    return answer


def chain(steps, closed: bool):
    """One wire from many edges, each given as start, end and curve (None for a line). Nothing when one does not begin where
    the one before it ends."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeVertex
    from OCP.TopoDS import TopoDS_Wire

    for i in range(0 if closed else 1, len(steps)):
        if steps[i - 1][1].Distance(steps[i][0]) > 1e-7:
            return None
    spots = [BRepBuilderAPI_MakeVertex(s[0]).Vertex() for s in steps]
    spots.append(spots[0] if closed else BRepBuilderAPI_MakeVertex(steps[-1][1]).Vertex())
    wire, builder = TopoDS_Wire(), BRep_Builder()
    builder.MakeWire(wire)
    for i, (_a, _b, curve) in enumerate(steps):
        made = BRepBuilderAPI_MakeEdge(spots[i], spots[i + 1]) if curve is None else BRepBuilderAPI_MakeEdge(curve, spots[i], spots[i + 1])
        if not made.IsDone():
            return None
        builder.Add(wire, made.Edge())
    wire.Closed(closed)
    return wire


def face_is_good(face) -> bool:
    """Whether a face with very many edges is proven to need no repair."""
    if edge_count(face) <= MANY:
        return False
    try:
        face_is_sound(TopoDS.Face(face))
        return face.Orientation() == TopAbs_FORWARD
    except (Unsure, RuntimeError, ValueError, FloatingPointError):
        return False


def turned(wire, loop, forward: bool):
    """The wire of a loop of vertices or a circle, running forward (against the clock) or backward."""
    if "circle" in loop:
        size = 1.0
    else:
        v = [(float(p[0]), float(p[1]), float(p[2]) if len(p) > 2 else 0.0) for p in loop["vertices"]]
        size = 0.0
        for (x, y, b), (x2, y2, _b) in zip(v, v[1:] + v[:1]):
            t = 4.0 * math.atan(b)
            chord = math.hypot(x2 - x, y2 - y)
            size += (x * y2 - x2 * y) / 2.0 + ((chord / 2.0 / math.sin(t / 2.0)) ** 2 / 2.0 * (t - math.sin(t)) if abs(b) > 1e-12 else 0.0)
    return wire if (size > 0) == forward else TopoDS.Wire(wire.Reversed())
