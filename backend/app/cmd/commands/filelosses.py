from app.cmd.context import CommandError
from app.cmd.registry import command, executes
from app.interchange import losses
from app.interchange.errors import InterchangeError

ALL = ("step", "iges", "x_t", "3dm", "stl", "obj", "3mf", "glb", "ply", "dxf", "dwg")


def told(ctx, name: str) -> dict:
    try:
        kinds = ALL if not name or name.lower() == "all" else (losses.kind_of(name),)
    except InterchangeError as err:
        raise CommandError(str(err))
    chosen = {h for h in ctx.doc.selection if ctx.d.get(h) is not None and ctx.d.get(h).kind in ("solidbody", "meshbody")} or None
    out = {}
    for kind in kinds:
        found = losses.rows(ctx.d, ctx.doc, kind, chosen)
        out[kind] = found
        if not found:
            ctx.say("%s: nothing is left out." % losses.FILES[kind])
        elif len(kinds) == 1:
            for text in losses.sentences(kind, found):
                ctx.say(text)
        else:
            ctx.say("%s: %s." % (losses.FILES[kind], ", ".join(r["text"] if r["fate"] == "lost" else "%s (%s)" % (r["text"], r["how"]) for r in found)))
    return {"formats": out}


@command("filelosses", group="file", label="What a File Leaves Out", description="List what of this drawing a STEP, IGES, Parasolid, 3DM, mesh, DXF or DWG file would leave out or change, before it is written.", menu="File > What a File Leaves Out...", undoable=False)
def filelosses_cmd(ctx):
    r = yield ctx.text("Enter a file type such as step, stl or dwg, or all", "all")
    if r.kind in ("text", "enter"):
        told(ctx, str(r.value) if r.kind == "text" else "all")


@executes("filelosses")
def filelosses_exec(ctx, args):
    return told(ctx, str(args.get("format", "") or ""))
