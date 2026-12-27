"""Plan work as commands: walls along a face, a room as a rectangle, dimensions, and lengths typed into them."""
from app.building import annotate, plandims, planview
from app.building import model as M
from app.cmd.commands.building import GROUP, _active, _h, _run, _xy
from app.cmd.context import CommandError
from app.cmd.registry import command, executes


def _held(ctx, fn):
    def go(h):
        out = fn(h)
        plandims.hold(ctx.d.header.get(M.HEADER), h)
        return out

    return _run(ctx, go)


def _found(h: dict, storey: str, p, tol: float = 300.0) -> dict:
    ref = annotate.snap(h, {"type": "plan", "storey": storey}, _xy(p), tol)["ref"]
    if ref.get("t") == "view":
        raise M.BuildingError("There is no wall, opening, column or grid line within %d mm of that point." % tol)
    return ref


@command("bwallbox", group=GROUP, label="Building Wall Rectangle", description="Draw four walls around a rectangle, with the room inside. The two corners give the centre, inner or outer faces.", menu="BIM > Wall Rectangle")
def bwallbox(ctx):
    a = yield ctx.point("Specify the first corner")
    b = yield ctx.point("Specify the opposite corner", base=a.value if a.kind == "point" else None)
    f = yield ctx.keyword("The corners are on the", ["Centre", "Inner", "Outer"], "Outer")
    t = yield ctx.distance("Specify the wall thickness", default=200.0, positive=True)
    if a.kind == "point" and b.kind == "point":
        got = bwallbox_exec(ctx, {"a": _xy(a.value), "b": _xy(b.value), "line": str(f.value or "Outer"), "thickness": t.value or 200.0, "room": ""})
        ctx.say("Walls %s and room %s added." % (", ".join(got["walls"]), ", ".join(got["rooms"])))


@executes("bwallbox")
def bwallbox_exec(ctx, args):
    raw = {k: args[k] for k in ("a", "b", "thickness", "type", "height", "external", "room", "storey") if args.get(k) is not None}
    raw["line"] = str(args.get("line") or "outer").lower()
    return _held(ctx, lambda h: planview.box(h, {"storey": _active(ctx, h), "external": True, **raw}))


@command("bplandim", group=GROUP, label="Building Plan Dimension", description="Dimension walls, openings and grid lines on the plan of the active storey. It shows on every sheet with that plan.", menu="BIM > Plan Dimension")
def bplandim(ctx):
    pts = []
    while True:
        r = yield ctx.point("Specify a point on a wall face, corner, opening or grid line (Enter when done)" if pts else "Specify the first point to measure")
        if r.kind != "point":
            break
        pts.append(_xy(r.value))
    if len(pts) < 2:
        return
    at = yield ctx.point("Specify where the dimension line goes")
    if at.kind == "point":
        n = bplandim_exec(ctx, {"points": pts, "at": _xy(at.value)})
        ctx.say("Dimension %s: %s." % (n["id"], ", ".join("%d" % round(v) for v in n["values"])))


@executes("bplandim")
def bplandim_exec(ctx, args):
    pts = args.get("points") or []
    if len(pts) < 2:
        raise CommandError("Give points, two or more places to measure between, and at, a place on the dimension line.")

    def go(h):
        storey = str(args.get("storey") or _active(ctx, h))
        n = plandims.add(h, storey, {"refs": [_found(h, storey, p, float(args.get("tolerance") or 300.0)) for p in pts], "at": args.get("at") or pts[0], "dir": args.get("dir"), "locked": bool(args.get("locked"))})
        return {"id": n["id"], "values": [round(s["value"], 3) for s in plandims.spans(h, n, storey)], "locked": bool(n.get("held"))}

    return _run(ctx, go)


@command("bdimsize", group=GROUP, label="Building Dimension Length", description="Type a length into a plan dimension: the wall, opening or grid line at its far end moves.", menu="BIM > Dimension Length")
def bdimsize(ctx):
    t = yield ctx.text("Enter the dimension, such as PD1")
    v = yield ctx.distance("Specify the new length", positive=True)
    if t.kind == "text" and v.value:
        got = bdimsize_exec(ctx, {"id": t.value.strip(), "value": v.value})
        ctx.say("%s moved." % (got["moved"] or "Nothing"))


@executes("bdimsize")
def bdimsize_exec(ctx, args):
    return _held(ctx, lambda h: plandims.size_note(h, str(args.get("id") or ""), args.get("value"), int(args.get("part") or 0), str(args.get("move") or "")))


@command("bdimlock", group=GROUP, label="Building Dimension Lock", description="Lock a plan dimension so that its length holds when one side moves, or unlock it.", menu="BIM > Lock Dimension")
def bdimlock(ctx):
    t = yield ctx.text("Enter the dimension, such as PD1")
    k = yield ctx.keyword("The dimension is", ["Locked", "Free"], "Locked")
    if t.kind == "text":
        bdimlock_exec(ctx, {"id": t.value.strip(), "locked": k.value != "Free"})


@executes("bdimlock")
def bdimlock_exec(ctx, args):
    n = _run(ctx, lambda h: plandims.lock(h, str(args.get("id") or ""), args.get("locked", True) is not False))
    return {"id": n["id"], "locked": bool(n.get("held"))}


@command("bdimdrop", group=GROUP, label="Remove Building Dimension", description="Remove a dimension from the plan of a storey.", menu="BIM > Remove Dimension")
def bdimdrop(ctx):
    t = yield ctx.text("Enter the dimension, such as PD1")
    if t.kind == "text":
        bdimdrop_exec(ctx, {"id": t.value.strip()})


@executes("bdimdrop")
def bdimdrop_exec(ctx, args):
    return _run(ctx, lambda h: plandims.drop(h, str(args.get("id") or "")))


@command("bflip", group=GROUP, label="Flip Door Or Wall", description="Flip doors to the next of their four positions, or swap the two sides of walls.", menu="BIM > Flip")
def bflip(ctx):
    t = yield ctx.text("Enter element ids separated by spaces")
    if t.kind == "text":
        bflip_exec(ctx, {"ids": t.value.split()})


@executes("bflip")
def bflip_exec(ctx, args):
    def go(h):
        out = planview.flip(h, [str(i) for i in args.get("ids") or []], str(args.get("what") or ""))
        turned = [i for i in out if h["elements"][i]["kind"] == "wall"]
        if turned:
            annotate.turned(ctx.d, h, turned)
        return out

    return _held(ctx, go)


@command("bplan", group=GROUP, label="Building Plan Data", description="Read the plan of a storey: elements with their outlines, dimensions, and the distances around one element.", menu="BIM > Plan Data", undoable=False)
def bplan(ctx):
    h = _h(ctx)
    storey = _active(ctx, h)
    got = planview.look(h, storey)
    ctx.say("%s: %d elements, %d dimensions." % (M.storey(h, storey)["name"], len(got["picks"]), len(got["dims"])))
    return
    yield


@executes("bplan")
def bplan_exec(ctx, args):
    h = _h(ctx)
    got = planview.look(h, str(args.get("storey") or _active(ctx, h)))
    return {"storey": got["storey"], "elements": got["picks"], "dims": got["dims"], "near": plandims.near(h, str(args["near"])) if args.get("near") else []}
