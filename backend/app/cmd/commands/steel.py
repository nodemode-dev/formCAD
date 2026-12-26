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
    from app.building import detailing

    def join(h):
        cn = M.add(h, {**args, "kind": "connection"})
        detailing.cut_for(h, cn)
        return cn

    return _run(ctx, join)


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


def _with_sheets(ctx, fn):
    from app.building import designer
    from app.building import sheets as SH

    def run(h):
        S_ = SH.header(ctx.d)
        designer.DOC.set(ctx.doc)
        out = fn(h, S_)
        SH.save(ctx.d, S_)
        return out

    return _run(ctx, run)


def _faults(out: dict) -> str:
    if not out["failing"]:
        return ""
    return " The check finds %d faults in the joints: %s." % (out["failing"], "; ".join("%s %s" % (r["connection"], r["check"]) for r in out["problems"][:5]))


@command("bsteelset", group=GROUP, label="Steel Drawing Set", description="Make every drawing of the steel frame in one step: arrangement, assemblies and plates. A second run adds what is new.", menu="BIM > Steel > Drawing Set")
def bsteelset(ctx):
    out = bsteelset_exec(ctx, {})
    ctx.say("%d sheets made, %d in the set.%s" % (len(out["made"]), out["sheets"], _faults(out)))


@executes("bsteelset")
def bsteelset_exec(ctx, args):
    from app.building import steelset

    return _with_sheets(ctx, lambda h, S_: steelset.make(h, S_, str(args.get("paper") or ""), bool(args.get("parts", True))))


@command("bsteelissue", group=GROUP, label="Issue Steel Sheets", description="Give the next revision letter to every steel sheet that is new or changed since it was issued.", menu="BIM > Steel > Issue Sheets")
def bsteelissue(ctx):
    from app.building import steelset

    t = yield ctx.text("Reason for the issue", default="First issue")
    found = _run(ctx, steelset._found)
    if found["failing"]:
        ctx.say(_faults(found).strip())
        a = yield ctx.keyword("Issue the sheets with these faults", ["Yes", "No"], "No")
        if a.value != "Yes":
            return
    out = bsteelissue_exec(ctx, {"text": t.value if t.kind == "text" else "", "anyway": bool(found["failing"])})
    ctx.say("Issued: %s." % ", ".join("%s %s" % (r["number"], r["revision"]) for r in out["issued"]))


@executes("bsteelissue")
def bsteelissue_exec(ctx, args):
    from app.building import steelset

    return _with_sheets(ctx, lambda h, S_: steelset.issue(h, S_, *(str(args.get(k) or "") for k in ("text", "by", "date")), bool(args.get("anyway"))))


@command("bnc1in", group=GROUP, label="NC1 Into The Model", description="Read an NC1 file, or every NC1 file of a folder, as steel members with their holes, copes and angled ends.", menu="BIM > Steel > Read NC1")
def bnc1in(ctx):
    t = yield ctx.text("NC1 file or a folder of them")
    if t.kind != "text":
        return
    out = bnc1in_exec(ctx, {"paths": [t.value.strip()]})
    ctx.say("%d members from %d files.%s" % (out["members"], len(out["made"]), "".join(" %s: %s" % (x["file"], x["why"]) for x in out["left"][:3])))


@executes("bnc1in")
def bnc1in_exec(ctx, args):
    from app.building import ncread
    from app.building.nc1 import Nc1Error
    from app.cmd import barred

    def guard(path):
        why = barred.path_refusal(path, ctx.runner)
        if why:
            raise CommandError(why)

    paths = args.get("paths") or [args.get("path")]
    try:
        files = ncread.read_files([p for p in paths if p], guard)
        return _run(ctx, lambda h: ncread.bring(h, files, str(args.get("storey") or ""), args.get("at"), bool(args.get("copies", True))))
    except (Nc1Error, OSError) as err:
        raise CommandError(str(err))


@command("bnc1", group=GROUP, label="Export NC1", description="Write one DSTV NC1 file per steel member and plate into a folder.", menu="BIM > Steel > Export NC1", undoable=False)
def bnc1(ctx):
    t = yield ctx.text("Folder to write the NC1 files into")
    if t.kind != "text":
        return
    out = bnc1_exec(ctx, {"folder": t.value.strip()})
    ctx.say("Wrote %d NC1 files to %s.%s" % (len(out["files"]), out["folder"], "".join(" Not written: %s, %s." % (x["piece"], x["why"].rstrip(".")) for x in out["left"][:5])))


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
    from app.building import nc1

    h = M.header(ctx.d)
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError as err:
        raise CommandError("The folder %s cannot be made: %s." % (folder, err.strerror or err))
    files, left = [], []
    for name, txt in nc1.pieces(h, None, (h.get("project") or {}).get("name") or "FormCAD", left):
        try:
            path = checked(os.path.join(folder, re.sub(r"[^A-Za-z0-9._-]", "_", name) + ".nc1"), (".nc1",))
        except OutputRefused as err:
            raise CommandError(str(err))
        with open(path, "w", encoding="ascii", errors="replace") as fh:
            fh.write(txt)
        files.append(path)
    if not files:
        raise CommandError("; ".join("%s: %s" % (x["piece"], x["why"]) for x in left[:3]) or "No catalogue steel members or connections to write.")
    return {"folder": folder, "files": files, "left": left}
