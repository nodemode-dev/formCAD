import os

from app.cmd.context import CommandError
from app.cmd.registry import command, executes
from app.sheetset import fields, lists, ops, package, publish, store
from app.sheetset.store import SheetSetError

GROUP = "layout"
ACTIONS = ("info", "new", "add", "edit", "renumber", "move", "remove", "group", "props", "check", "sync")


def path_of(ctx, args) -> str:
    p = str(args.get("path") or "").strip()
    if p:
        return p
    st = fields.set_for(ctx.doc)
    if st is None:
        raise CommandError("Give the path of a sheet set; this drawing is in none.")
    return st["path"]


def act(ctx, args) -> dict:
    action = str(args.get("action") or "info").lower()
    if action not in ACTIONS:
        raise CommandError("The action is one of %s." % ", ".join(ACTIONS))
    try:
        if action == "new":
            st = store.create(args.get("path") or "", args.get("name") or "")
            if args.get("props"):
                st, _got = store.change(st["path"], lambda s: ops.put_props(s["props"], args["props"]))
            return ops.view(st)
        path = path_of(ctx, args)
        ops.allowed(store.full_path(path))
        if action == "info":
            return ops.view(store.load(path))
        if action == "check":
            return {"problems": ops.check(store.load(path))}
        if action == "sync":
            return ops.refresh_open(store.load(path))
        refs = args.get("sheets", args.get("sheet"))
        fns = {
            "add": lambda s: ops.add(s, args.get("file") or ctx.doc.path or "", args.get("layouts"), args.get("group") or "", args.get("numbers"), args.get("titles"), args.get("before")),
            "edit": lambda s: ops.edit(s, args.get("sheet"), args),
            "renumber": lambda s: ops.renumber(s, refs, args.get("start"), args.get("prefix"), args.get("suffix"), args.get("step", 1), args.get("digits")),
            "move": lambda s: ops.move(s, refs, args.get("before"), args.get("after"), args.get("group"), args.get("index")),
            "remove": lambda s: ops.remove(s, refs),
            "group": lambda s: ops.edit_group(s, args.get("group"), args.get("name"), args.get("index"), bool(args.get("delete")), bool(args.get("create"))),
            "props": lambda s: props(s, args),
        }
        if action == "remove" and refs in (None, "", "*"):
            raise SheetSetError("Name the sheets to take out of the set.")
        st, _got, done = ops.change(path, fns[action])
        return {**ops.view(st), "updated": done}
    except SheetSetError as err:
        raise CommandError(str(err))


def props(st, args):
    if args.get("name"):
        st["name"] = str(args["name"]).strip()[:200]
    if args.get("description") is not None:
        st["description"] = str(args["description"])
    return ops.put_props(st["props"], args.get("props") or {})


@command("sheetset", aliases=("ssm",), group=GROUP, label="Sheet Set", description="A sheet set lists layouts of many drawings with numbers and titles. Args: action (%s), path, and for add file, layouts, group, numbers, titles; for edit sheet, number, title, group, publish, props; for renumber sheets, start, prefix, suffix, step, digits; for move sheets, before, after, group, index; for group group, name, index, create, delete; for props name, description, props." % ", ".join(ACTIONS), menu="View > Sheet Set Manager", undoable=False)
def sheetset(ctx):
    k = yield ctx.keyword("Sheet set option", ["New", "Add drawing", "Renumber", "Check", "List", "Update"], "List")
    if k.kind not in ("keyword", "enter", "text"):
        return
    word = "List" if k.kind == "enter" else str(k.value)
    args = {}
    here = fields.set_for(ctx.doc)
    if word == "New" or here is None:
        p = yield ctx.text("Enter path of the sheet set file" + (" to create" if word == "New" else ""), here["path"] if here and word != "New" else None)
        if p.kind not in ("text", "enter") or not (p.value or here):
            return
        args["path"] = p.value if p.kind == "text" else here["path"]
    else:
        args["path"] = here["path"]
    if word == "New":
        n = yield ctx.text("Enter name of the set", os.path.splitext(os.path.basename(args["path"]))[0])
        args.update(action="new", name=n.value if n.kind == "text" else "")
    elif word.startswith("Add"):
        f = yield ctx.text("Enter path of the drawing file", ctx.doc.path or None)
        if f.kind not in ("text", "enter"):
            return
        args.update(action="add", file=f.value if f.kind == "text" else ctx.doc.path)
    elif word == "Renumber":
        s = yield ctx.word("Enter first number, such as A-101", [], "101")
        args.update(action="renumber", start=s.value if s.kind == "text" else "101")
    elif word == "Check":
        args["action"] = "check"
    elif word == "Update":
        args["action"] = "sync"
    try:
        got = act(ctx, args)
    except CommandError as err:
        ctx.say(str(err))
        return
    if "problems" in got:
        for p in got["problems"]:
            ctx.say(p["text"])
        ctx.say("%d problem(s) found." % len(got["problems"]))
    elif "sheets" in got:
        for s in got["sheets"]:
            ctx.say("%-10s %s  (%s, %s)" % (s["number"], s["title"], s["file"], s["layout"]))
        ctx.say("%s: %d sheet(s)." % (got["name"], len(got["sheets"])))
    else:
        ctx.say("%d sheet list(s) updated." % got["tables"])


@executes("sheetset")
def sheetset_exec(ctx, args):
    return act(ctx, args)


def place(ctx, args) -> dict:
    try:
        path = path_of(ctx, args)
        ops.allowed(store.full_path(path))
        st = store.load(path)
        h = lists.place(ctx, st, args.get("point") or [0.0, 0.0], args.get("columns"), args.get("group") or "", bool(args.get("grouped")), args.get("widths"))
    except SheetSetError as err:
        raise CommandError(str(err))
    t = ctx.d.get(h)
    return {"handle": h, "rows": t.rows(), "cols": t.cols()}


@command("sheetlist", group=GROUP, label="Sheet List Table", description="Place a table of the sheets of a set that follows the set. Args: path, point, columns (number, title, group, index, file, layout or a field name), group, grouped, widths.", menu="Insert > Sheet List Table...")
def sheetlist(ctx):
    here = fields.set_for(ctx.doc)
    p = yield ctx.text("Enter path of the sheet set file", here["path"] if here else None)
    if p.kind not in ("text", "enter") or (p.kind == "enter" and here is None):
        return
    args = {"path": p.value if p.kind == "text" else here["path"]}
    at = yield ctx.point("Specify insertion point")
    if at.kind != "point":
        return
    args["point"] = at.value
    try:
        got = place(ctx, args)
        ctx.say("Sheet list of %d row(s) placed." % got["rows"])
    except CommandError as err:
        ctx.say(str(err))


@executes("sheetlist")
def sheetlist_exec(ctx, args):
    return place(ctx, args)


def out_run(ctx, args, kind) -> dict:
    try:
        path = str(args.get("set_path") or "") or path_of(ctx, {})
        ops.allowed(store.full_path(path))
        st = store.load(path)
        target = args.get("path") or os.path.splitext(st["path"])[0] + (".pdf" if kind == "pdf" else ".zip")
        ops.allowed(os.path.realpath(os.path.expanduser(str(target))))
        if kind == "pdf":
            return publish.run(st, target, args.get("sheets"), bool(args.get("index", True)), args.get("options"))
        return package.run(st, target)
    except SheetSetError as err:
        raise CommandError(str(err))


def ask_out(ctx, kind):
    here = fields.set_for(ctx.doc)
    p = yield ctx.text("Enter path of the sheet set file", here["path"] if here else None)
    if p.kind not in ("text", "enter") or (p.kind == "enter" and here is None):
        return
    args = {"set_path": p.value if p.kind == "text" else here["path"]}
    try:
        std = os.path.splitext(store.full_path(args["set_path"]))[0] + "." + kind
    except SheetSetError as err:
        ctx.say(str(err))
        return
    o = yield ctx.text("Enter path of the %s file to write" % kind.upper(), std)
    args["path"] = o.value if o.kind == "text" else std
    try:
        got = out_run(ctx, args, kind)
    except CommandError as err:
        ctx.say(str(err))
        return
    for n in got.get("notes", []):
        ctx.say(n)
    for m in got.get("missing", []):
        ctx.say("Missing: %s %s" % (m["what"], m["path"]))
    ctx.say("%d page(s) written to %s." % (got["pages"], got["path"]) if kind == "pdf" else "%d file(s) packed into %s." % (got["files"], got["path"]))


@command("sheetpublish", group=GROUP, label="Publish Sheet Set", description="Publish all or chosen sheets of a set to one PDF with a clickable index. Args: set_path, path, sheets (ids, numbers or group names), index, options.", menu="File > Publish Sheet Set...", undoable=False)
def sheetpublish(ctx):
    yield from ask_out(ctx, "pdf")


@executes("sheetpublish")
def sheetpublish_exec(ctx, args):
    return out_run(ctx, args, "pdf")


def pack_drawing(ctx, target) -> dict:
    try:
        ops.allowed(os.path.realpath(os.path.expanduser(str(target))))
        return package.drawing(ctx.doc, target)
    except SheetSetError as err:
        raise CommandError(str(err))


@command("etransmit", aliases=("packdrawing",), group=GROUP, label="Package Drawing", description="Pack the drawing with its outside drawings, pictures, PDF files, data files, plot style files and shape fonts into one zip, with a list of what is inside and what is missing. Args: path.", menu="File > Package Drawing...", undoable=False)
def etransmit(ctx):
    if not ctx.doc.path:
        raise CommandError("Save the drawing first, so that the files beside it can be found.")
    std = os.path.splitext(ctx.doc.path)[0] + ".zip"
    o = yield ctx.text("Enter path of the ZIP file to write", std)
    if o.kind not in ("text", "enter"):
        return
    told(ctx, pack_drawing(ctx, o.value if o.kind == "text" else std))


def told(ctx, got) -> None:
    for m in got["missing"]:
        ctx.say("Missing: %s %s" % (m["what"], m["path"]))
    for c in got["clashes"]:
        ctx.say(c)
    if got["unsaved"]:
        ctx.say("The package holds the drawing as it was last saved. Save it and pack again to send the latest changes.")
    if got["fonts"]:
        ctx.say("Fonts that the other computer needs itself: %s." % ", ".join(got["fonts"]))
    ctx.say("%d file(s) packed into %s." % (got["files"], got["path"]))


@executes("etransmit")
def etransmit_exec(ctx, args):
    if not ctx.doc.path:
        raise CommandError("Save the drawing first, so that the files beside it can be found.")
    got = pack_drawing(ctx, args.get("path") or os.path.splitext(ctx.doc.path)[0] + ".zip")
    told(ctx, got)
    return got


@command("sheetpackage",group=GROUP, label="Package Sheet Set", description="Pack a sheet set, its drawings and every file they need into one zip. Args: set_path, path.", menu="File > Package Sheet Set...", undoable=False)
def sheetpackage(ctx):
    yield from ask_out(ctx, "zip")


@executes("sheetpackage")
def sheetpackage_exec(ctx, args):
    return out_run(ctx, args, "zip")
