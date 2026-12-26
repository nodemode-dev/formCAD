from app.building import data, query
from app.building import model as M
from app.cmd.context import CommandError
from app.cmd.registry import command, executes

GROUP = "building"


@command("bfind", group=GROUP, label="Find Building Elements", description="Find building elements from a plain sentence, such as doors wider than 900 on level 1, and select them.", menu="BIM > Data > Find")
def bfind(ctx):
    t = yield ctx.text("What to find")
    if t.kind != "text":
        return
    out = bfind_exec(ctx, {"text": t.value})
    ctx.say("%d found (%s): %s" % (out["count"], out["understood"], " ".join(out["ids"][:40]) + (" ..." if out["count"] > 40 else "")))


@executes("bfind")
def bfind_exec(ctx, args):
    try:
        return query.run(M.header(ctx.d), str(args.get("text") or ""))
    except (data.DataError, KeyError) as err:
        raise CommandError(str(err))


@command("bids", group=GROUP, label="Check Building against IDS", description="Check the building against an IDS file of information requirements, as its IFC export would be, and name the elements that fail.", menu="BIM > Data > Check IDS", undoable=False)
def bids(ctx):
    t = yield ctx.text("IDS file with the requirements (.ids)")
    if t.kind != "text":
        return
    out = bids_exec(ctx, {"ids_path": t.value.strip()})
    for s in out["specifications"]:
        ctx.say("%s: %s, %d of %d pass." % (s["name"], "passed" if s["status"] else "failed", s["passed"], s["applicable"]))
    bad = sorted({r["element"] or r["name"] for s in out["specifications"] for q in s["requirements"] for r in q["failed"]})
    ctx.say("The building meets the IDS file." if out["passed"] else "%d elements fail: %s" % (len(bad), " ".join(bad[:40]) + (" ..." if len(bad) > 40 else "")))


@executes("bids")
def bids_exec(ctx, args):
    from app.bim import requirements
    from app.bim.store import BimStoreError
    from app.building import identity
    from app.cmd import barred
    from app.routers.bim import _ids_path
    from app.services import bim

    try:
        path = _ids_path(str(args.get("ids_path") or args.get("path") or ""))
        why = barred.path_refusal(path, ctx.runner)
        if why:
            raise CommandError(why)
        return requirements.check(M.header(ctx.d), identity.of(ctx.d), path, str(args.get("schema") or "IFC4"))
    except (BimStoreError, bim.BimError, KeyError, M.BuildingError) as err:
        raise CommandError(str(err))


@command("bcobie",group=GROUP, label="Export COBie", description="Write the building's floors, spaces, types and components as a COBie workbook.", menu="BIM > Data > Export COBie", undoable=False)
def bcobie(ctx):
    t = yield ctx.text("COBie workbook to write (.xlsx)")
    if t.kind != "text":
        return
    out = bcobie_exec(ctx, {"path": t.value.strip()})
    ctx.say("Wrote %s: %d floors, %d spaces, %d types, %d components." % (out["path"], out["floors"], out["spaces"], out["types"], out["components"]))


@executes("bcobie")
def bcobie_exec(ctx, args):
    from app.cmd import barred
    from app.core.outputs import OutputRefused, checked

    try:
        target = checked(str(args.get("path") or ""), (".xlsx",), ".xlsx")
    except OutputRefused as err:
        raise CommandError(str(err))
    why = barred.path_refusal(target, ctx.runner)
    if why:
        raise CommandError(why)
    return data.cobie(M.header(ctx.d), target, "", ctx.d)
