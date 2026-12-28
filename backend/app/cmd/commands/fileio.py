import os

from app.assembly import flat
from app.cmd.context import CommandError, CommandUndone
from app.cmd import barred
from app.cmd.registry import COMMANDS, command, executes
from app.core import outputs
from app.doc.service import DocumentFault, service
from app.interchange import faults, files, losses, solidlines
from app.interchange.errors import InterchangeError, Report

OTHERS = ".sat, .sab, .x_t, .x_b, .jt, .sldprt, .sldasm, .slddrw, .skp, .rvt, .rfa, .rte, .gh, .ghx"
HINT = {"open": ".dxf, .dwg, .dwt, .svg, .svgz, .step, .iges, .3dm, .stl, .obj, .3mf, .glb, .gltf, .ply, %s or .fcad" % OTHERS, "saveas": ".fcad, .dxf, .dwg, .dwt or .3dm", "export": ".dxf, .dwg, .dwt, .svg, .png, .pdf, .step, .iges, .x_t, .3dm, .stl, .obj, .3mf, .glb or .ply", "import": ".dxf, .dwg, .svg, .svgz, .step, .iges, .3dm, .stl, .obj, .3mf, .glb, .gltf, .ply, %s" % OTHERS}


def stem(ctx) -> str:
    return os.path.splitext(os.path.basename(ctx.doc.path))[0] if ctx.doc.path else str(ctx.doc.name or "Drawing")


def ask(ctx, what, default):
    r = yield ctx.text("Enter file name (%s)" % HINT[what], default)
    if r.kind == "enter" or r.from_default:
        if default:
            why = barred.args_refusal(ctx.runner, COMMANDS[what], {"path": default})
            if why:
                raise CommandError(why)
        return default or None
    if r.kind != "text":
        return None
    return str(r.value).strip() or None


def notes_line(report) -> str:
    d = report if isinstance(report, dict) else report.to_dict()
    n = d.get("notes") or d.get("lost") or []
    return "%d note%s." % (len(n), "" if len(n) == 1 else "s") if n else ""


def allowed(ctx, full):
    why = barred.open_refusal(full, ctx.runner)
    if why:
        raise CommandError(why)


def do_open(ctx, path):
    full = os.path.realpath(os.path.expanduser(path))
    allowed(ctx, full)
    try:
        doc = service.open(full)
    except DocumentFault as err:
        raise CommandError(err.message)
    ctx.say("Opened %s." % full)
    said = getattr(doc, "notice", "")
    if said:
        ctx.say(said)
    return {"path": full, "doc": doc.id, **({"notice": said} if said else {})}


def do_saveas(ctx, path, version="", binary=False):
    try:
        path = outputs.checked(path, (".fcad", ".dxf", ".dwg", ".dwt") + files.THREEDM_EXT, ".fcad")
    except outputs.OutputRefused as err:
        raise CommandError(str(err))
    ext = files.ext_of(path)
    if ext in files.THREEDM_EXT:
        return do_export(ctx, path, version)
    try:
        if ext in (".dxf", ".dwg", ".dwt"):
            service.save_foreign(ctx.doc, path, version, binary)
        elif ext in (".svg", ".png", ".pdf", ".step", ".stp", ".iges", ".igs") + files.SOLID_EXT:
            raise CommandError("Use EXPORT to write %s files." % ext[1:].upper())
        else:
            service.save(ctx.doc, path)
    except DocumentFault as err:
        raise CommandError(err.message)
    ctx.doc.save_version = version
    ctx.doc.save_binary = bool(binary)
    ctx.say("Saved %s." % path)
    return {"path": path}


def export_interchange(ctx, path, version, binary, unit, options):
    opts = dict(options or {})
    if unit:
        opts.setdefault("unit", unit)
    chosen = [h for h in ctx.doc.selection if ctx.d.get(h) is not None and ctx.d.get(h).kind in ("solidbody", "meshbody")]
    if chosen and not flat.shown(ctx.doc)[0]:
        opts.setdefault("bodies", chosen)
    try:
        report = files.write_any(ctx.d, path, version, binary, 16, opts, ctx.doc)
    except InterchangeError as err:
        raise CommandError(str(err))
    if files.ext_of(path) in files.NEW_MESH_EXT:
        losses.tell(report, ctx.d, ctx.doc, losses.kind_of(files.ext_of(path)), opts.get("bodies"))
    ctx.say("Exported %s." % path)
    for w in report.warnings[:6]:
        ctx.say(w)
    return {"path": path, "notes": report.to_dict()}


def do_export(ctx, path, version="", binary=False, unit="", options=None):
    try:
        path = outputs.checked(path, (".dxf", ".dwg", ".dwt", ".svg", ".png", ".pdf") + tuple(files.MODEL_EXT) + files.SOLID_EXT + files.THREEDM_EXT + files.MESH_EXT, ".dxf")
    except outputs.OutputRefused as err:
        raise CommandError(str(err))
    ext = files.ext_of(path)
    if ext in files.MODEL_EXT + files.SOLID_EXT + files.NEW_MESH_EXT:
        return export_interchange(ctx, path, version, binary, unit, options)
    if ext in files.THREEDM_EXT or ext in files.MESH_EXT:
        return export_threedm_mesh(ctx, path, ext, version, binary, unit)
    if ext in files.PLOT_EXT:
        from app.cmd.commands import plot as P

        raw = {"layout": P.current_name(ctx), "path": path}
        res = P.run_plot(ctx, raw, None if ext != ".png" else "png", svg=ext == ".svg") if ext != ".pdf" else P.run_plot(ctx, raw, "pdf")
        P.echo(ctx, res)
        return P.pack(res)
    how = str((options or {}).get("solids") or "edges").lower()
    if how not in ("edges", "leave"):
        raise CommandError("The solids option is edges or leave.")
    first = Report()
    try:
        drawing = solidlines.with_edges(ctx.d, first, ctx.doc) if how == "edges" else ctx.d
        report = files.write_any(drawing, path, version, binary, doc=ctx.doc if drawing is ctx.d else None)
    except InterchangeError as err:
        raise CommandError(str(err))
    for text in first.warnings:
        report.warn(text)
    for k, n in first.converted.items():
        report.convert(k, n)
    ctx.say("Exported %s." % path)
    for w in report.warnings[:6]:
        ctx.say(w)
    return {"path": path, "notes": report.to_dict()}


def export_threedm_mesh(ctx, path, ext, version, binary, unit):
    from app.interchange.errors import Report

    d = ctx.doc.drawing
    report = Report()
    chosen = [e for e in (d.get(h) for h in ctx.doc.selection) if e is not None]
    try:
        with faults.writing(path) as tmp:
            if not chosen:
                d = flat.drawing(ctx.doc, report)[0]
            if ext in files.THREEDM_EXT:
                from app.interchange import threedm

                try:
                    number = int(version) if version else 0
                except ValueError:
                    raise CommandError('The 3DM archive version "%s" is not a number. Use 0 for the latest or a number from 2 up.' % version)
                threedm.write(d, tmp, report, number, unit, chosen or None)["path"] = path
            else:
                from app.meshes import files as mesh_files

                bodies = [e for e in (chosen or d.entities("model")) if e.kind in ("meshbody", "solidbody")]
                res = mesh_files.write_file(d, tmp, bodies, str(version).lower() != "ascii", unit)
                res["path"] = path
                report.lost(res["lost"])
                report.note("%d triangles written as %s." % (res["triangles"], res["form"]))
                if res["beside"]:
                    report.note("Written beside it: %s." % ", ".join(res["beside"]))
                report.warn("%s carries no unit; one unit in this file is %g mm, so say so to whoever opens it." % (ext[1:].upper(), res["unit_mm"]))
                report.extra["mesh"] = res
                losses.tell(report, ctx.doc.drawing, ctx.doc, losses.kind_of(ext), ctx.doc.selection if chosen else None)
    except InterchangeError as err:
        raise CommandError(str(err))
    ctx.say("Exported %s." % path)
    for w in report.warnings[:6]:
        ctx.say(w)
    return {"path": path, "notes": report.to_dict()}


def do_import(ctx, path, recover=False, unit="", options=None):
    allowed(ctx, os.path.expanduser(path))
    try:
        out = files.merge_into(ctx.doc, path, "IMPORT", recover, unit, options)
    except InterchangeError as err:
        raise CommandUndone(str(err))
    ctx.say("Imported %s." % path)
    for w in out["report"]["warnings"][:6]:
        ctx.say(w)
    return out


@command("open", group="file", label="Open", description="Open a drawing file.", menu="File > Open...", undoable=False, repeatable=False)
def open_cmd(ctx):
    path = yield from ask(ctx, "open", None)
    if path:
        do_open(ctx, path)


@executes("open")
def open_exec(ctx, args):
    return do_open(ctx, str(args.get("path", "")))


@command("saveas", group="file", label="Save As", description="Save the drawing under a new name, in the format its extension names.", menu="File > Save As...", undoable=False, repeatable=False)
def saveas_cmd(ctx):
    path = yield from ask(ctx, "saveas", os.path.join(os.path.dirname(os.path.abspath(ctx.doc.path)) if ctx.doc.path else os.path.expanduser("~"), stem(ctx) + ".fcad"))
    if path:
        do_saveas(ctx, path)


@executes("saveas")
def saveas_exec(ctx, args):
    return do_saveas(ctx, str(args.get("path", "")), str(args.get("version", "") or ""), bool(args.get("binary", False)))


@command("export", group="file", label="Export", description="Write the drawing as DXF, DWG, SVG, PNG or PDF, by the file name's extension.", menu="File > Export...", undoable=False, repeatable=False)
def export_cmd(ctx):
    path = yield from ask(ctx, "export", os.path.join(os.path.dirname(os.path.abspath(ctx.doc.path)) if ctx.doc.path else os.path.expanduser("~"), stem(ctx) + ".dxf"))
    if path:
        do_export(ctx, path)


@executes("export")
def export_exec(ctx, args):
    return do_export(ctx, str(args.get("path", "")), str(args.get("version", "") or ""), bool(args.get("binary", False)), str(args.get("unit", "") or ""), args.get("options") if isinstance(args.get("options"), dict) else None)


@command("import", group="file", label="Import", description="Bring a DXF, DWG or SVG file into the current drawing.", menu="File > Import...", undoable=True, repeatable=False)
def import_cmd(ctx):
    path = yield from ask(ctx, "import", None)
    if path:
        do_import(ctx, path)


@executes("import")
def import_exec(ctx, args):
    return do_import(ctx, str(args.get("path", "")), bool(args.get("recover", False)), str(args.get("unit", "") or ""), args.get("options") if isinstance(args.get("options"), dict) else None)
