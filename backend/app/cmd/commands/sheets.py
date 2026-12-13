import os

from app.building import drawings as D
from app.building import model as M
from app.building import sheets as SH
from app.cmd.context import CommandError
from app.cmd.registry import command, executes

GROUP = "building"


def _run(ctx, fn):
    from app.bim import store as bstore

    if not bstore.is_bim(ctx.d):
        bstore.ensure(ctx.d)
    h = M.ensure(ctx.d)
    S = SH.header(ctx.d)
    try:
        out = fn(h, S)
    except (SH.SheetError, D.DrawingError, M.BuildingError, KeyError) as err:
        raise CommandError(str(err.args[0]) if isinstance(err, KeyError) and err.args else str(err))
    SH.save(ctx.d, S)
    return out


@command("bsheetset", group=GROUP, label="Make Sheet Set", description="Make plans of every storey, a section, two elevations, schedules and a drawing list, laid out on sheets.", menu="BIM > Sheets > Make Sheet Set")
def bsheetset(ctx):
    p = yield ctx.keyword("Sheet size", ["A0", "A1", "A2", "A3"], default="A1")
    paper = p.value if p.kind == "keyword" else "A1"
    made = bsheetset_exec(ctx, {"paper": paper, "replace": True})
    ctx.say("Made %d sheets: %s." % (len(made), ", ".join("%s %s" % (s["number"], s["name"]) for s in made)))


@executes("bsheetset")
def bsheetset_exec(ctx, args):
    def go(h, S):
        if (S["sheets"] or S["views"]) and not args.get("replace"):
            raise SH.SheetError("The project already has views or sheets; pass replace to start the set again.")
        fresh = SH.blank()
        fresh["rules"], fresh["titles"] = S["rules"], S["titles"]
        S.clear()
        S.update(fresh)
        return SH.default_set(h, S, str(args.get("paper") or "A1"))

    return _run(ctx, go)


@command("bview", group=GROUP, label="Add Drawing View", description="Add a plan, section, elevation, 3D view or schedule to the sheet set.", menu="BIM > Sheets > Add View")
def bview(ctx):
    t = yield ctx.keyword("View type", ["Plan", "Section", "Elevation", "Axon", "Schedule"], default="Plan")
    if t.kind != "keyword":
        return
    kind = t.value.lower()
    raw = {"type": kind}
    if kind == "plan":
        s = yield ctx.text("Storey id")
        if s.kind != "text":
            return
        raw["storey"] = s.value.strip()
    elif kind == "section":
        a = yield ctx.point("First point of the section line")
        if a.kind != "point":
            return
        b = yield ctx.point("Second point (the view looks to the left of the line)", base=a.value)
        if b.kind != "point":
            return
        raw["p0"], raw["p1"] = [a.value[0], a.value[1]], [b.value[0], b.value[1]]
    elif kind == "elevation":
        s = yield ctx.keyword("Looking from", ["North", "South", "East", "West"], default="South")
        raw["side"] = s.value.lower() if s.kind == "keyword" else "south"
    elif kind == "schedule":
        s = yield ctx.keyword("Schedule of", ["Door", "Window", "Space"], default="Door")
        raw["schedule"] = s.value.lower() if s.kind == "keyword" else "door"
    sc = yield ctx.number("Scale 1:", default=100 if kind != "axon" else 200, integer=True, positive=True)
    if sc.kind == "number":
        raw["scale"] = sc.value
    v = bview_exec(ctx, raw)
    ctx.say("View %s, %s, added." % (v["id"], v["name"]))


@executes("bview")
def bview_exec(ctx, args):
    return _run(ctx, lambda h, S: SH.add_view(h, S, dict(args)))


@command("bsheet", group=GROUP, label="Add Sheet", description="Add a sheet and place views on it.", menu="BIM > Sheets > Add Sheet")
def bsheet(ctx):
    n = yield ctx.text("Sheet name")
    if n.kind != "text":
        return
    p = yield ctx.keyword("Sheet size", ["A0", "A1", "A2", "A3"], default="A1")
    v = yield ctx.text("Views to place (ids separated by spaces), or Enter for none")
    views = v.value.split() if v.kind == "text" else []
    s = bsheet_exec(ctx, {"name": n.value, "paper": p.value if p.kind == "keyword" else "A1", "views": views})
    ctx.say("Sheet %s %s added." % (s["number"], s["name"]))


@executes("bsheet")
def bsheet_exec(ctx, args):
    def go(h, S):
        s = SH.add_sheet(S, {k: args.get(k) for k in ("name", "number", "paper")})
        for vid in args.get("views") or []:
            SH.place(S, s["id"], vid)
        return s

    return _run(ctx, go)


@command("bpublish", group=GROUP, label="Publish Sheets", description="Publish the sheet set as one PDF, or as one DXF or DWG file per sheet.", menu="BIM > Sheets > Publish", undoable=False)
def bpublish(ctx):
    f = yield ctx.keyword("Format", ["PDF", "DXF", "DWG"], default="PDF")
    fmt = f.value.lower() if f.kind == "keyword" else "pdf"
    t = yield ctx.text("PDF file to write" if fmt == "pdf" else "Folder to write the files into")
    if t.kind != "text":
        return
    out = bpublish_exec(ctx, {"format": fmt, "path": t.value.strip()})
    ctx.say("Published %d sheets to %s." % (out["sheets"], ", ".join(out["files"]) if len(out["files"]) < 4 else os.path.dirname(out["files"][0])))
    for f in out.get("failed") or []:
        ctx.say("Sheet %s was not written: %s" % (f["sheet"], f["error"]))


@executes("bpublish")
def bpublish_exec(ctx, args):
    from app.cmd import barred
    from app.core.outputs import OutputRefused, checked

    fmt = str(args.get("format") or "pdf").lower()
    raw = str(args.get("path") or "")
    try:
        if fmt == "pdf":
            target = checked(raw, (".pdf",), ".pdf")
        else:
            target = os.path.abspath(os.path.expanduser(raw.strip()))
            if not raw.strip() or not os.path.isdir(os.path.dirname(target) or "/"):
                raise OutputRefused("Publish %s files into a folder whose parent exists." % fmt.upper())
    except OutputRefused as err:
        raise CommandError(str(err))
    why = barred.path_refusal(target, ctx.runner)
    if why:
        raise CommandError(why)
    h = M.header(ctx.d)
    S = SH.header(ctx.d)
    try:
        return SH.publish(h, S, fmt, target, args.get("sheets") or None)
    except (SH.SheetError, D.DrawingError, OutputRefused) as err:
        raise CommandError(str(err))
