from app.cmd.commands.inquiry import area_exec, area_flow
from app.cmd.context import CommandError
from app.cmd.registry import command, executes
from app.doc import blockdefs


@command("area", aliases=("aa",), group="inquiry", label="Area", description="Measure the area and perimeter of an object or of points you pick, adding and subtracting.", menu="Tools > Inquiry > Area", undoable=False)
def area(ctx):
    yield from area_flow(ctx, False)


@executes("area")
def area_run(ctx, args):
    return area_exec(ctx, args)


def _describe(ctx, name, text) -> dict:
    rec = blockdefs.lookup(ctx.d, str(name))
    if rec is None:
        raise CommandError('Block "%s" not found.' % name)
    if rec.get("xref"):
        raise CommandError('Block "%s" is an external reference.' % rec["name"])
    text = str(text)
    if len(text) > blockdefs.MAX_DESCRIPTION:
        raise CommandError("The description is longer than %d characters." % blockdefs.MAX_DESCRIPTION)
    ctx.d.modify_record("blocks", rec["name"])["description"] = text
    ctx.say('The description of "%s" was changed.' % rec["name"])
    return {"block": rec["name"], "description": text}


@command("blockdesc", group="modify", label="Block Description", description="Change the description kept with a block.", menu="Modify > Object > Block Description...")
def blockdesc(ctx):
    now = [e for h in ctx.runner.current_selection() if (e := ctx.d.get(h)) is not None and e.kind == "insert"]
    n = yield ctx.word("Enter block name", default=now[0].block if now else None)
    if n.kind != "text":
        return
    rec = blockdefs.lookup(ctx.d, n.value)
    if rec is None:
        ctx.say('Block "%s" not found.' % n.value)
        return
    t = yield ctx.text("Enter block description", default=rec.get("description") or "")
    if t.kind in ("text", "enter"):
        _describe(ctx, rec["name"], t.value if t.kind == "text" else rec.get("description") or "")


@executes("blockdesc")
def blockdesc_exec(ctx, args):
    if not args.get("name"):
        raise CommandError("Give the block name.")
    return _describe(ctx, args["name"], args.get("description", ""))


@command("annoallvisible", group="annotation", label="Show Annotative Objects", description="Show annotative objects at every scale, or only those of the current scale.", menu="View > Show Annotative Objects")
def annoallvisible(ctx):
    k = yield ctx.keyword("Show annotative objects", ["All", "Current"], default="All")
    if k.kind == "keyword":
        _anno(ctx, k.value == "All")


def _anno(ctx, every) -> dict:
    ctx.setvar("ANNOALLVISIBLE", 1 if every else 0)
    ctx.say("Annotative objects show at %s." % ("all scales" if every else "the current scale only"))
    return {"ANNOALLVISIBLE": 1 if every else 0}


@executes("annoallvisible")
def annoallvisible_exec(ctx, args):
    want = str(args.get("option", "all")).lower()
    if want not in ("all", "current"):
        raise CommandError("option must be all or current.")
    return _anno(ctx, want == "all")
