"""The relations a sketch tool means: what is drawn level stays level, what is drawn joined stays joined."""

import math

from app.param import adapt, infer, ops
from app.param import store as S

MOST_NEW = 300
MOST_SEGMENTS = 64
MOST_OTHERS = 4000
SAME = 2e-10
ANGLE = 1e-9


class Piece:
    __slots__ = ("h", "part", "kind", "a", "b", "c", "r", "a0", "a1", "ends", "box")

    def __init__(self, h, part, kind):
        self.h, self.part, self.kind = h, part, kind
        self.a = self.b = self.c = None
        self.r = self.a0 = self.a1 = 0.0
        self.ends = ()

    def ref(self):
        return [self.h, self.part]

    def seal(self):
        if self.kind == "line":
            self.box = (min(self.a[0], self.b[0]), min(self.a[1], self.b[1]), max(self.a[0], self.b[0]), max(self.a[1], self.b[1]))
        else:
            self.box = (self.c[0] - self.r, self.c[1] - self.r, self.c[0] + self.r, self.c[1] + self.r)
        return self

    def way(self, at):
        """The direction of travel at one of the ends, along the curve."""
        if self.kind == "line":
            return unit(self.a, self.b)
        u = unit(self.c, self.a if at == 0 else self.b)
        return [-u[1], u[0]]


def unit(p, q):
    dx, dy = q[0] - p[0], q[1] - p[1]
    n = math.hypot(dx, dy) or 1.0
    return [dx / n, dy / n]


def close(p, q, tol) -> bool:
    return abs(p[0] - q[0]) <= tol and abs(p[1] - q[1]) <= tol


def round_piece(h, part, kind, c, r, a0=0.0, a1=0.0, names=()):
    p = Piece(h, part, kind)
    p.c, p.r, p.a0, p.a1 = [c[0], c[1]], r, a0, a1
    if kind == "arc":
        p.a = [c[0] + r * math.cos(a0), c[1] + r * math.sin(a0)]
        p.b = [c[0] + r * math.cos(a1), c[1] + r * math.sin(a1)]
        p.ends = names
    return p.seal()


def pieces(ent) -> list:
    h = ent.handle
    if ent.kind == "line":
        p = Piece(h, "whole", "line")
        p.a, p.b, p.ends = list(ent.start[:2]), list(ent.end[:2]), ("start", "end")
        return [p.seal()]
    if ent.kind == "circle":
        return [round_piece(h, "whole", "circle", ent.center, ent.radius)]
    if ent.kind == "arc":
        return [round_piece(h, "whole", "arc", ent.center, ent.radius, ent.start_angle, ent.end_angle, ("start", "end"))]
    if ent.kind != "lwpolyline":
        return []
    n = len(ent.vertices)
    count = n if ent.closed and n >= 3 else n - 1
    out = []
    for i in range(count if count <= MOST_SEGMENTS else 0):
        a, b = ent.vertices[i]["p"], ent.vertices[(i + 1) % n]["p"]
        names = ("v%d" % i, "v%d" % ((i + 1) % n))
        arc = adapt.seg_arc(a, b, ent.vertices[i].get("bulge"))
        if arc is not None:
            out.append(round_piece(h, "s%d" % i, "arc", arc[0], arc[1], arc[2], arc[3], names if arc[4] else names[::-1]))
            continue
        p = Piece(h, "s%d" % i, "line")
        p.a, p.b, p.ends = list(a[:2]), list(b[:2]), names
        out.append(p.seal())
    return out


def anchors(ent) -> list:
    """Every named point of an object that another one can be joined to: (part, point, is an end)."""
    return [(n, [p[0], p[1]], end) for n, p, end in named(ent)]


def named(ent) -> list:
    if ent.kind in ("line", "spline", "point"):
        return [(n, p, True) for n, p in infer.end_points(ent)]
    if ent.kind == "arc":
        return [(n, p, True) for n, p in infer.end_points(ent)] + [("center", ent.center, False)]
    if ent.kind in ("circle", "ellipse"):
        return [("center", ent.center, False)]
    if ent.kind == "lwpolyline" and len(ent.vertices) <= MOST_SEGMENTS:
        out = [("v%d" % i, v["p"], True) for i, v in enumerate(ent.vertices)]
        return out + [("c%s" % p.part[1:], p.c, False) for p in pieces(ent) if p.kind == "arc"]
    return []


def is_regular(ps) -> bool:
    n = len(ps)
    if n < 3 or any(p.kind != "line" for p in ps):
        return False
    c = [sum(p.a[0] for p in ps) / n, sum(p.a[1] for p in ps) / n]
    r = [math.dist(p.a, c) for p in ps]
    s = [math.dist(p.a, p.b) for p in ps]
    return min(s) > 0 and max(r) - min(r) <= 1e-9 * max(r) and max(s) - min(s) <= 1e-9 * max(r)


def level(p):
    u = unit(p.a, p.b)
    return "horizontal" if abs(u[1]) <= ANGLE else "vertical" if abs(u[0]) <= ANGLE else ""


def meet(p, q, at_p, at_q):
    """The relation of two pieces that share an end: tangent, a right angle, or none."""
    u, v = p.way(at_p), q.way(at_q)
    if p.kind == q.kind == "line":
        return "perpendicular" if abs(u[0] * v[0] + u[1] * v[1]) <= ANGLE and not (level(p) and level(q)) else ""
    return "tangent" if abs(u[0] * v[1] - u[1] * v[0]) <= 1e-8 else ""


def shape(ps, closed, label) -> list:
    """The relations inside one polyline: rectangle, slot, polygon, rounded shape, free chain."""
    out = []
    n = len(ps)
    if closed and is_regular(ps) and (n != 4 or label.startswith("POLYGON")):
        out.append(("regular", [[ps[0].h, "ring"]]))
        flat = next((p for p in ps if level(p)), None)
        return out + ([(level(flat), [flat.ref()])] if flat else [])
    for p in ps:
        if p.kind == "line" and level(p):
            out.append((level(p), [p.ref()]))
    pairs = [(ps[i], ps[(i + 1) % n]) for i in range(n if closed else n - 1)]
    for p, q in pairs:
        at_p = next((k for k in (0, 1) if p.ends[k] in q.ends), None)
        if at_p is None:
            continue
        kind = meet(p, q, at_p, q.ends.index(p.ends[at_p]))
        if kind:
            out.append((kind, [p.ref(), q.ref()]))
    arcs = [p for p in ps if p.kind == "arc"]
    for p, q in zip(arcs, arcs[1:]):
        if abs(p.r - q.r) <= 1e-9 * max(p.r, q.r):
            out.append(("equal", [p.ref(), q.ref()]))
    return out


def grid(points, tol):
    cell = max(tol * 4.0, 1e-12)
    table = {}
    for row in points:
        table.setdefault((math.floor(row[2][0] / cell), math.floor(row[2][1] / cell)), []).append(row)
    return table, cell


def near(table, cell, p, tol):
    i, j = math.floor(p[0] / cell), math.floor(p[1] / cell)
    return [r for x in (i - 1, i, i + 1) for y in (j - 1, j, j + 1) for r in table.get((x, y), ()) if close(r[2], p, tol)]


def on_piece(p, q, tol) -> str:
    """Where a point lies on a piece: '' beside it or on its end, 'midpoint' or 'on'."""
    if not (q.box[0] - tol <= p[0] <= q.box[2] + tol and q.box[1] - tol <= p[1] <= q.box[3] + tol):
        return ""
    if q.kind == "line":
        u = unit(q.a, q.b)
        ln = math.dist(q.a, q.b)
        t = (p[0] - q.a[0]) * u[0] + (p[1] - q.a[1]) * u[1]
        if abs(u[0] * (p[1] - q.a[1]) - u[1] * (p[0] - q.a[0])) > tol or t <= tol or t >= ln - tol:
            return ""
        return "midpoint" if abs(t - ln / 2.0) <= tol else "on"
    if abs(math.dist(p, q.c) - q.r) > tol:
        return ""
    if q.kind == "arc":
        if close(p, q.a, tol) or close(p, q.b, tol) or (math.atan2(p[1] - q.c[1], p[0] - q.c[0]) - q.a0) % math.tau > (q.a1 - q.a0) % math.tau:
            return ""
    return "on"


def joined(d, new, ents, mine, theirs, tol) -> list:
    """The relations of the new objects with each other and with what was there."""
    out = []
    rows = [(e.handle, part, p, end) for e in ents for part, p, end in anchors(e)]
    table, cell = grid(rows, tol)
    order = {e.handle: i for i, e in enumerate(ents)}
    done = set()
    for h, part, p, end in rows:
        if h not in new:
            continue
        spot = sorted((r for r in near(table, cell, p, tol) if r[0] != h), key=lambda r: (r[0] in new, order[r[0]]))
        for r in spot[:1] if spot and spot[0][0] not in new else spot:
            if not end and not r[3] and d.get(h).kind != "ellipse" and d.get(r[0]).kind != "ellipse" and part == "center" and r[1] == "center":
                kind, refs = "concentric", [[r[0], "whole"], [h, "whole"]]
            else:
                kind, refs = "coincident", [[r[0], r[1]], [h, part]]
            key = (kind, frozenset((r[0], h)), frozenset((r[1], part)))
            if key not in done:
                done.add(key)
                out.append((kind, refs))
            if r[0] in new:
                break
        if spot:
            continue
        for q in mine + theirs:
            if q.h == h:
                continue
            where = on_piece(p, q, tol)
            if where and (end or where == "midpoint"):
                out.append(("midpoint" if where == "midpoint" else "coincident", [[h, part], q.ref()]))
                break
    return out


def contacts(mine, theirs, tol) -> list:
    """Tangencies and right angles where a new piece meets another one."""
    out = []
    for i, p in enumerate(mine):
        for q in [m for m in mine[i + 1:] if m.h != p.h] + theirs:
            if p.box[0] > q.box[2] + tol or q.box[0] > p.box[2] + tol or p.box[1] > q.box[3] + tol or q.box[1] > p.box[3] + tol:
                continue
            kind = ""
            for a, pa in ((0, p.a), (1, p.b)):
                for b, qb in ((0, q.a), (1, q.b)):
                    if pa is not None and qb is not None and "circle" not in (p.kind, q.kind) and close(pa, qb, tol):
                        kind = kind or meet(p, q, a, b)
            if not kind:
                kind = touch(p, q, tol)
            if kind:
                out.append((kind, [p.ref(), q.ref()]))
    return out


def touch(p, q, tol) -> str:
    """A curve that touches another between their ends, or a line that stands on one at a right angle."""
    if p.kind == q.kind == "line":
        u, v = unit(p.a, p.b), unit(q.a, q.b)
        if abs(u[0] * v[0] + u[1] * v[1]) > ANGLE or level(p) and level(q):
            return ""
        return "perpendicular" if any(on_piece(x, q, tol) for x in (p.a, p.b)) or any(on_piece(x, p, tol) for x in (q.a, q.b)) else ""
    if q.kind == "line":
        p, q = q, p
    if p.kind == "line":
        u = unit(p.a, p.b)
        off = u[0] * (q.c[1] - p.a[1]) - u[1] * (q.c[0] - p.a[0])
        at = [q.c[0] + u[1] * off, q.c[1] - u[0] * off]
        t = (at[0] - p.a[0]) * u[0] + (at[1] - p.a[1]) * u[1]
        if abs(abs(off) - q.r) > tol or not -tol <= t <= math.dist(p.a, p.b) + tol:
            return ""
        return "tangent" if q.kind == "circle" or on_arc(at, q) else ""
    gap = math.dist(p.c, q.c)
    if gap <= tol or min(abs(gap - p.r - q.r), abs(gap - abs(p.r - q.r))) > tol:
        return ""
    u = unit(p.c, q.c)
    s = 1.0 if abs(gap - p.r - q.r) <= tol or p.r > q.r else -1.0
    at = [p.c[0] + s * p.r * u[0], p.c[1] + s * p.r * u[1]]
    return "tangent" if all(k.kind == "circle" or on_arc(at, k) for k in (p, q)) else ""


def on_arc(p, q) -> bool:
    a = (math.atan2(p[1] - q.c[1], p[0] - q.c[0]) - q.a0) % math.tau
    return a <= (q.a1 - q.a0) % math.tau + 1e-9 or a >= math.tau - 1e-9


def at_origin(d, ents, tol) -> list:
    space = {r["id"] for r in S.constraints(d) if r["kind"] == "fix" for h, p in r["refs"] if d.get(int(h)) is not None and d.get(int(h)).owner == ents[0].owner}
    if space:
        return []
    for e in ents:
        for part, p, _end in anchors(e):
            if close(p, (0.0, 0.0), tol):
                return [("fix", [[e.handle, part]])]
    for e in ents:
        if e.kind == "lwpolyline" and e.closed and 3 <= len(e.vertices) <= MOST_SEGMENTS:
            n = len(e.vertices)
            if close([sum(v["p"][k] for v in e.vertices) / n for k in (0, 1)], (0.0, 0.0), tol * 4):
                return [("fix", [[e.handle, "center"]])]
    return []


def found(d, handles, label="", origin=True) -> list:
    ents = [e for e in (d.get(h) for h in handles) if e is not None and adapt.constrainable(e)]
    if not ents or len(ents) > MOST_NEW:
        return []
    new = {e.handle for e in ents}
    others = [e for e in d.entities(ents[0].owner) if e.handle not in new and adapt.constrainable(e)]
    if len(others) > MOST_OTHERS:
        others = []
    boxes = [b for b in (e.bounds() for e in ents) if b]
    scale = max([1.0] + [abs(v) for b in boxes for v in b])
    tol = SAME * scale
    room = [min(b[0] for b in boxes) - tol, min(b[1] for b in boxes) - tol, max(b[2] for b in boxes) + tol, max(b[3] for b in boxes) + tol]
    others = [e for e in others if (lambda b: b and b[0] <= room[2] and b[2] >= room[0] and b[1] <= room[3] and b[3] >= room[1])(e.bounds())]
    mine = [p for e in ents for p in pieces(e)]
    theirs = [p for e in others for p in pieces(e)]
    out = joined(d, new, others + ents, mine, theirs, tol)
    for e in ents:
        own = [p for p in mine if p.h == e.handle]
        if e.kind == "lwpolyline":
            out += shape(own, bool(e.closed) and len(e.vertices) >= 3, label)
        elif e.kind == "line" and own and level(own[0]):
            out.append((level(own[0]), [[e.handle, "whole"]]))
    out += contacts(mine, theirs, tol)
    if origin:
        out += at_origin(d, ents, tol)
    rank = {k: i for i, k in enumerate(("fix",) + infer.PRIORITY)}
    seen = infer.existing_keys(d)
    out = [r for r in out if (r[0], tuple(sorted((int(a), str(b)) for a, b in r[1]))) not in seen]
    out.sort(key=lambda r: rank.get(r[0], -1))
    return out


def relate(d, handles, label="", origin=True) -> int:
    """Give new sketch objects the relations they were drawn with. Returns how many were added."""
    rows = found(d, handles, label, origin)
    count = 0
    half = []
    parts = [rows] if rows else []
    while parts:
        part = parts.pop()
        made = ops.add_relations(d, part, auto=True, half=half)
        if made is None:
            if len(part) > 1:
                k = len(part) // 2
                parts += [part[k:], part[:k]]
            continue
        count += len(made)
    for refs in half:
        for kind in ("horizontal", "vertical"):
            made = ops.add_relations(d, [(kind, refs)], auto=True)
            if made:
                count += 1
                break
    return count
