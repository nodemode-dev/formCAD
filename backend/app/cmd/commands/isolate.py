from app.cmd import registry
from app.cmd.commands import modify
from app.cmd.context import CommandError
from app.cmd.registry import command, executes
from app.doc.entities import clone

SAME_WAY = {
    "line": "line", "circle": "circle", "arc": "arc", "ellipse": "ellipse", "lwpolyline": "pline", "polyline3d": "3dpoly", "spline": "spline", "point": "point",
    "text": "text", "mtext": "mtext", "hatch": "hatch", "insert": "insert", "xline": "xline", "ray": "ray", "mline": "mline", "mleader": "mleader", "leader": "leader",
    "table": "table", "region": "region", "wipeout": "wipeout",
}
DIMS = {"linear": "dimlinear", "rotated": "dimlinear", "aligned": "dimaligned", "angular": "dimangular", "angular3p": "dimangular", "radius": "dimradius", "diameter": "dimdiameter", "ordinate": "dimordinate"}
LOOK = ("layer", "color", "linetype", "lineweight", "ltscale", "transparency", "plot_style", "thickness")


def _hide(ctx, hidden) -> None:
    d = ctx.d
    d.session_hidden = {h for h in hidden if h in d.ents}
    ctx.doc.selection = []
    ctx.doc.announce("selection")
    ctx.doc.bump("isolate")


def isolate(ctx, handles) -> dict:
    keep = set(handles)
    here = [e.handle for e in ctx.visible_entities()]
    if not keep & set(here):
        raise CommandError("Select at least one visible object.")
    out = {h for h in here if h not in keep}
    _hide(ctx, ctx.d.session_hidden | out)
    ctx.say("%d object(s) isolated, %d hidden." % (len(here) - len(out), len(out)))
    return {"hidden": len(out)}


def hide(ctx, handles) -> dict:
    gone = {h for h in handles if h in ctx.d.ents} - ctx.d.session_hidden
    _hide(ctx, ctx.d.session_hidden | gone)
    ctx.say("%d object(s) hidden." % len(gone))
    return {"hidden": len(gone)}


def show_all(ctx, only=None) -> dict:
    keep = set() if only is None else ctx.d.session_hidden - set(only)
    n = len(ctx.d.session_hidden) - len(keep)
    if n:
        _hide(ctx, keep)
    ctx.say("%d hidden object(s) shown again." % n if n else "No objects are hidden.")
    return {"shown": n}


def _with_selection(ctx, fn):
    handles = ctx.runner.current_selection()
    if not handles:
        s = yield ctx.select("Select objects")
        handles = list(s.value) if s.kind == "selection" else []
    if handles:
        fn(ctx, handles)


@command("isolateobjects", aliases=("isolate",), group="view", label="Isolate Objects", description="Hide everything except the selected objects until the isolation ends.", menu="Tools > Isolate > Isolate Objects", undoable=False)
def isolateobjects(ctx):
    yield from _with_selection(ctx, isolate)


@executes("isolateobjects")
def isolateobjects_exec(ctx, args):
    return isolate(ctx, modify.targets(ctx, args))


@command("hideobjects", group="view", label="Hide Objects", description="Hide the selected objects until the isolation ends.", menu="Tools > Isolate > Hide Objects", undoable=False)
def hideobjects(ctx):
    yield from _with_selection(ctx, hide)


@executes("hideobjects")
def hideobjects_exec(ctx, args):
    return hide(ctx, modify.targets(ctx, args))


@command("unisolateobjects", aliases=("unisolate", "unhide"), group="view", label="End Object Isolation", description="Show every object hidden by Isolate Objects or Hide Objects.", menu="Tools > Isolate > End Object Isolation", undoable=False)
def unisolateobjects(ctx):
    show_all(ctx)
    yield from ()


@executes("unisolateobjects")
def unisolateobjects_exec(ctx, args):
    return show_all(ctx, [int(h) for h in args["handles"]] if args.get("handles") else None)


def _like(e) -> tuple:
    return (e.kind, e.layer.casefold(), str(getattr(e, "block", "")).casefold() if e.kind == "insert" else "", getattr(e, "dim_type", ""))


def similar(ctx, handles) -> dict:
    wanted = {_like(e) for h in handles if (e := ctx.d.get(h)) is not None}
    if not wanted:
        raise CommandError("Select at least one object.")
    found = [e.handle for e in ctx.visible_entities() if _like(e) in wanted]
    ctx.doc.selection = found
    ctx.doc.announce("selection")
    ctx.say("%d object(s) selected." % len(found))
    return {"handles": found, "count": len(found)}


@command("selectsimilar", group="modify", label="Select Similar", description="Select every object of the same kind on the same layer; blocks must also have the same name.", menu="", undoable=False)
def selectsimilar(ctx):
    yield from _with_selection(ctx, similar)


@executes("selectsimilar")
def selectsimilar_exec(ctx, args):
    return similar(ctx, modify.targets(ctx, args))


@command("addselected", group="draw", label="Add Selected", description="Draw a new object of the same kind, layer and look as the selected one.", menu="")
def addselected(ctx):
    now = ctx.runner.current_selection()
    if len(now) != 1:
        p = yield ctx.select("Select object", pick_one=True)
        now = list(p.value) if p.kind == "selection" else []
    model = ctx.d.get(now[0]) if now else None
    if model is None:
        return
    name = DIMS.get(getattr(model, "dim_type", ""), "") if model.kind == "dimension" else SAME_WAY.get(model.kind, "")
    entry = registry.resolve(name) if name else None
    if entry is None:
        ctx.say("Add Selected cannot draw a new object of this kind.")
        return
    ctx.doc.selection = []
    ctx.doc.announce("selection")
    look = {k: clone(getattr(model, k)) for k in LOOK}
    style = getattr(model, "style", None)
    plain = ctx.stamp

    def stamp(ent):
        plain(ent)
        for k, v in look.items():
            setattr(ent, k, clone(v))
        if ent.kind == model.kind and isinstance(style, str):
            ent.style = style
        return ent

    ctx.stamp = stamp
    try:
        yield from entry.fn(ctx)
    finally:
        del ctx.stamp
