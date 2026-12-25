from app.cmd.commands.part import run
from app.cmd.context import CommandError
from app.cmd.registry import command, executes
from app.part import edgelink


def picked(ctx, args, what):
    return args[what] if what in args else [r for r in ctx.doc.subselection.get(what) or [] if r.get("body") is not None]


@command("sketchconvert", aliases=("convertedges",), group="solids", label="Convert Edges", description="Bring edges and outlines of faces into the open sketch and keep them linked: they follow when the part changes.", menu="Draw > Modeling > Convert Edges")
def sketchconvert(ctx):
    sketchconvert_exec(ctx, {})
    yield from ()


@executes("sketchconvert")
def sketchconvert_exec(ctx, args):
    edges, faces = picked(ctx, args, "edges"), picked(ctx, args, "faces")
    if not edges and not faces:
        raise CommandError("Select the edges or faces to convert in the 3D view first.")
    out = run(edgelink.convert, ctx.doc, edges, faces, str(args.get("sketch") or ""))
    ctx.say("%d objects converted into %s, %d of them linked to the part." % (len(out["handles"]), out["label"], len(out["linked"])))
    return out
