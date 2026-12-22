from app.cmd.context import CommandError
from app.cmd.registry import command, executes
from app.doc import events
from app.standards import batch as B
from app.standards import check as K
from app.standards.check import StandardsError

GROUP = "format"
FILE_KEY = "STANDARDSFILE"
SKIP_KEY = "STANDARDSIGNORE"
CURRENT = ("CLAYER", "TEXTSTYLE", "DIMSTYLE", "CELTYPE")


def allowed(path) -> None:
    from app.cmd import barred

    why = barred.path_refusal(str(path or ""))
    if why:
        raise StandardsError(why)


def standard_of(ctx, args) -> dict:
    path = str(args.get("standard") or ctx.d.header.get(FILE_KEY) or "")
    if not path:
        raise StandardsError("Give the standards file; none is linked to this drawing.")
    from app.doc import underlays as U

    full = U.resolve(path, U.folder_of(ctx.doc))
    allowed(full)
    return K.load(full)


def skipped(ctx) -> list:
    got = ctx.d.header.get(SKIP_KEY)
    return [str(v) for v in got] if isinstance(got, list) else []


def link(ctx, args) -> dict:
    from app.doc import underlays as U

    path = args.get("standard")
    if path in ("", None):
        ctx.d.set_header(FILE_KEY, "")
        return {"standard": ""}
    full = U.resolve(str(path), U.folder_of(ctx.doc))
    allowed(full)
    std = K.load(full)
    ctx.d.set_header(FILE_KEY, U.stored(std["path"], U.folder_of(ctx.doc)))
    return {"standard": std["path"], "name": std["name"]}


def save_from(ctx, args) -> dict:
    allowed(args.get("path"))
    std = K.take(ctx.d, str(args.get("name") or ctx.doc.name), args.get("rules"))
    return {"path": K.save(std, args.get("path")), **{t: len(std[t]) for t in K.TABLES}}


def report(ctx, args) -> dict:
    std = standard_of(ctx, args)
    found = K.check(ctx.d, std, skipped(ctx))
    return {"standard": std["name"], "path": std["path"], "rules": std["rules"], "names": {t: [r["name"] for r in std[t]] for t in K.TABLES}, "problems": found, "count": sum(1 for p in found if not p["ignored"])}


def mend(ctx, args) -> dict:
    std = standard_of(ctx, args)
    ids = args.get("ids")
    if ids is None:
        off = set(skipped(ctx))
        ids = [p["id"] for p in K.check(ctx.d, std) if p["id"] not in off]
    before = {k: ctx.d.header.get(k) for k in CURRENT}
    out = K.fix(ctx.d, std, [str(i) for i in ids], args.get("replace"))
    for k, v in before.items():
        if ctx.d.header.get(k) != v:
            events.publish({"type": "sysvar", "name": k, "value": ctx.d.header.get(k), "doc": ctx.doc.id})
    return out


def leave(ctx, args) -> dict:
    have = skipped(ctx)
    ids = [str(i) for i in args.get("ids") or []]
    keep = [i for i in have if i not in ids] if args.get("ignore") is False else have + [i for i in ids if i not in have]
    ctx.d.set_header(SKIP_KEY, keep)
    return {"ignored": keep}


ACTIONS = {"check": report, "fix": mend, "ignore": leave, "link": link, "save": save_from}


def act(ctx, args) -> dict:
    fn = ACTIONS.get(str(args.get("action") or "check").lower())
    if fn is None:
        raise CommandError("The action is one of %s." % ", ".join(ACTIONS))
    try:
        return fn(ctx, args)
    except StandardsError as err:
        raise CommandError(str(err))


@command("standards", aliases=("sta",), group=GROUP, label="Check Standards", description="Compare the drawing's layers, text styles, dimension styles and linetypes with a standards file or drawing, and fix what differs. Args: action (check, fix, ignore, link, save), standard (file), ids and replace {id: name} for fix, ids and ignore for ignore, path, name and rules {unknown, missing, objects} for save.", menu="Tools > Check Standards...")
def standards(ctx):
    k = yield ctx.keyword("Standards option", ["Link", "Check", "Fix all", "Save"], "Check")
    if k.kind not in ("keyword", "enter", "text"):
        return
    word = "Check" if k.kind == "enter" else str(k.value)
    args = {}
    if word == "Save":
        p = yield ctx.text("Enter path of the standards file to write")
        if p.kind != "text":
            return
        args = {"action": "save", "path": p.value}
    elif word == "Link" or not ctx.d.header.get(FILE_KEY):
        p = yield ctx.text("Enter path of the standards file or drawing")
        if p.kind != "text":
            return
        try:
            got = act(ctx, {"action": "link", "standard": p.value})
        except CommandError as err:
            ctx.say(str(err))
            return
        ctx.say("Standard %s linked." % got["name"])
    if word == "Fix all":
        args["action"] = "fix"
    try:
        got = act(ctx, args)
    except CommandError as err:
        ctx.say(str(err))
        return
    if "problems" in got:
        for p in got["problems"]:
            ctx.say(p["text"] + (" (ignored)" if p["ignored"] else ""))
        ctx.say("%d problem(s) against %s." % (got["count"], got["standard"]))
    elif "fixed" in got:
        ctx.say("%d problem(s) fixed." % len(got["fixed"]))
        for x in got["left"]:
            ctx.say(x["why"])
    else:
        ctx.say("Standards file written to %s." % got["path"])


@executes("standards")
def standards_exec(ctx, args):
    return act(ctx, args)


@command("standardsbatch", group=GROUP, label="Check Standards of Many Drawings", description="Check many drawings against a standards file without opening them, and write a report. Args: standard, files (drawings, folders or sheet sets), fix (formCAD drawings only, a backup is kept), out (.html, .csv or .txt).", menu="Tools > Check Standards of Many Drawings...", undoable=False)
def standardsbatch(ctx):
    s = yield ctx.text("Enter path of the standards file", str(ctx.d.header.get(FILE_KEY) or "") or None)
    if s.kind not in ("text", "enter"):
        return
    f = yield ctx.text("Enter path of a folder, sheet set or drawing file")
    if f.kind != "text":
        return
    r = yield ctx.text("Enter path of the report file or <none>")
    try:
        got = many(ctx, {"standard": s.value if s.kind == "text" else None, "files": [f.value], "out": r.value if r.kind == "text" else ""})
    except CommandError as err:
        ctx.say(str(err))
        return
    for line in B.text_of(got).splitlines():
        ctx.say(line)


def many(ctx, args) -> dict:
    try:
        std = standard_of(ctx, args)
        files = B.expand(args.get("files"))
        for f in files:
            allowed(f)
        if args.get("out"):
            allowed(args["out"])
        return B.run(std, files, bool(args.get("fix")), str(args.get("out") or ""))
    except StandardsError as err:
        raise CommandError(str(err))


@executes("standardsbatch")
def standardsbatch_exec(ctx, args):
    return many(ctx, args)
