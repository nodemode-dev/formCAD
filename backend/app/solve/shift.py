"""Ways to give a size its new value that leave the lengths of everything else alone."""

import math

NEAR = 1e-7
SETTLED = 1e-6


def spots(sk, e) -> list:
    """Every point of an object: (x, y)."""
    x, o = sk._x, e.off
    if e.kind == "line":
        return [(x[o], x[o + 1]), (x[o + 2], x[o + 3])]
    if e.kind == "arc":
        c, r = (x[o], x[o + 1]), x[o + 2]
        return [c] + [(c[0] + r * math.cos(a), c[1] + r * math.sin(a)) for a in x[o + 3:o + 5]]
    if e.kind in ("point", "circle", "ellipse"):
        return [(x[o], x[o + 1])]
    return [(x[i], x[i + 1]) for i in range(o, o + e.n - 1, 2)]


def axis(sk, kind, refs):
    """The two places a distance runs between and its direction, taken from the present values."""
    ends = []
    for eid, part in refs:
        e = sk.ents[eid]
        pts = spots(sk, e)
        if part == "whole" and e.kind == "line":
            ends.append(("line", pts))
        elif part == "whole" and e.kind in ("point", "circle", "arc") or part == "center":
            ends.append(("spot", pts[0]))
        elif e.kind == "line" and part in ("start", "end"):
            ends.append(("spot", pts[part == "end"]))
        elif e.kind == "arc" and part in ("start", "end"):
            ends.append(("spot", pts[1 + (part == "end")]))
        else:
            return None
    if len(ends) == 1:
        if ends[0][0] != "line":
            return None
        ends = [("spot", ends[0][1][0]), ("spot", ends[0][1][1])]
    if len(ends) != 2:
        return None
    if ends[0][0] == "line" and ends[1][0] == "line":
        ends[1] = ("spot", ends[1][1][0])
    if ends[1][0] == "line":
        ends.reverse()
    b = ends[1][1]
    if ends[0][0] == "line":
        p, q = ends[0][1]
        n = math.hypot(q[0] - p[0], q[1] - p[1])
        if n <= 0.0:
            return None
        t = ((b[0] - p[0]) * (q[0] - p[0]) + (b[1] - p[1]) * (q[1] - p[1])) / (n * n)
        a = (p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1]))
    else:
        a = ends[0][1]
    if kind in ("hdistance", "vdistance"):
        k = 0 if kind == "hdistance" else 1
        u = [0.0, 0.0]
        u[k] = 1.0 if b[k] >= a[k] else -1.0
        return a, b, u
    n = math.hypot(b[0] - a[0], b[1] - a[1])
    return (a, b, ((b[0] - a[0]) / n, (b[1] - a[1]) / n)) if n > 0.0 else None


def ties(sk, goals) -> list:
    """The pairs of points that other sizes hold apart."""
    asked = [refs for _kind, refs, _value in goals]
    out = []
    for c in sk.cons.values():
        if c.kind == "distance" and c.refs not in asked:
            got = axis(sk, c.kind, c.refs)
            if got is not None:
                out.append((c.refs, got[0], got[1]))
    return out


def turned(sk, before) -> bool:
    """Whether a size now points the other way, as when a cut corner lands on the wrong side of its corner."""
    for refs, a, b in before:
        got = axis(sk, "distance", refs)
        if got is None or (got[1][0] - got[0][0]) * (b[0] - a[0]) + (got[1][1] - got[0][1]) * (b[1] - a[1]) <= 0.0:
            return True
    return False


def push(sk, kind, refs, value, back, pairs=()) -> bool:
    """Move all that lies beyond the far end (or before the near end) along with it, and with `pairs` what other sizes tie to it."""
    got = axis(sk, kind, refs) if kind in ("distance", "hdistance", "vdistance") else None
    if got is None:
        return False
    a, b, u = got
    have = (b[0] - a[0]) * u[0] + (b[1] - a[1]) * u[1]
    by = value - have
    if back:
        a, u = b, (-u[0], -u[1])
    tol = NEAR * max(1.0, abs(have))
    held = {eid: spots(sk, e) for eid, e in sk.ents.items()}
    key = lambda p: (round(p[0] / tol / 4.0), round(p[1] / tol / 4.0))
    beyond = lambda p: (p[0] - a[0]) * u[0] + (p[1] - a[1]) * u[1] >= have - tol
    gone = {key(p) for pts in held.values() for p in pts if beyond(p)}
    groups = [pts for eid, pts in held.items() if sk.ents[eid].kind == "arc"] + [[p, q] for _refs, p, q in pairs]
    grew = True
    while grew:
        grew = False
        for pts in groups:
            keys = {key(p) for p in pts}
            if keys & gone and not keys <= gone:
                gone |= keys
                grew = True
    dx, dy = u[0] * by, u[1] * by
    for eid, pts in held.items():
        e = sk.ents[eid]
        rows = pts[:1] if e.kind == "arc" else pts
        for k, p in enumerate(rows):
            if key(p) in gone:
                sk._x[e.off + 2 * k] += dx
                sk._x[e.off + 2 * k + 1] += dy
    return True


def strain(sk, was) -> float:
    """How many lengths and radii differ from what they were, and by how much: one long change counts less than many short ones."""
    x = sk._x
    total = 0.0
    for e in sk.ents.values():
        o = e.off
        if e.kind == "line":
            now, old = math.hypot(x[o + 2] - x[o], x[o + 3] - x[o + 1]), math.hypot(was[o + 2] - was[o], was[o + 3] - was[o + 1])
        elif e.kind in ("circle", "arc"):
            now, old = x[o + 2], was[o + 2]
        else:
            continue
        if now > 0.0 and old > 0.0:
            total += math.sqrt(abs(math.log(now / old)))
    return total


def settle(sk, goals, start):
    """Solve for new sizes, given as (kind, references, value), with the shape that keeps the most lengths. Returns the values, or None when none is sound."""
    best = None
    sk._x = list(start)
    before = ties(sk, goals)
    for way, pairs in ((None, ()), (False, ()), (True, ()), (False, before), (True, before)):
        if pairs and best is not None:
            break
        sk._x = list(start)
        if way is not None and not any([push(sk, kind, refs, value, way, pairs) for kind, refs, value in goals]):
            break
        if not sk.solve(analyse=False).ok or not sk.sound(start, every=True) or turned(sk, before):
            continue
        cost = strain(sk, start)
        if best is None or cost < best[0] - SETTLED * max(1.0, best[0]):
            best = (cost, list(sk._x))
    sk._x = list(start) if best is None else best[1]
    return None if best is None else best[1]
