import math

from app.cam import geom, limits
from app.cam import toolpath as T
from app.cam.limits import CamError
from app.cam.ops import common
from app.cam.registry import Field, OpType, register


def _cut_rings(ctx, pen, rings, z, f, climb_ccw=None):
    for ring in rings:
        ctx.check()
        pts = list(ring)
        if climb_ccw is not None and geom.is_ccw(pts) != climb_ccw:
            pts = geom.reverse(pts)
        pts = pts + [pts[0]] if math.dist(pts[0], pts[-1]) > 1e-9 else pts
        pen.over(pts[0][0], pts[0][1])
        pen.feed(pts[0][0], pts[0][1], z, f["vf_plunge"], "plunge")
        common.cut_polyline(pen, pts, z, f["vf_cut"])
        pen.rapid(pen.pos[0], pen.pos[1], ctx.h.retract, k="retract")


def gen_chamfer(ctx):
    p = ctx.p
    t = ctx.tool
    h = ctx.h
    region = ctx.region()
    half = math.radians(t.tip_angle / 2.0)
    tip_r = float(t.rec.get("tip_diameter") or 0.0) / 2.0
    w = p["width"]
    clear = p["tip_clearance"]
    dz = w / math.tan(half) + clear
    off = tip_r + clear * math.tan(half)
    if tip_r + dz * math.tan(half) > t.radius + 1e-9:
        raise CamError("A %.3g mm chamfer needs a cutter wider than %.3g mm." % (w, 2.0 * t.radius))
    side = p["side"]
    rings = geom.offset(region.rings, off if side == "outside" else -off)
    if not rings:
        raise CamError("The offset removed the whole outline.")
    limits.need(geom.vertex_count(rings), "region_vertices", "Chamfer path")
    f = ctx.feed_for(w, w)
    moves = common.start_moves(ctx, f)
    pen = common.Pen(ctx, moves)
    want = (p["direction"] == "climb") == (side == "outside")
    _cut_rings(ctx, pen, rings, h.top - dz, f, want)
    pen.finish()
    ctx.meta = {"width": w, "tool_depth": dz, "offset": off, "rings": len(rings)}
    return T.Toolpath(moves, ctx.meta)


def gen_engrave(ctx):
    p = ctx.p
    t = ctx.tool
    h = ctx.h
    region = ctx.region()
    rings = region.rings
    if not rings:
        raise CamError("Nothing to engrave.")
    limits.need(geom.vertex_count(rings), "region_vertices", "Engraving path")
    zs = common.levels(h.top, h.top - p["depth"], p["stepdown"] if p["stepdown"] is not None else p["depth"])
    limits.need(len(zs) * len(rings), "passes", "Engraving passes")
    f = ctx.feed_for(0.0, p["depth"])
    moves = common.start_moves(ctx, f)
    pen = common.Pen(ctx, moves)
    for z in zs:
        _cut_rings(ctx, pen, rings, z, f)
    pen.finish()
    width = 2.0 * (float(t.rec.get("tip_diameter") or 0.0) / 2.0 + p["depth"] * math.tan(math.radians(t.tip_angle / 2.0))) if t.kind in ("engraver", "chamfer") else t.diameter
    ctx.meta = {"depth": p["depth"], "passes": len(zs), "line_width": width, "rings": len(rings)}
    return T.Toolpath(moves, ctx.meta)


register(OpType(
    kind="chamfer", label="Chamfer edges", group="2d", generate=gen_chamfer, tool_kinds=("chamfer", "engraver"), geometry=("polygons", "rect", "entities", "section"),
    description="Break the top edges of an outline with a chamfer cutter: the cutter runs deep enough for the chamfer width with its tip clear of the wall.",
    fields=[
        Field("width", "number", 0.5, "Chamfer width", 0.01, 50.0, "mm", group="Chamfer"),
        Field("tip_clearance", "number", 0.2, "Tip below the chamfer", 0.0, 10.0, "mm", group="Chamfer"),
        Field("side", "choice", "outside", "Edges", choices=("outside", "inside"), group="Chamfer"),
        Field("direction", "choice", "climb", "Direction", choices=("climb", "conventional"), group="Chamfer"),
    ]))

register(OpType(
    kind="engrave", label="Engrave", group="2d", generate=gen_engrave, tool_kinds=("engraver", "chamfer", "ball", "flat"), geometry=("polygons", "entities"),
    description="Follow text and outlines on their centre line at a depth, in one or several passes.",
    fields=[
        Field("depth", "number", 0.3, "Depth", 0.01, 50.0, "mm", group="Engrave"),
        Field("stepdown", "number", None, "Depth per pass", 0.01, 50.0, "mm", group="Engrave", nullable=True),
    ]))
