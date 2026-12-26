import copy
import os

from app.core import plaintext
from app.interchange import dwg, dwgfast, dwgkept, dwgstraight, dxfcommon, faults, foreign, whatis
from app.interchange.errors import InterchangeError, Report, in_plain_words
from app.interchange.steady import steady

MODEL_EXT = (".step", ".stp", ".iges", ".igs")
THREEDM_EXT = (".3dm",)
NEW_MESH_EXT = (".3mf", ".glb", ".gltf", ".ply")
MESH_EXT = (".stl", ".obj") + NEW_MESH_EXT
READ_EXT = (".dxf", ".dwg", ".dwt", ".svg", ".svgz") + MODEL_EXT + THREEDM_EXT + MESH_EXT + foreign.EXT
SOLID_EXT = (".x_t", ".brep")
DRAWING_EXT = (".dxf", ".dwt", ".dwg")
DROPPED_WORDS = {"solidbody": "solids and surfaces", "meshbody": "meshes", "nurbscurve": "3D curves", "subdbody": "subdivision bodies", "sketch": "sketches",
                 "building": "building elements", "underlay": "attached sheets", "IMAGE": "pictures", "layouts": "layouts", "hatch": "hatches", "ray": "rays",
                 "xline": "construction lines", "leader": "leaders", "mleader": "multileaders", "mline": "multilines", "wipeout": "wipeouts", "table": "tables",
                 "assoc_array": "arrays", "region": "regions", "part of a dynamic block": "parts of dynamic blocks", "object of another program": "objects of other programs"}
WRITE_EXT = (".dxf", ".dwg", ".dwt", ".svg", ".png", ".pdf") + MODEL_EXT + SOLID_EXT + THREEDM_EXT + MESH_EXT
PLOT_EXT = (".svg", ".png", ".pdf")
NATIVE = ".fcad"
MERGED = ("layers", "linetypes", "textstyles", "dimstyles", "mleaderstyles", "tablestyles", "mlinestyles", "scales")


def ext_of(path: str) -> str:
    return os.path.splitext(str(path).strip())[1].lower()


def sniff(path: str) -> str:
    try:
        with open(path, "rb") as fh:
            head = fh.read(32)
    except OSError as err:
        raise InterchangeError("Cannot open the file: %s" % err, "io")
    if head.startswith(b"AC10") or head.startswith(b"AC1."):
        return ".dwg"
    if head.startswith(b"AutoCAD Binary DXF"):
        return ".dxf"
    if head[:2] == b"\x1f\x8b":
        return ".svgz"
    if head.lstrip()[:5] == b"<?xml" or b"<svg" in head:
        return ".svg"
    return ""


def detect(path: str) -> str:
    e = ext_of(path)
    if e in READ_EXT or e == NATIVE:
        return e
    if e == "":
        return ".dxf"
    guess = sniff(path) if os.path.isfile(path) else ""
    if guess:
        return guess
    raise InterchangeError(whatis.refusal(path) or 'Files of type "%s" are not supported.' % e, "unsupported")


MODEL_OPTIONS = {
    "step": ["schema", "unit", "pmi", "bodies"],
    "iges": ["unit", "bodies"],
    "xt": ["bodies"],
    "solidworks": ["configuration"],
    "3mf": ["unit", "linear", "angular", "bodies"],
    "glb": ["linear", "angular", "bodies"],
    "ply": ["unit", "binary", "linear", "angular", "bodies"],
}


def formats() -> dict:
    read = [(".dxf", "DXF", "drawing"), (".dwg", "DWG", "drawing"), (".dwt", "Drawing template", "drawing"), (".svg", "SVG", "drawing"), (".svgz", "SVGZ", "drawing"), (".step", "STEP (needs the kernel)", "step"), (".stp", "STEP (needs the kernel)", "step"), (".iges", "IGES (needs the kernel)", "iges"), (".igs", "IGES (needs the kernel)", "iges"), (".3dm", "3DM (needs the kernel)", "3dm"), (".stl", "STL mesh", "mesh"), (".obj", "OBJ mesh", "mesh"), (".3mf", "3MF mesh", "3mf"), (".glb", "glTF binary", "glb"), (".gltf", "glTF", "glb"), (".ply", "PLY mesh", "ply")] + foreign.FORMATS
    write = [(".dxf", "DXF", "drawing"), (".dwg", "DWG", "drawing"), (".dwt", "Drawing template", "drawing"), (".svg", "SVG", "drawing"), (".png", "PNG", "drawing"), (".pdf", "PDF", "drawing"), (".step", "STEP (needs the kernel)", "step"), (".stp", "STEP (needs the kernel)", "step"), (".iges", "IGES (needs the kernel)", "iges"), (".igs", "IGES (needs the kernel)", "iges"), (".x_t", "Parasolid text (needs the kernel)", "xt"), (".brep", "Kernel shape text (needs the kernel)", "brep"), (".3dm", "3DM (needs the kernel)", "3dm"), (".stl", "STL mesh", "mesh"), (".obj", "OBJ mesh", "mesh"), (".3mf", "3MF mesh", "3mf"), (".glb", "glTF binary", "glb"), (".ply", "PLY mesh", "ply")]
    return {
        "read": [{"ext": e, "name": n, "kind": k, "options": MODEL_OPTIONS.get(k, [])} for e, n, k in read],
        "write": [{"ext": e, "name": n, "kind": k, "options": MODEL_OPTIONS.get(k, [])} for e, n, k in write],
        "versions": list(dxfcommon.VERSION_ORDER),
        "schemas": [{"id": "ap203", "name": "AP203"}, {"id": "ap214", "name": "AP214 (default)"}, {"id": "ap242", "name": "AP242 (DIS schema, carries PMI)"}],
        "units": ["mm", "cm", "m", "in", "ft", "um"],
    }


def svg_drawing(path: str, report: Report):
    from app.doc.model import Drawing
    from app.interchange import svg_import
    from app.doc import tables as T

    ents, layers, page, rep = svg_import.import_svg(path, report)
    d = Drawing(True)
    for name in layers:
        d.table_set("layers", T.new_layer(name))
    for e in ents:
        d.add_entity(e, "model")
    return d


def model_drawing(path: str, kind: str, report: Report, target=None, options=None):
    from app.interchange import stepio

    return stepio.read_into(path, kind, report, target, options)


def keep_version(d, path: str, report: Report) -> None:
    """A DWG file is saved again in the version it has. The text it passes through on its way in is of another one."""
    with open(path, "rb") as fh:
        tag = fh.read(6).decode("ascii", "replace")
    d.foreign["dxf"] = {**(d.foreign.get("dxf") or {}), "acadver": tag}
    if tag < "AC1015":
        report.note("This drawing is older than DWG 2000. FormCAD saves it as DWG 2000, the oldest version it writes.")


CUT = "%s was cut off before its end, and the drawing holds only the part that could be read. Saving it here would replace the rest for good. Save it under another name."


def refuse_cut(drawing, target: str) -> None:
    """A file that came in cut off is not replaced by what is left of it."""
    if getattr(drawing, "cut_from", "") == target and os.path.lexists(target):
        raise InterchangeError(CUT % os.path.basename(target), "cutoff")


@steady
@in_plain_words
def read_any(path: str, recover: bool = False, report: Report | None = None, unit: str = "", target=None, options=None):
    report = report or Report()
    unit = str(unit or (options or {}).get("unit") or "")
    from app.interchange.fileunits import ALIASES

    unit = ALIASES.get(unit.strip().lower(), unit)
    full =os.path.realpath(os.path.expanduser(path))
    if not os.path.isfile(full):
        raise InterchangeError('Cannot find the file "%s".' % path, "missing")
    kind = detect(full)
    from app.interchange import dxf_read

    if kind in (".dxf", ".dwt"):
        d, _ = dxf_read.read_file(full, recover, report)
        if "end of the file" in report.dropped:
            d.cut_from = full
    elif kind == ".dwg":
        held = dwgfast.Held()
        produced, work = dwg.dwg_to_dxf(full, report=report, held=held)
        try:
            d, _ = dxf_read.read_file(produced, recover, report, held)
            dwgfast.merge(d, held, report)
            dwgkept.dress(d)
            keep_version(d, full, report)
        finally:
            import shutil

            shutil.rmtree(work, ignore_errors=True)
    elif kind in (".svg", ".svgz"):
        d = svg_drawing(full, report)
    elif kind in MODEL_EXT:
        d = model_drawing(full, kind, report, target, options)
    elif kind in THREEDM_EXT:
        from app.interchange import threedm

        d = threedm.read_drawing(full, report, target)
    elif kind in NEW_MESH_EXT:
        from app.meshes import exchange

        d = exchange.mesh_drawing_new(full, report, unit, target, options)
    elif kind in MESH_EXT:
        from app.meshes import files as mesh_files

        d = mesh_files.mesh_drawing(full, report, unit, target)
    elif kind in foreign.READERS:
        d = foreign.READERS[kind](full, report, target, options)
    else:
        raise InterchangeError("Files of this type are not read here.", "unsupported")
    from app.doc.kinds import blockcache

    if kind not in (".dxf", ".dwt", ".dwg"):
        plaintext.clean_drawing(d)
    blockcache.refresh_all(d)
    return d, report, kind


@steady
def write_any(drawing, path: str, version: str = "", binary: bool = False, precision: int = 16, options=None, doc=None, before=None) -> Report:
    if ext_of(path) not in WRITE_EXT or ext_of(path) in PLOT_EXT:
        raise InterchangeError('Files of type "%s" cannot be written here.' % (ext_of(path) or "this"), "unsupported")
    with faults.writing(path, before) as tmp:
        report = _write(drawing, tmp, version, binary, precision, options, doc)
    for part in ("mesh", "threedm"):
        if part in report.extra:
            report.extra[part]["path"] = path
    return report


def drop_unwritten(drawing, report: Report, doc) -> int:
    """Counts what a DXF or DWG file leaves out before the drawing itself is written. Returns the number of solids in components."""
    from app.assembly import flat

    parts = len(flat.shown(doc)[0])
    if parts:
        report.drop("solidbody", parts)
    if elements := len((drawing.header.get("BUILDING") or {}).get("elements") or ()):
        report.drop("building", elements)
    return parts


def tell_older(drawing, version: str, report: Report) -> None:
    """Version 2000 and older files have no true colours and no transparency."""
    if not version or dxfcommon.version_rank(version) > dxfcommon.version_rank("R2000"):
        return
    ents, layers = drawing.ents.values(), drawing.tables["layers"].values()
    true = sum(type(e.color) is str for e in ents) + sum(type(r.get("color")) is str for r in layers)
    glass = sum(type(e.transparency) in (int, float) and e.transparency > 0 for e in ents) + sum(bool(r.get("transparency")) for r in layers)
    if true:
        report.convert("true colour to the nearest of 255 colours", true)
    if glass:
        report.convert("transparent object or layer to a solid one", glass)


def foretell(drawing, ext: str, version: str, report: Report) -> int:
    """For the check before a save: counts what a DWG file of `version` will leave out beyond what the DXF writer counts. Returns the
    year of the DWG file, which that writer needs to know."""
    from app.interchange import dwgraw, dxfobjs

    year = dwg.year_of(version or "R2018") if ext == ".dwg" else 0
    kept = drawing.foreign.get(dxfobjs.KEY) if year and isinstance(drawing.foreign, dict) else None
    for name in dwgraw.bound((kept or {}).get("items") or {}, year):
        report.drop(name)
    return year


def tell_left_out(report: Report, drawing, doc, kind: str, chosen=None) -> None:
    from importlib.util import find_spec

    if find_spec("app.interchange.losses") is None:
        return
    from app.interchange import losses

    losses.tell(report, drawing, doc, losses.kind_of(kind), chosen)


def for_export(doc, path: str, options=None, report: Report | None = None) -> tuple:
    """What an export writes: the drawing with the edges of its solids in their place for DXF and DWG, the document itself otherwise."""
    from importlib.util import find_spec

    if ext_of(path) not in DRAWING_EXT or (options or {}).get("solids") == "leave" or find_spec("app.interchange.solidlines") is None:
        return doc.drawing, doc
    from app.interchange import solidlines

    drawing = solidlines.with_edges(doc.drawing, report or Report(), doc)
    return drawing, doc if drawing is doc.drawing else None


def in_words(dropped: dict) -> str:
    return ", ".join("%s (%d)" % (DROPPED_WORDS.get(k) or str(k).replace("_", " "), n) for k, n in sorted(dropped.items(), key=lambda kv: (-kv[1], kv[0])) if n > 0)


def tell_dropped(report: Report, parts: int) -> Report:
    left = {k: n - (parts if k == "solidbody" else 0) for k, n in report.dropped.items() if k != "building"}
    if words := in_words(left):
        report.warnings.insert(0, "Not in the file: %s. Save the drawing as .fcad to keep them." % words)
    return report


def _write(drawing, path: str, version: str, binary: bool, precision: int, options, doc) -> Report:
    report = Report()
    kind = ext_of(path)
    from app.assembly import flat
    from app.interchange import dxf_write

    ver = dxfcommon.parse_version(version) if version else ""
    if kind in MODEL_EXT:
        from app.interchange import stepio

        opts = dict(options or {})
        if version and not opts.get("schema"):
            opts["schema"] = str(version).lower()
        stepio.write_file(drawing, path, report, opts, doc)
        return report
    if kind == ".brep":
        from app.interchange.brep import shapefile

        shapefile.write_file(drawing, path, report, options, doc)
        return report
    if kind in SOLID_EXT:
        from app.interchange.xt import export

        export.write_file(drawing, path, report, options, doc)
        return report
    if kind in NEW_MESH_EXT:
        from app.meshes import exchange

        opts = dict(options or {})
        opts.setdefault("binary", bool(binary) or str(version).lower() != "ascii")
        chosen = opts.get("bodies")
        tell_left_out(report, drawing, doc, kind, chosen)
        if doc is not None:
            drawing, chosen = flat.drawing(doc, report, chosen)
        ents = [e for e in drawing.entities("model") if e.kind in ("meshbody", "solidbody") and (not chosen or e.handle in {int(h) for h in chosen})]
        res = exchange.write_new(drawing, path, ents, opts, report)
        report.note("%d triangles written as %s." % (res["triangles"], res["form"]))
        report.extra["mesh"] = res
        return report
    if version and not ver and kind not in THREEDM_EXT + MESH_EXT:
        raise InterchangeError('Unknown DXF version "%s". Use one of %s.' % (version, ", ".join(dxfcommon.VERSION_ORDER)), "badversion")
    if kind in DRAWING_EXT and (parts := drop_unwritten(drawing, report, doc)):
        report.warn("%d solid%s of the components %s not in the file: DXF and DWG are written without solids. Choose STEP, 3DM or a mesh format for them." % (parts, "" if parts == 1 else "s", "is" if parts == 1 else "are"))
    if kind in (".dxf", ".dwt", ".dwg") and drawing.header.get("BUILDING"):
        from app.building import planfile

        own = bool(drawing.ents)
        drawn = planfile.plans(drawing, report)
        if not own and (drawn is None or not drawn.ents):
            raise InterchangeError("DXF and DWG hold no building elements, and no storey has anything to draw in plan. Choose IFC, or publish the sheets.", "empty")
        if drawn is None:
            report.warn("DXF and DWG hold no building elements; the building is not in the file. Choose IFC to keep it.")
        drawing = drawn or drawing
    if kind in DRAWING_EXT:
        tell_older(drawing, ver, report)
    if kind in (".dxf", ".dwt"):
        dxf_write.write_file(drawing, path, ver, report, precision, binary)
        return tell_dropped(report, parts)
    if kind == ".dwg":
        import tempfile

        with tempfile.TemporaryDirectory(prefix="fcdwgw_") as tmp:
            mid = os.path.join(tmp, "tmp.dxf")
            year = dwg.year_of(ver or "R2018")
            held = {} if year else None
            middle = dwg.mid_version(ver or "R2018")
            stands = None
            if year and not dwg.load_settings()["dwgEnabled"]:
                drawing, stands = dwgstraight.split(drawing, middle, report)
            dxf_write.write_file(drawing, mid, middle, report, precision, dwg_year=year, held=held)
            for n in dwg.dxf_to_dwg(mid, path, ver or "R2018", held=held, report=report, stands=stands):
                report.note(n)
        return tell_dropped(report, parts)
    if kind in THREEDM_EXT:
        from app.interchange import threedm

        try:
            number = int(version) if version else 0
        except ValueError:
            raise InterchangeError('The 3DM archive version "%s" is not a number. Use 0 for the latest or a number from 2 up.' % version, "badversion")
        threedm.write(flat.drawing(doc, report)[0] if doc is not None else drawing, path, report, number)
        return report
    if kind in MESH_EXT:
        from app.meshes import files as mesh_files

        tell_left_out(report, drawing, doc, kind, (options or {}).get("bodies"))
        if doc is not None:
            drawing = flat.drawing(doc, report)[0]
        bodies = [e for e in drawing.entities("model") if e.kind in ("meshbody", "solidbody")]
        res = mesh_files.write_file(drawing, path, bodies, str(version).lower() != "ascii")
        report.lost(res["lost"])
        report.note("%d triangles written as %s." % (res["triangles"], res["form"]))
        if res["beside"]:
            report.note("Written beside it: %s." % ", ".join(res["beside"]))
    return report


def merge_into(doc, path: str, label: str = "IMPORT", recover: bool = False, unit: str = "", options=None) -> dict:
    src, report, kind = read_any(path, recover, None, unit, doc.drawing, options)
    try:
        added = _merge(doc, src, kind, label)
    except Exception as err:
        if faults.own(err):
            raise InterchangeError(str(err)) from err
        faults.log("%s could not be imported" % path, err)
        raise InterchangeError(faults.not_imported(path, err), faults.FAULT) from err
    from app.doc.kinds import blockcache

    blockcache.refresh_all(doc.drawing)
    return {"added": added, "report": report.to_dict(), "summary": report.summary()}


def _merge(doc, src, kind: str, label: str) -> dict:
    d = doc.drawing
    added = {"objects": 0, "layers": 0, "blocks": 0}
    handle_map, pid_map = {}, {}
    from app.doc import blockdefs, groups
    from app.doc.entities import entity_from_dict
    from app.doc.model import SPACE_MODEL, block_space

    with doc.transaction(label):
        if kind in (".svg", ".svgz"):
            for rec in src.tables["layers"].values():
                if not d.tables["layers"].has(rec["name"]):
                    d.table_set("layers", copy.deepcopy(rec))
                    added["layers"] += 1
        else:
            for t in MERGED:
                for rec in src.tables[t].values():
                    if not d.tables[t].has(rec["name"]):
                        d.table_set(t, copy.deepcopy(rec))
                        if t == "layers":
                            added["layers"] += 1
        for name, data in src.blobs.items():
            d.blobs.setdefault(name, data)
        if src.tables.get("graphs"):
            from app.graph import store as graph_store

            rows = graph_store.records(src)
            for rec in rows:
                graph_store.create(d, rec["label"], rec["definition"])
            added["graphs"] = len(rows)
        remap = {}
        taken = set()
        for rec in list(src.tables["blocks"].values()):
            if rec.get("xref"):
                continue
            nm = rec["name"]
            if d.tables["blocks"].has(nm):
                if nm.startswith("*"):
                    n = 1
                    while d.tables["blocks"].has("*U%d" % n) or ("*U%d" % n) in taken:
                        n += 1
                    remap[nm.casefold()] = "*U%d" % n
                    taken.add("*U%d" % n)
                continue
            remap[nm.casefold()] = nm
        for rec in list(src.tables["blocks"].values()):
            target = remap.get(rec["name"].casefold())
            if not target or d.tables["blocks"].has(target) or rec.get("xref"):
                continue
            nr = d.define_block(target, rec.get("base"), rec.get("description", ""))
            nr["explodable"] = bool(rec.get("explodable", True))
            nr["annotative"] = bool(rec.get("annotative", False))
            d.table_set("blocks", nr)
            for e in src.entities(block_space(rec["name"])):
                c = entity_from_dict(e.to_dict())
                c.handle = 0
                c.reactors = []
                if getattr(c, "block", None) and c.block.casefold() in remap:
                    c.block = remap[c.block.casefold()]
                d.add_entity(c, block_space(target))
            added["blocks"] += 1
        for e in src.entities(SPACE_MODEL):
            c = entity_from_dict(e.to_dict())
            c.handle = 0
            c.reactors = []
            if getattr(c, "block", None) and c.block.casefold() in remap:
                c.block = remap[c.block.casefold()]
            if c.kind == "dimension":
                c.associativity = {}
            if c.kind in ("solidbody", "meshbody"):
                from app.render import looks

                pid_map.update({(e.handle, *old): new for old, new in looks.moved_in(d, e, c).items()})
            handle_map[e.handle] = d.add_entity(c, SPACE_MODEL)
            added["objects"] += 1
        for g in groups.all_groups(src):
            members = [handle_map[h] for h in g["members"] if h in handle_map]
            if members:
                groups.create(d, members, None if g["unnamed"] or groups.find(d, g["name"]) or not groups.valid_name(g["name"]) else g["name"], g["description"], g["selectable"])
        if handle_map and isinstance(src.header.get("PMI"), dict):
            from app.pmi import store as pmi_store

            added["pmi"] = pmi_store.merge(d, src, handle_map, pid_map)
    return added


def save_version(doc, ext: str, version: str = "") -> str:
    """The version a save writes when none, or an empty one, is given."""
    fx = (doc.drawing.foreign or {}).get("dxf", {}) if hasattr(doc.drawing, "foreign") else {}
    chosen, given = getattr(doc, "asked_version", ("", ""))
    if not version and chosen == ext:
        version = given
    if not version and fx.get("acadver"):
        version = dxfcommon.default_version(fx["acadver"])
    if not version and ext in (".dxf", ".dwg"):
        from app.sysvars import registry as sv

        version = dxfcommon.parse_version(sv.session_value("SAVEASVERSION"))
    return version


def save_document(doc, path: str, version: str = "", binary: bool = False, before=None) -> Report:
    ext = ext_of(path)
    if ext in PLOT_EXT:
        raise InterchangeError("Use the plot export for %s files." % ext[1:].upper(), "plot")
    target = os.path.realpath(os.path.expanduser(path))
    refuse_cut(doc.drawing, target)
    asked, version = version, save_version(doc, ext, version)
    rep = write_any(doc.drawing, target, version, binary, doc=doc, before=before)
    if asked and ext in (".dxf", ".dwg"):
        doc.asked_version = (ext, dxfcommon.parse_version(asked) or asked)
    return rep
