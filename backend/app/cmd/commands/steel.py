import os
import re

from app.building import model as M
from app.building import steel as S
from app.cmd.context import CommandError
from app.cmd.registry import command, executes

GROUP = "building"


def _run(ctx, fn):
    from app.bim import store as bstore

    if not bstore.is_bim(ctx.d):
        bstore.ensure(ctx.d)
    h = M.ensure(ctx.d)
    try:
        out = fn(h)
    except (M.BuildingError, S.SteelError, KeyError) as err:
        raise CommandError(str(err.args[0]) if isinstance(err, KeyError) and err.args else str(err))
    M.save(ctx.d, h)
    return out


@command("bconnect", group=GROUP, label="Steel Connection", description="Join a column and a beam with a bolted end plate, or put a base plate under a column.", menu="BIM > Steel > Connection")
def bconnect(ctx):
    k = yield ctx.keyword("Connection", ["Endplate", "Baseplate", "Fin"], default="Endplate")
    kind = k.value.lower() if k.kind == "keyword" else "endplate"
    m = yield ctx.text("Column id" if kind == "baseplate" else "Column id and beam id, separated by a space")
    if m.kind != "text":
        return
    c = bconnect_exec(ctx, {"type": kind, "members": m.value.split()})
    ctx.say("Connection %s added with %d bolts." % (c["id"], c["bolts"]["rows"] * c["bolts"]["cols"]))


@executes("bconnect")
def bconnect_exec(ctx, args):
    return _run(ctx, lambda h: M.add(h, {**args, "kind": "connection"}))


@command("brebarmesh", group=GROUP, label="Rebar Mesh", description="Fill a slab with a mesh of bars in two directions at a spacing and cover.", menu="BIM > Steel > Rebar Mesh")
def brebarmesh(ctx):
    s = yield ctx.text("Slab id")
    if s.kind != "text":
        return
    sp = yield ctx.number("Spacing (mm)", default=200, positive=True)
    d = yield ctx.number("Bar diameter (mm)", default=12, positive=True)
    made = brebarmesh_exec(ctx, {"slab": s.value.strip(), "spacing": sp.value if sp.kind == "number" else 200, "diameter": d.value if d.kind == "number" else 12})
    ctx.say("Rebar sets %s added." % ", ".join(made))


@executes("brebarmesh")
def brebarmesh_exec(ctx, args):
    return _run(ctx, lambda h: [e["id"] for e in S.mesh_for(h, str(args.get("slab") or ""), float(args.get("spacing", 200)), float(args.get("diameter", 12)), float(args.get("cover", 30)), str(args.get("layer") or "bottom"))])


@command("bnc1", group=GROUP, label="Export NC1", description="Write one DSTV NC1 file per steel member and plate into a folder.", menu="BIM > Steel > Export NC1", undoable=False)
def bnc1(ctx):
    t = yield ctx.text("Folder to write the NC1 files into")
    if t.kind != "text":
        return
    out = bnc1_exec(ctx, {"folder": t.value.strip()})
    ctx.say("Wrote %d NC1 files to %s." % (len(out["files"]), out["folder"]))


@executes("bnc1")
def bnc1_exec(ctx, args):
    from app.cmd import barred
    from app.core.outputs import OutputRefused, checked

    folder = os.path.abspath(os.path.expanduser(str(args.get("folder") or "").strip()))
    if not str(args.get("folder") or "").strip() or not os.path.isdir(os.path.dirname(folder) or "/"):
        raise CommandError("Give a folder whose parent exists.")
    why = barred.path_refusal(folder, ctx.runner)
    if why:
        raise CommandError(why)
    h = M.header(ctx.d)
    os.makedirs(folder, exist_ok=True)
    files = []
    for e in sorted(h["elements"].values(), key=lambda x: x["id"]):
        if e["kind"] in ("column", "beam") and e["profile"].get("name"):
            txt = S.nc1(h, e)
        elif e["kind"] == "connection":
            txt = S.nc1_plate(h, e)
        else:
            continue
        try:
            path = checked(os.path.join(folder, re.sub(r"[^A-Za-z0-9._-]", "_", e["id"]) + ".nc1"), (".nc1",))
        except OutputRefused as err:
            raise CommandError(str(err))
        with open(path, "w", encoding="ascii", errors="replace") as fh:
            fh.write(txt)
        files.append(path)
    if not files:
        raise CommandError("No catalogue steel members or connections to write.")
    return {"folder": folder, "files": files}
