from app.building import sheets as SH
from app.cmd.commands.sheets import _run
from app.cmd.context import CommandError
from app.cmd.registry import command, executes

GROUP = "building"


@command("brevision", group=GROUP, label="Add Sheet Revision", description="Add a revision to one sheet or to every sheet: its letter, date, text and who made it stand in the revision table above the title block and in the drawing list.", menu="BIM > Sheets > Add Revision")
def brevision(ctx):
    s = yield ctx.text("Sheet number, or ALL")
    if s.kind != "text":
        return
    t = yield ctx.text("What changed")
    if t.kind != "text":
        return
    b = yield ctx.text("Made by, or Enter for none")
    got = brevision_exec(ctx, {"sheet": s.value.strip(), "text": t.value, "by": b.value.strip() if b.kind == "text" else ""})
    ctx.say("Revision %s added to %s." % (got["revision"]["code"], ", ".join(got["sheets"])))


@executes("brevision")
def brevision_exec(ctx, args):
    """args: sheet (number, id or all), text, by, code (the next free letter when left out), date (year-month-day)."""
    wrong = sorted(set(args) - {"sheet", "text", "by", "code", "date"})
    if wrong:
        raise CommandError("brevision takes sheet, text, by, code and date, not %s." % ", ".join(wrong))

    def go(h, S):
        want = str(args.get("sheet") or "all")
        rows = S["sheets"] if want.lower() == "all" else [SH.sheet_of(S, want)]
        if not rows:
            raise SH.SheetError("There is no sheet yet; make the set first.")
        raw = {k: args[k] for k in ("text", "by", "code", "date") if args.get(k)}
        for s in rows:
            SH.edit_sheet(S, s["id"], {"revision": raw})
        return {"revision": dict(rows[0]["revisions"][-1]), "sheets": [s["number"] for s in rows]}

    return _run(ctx, go)


@command("bcloud", group=GROUP, label="Add Revision Cloud", description="Draw a revision cloud on a sheet, in millimetres of the paper or in a view, where it moves along with the view.", menu="BIM > Sheets > Add Revision Cloud")
def bcloud(ctx):
    s = yield ctx.text("Sheet number")
    if s.kind != "text":
        return
    v = yield ctx.text("Id of the view, or Enter for the paper")
    b = yield ctx.text("Box as x0,y0,x1,y1 in millimetres")
    if b.kind != "text":
        return
    try:
        box = [float(x) for x in b.value.replace(";", ",").split(",")]
    except ValueError:
        raise CommandError("Give the box as four numbers: x0,y0,x1,y1.")
    got = bcloud_exec(ctx, {"sheet": s.value.strip(), "view": v.value.strip() if v.kind == "text" else "", "box": box})
    ctx.say("Cloud %s for revision %s added." % (got["id"], got["rev"]))


@executes("bcloud")
def bcloud_exec(ctx, args):
    """args: sheet (number or id), box [x0, y0, x1, y1], view, rev (the newest revision when left out), text; id moves a cloud."""
    wrong = sorted(set(args) - {"sheet", "box", "view", "rev", "text", "id"})
    if wrong:
        raise CommandError("bcloud takes sheet, box, view, rev, text and id, not %s." % ", ".join(wrong))

    def go(h, S):
        s = SH.sheet_of(S, str(args.get("sheet") or ""))
        SH.edit_sheet(S, s["id"], {"cloud": {k: args[k] for k in ("box", "view", "rev", "text", "id") if args.get(k) not in (None, "")}})
        return dict(next((c for c in s["clouds"] if c["id"] == args.get("id")), s["clouds"][-1]))

    return _run(ctx, go)
