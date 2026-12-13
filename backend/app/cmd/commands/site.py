import os

from app.cmd.context import CommandError
from app.cmd.registry import command, executes

GROUP = "building"


def _site(ctx, fn):
    from app.bim import store as bstore
    from app.site import store as S
    from app.site.tin import SiteError

    if not bstore.is_bim(ctx.d):
        bstore.ensure(ctx.d)
    St = S.header(ctx.d)
    try:
        out = fn(St)
    except (SiteError, KeyError, ValueError) as err:
        raise CommandError(str(err.args[0]) if isinstance(err, KeyError) and err.args else str(err))
    S.save(ctx.d, St)
    return out


def _path(ctx, raw: str) -> str:
    from app.cmd import barred

    p = os.path.abspath(os.path.expanduser(str(raw or "").strip()))
    why = barred.path_refusal(p, ctx.runner)
    if why:
        raise CommandError(why)
    return p


@command("bsurface", group=GROUP, label="Site Surface", description="Make a ground surface from survey points in a CSV, TXT, XYZ or LAS file.", menu="BIM > Site > Surface")
def bsurface(ctx):
    t = yield ctx.text("Point file")
    if t.kind != "text":
        return
    s = bsurface_exec(ctx, {"path": t.value})
    ctx.say("Surface %s made from %d points with %d triangles." % (s["id"], s["points"], s["triangles"]))


@executes("bsurface")
def bsurface_exec(ctx, args):
    from app.site import store as S

    path = _path(ctx, args.get("path"))
    if not os.path.isfile(path):
        raise CommandError("No point file at %s." % path)
    return _site(ctx, lambda St: S.add_surface(St, "", {"path": path, "name": args.get("name") or "Existing ground", "breaklines": args.get("breaklines") or [], "max_edge": args.get("max_edge") or 0}))


@command("blandxml", group=GROUP, label="Export LandXML", description="Write the site's surfaces and alignments to a LandXML 1.2 file.", menu="BIM > Site > Export LandXML", undoable=False)
def blandxml(ctx):
    t = yield ctx.text("LandXML file to write")
    if t.kind != "text":
        return
    out = blandxml_exec(ctx, {"path": t.value})
    ctx.say("Wrote %d alignments and %d surfaces to %s." % (out["alignments"], out["surfaces"], out["path"]))


@executes("blandxml")
def blandxml_exec(ctx, args):
    from app.core.outputs import OutputRefused, checked
    from app.site import align as A
    from app.site import store as S

    try:
        target = checked(_path(ctx, args.get("path")), (".xml",), ".xml")
    except OutputRefused as err:
        raise CommandError(str(err))
    St = S.header(ctx.d)
    text = A.to_landxml(list(St["alignments"].values()), [{"name": s["name"], "verts": s["verts"], "tris": s["tris"]} for s in St["surfaces"].values()])
    with open(target + ".part", "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(target + ".part", target)
    return {"path": target, "alignments": len(St["alignments"]), "surfaces": len(St["surfaces"])}
