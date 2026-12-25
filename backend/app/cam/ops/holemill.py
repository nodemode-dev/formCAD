import math

from app.cam import limits
from app.cam import toolpath as T
from app.cam.limits import CamError
from app.cam.ops import common
from app.cam.ops.drill import nearest_order
from app.cam.registry import Field, OpType, register


def _holes(ctx, want_d):
    holes = ctx.points()
    if not holes:
        raise CamError("No holes to machine.")
    limits.need(len(holes), "holes", "Holes")
    out = []
    for q in holes:
        d = want_d if want_d is not None else q.get("diameter")
        if d is None:
            raise CamError("Give the hole diameter, or pick circles or model holes that carry one.")
        out.append({**q, "diameter": float(d)})
    return nearest_order(out)


def gen_bore(ctx):
    p = ctx.p
    t = ctx.tool
    h = ctx.h
    f = ctx.feed_for(t.diameter * 0.2, p["pitch"])
    moves = common.start_moves(ctx, f)
    pen = common.Pen(ctx, moves)
    bottom = ctx.bottom()
    sense = "ccw" if p["direction"] == "climb" else "cw"
    rows = []
    for i, hole in enumerate(_holes(ctx, p["diameter"])):
        ctx.check()
        R = (hole["diameter"] - t.diameter) / 2.0
        if R <= 0.01:
            raise CamError("A %.3g mm hole is not larger than the %.3g mm cutter." % (hole["diameter"], t.diameter))
        cx, cy = hole["x"], hole["y"]
        z = h.top + 0.5
        turns = max(1, int(math.ceil((z - bottom) / p["pitch"] - 1e-9)))
        inner = 0.9 * t.radius
        rings = max(0, int(math.ceil((R - inner) / (1.6 * t.radius) - 1e-9))) if R > t.radius else 0
        limits.need(turns * (rings + 1), "passes", "Helix turns")
        pen.over(cx, cy)
        pen.feed(cx, cy, z, f["vf_plunge"], "approach")
        for ring in range(rings + 1):
            ctx.check()
            r = inner + (R - inner) * ring / rings if rings else R
            if ring:
                pen.rapid(cx, cy, z, k="retract")
            pen.feed(cx + r, cy, z, f["vf_ramp"], "lead")
            for k in range(2 * turns):
                zn = z - (z - bottom) * (k + 1) / (2 * turns)
                ang = math.pi * (k + 1) * (1 if sense == "ccw" else -1)
                pen.arc(sense, cx + r * math.cos(ang), cy + r * math.sin(ang), zn, cx, cy, zn, f["vf_ramp"], "ramp")
            for k in range(2):
                ang = math.pi * (2 * turns + k + 1) * (1 if sense == "ccw" else -1)
                pen.arc(sense, cx + r * math.cos(ang), cy + r * math.sin(ang), bottom, cx, cy, bottom, f["vf_cut"], "cut")
            pen.feed(cx, cy, bottom, f["vf_cut"], "lead")
        pen.rapid(cx, cy, h.retract, k="retract")
        rows.append({"x": cx, "y": cy, "diameter": hole["diameter"], "turns": turns})
        ctx.progress((i + 1) / max(1, len(rows)))
    pen.finish()
    ctx.meta = {"holes": len(rows), "bottom": bottom, "direction": p["direction"]}
    return T.Toolpath(moves, ctx.meta)


def gen_thread(ctx):
    p = ctx.p
    t = ctx.tool
    h = ctx.h
    P = p["pitch"]
    internal = p["side"] == "internal"
    if internal and t.diameter >= p["diameter"] - P:
        raise CamError("The %.3g mm cutter does not fit a %.3g mm internal thread." % (t.diameter, p["diameter"]))
    f = ctx.feed_for(P * 0.6, P)
    moves = common.start_moves(ctx, f)
    pen = common.Pen(ctx, moves)
    bottom = ctx.bottom()
    top = h.top
    climb = p["direction"] == "climb"
    right = p["hand"] == "right"
    up = (internal and right and climb) or (internal and not right and not climb) or (not internal and right and not climb) or (not internal and not right and climb)
    sense = "ccw" if (internal == climb) else "cw"
    depth = 0.5413 * P if internal else 0.6134 * P
    lead = sense if internal else ("cw" if sense == "ccw" else "ccw")
    rows = []
    for i, hole in enumerate(_holes(ctx, p["diameter"])):
        ctx.check()
        D = hole["diameter"]
        R = (D - t.diameter) / 2.0 if internal else (D + t.diameter) / 2.0
        R0 = R - depth if internal else R + depth
        cx, cy = hole["x"], hole["y"]
        z0, z1 = (bottom, top) if up else (top, bottom)
        turns = max(1, int(math.ceil(abs(z1 - z0) / P - 1e-9)))
        limits.need(turns, "passes", "Thread turns")
        dz = (z1 - z0) / turns
        sign = 1.0 if sense == "ccw" else -1.0
        pen.over(cx + (0.0 if internal else R0), cy)
        pen.feed(pen.pos[0], pen.pos[1], z0, f["vf_plunge"], "approach")
        pen.feed(cx + R0, cy, z0, f["vf_cut"], "lead")
        mid = (R + R0) / 2.0
        pen.arc(lead, cx + R, cy, z0, cx + mid, cy, z0, f["vf_cut"], "lead")
        for k in range(2 * turns):
            ang = math.pi * (k + 1) * sign
            z = z0 + dz * (k + 1) / 2.0
            pen.arc(sense, cx + R * math.cos(ang), cy + R * math.sin(ang), z, cx, cy, z, f["vf_cut"], "cut")
        pen.arc(lead, cx + R0, cy, z1, cx + mid, cy, z1, f["vf_cut"], "lead")
        pen.feed(cx + (0.0 if internal else R0), cy, z1, f["vf_cut"], "lead")
        pen.rapid(pen.pos[0], pen.pos[1], h.retract, k="retract")
        rows.append({"x": cx, "y": cy, "turns": turns})
    pen.finish()
    ctx.meta = {"threads": len(rows), "pitch": P, "side": p["side"], "hand": p["hand"], "upward": up, "thread_depth": depth}
    return T.Toolpath(moves, ctx.meta)


register(OpType(
    kind="bore", label="Helical bore", group="2d", generate=gen_bore, tool_kinds=("flat", "bull"), geometry=("points", "model_holes", "entities"),
    description="Mill holes larger than the cutter with a helix down to the bottom and a full circle there, nearest-neighbour order.",
    fields=[
        Field("diameter", "number", None, "Hole diameter (empty uses each circle's)", 0.1, 5000.0, "mm", group="Hole", nullable=True),
        Field("pitch", "number", 1.0, "Depth per turn", 0.01, 100.0, "mm", group="Hole"),
        Field("direction", "choice", "climb", "Direction", choices=("climb", "conventional"), group="Hole"),
    ]))

register(OpType(
    kind="thread_mill", label="Thread milling", group="2d", generate=gen_thread, tool_kinds=("thread", "flat"), geometry=("points", "model_holes", "entities"),
    description="Mill internal or external threads with a helix of one pitch per turn, entering and leaving on tangent arcs.",
    fields=[
        Field("diameter", "number", None, "Major diameter (empty uses each circle's)", 0.5, 5000.0, "mm", group="Thread", nullable=True),
        Field("pitch", "number", 1.5, "Pitch", 0.1, 20.0, "mm", group="Thread"),
        Field("side", "choice", "internal", "Thread", choices=("internal", "external"), group="Thread"),
        Field("hand", "choice", "right", "Hand", choices=("right", "left"), group="Thread"),
        Field("direction", "choice", "climb", "Direction", choices=("climb", "conventional"), group="Thread"),
    ]))
