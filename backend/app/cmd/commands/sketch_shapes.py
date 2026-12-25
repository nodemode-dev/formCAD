import math

from app.cmd import jig
from app.cmd.context import CommandError
from app.cmd.registry import command, executes
from app.doc import geom
from app.doc.entities import LwPolyline

SMALL = "The shape has no area."


def ring(points, bulges=None):
    return LwPolyline.from_points([[p[0], p[1]] for p in points], closed=True, bulges=bulges)


def three_points(a, b, c):
    """The rectangle on the side a-b that reaches as far as c."""
    ln = geom.dist(a, b)
    if ln < geom.EPS:
        return None
    n = [-(b[1] - a[1]) / ln, (b[0] - a[0]) / ln]
    d = (c[0] - a[0]) * n[0] + (c[1] - a[1]) * n[1]
    if abs(d) < geom.EPS:
        return None
    return [a, b, [b[0] + n[0] * d, b[1] + n[1] * d], [a[0] + n[0] * d, a[1] + n[1] * d]]


def slot_points(a, b, r):
    """The straight slot around the two arc centres."""
    ln = geom.dist(a, b)
    if ln < geom.EPS or not r > geom.EPS:
        return None
    n = [-(b[1] - a[1]) / ln * r, (b[0] - a[0]) / ln * r]
    return [[a[0] - n[0], a[1] - n[1]], [b[0] - n[0], b[1] - n[1]], [b[0] + n[0], b[1] + n[1]], [a[0] + n[0], a[1] + n[1]]]


def off_line(a, b, p):
    ln = geom.dist(a, b) or 1.0
    return abs((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])) / ln


def add(ctx, pts, bulges=None):
    if pts is None:
        raise CommandError(SMALL)
    return ctx.add(ring(pts, bulges))


def shown(pts, bulges, a, b):
    return [jig.poly([{"p": p[:2], "bulge": k, "sw": 0.0, "ew": 0.0} for p, k in zip(pts, bulges)], True)] if pts else jig.rubber(a, b)


SLOT = [0.0, 1.0, 0.0, 1.0]
FLAT = [0.0] * 4


@command("rectang.3p", aliases=("rect3p",), group="draw", label="Rectangle by 3 Points", description="Rectangle at any angle: two corners of a side, then the width.", menu="Draw > Rectangle by 3 Points")
def rect3p(ctx):
    a = yield ctx.point("Specify first corner point")
    if a.kind != "point":
        return
    b = yield ctx.point("Specify the other end of the side", base=a.value, jig=lambda p: jig.rubber(a.value, p))
    if b.kind != "point":
        return
    while True:
        c = yield ctx.point("Specify a point on the opposite side", base=b.value, jig=lambda p: shown(three_points(a.value, b.value, p), FLAT, b.value, p))
        if c.kind != "point":
            return
        pts = three_points(a.value, b.value, c.value)
        if pts is None:
            ctx.say(SMALL)
            continue
        add(ctx, pts)
        return


@executes("rectang.3p")
def rect3p_exec(ctx, args):
    pts = [geom.as_pt(p) for p in args.get("points", [])]
    if len(pts) != 3:
        raise CommandError("Give three points.")
    return {"handle": add(ctx, three_points(*pts))}


@command("slot", group="draw", label="Slot", description="Straight slot with round ends: the two arc centres, then the radius.", menu="Draw > Slot")
def slot(ctx):
    a = yield ctx.point("Specify the first arc centre", ["Middle"])
    middle = a.kind == "keyword"
    if middle:
        a = yield ctx.point("Specify the middle of the slot")
    if a.kind != "point":
        return
    b = yield ctx.point("Specify the second arc centre" if not middle else "Specify an arc centre", base=a.value, jig=lambda p: jig.rubber(a.value, p))
    if b.kind != "point":
        return
    first = [2 * a.value[k] - b.value[k] for k in (0, 1)] + [0.0] if middle else a.value
    while True:
        r = yield ctx.distance("Specify the end radius", base=b.value, positive=True, jig=lambda p: shown(slot_points(first, b.value, off_line(first, b.value, p)), SLOT, b.value, p))
        if r.kind not in ("number", "point"):
            return
        pts = slot_points(first, b.value, r.value if r.kind == "number" else off_line(first, b.value, r.value))
        if pts is None:
            ctx.say(SMALL)
            continue
        add(ctx, pts, SLOT)
        return


@executes("slot")
def slot_exec(ctx, args):
    try:
        a, b, r = geom.as_pt(args["start"]), geom.as_pt(args["end"]), float(args.get("radius") or float(args.get("width") or 0.0) / 2.0)
    except KeyError:
        raise CommandError("Give start and end, the two arc centres, and radius or width.")
    pts = slot_points(a, b, r)
    if pts is None or not math.isfinite(r):
        raise CommandError(SMALL)
    return {"handle": add(ctx, pts, SLOT)}
