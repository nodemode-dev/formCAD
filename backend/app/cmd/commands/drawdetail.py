from app.cmd.commands import drawann as base
from app.cmd.commands import drawviews
from app.cmd.context import CommandError
from app.cmd.registry import command, executes
from app.drawann import autodims, holetable, ops, settings, viewops, viewsrc, weldmark
from app.views import cutout
from app.views import ops as view_ops

guarded = base.guarded


def pick_view(ctx):
    r = yield ctx.entity("Select a drawing view")
    return r.value["handle"] if r.kind == "entity" else None


def tell(ctx, fn, args, words):
    try:
        out = fn(ctx, args)
    except CommandError as err:
        ctx.say(str(err))
        return
    ctx.say(words % len(out["created"]))


def drop(ctx, view, mark, value=None):
    for e in list(ctx.d.ents.values()):
        if e.kind == "dimension" and e.marks.get(autodims.VIEW) == view.handle and e.marks.get(mark) and (value is None or e.marks[mark] == value) and not ctx.locked(e):
            ctx.d.erase_entity(e.handle)


@command("viewcutout", group="layout", label="Broken-out Section", description="Cut away the front of the model inside an outline drawn on a view, down to a depth, and hatch the cut.", menu="Draw > Drawing View > Broken-out Section")
def viewcutout(ctx):
    handle = yield from pick_view(ctx)
    if handle is None:
        return
    v = drawviews.run(view_ops.find, ctx.doc.drawing, handle)
    pts = []
    while True:
        p = yield ctx.point("Next corner of the outline" if pts else "First corner of the outline", base=pts[-1] if pts else None)
        if p.kind != "point":
            break
        pts.append(p.value)
    if len(pts) < 3:
        return
    r = yield ctx.distance("Depth from the front of the model", positive=True)
    if r.kind not in ("number", "distance"):
        return
    viewcutout_exec(ctx, {"view": handle, "polygon": [drawviews.local_of(ctx, v, p) for p in pts], "depth": r.value})


@executes("viewcutout")
@guarded
def viewcutout_exec(ctx, args):
    v = drawviews.run(view_ops.find, ctx.doc.drawing, args.get("view"))
    if args.get("clear"):
        rows = []
    elif args.get("cutouts") is not None:
        rows = args["cutouts"]
    else:
        rows = cutout.of(v) + [{"polygon": args.get("polygon") or [], "depth": args.get("depth")}]
    h = drawviews.run(cutout.put, ctx.doc, v.handle, rows)
    hatched = base.sectionhatch_exec(ctx, {"view": h})["created"]
    return {**drawviews.done(ctx, h, "Broken-out section"), "cutouts": cutout.of(ctx.d.ents[h]), "created": hatched}


@command("weldsymbol", aliases=("weldmark",), group="annotation", label="Weld Symbol", description="Place a welding symbol with its leader: the weld on the arrow side and the other side, size, length and pitch, all around, field weld and tail.", menu="Dimension > Weld Symbol")
def weldsymbol(ctx):
    mem = ctx.mem.setdefault("weldmark", {"type": "fillet", "size": "5"})
    r = yield ctx.word("Weld [%s]" % "/".join(weldmark.TYPES), list(weldmark.TYPES), mem["type"])
    if r.kind not in ("keyword", "text"):
        return
    kind = str(r.value).lower()
    s = yield ctx.text("Enter the weld size", mem["size"])
    if s.kind != "text":
        return
    tip = yield from base.ask_point(ctx, "Specify the point on the joint")
    if tip is None:
        return
    p = yield from base.ask_point(ctx, "Specify the start of the reference line", base=tip)
    if p is None:
        return
    try:
        ctx.add(weldmark.new(ctx.d, {"arrow_side": {"type": kind, "size": str(s.value)}, "point": [p[0], p[1]], "tip": [tip[0], tip[1]]}))
    except ops.AnnError as err:
        ctx.say(str(err))
        return
    mem.update(type=kind, size=str(s.value))


@executes("weldsymbol")
@guarded
def weldsymbol_exec(ctx, args):
    if args.get("handle"):
        e = base.editable(ctx, args["handle"], ("weldmark",))
        m = ctx.d.modify(e.handle)
        weldmark.apply(ctx.d, m, args)
        return {"changed": m.handle}
    return {"created": ctx.add(weldmark.new(ctx.d, args))}


@command("holecallouts", group="annotation", label="Hole Callouts", description="Write the size, depth and number of every kind of hole in a view beside it; the callouts follow the model.", menu="Dimension > Hole Callouts")
def holecallouts(ctx):
    handle = yield from pick_view(ctx)
    if handle is not None:
        tell(ctx, holecallouts_exec, {"view": handle}, "%d hole callout(s) placed.")


@executes("holecallouts")
@guarded
def holecallouts_exec(ctx, args):
    view = base.exact_view(ctx, args.get("view"))
    try:
        plans = autodims.callouts(ctx.doc, view)
    except holetable.HoleTableError as err:
        raise CommandError(str(err))
    drop(ctx, view, autodims.CALLOUT)
    if not plans:
        return {"created": [], "sizes": []}
    st = settings.get(ctx.d)
    th = float(st["text_height"])
    spots = autodims.places(viewops.view_box(ctx.d, view), plans, ops.num(args.get("offset", 6.0 * th), "The offset", 0.5, 1000.0), 4.2 * th)
    made = []
    for plan, spot in zip(plans, spots):
        at = [spot[0] + 0.4 * th * len(plan["text"]), spot[1]]
        r = base.viewdim_exec(ctx, {"view": view.handle, "kind": "diameter", "edge": plan["circle"]["id"], "location": at, "text": plan["text"], "overrides": {"DIMTOH": 1, "DIMTIH": 1, **(args.get("overrides") or {})}, "marks": {autodims.CALLOUT: True, autodims.VIEW: view.handle}})
        made.append(r["created"])
    return {"created": made, "sizes": [p["text"] for p in plans]}


def sides(args) -> list:
    axis = str(args.get("axis", "both")).lower()
    if axis not in ("x", "y", "both"):
        raise CommandError("The axis is x, y or both.")
    return [0, 1] if axis == "both" else [0 if axis == "x" else 1]


def datum_of(ctx, view, args) -> dict:
    if args.get("origin") is None:
        return autodims.corner(ctx.doc, view)
    link, p = base.end_of(ctx, view, args["origin"])
    return {"p": [p[0], p[1]], "link": link}


def as_end(q) -> dict:
    return q["link"] if q.get("link") else {"point": q["p"]}


def dim_set(ctx, args, kind):
    view = base.exact_view(ctx, args.get("view"))
    what = str(args.get("what", "all")).lower()
    if what not in ("holes", "corners", "all"):
        raise CommandError("Dimension holes, corners or all.")
    datum = datum_of(ctx, view, args)
    pts = autodims.features(ctx.doc, view, what)
    box = viewops.view_box(ctx.d, view)
    if not pts or box is None:
        raise CommandError("The view has nothing to dimension.")
    drop(ctx, view, autodims.SET, kind)
    th = float(settings.get(ctx.d)["text_height"])
    gap = ops.num(args.get("offset", 3.5 * th), "The offset", 0.5, 1000.0)
    marks = {autodims.SET: kind, autodims.VIEW: view.handle}
    made = []
    for axis in sides(args):
        row = autodims.steps(pts, axis, datum)
        if kind == "ordinate":
            row = [datum] + row
            row.sort(key=lambda q: q["p"][axis])
            seats = autodims.spread([q["p"][axis] for q in row], 1.6 * th)
            for q, s in zip(row, seats):
                loc = [s, box[1] - gap] if axis == 0 else [box[0] - gap, s]
                r = base.viewdim_exec(ctx, {"view": view.handle, "kind": "ordinate", "axis": "xy"[axis], "a": as_end(datum), "b": as_end(q), "location": loc, "marks": {**marks, "text_off": s - q["p"][axis]}})
                made.append(r["created"])
            continue
        row.sort(key=lambda q: abs(q["p"][axis] - datum["p"][axis]))
        for k, q in enumerate(row):
            away = gap + 2.4 * th * k
            loc = [q["p"][0], box[1] - away] if axis == 0 else [box[0] - away, q["p"][1]]
            r = base.viewdim_exec(ctx, {"view": view.handle, "kind": "linear", "orientation": "hv"[axis], "a": as_end(datum), "b": as_end(q), "location": loc, "marks": marks})
            made.append(r["created"])
    return {"created": made}


@command("viewordinate", group="annotation", label="Ordinate Set", description="Ordinate dimensions for the holes and corners of a view, all from one corner; they follow the model.", menu="Dimension > Ordinate Set")
def viewordinate(ctx):
    handle = yield from pick_view(ctx)
    if handle is not None:
        tell(ctx, viewordinate_exec, {"view": handle}, "%d ordinate dimension(s) placed.")


@executes("viewordinate")
@guarded
def viewordinate_exec(ctx, args):
    return dim_set(ctx, args, "ordinate")


@command("viewbaseline", group="annotation", label="Baseline Set", description="Stacked dimensions from one corner of a view to its holes and corners; they follow the model.", menu="Dimension > Baseline Set")
def viewbaseline(ctx):
    handle = yield from pick_view(ctx)
    if handle is not None:
        tell(ctx, viewbaseline_exec, {"view": handle}, "%d baseline dimension(s) placed.")


@executes("viewbaseline")
@guarded
def viewbaseline_exec(ctx, args):
    return dim_set(ctx, args, "baseline")


@command("drawdetail", group="annotation", label="Annotate View", description="Add centre marks and centre lines, the driving dimensions of the part and hole callouts to a view in one step.", menu="Dimension > Annotate View")
def drawdetail(ctx):
    handle = yield from pick_view(ctx)
    if handle is not None:
        tell(ctx, drawdetail_exec, {"view": handle}, "%d annotation(s) placed.")


@executes("drawdetail")
@guarded
def drawdetail_exec(ctx, args):
    view = base.exact_view(ctx, args.get("view"))
    out = {"centers": base.centermarks_exec(ctx, {"view": view.handle})["created"], "callouts": [], "dimensions": []}
    if args.get("callouts", True):
        try:
            out["callouts"] = holecallouts_exec(ctx, {"view": view.handle, "overrides": args.get("overrides")})["created"]
        except CommandError:
            pass
    if args.get("dimensions", True):
        skip = ("diameter", "cbore_diameter", "csk_diameter", "cbore_depth")
        prov = viewsrc.provider_for(view)
        from app.drawann import modelitems

        dm = prov.model_drawing(ctx.d, view, getattr(ctx.doc, "path", "") or "")
        want = [it["id"] for it in modelitems.items(dm) if it["source"] != "feature" or it["id"].rpartition(".")[2] not in skip] if dm is not None else []
        if want:
            out["dimensions"] = [r["dimension"] for r in base.modelitems_exec(ctx, {"views": [view.handle], "items": want})["placed"]]
    out["created"] = out["centers"] + out["callouts"] + out["dimensions"]
    return out
