from app.cmd.commands import modify
from app.cmd.context import CommandError
from app.cmd.registry import command, executes

ANNOTATION = {
    "annotext": ("text", "mtext", "attdef"),
    "annodim": ("dimension", "gdtframe", "datumsym", "centermark"),
    "annoleader": ("leader", "mleader", "balloon"),
}
ANNOTATION["annoall"] = ANNOTATION["annotext"] + ANNOTATION["annodim"] + ANNOTATION["annoleader"] + ("table",)
WORDS = {"Front": "front", "Back": "back", "Above objects": "above", "Under objects": "under"}


def arrange(ctx, handles, where, refs=()) -> int:
    d = ctx.d
    space = ctx.doc.current_space
    order = list(d.spaces.get(space, ()))
    there = set(order)
    refs = [h for h in dict.fromkeys(refs) if h in there]
    moving = {e.handle for e in ctx.editable(handles) if e.handle in there} - set(refs)
    if not moving:
        return 0
    chosen = [h for h in order if h in moving]
    rest = [h for h in order if h not in moving]
    if where == "front":
        out = rest + chosen
    elif where == "back":
        out = chosen + rest
    else:
        if not refs:
            raise CommandError("Choose the objects to compare with.")
        spots = [i for i, h in enumerate(rest) if h in set(refs)]
        at = max(spots) + 1 if where == "above" else min(spots)
        out = rest[:at] + chosen + rest[at:]
    if out != order:
        d._rec_space(space)
        d.spaces[space] = out
    return len(chosen)


def by_kind(ctx, option) -> tuple:
    if option == "hatchback":
        return [e.handle for e in ctx.visible_entities() if e.kind == "hatch"], "back"
    return [e.handle for e in ctx.visible_entities() if e.kind in ANNOTATION[option]], "front"


def _tell(ctx, n) -> dict:
    ctx.say("%d object%s moved in the draw order." % (n, "" if n == 1 else "s"))
    return {"moved": n}


def _flow(ctx, where):
    handles = ctx.runner.current_selection()
    if not handles:
        s = yield ctx.select("Select objects")
        if s.kind != "selection" or not s.value:
            return
        handles = list(s.value)
    if where is None:
        k = yield ctx.keyword("Enter object ordering option", list(WORDS), default="Back")
        if k.kind != "keyword":
            return
        where = WORDS[k.value]
    refs = ()
    if where in ("above", "under"):
        r = yield ctx.select("Select reference objects")
        if r.kind != "selection" or not r.value:
            return
        refs = r.value
    _tell(ctx, arrange(ctx, handles, where, refs))


def _exec(ctx, args, where):
    return _tell(ctx, arrange(ctx, modify.targets(ctx, args), where, args.get("reference") or ()))


@command("draworder", aliases=("dr",), group="modify", label="Draw Order", description="Put objects in front of or behind other objects.", menu="Tools > Draw Order")
def draworder(ctx):
    yield from _flow(ctx, None)


@executes("draworder")
def draworder_exec(ctx, args):
    where = str(args.get("option") or args.get("order") or "").lower()
    if where in ("hatchback", *ANNOTATION):
        handles, side = by_kind(ctx, where)
        return _tell(ctx, arrange(ctx, handles, side))
    if where not in WORDS.values():
        raise CommandError("option must be front, back, above, under, hatchback, annoall, annotext, annodim or annoleader.")
    return _exec(ctx, args, where)


def _side(name, label, where, description):
    @command(name, group="modify", label=label, description=description, menu="Tools > Draw Order > %s" % label)
    def flow(ctx):
        yield from _flow(ctx, where)

    @executes(name)
    def run(ctx, args):
        return _exec(ctx, args, where)


_side("drawordertofront", "Bring to Front", "front", "Draw the selected objects over everything else.")
_side("drawordertoback", "Send to Back", "back", "Draw the selected objects under everything else.")
_side("draworderabove", "Bring Above Objects", "above", "Draw the selected objects just over other objects.")
_side("draworderunder", "Send Under Objects", "under", "Draw the selected objects just under other objects.")


@command("hatchtoback", group="modify", label="Send Hatches to Back", description="Draw every hatch under the other objects.", menu="Tools > Draw Order > Send Hatches to Back")
def hatchtoback(ctx):
    handles, side = by_kind(ctx, "hatchback")
    _tell(ctx, arrange(ctx, handles, side))
    yield from ()


@executes("hatchtoback")
def hatchtoback_exec(ctx, args):
    handles, side = by_kind(ctx, "hatchback")
    return _tell(ctx, arrange(ctx, handles, side))
