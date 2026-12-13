import os

from app.cmd.context import CommandError
from app.cmd.registry import command, executes

GROUP = "building"


def _run(ctx, fn):
    from app.bim import store as bstore
    from app.building import model as M

    if not bstore.is_bim(ctx.d):
        bstore.ensure(ctx.d)
    h = M.ensure(ctx.d)
    try:
        out = fn(h)
    except (M.BuildingError, ValueError, KeyError) as err:
        raise CommandError(str(err.args[0]) if isinstance(err, KeyError) and err.args else str(err))
    M.save(ctx.d, h)
    return out


@command("bpushpull", group=GROUP, label="Push or Pull a Mass Face", description="Move a mass's top or one of its side faces, or pull part of a side face out into a wing.", menu="BIM > Concept > Push Pull")
def bpushpull(ctx):
    m = yield ctx.text("Mass id")
    if m.kind != "text":
        return
    f = yield ctx.text("Face (top, or the side face number from 0)")
    if f.kind != "text":
        return
    d = yield ctx.number("Distance (mm, negative pushes in)")
    if d.kind != "number":
        return
    out = bpushpull_exec(ctx, {"mass": m.value.strip(), "face": f.value.strip(), "distance": d.value})
    ctx.say("%s now has %d corners and a height of %.0f mm." % (out["id"], len(out["outline"]), out["height"]))


@executes("bpushpull")
def bpushpull_exec(ctx, args):
    from app.concept import shape

    face = str(args.get("face", "top")).strip().lower()
    face = "top" if face == "top" else int(face) if face.lstrip("-").isdigit() else face
    if face != "top" and not isinstance(face, int):
        raise CommandError("The face is top or a side face number.")
    return _run(ctx, lambda h: shape.push_pull(h, str(args.get("mass") or ""), face, float(args.get("distance") or 0.0), args.get("start"), args.get("end")))


@command("bdae", group=GROUP, label="Export COLLADA", description="Write the building, the site and the concept items as one COLLADA (.dae) file.", menu="BIM > Concept > Export DAE", undoable=False)
def bdae(ctx):
    t = yield ctx.text("COLLADA file to write")
    if t.kind != "text":
        return
    out = bdae_exec(ctx, {"path": t.value})
    ctx.say("Wrote %d elements to %s." % (out["elements"], out["path"]))


@executes("bdae")
def bdae_exec(ctx, args):
    from app.building import model as M
    from app.building import service as bservice
    from app.cmd import barred
    from app.concept import mesh as CM
    from app.concept import store as CS
    from app.core.outputs import OutputRefused, checked

    raw = os.path.abspath(os.path.expanduser(str(args.get("path") or "").strip()))
    why = barred.path_refusal(raw, ctx.runner)
    if why:
        raise CommandError(why)
    try:
        target = checked(raw, (".dae",), ".dae")
    except OutputRefused as err:
        raise CommandError(str(err))
    h = M.header(ctx.d)
    parts = []
    if bservice.has_geometry(h):
        parts.append(("Building", bservice.arrays("cmd", h)[1]))
    c = CM.build(CS.header(ctx.d), [])
    if len(c["verts"]):
        parts.append(("Concept", c))
    if not parts:
        raise CommandError("There is nothing to export yet.")
    with open(target + ".part", "w", encoding="utf-8") as fh:
        fh.write(CM.dae(parts))
    os.replace(target + ".part", target)
    return {"path": target, "elements": sum(len(p[1]["tstart"]) for p in parts)}
