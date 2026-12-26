import math

from app.part.registry import PartError

SPOT = 1e-5
FLAT = 1e-6
FAR = "The change would make the solid run through itself. Move it less far, or in another direction."


def sub(a, b):
    return [a[i] - b[i] for i in range(3)]


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def unit(a):
    n = math.sqrt(dot(a, a))
    return [v / n for v in a] if n > 0 else [0.0, 0.0, 0.0]


def newell(pts):
    n = [0.0, 0.0, 0.0]
    for i, p in enumerate(pts):
        q = pts[(i + 1) % len(pts)]
        n[0] += (p[1] - q[1]) * (p[2] + q[2])
        n[1] += (p[2] - q[2]) * (p[0] + q[0])
        n[2] += (p[0] - q[0]) * (p[1] + q[1])
    return n


class Face:
    def __init__(self, src, loops, normal):
        self.src = src
        self.loops = loops
        self.normal = normal


class Solid:
    """A solid with flat faces and straight edges, as corners and loops of corners."""

    def __init__(self, points, faces):
        self.points = [list(p) for p in points]
        self.faces = faces

    @property
    def size(self):
        return max(max(p[k] for p in self.points) - min(p[k] for p in self.points) for k in range(3)) or 1.0

    def corner(self, p, reach=None):
        near = SPOT * max(1.0, self.size) if reach is None else reach
        best = min(range(len(self.points)), key=lambda i: math.dist(self.points[i], p))
        return best if math.dist(self.points[best], p) <= near else None

    def loop_points(self, loop):
        return [self.points[i] for i in loop]

    def volume(self):
        total = 0.0
        for f in self.faces:
            for loop in f.loops:
                a = self.points[loop[0]]
                for i in range(1, len(loop) - 1):
                    total += dot(a, cross(self.points[loop[i]], self.points[loop[i + 1]]))
        return total / 6.0

    def split_edge(self, p):
        """A corner in the middle of an edge, in both faces that meet there."""
        made = None
        near = SPOT * max(1.0, self.size)
        for f in self.faces:
            for loop in f.loops:
                for i in range(len(loop)):
                    a, b = self.points[loop[i]], self.points[loop[(i + 1) % len(loop)]]
                    way = sub(b, a)
                    size = math.sqrt(dot(way, way))
                    k = dot(sub(p, a), way) / (size * size)
                    if not near < k * size < size - near or math.dist([a[j] + way[j] * k for j in range(3)], p) > near:
                        continue
                    if made is None:
                        made = len(self.points)
                        self.points.append([a[j] + way[j] * k for j in range(3)])
                    loop.insert(i + 1, made)
                    break
        return made

    def crease(self, a, b, src=None):
        """Split the flat face that holds the line from a to b in two along it; gives the two corners."""
        ends = [self.corner(p) for p in (a, b)]
        ends = [self.split_edge(p) if e is None else e for e, p in zip(ends, (a, b))]
        if None in ends or ends[0] == ends[1]:
            raise PartError("The line must run across a flat face from edge to edge.")
        for f in self.faces:
            if src is not None and f.src != src:
                continue
            loop = f.loops[0]
            if ends[0] not in loop or ends[1] not in loop:
                continue
            i, j = sorted((loop.index(ends[0]), loop.index(ends[1])))
            if j - i == 1 or j - i == len(loop) - 1:
                return ends
            if not self.runs_inside(f, ends[0], ends[1]):
                continue
            one, two = loop[i:j + 1], loop[j:] + loop[:i + 1]
            holes = [[], []]
            flat = Flat(f.normal, self.points[loop[0]])
            for h in f.loops[1:]:
                holes[0 if inside(flat.uv(self.points[h[0]]), [flat.uv(self.points[v]) for v in one]) else 1].append(h)
            self.faces.remove(f)
            self.faces += [Face(f.src, [one] + holes[0], f.normal), Face(f.src, [two] + holes[1], f.normal)]
            return ends
        raise PartError("The line must run across a flat face from edge to edge.")

    def runs_inside(self, f, i, j) -> bool:
        flat = Flat(f.normal, self.points[f.loops[0][0]])
        a, b = flat.uv(self.points[i]), flat.uv(self.points[j])
        near = SPOT * max(1.0, self.size)
        mid = [(a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0]
        rings = [[flat.uv(self.points[v]) for v in loop] for loop in f.loops]
        if not inside(mid, rings[0]) or any(inside(mid, r) for r in rings[1:]):
            return False
        for loop, ring in zip(f.loops, rings):
            for k in range(len(loop)):
                u, v = loop[k], loop[(k + 1) % len(loop)]
                if {u, v} & {i, j}:
                    w = ring[(k + 1) % len(loop)] if u in (i, j) else ring[k]
                    if u in (i, j) and v in (i, j):
                        return False
                    if between(w, a, b, near):
                        return False
                    continue
                if meet(a, b, ring[k], ring[(k + 1) % len(loop)], near):
                    return False
        return True

    def lift(self, moves):
        """Give corners new places and fold the faces that no longer lie flat."""
        was = [list(p) for p in self.points]
        for i, p in moves.items():
            self.points[i] = list(p)
        near = FLAT * max(1.0, self.size)
        out = []
        for f in self.faces:
            if self.is_flat(f.loops, near):
                out.append(Face(f.src, f.loops, self.normal_of(f, was)))
                continue
            for loops in self.folded(f, moves, was, near):
                out.append(Face(f.src, loops, unit(newell(self.loop_points(loops[0])))))
        self.faces = out
        self.check(set(moves), near)

    def normal_of(self, f, was):
        return unit(newell(self.loop_points(f.loops[0])))

    def is_flat(self, loops, near) -> bool:
        n = newell(self.loop_points(loops[0]))
        size = math.sqrt(dot(n, n))
        if size < near * near:
            return False
        n = [v / size for v in n]
        c = self.points[loops[0][0]]
        return all(abs(dot(sub(self.points[v], c), n)) <= near for loop in loops for v in loop)

    def folded(self, f, moves, was, near) -> list:
        """The pieces of a face whose corners moved apart from the rest: first cut off what moved, else cut into triangles."""
        loop = f.loops[0]
        held = [v for v in loop if v not in moves]
        if any(v in moves for h in f.loops[1:] for v in h):
            raise PartError("An opening in the face would have to bend. Move the whole face instead.")
        if held and len(held) >= 3:
            start = next(i for i in range(len(loop)) if loop[i] not in moves)
            turned = loop[start:] + loop[:start]
            runs, rest = [], []
            for v in turned:
                if v in moves:
                    if not runs or runs[-1][-1] is None:
                        runs.append([rest[-1]])
                    runs[-1].append(v)
                else:
                    if runs and runs[-1][-1] is not None:
                        runs[-1] += [v, None]
                    rest.append(v)
            if runs and runs[-1][-1] is not None:
                runs[-1] += [rest[0], None]
            runs = [r[:-1] for r in runs]
            flat = Flat(f.normal, was[loop[0]])
            clear = all(self.clear_of(was, f, r[0], r[-1], flat) and r[0] != r[-1] for r in runs)
            if clear and self.is_flat([rest] + f.loops[1:], near):
                out = [[rest] + f.loops[1:]]
                for r in runs:
                    out += [[r]] if self.is_flat([r], near) else [[t] for t in self.triangles(r, f.normal, was)]
                return out
        if len(f.loops) > 1:
            raise PartError("A face with an opening would have to bend. Move the whole face instead.")
        if len(loop) == 4:
            return [[t] for t in self.triangles(loop, f.normal, was, [v for v in loop if v in moves])]
        return [[t] for t in self.triangles(loop, f.normal, was)]

    def clear_of(self, was, f, i, j, flat) -> bool:
        now, self.points = self.points, was
        try:
            return self.runs_inside(f, i, j)
        finally:
            self.points = now

    def triangles(self, loop, normal, was, tips=()) -> list:
        flat = Flat(normal, was[loop[0]])
        left = list(loop)
        out = []
        if len(left) == 4 and tips:
            k = left.index(tips[0])
            left = left[k - 1:] + left[:k - 1]
        while len(left) > 3:
            for i in range(len(left)):
                a, b, c = left[i - 1], left[i], left[(i + 1) % len(left)]
                if tips and len(left) == 4 and b not in tips:
                    continue
                pa, pb, pc = (flat.uv(was[v]) for v in (a, b, c))
                turn = (pb[0] - pa[0]) * (pc[1] - pa[1]) - (pb[1] - pa[1]) * (pc[0] - pa[0])
                if turn <= 1e-12 * max(1.0, math.dist(pa, pb) * math.dist(pb, pc)):
                    continue
                if any(inside(flat.uv(was[v]), [pa, pb, pc]) for v in left if v not in (a, b, c)):
                    continue
                out.append([a, b, c])
                left.pop(i)
                break
            else:
                raise PartError("The face cannot be folded there.")
        return out + [left]

    def check(self, moved, near) -> None:
        if self.volume() <= near ** 3:
            raise PartError(FAR)
        lines = {}
        for f in self.faces:
            for loop in f.loops:
                for i in range(len(loop)):
                    a, b = loop[i], loop[(i + 1) % len(loop)]
                    lines[(min(a, b), max(a, b))] = lines.get((min(a, b), max(a, b)), 0) + 1
                    if math.dist(self.points[a], self.points[b]) <= near:
                        raise PartError("Two corners would fall on the same place. Move it a little less or a little more.")
        touched = [f for f in self.faces if any(v in moved for loop in f.loops for v in loop)]
        fresh = [e for e in lines if e[0] in moved or e[1] in moved]
        for f in self.faces:
            pl = Flat(f.normal, self.points[f.loops[0][0]])
            rings = [[pl.uv(self.points[v]) for v in loop] for loop in f.loops]
            mine = {v for loop in f.loops for v in loop}
            for a, b in (lines if f in touched else fresh):
                if a in mine or b in mine:
                    if a in mine and b in mine:
                        continue
                if pierces(self.points[a], self.points[b], pl, rings, near, a in mine or b in mine):
                    raise PartError(FAR)
        for f in touched:
            pl = Flat(f.normal, self.points[f.loops[0][0]])
            sides = [(loop[i], loop[(i + 1) % len(loop)]) for loop in f.loops for i in range(len(loop))]
            for i, (a, b) in enumerate(sides):
                for c, d in sides[i + 1:]:
                    if not {a, b} & {c, d} and meet(*(pl.uv(self.points[v]) for v in (a, b, c, d)), near):
                        raise PartError(FAR)


class Flat:
    def __init__(self, n, origin):
        self.n = unit(n)
        ref = [1.0, 0.0, 0.0] if abs(self.n[0]) < 0.7 else [0.0, 1.0, 0.0]
        self.x = unit(cross(ref, self.n))
        self.y = cross(self.n, self.x)
        self.o = origin

    def uv(self, p):
        r = sub(p, self.o)
        return [dot(r, self.x), dot(r, self.y)]


def inside(p, ring) -> bool:
    hit = False
    for i in range(len(ring)):
        a, b = ring[i - 1], ring[i]
        if (a[1] > p[1]) != (b[1] > p[1]) and p[0] < (b[0] - a[0]) * (p[1] - a[1]) / (b[1] - a[1]) + a[0]:
            hit = not hit
    return hit


def between(p, a, b, near) -> bool:
    way = [b[0] - a[0], b[1] - a[1]]
    size = math.hypot(*way)
    k = ((p[0] - a[0]) * way[0] + (p[1] - a[1]) * way[1]) / size
    return near < k < size - near and abs((p[0] - a[0]) * way[1] - (p[1] - a[1]) * way[0]) / size <= near


def meet(a, b, c, d, near) -> bool:
    def side(p, q, r):
        size = math.dist(p, q) or 1.0
        return ((q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])) / size

    one, two, three, four = side(a, b, c), side(a, b, d), side(c, d, a), side(c, d, b)
    if max(abs(one), abs(two)) <= near:
        return between(c, a, b, near) or between(d, a, b, near) or between(a, c, d, near) or between(b, c, d, near)
    return one * two <= near * near and three * four <= near * near and min(abs(one), abs(two)) + max(abs(one), abs(two)) > near and not (one * two > 0 or three * four > 0)


def pierces(a, b, pl, rings, near, joined) -> bool:
    da, db = dot(sub(a, pl.o), pl.n), dot(sub(b, pl.o), pl.n)
    if joined:
        far, d = (a, da) if abs(da) > abs(db) else (b, db)
        if abs(d) > near:
            return False
        q = [(x + y) / 2.0 for x, y in zip(a, b)]
    else:
        if abs(da) <= near and abs(db) <= near or da * db > 0 and min(abs(da), abs(db)) > near:
            return False
        k = da / (da - db)
        if not -1e-9 <= k <= 1 + 1e-9:
            return False
        q = [a[i] + (b[i] - a[i]) * k for i in range(3)]
    p = pl.uv(q)
    if not inside(p, rings[0]) or any(inside(p, r) for r in rings[1:]):
        return False
    return all(away(p, ring[i - 1], ring[i]) > near * 10 for ring in rings for i in range(len(ring)))


def away(p, a, b) -> float:
    way = [b[0] - a[0], b[1] - a[1]]
    size = way[0] ** 2 + way[1] ** 2
    k = max(0.0, min(1.0, ((p[0] - a[0]) * way[0] + (p[1] - a[1]) * way[1]) / size)) if size else 0.0
    return math.hypot(p[0] - a[0] - way[0] * k, p[1] - a[1] - way[1] * k)


def read(edges, adjacency, sigs) -> Solid:
    """A body as the kernel describes it: edge and face signatures and which faces meet at an edge."""
    points = []

    def corner(p):
        for i, q in enumerate(points):
            if math.dist(p, q) <= SPOT:
                return i
        points.append(list(p))
        return len(points) - 1

    sides = {}
    for i, s in edges.items():
        if s.get("k") != 0 or not s.get("n"):
            raise PartError("Edges and corners can be moved on bodies with flat faces and straight edges. This body has a round one.")
        half = [v * s["l"] / 2.0 for v in s["n"]]
        a, b = (corner([s["c"][k] + e * half[k] for k in range(3)]) for e in (-1, 1))
        for f in set(adjacency[int(i)]):
            sides.setdefault(f, []).append((a, b))
    faces = []
    for f, s in sigs.items():
        f = int(f)
        if s.get("k") != 0:
            raise PartError("Edges and corners can be moved on bodies with flat faces and straight edges. This body has a round one.")
        loops = rings_of(sides.get(f, []))
        flat = Flat(s["n"], points[loops[0][0]])
        areas = [area([flat.uv(points[v]) for v in loop]) for loop in loops]
        outer = max(range(len(loops)), key=lambda i: abs(areas[i]))
        made = [loops[i] if (areas[i] > 0) == (i == outer) else loops[i][::-1] for i in range(len(loops))]
        faces.append(Face(f, [made[outer]] + [r for i, r in enumerate(made) if i != outer], unit(s["n"])))
    return Solid(points, faces)


def area(ring) -> float:
    return sum(ring[i - 1][0] * ring[i][1] - ring[i][0] * ring[i - 1][1] for i in range(len(ring))) / 2.0


def rings_of(sides) -> list:
    left = list(sides)
    out = []
    while left:
        a, b = left.pop(0)
        ring = [a, b]
        while ring[-1] != ring[0]:
            k = next((i for i, s in enumerate(left) if ring[-1] in s), None)
            if k is None:
                raise PartError("The outline of a face is not closed.")
            s = left.pop(k)
            ring.append(s[1] if s[0] == ring[-1] else s[0])
        out.append(ring[:-1])
    if not out:
        raise PartError("The outline of a face is not closed.")
    return out
