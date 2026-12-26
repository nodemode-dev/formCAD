"""What a drawing loses in a file of another kind, counted in the drawing itself, so that it can be said before the file is
written and in the same words for every kind of file."""

from app.interchange.errors import InterchangeError

SOLID_FILES = {"step": "STEP", "iges": "IGES", "x_t": "Parasolid", "brep": "Shape"}
MESH_FILES = {"stl": "STL", "obj": "OBJ", "3mf": "3MF", "glb": "glTF", "ply": "PLY"}
FILES = {**SOLID_FILES, "3dm": "3DM", **MESH_FILES, "dxf": "DXF", "dwg": "DWG", "fcad": "FCAD"}
ALIAS = {"stp": "step", "igs": "iges", "xt": "x_t", "parasolid": "x_t", "gltf": "glb", "dwt": "dxf"}
HOLDS = {
    "step": {"solids", "names", "colours", "layers", "sizes", "structure", "faces"},
    "iges": {"solids", "names", "colours"},
    "x_t": {"solids", "names", "colours"},
    "brep": {"solids"},
    "3dm": {"solids", "meshes", "names", "colours", "layers", "drawing"},
    "stl": {"meshes"},
    "obj": {"meshes", "names", "colours"},
    "3mf": {"meshes", "names", "colours"},
    "glb": {"meshes", "names", "colours"},
    "ply": {"meshes", "colours"},
    "dxf": {"drawing", "layers", "layouts"},
    "dwg": {"drawing", "layers", "layouts"},
}
ONE_MANY = {
    "lwpolyline": ("polyline", "polylines"), "polyline2d": ("polyline", "polylines"), "polyline3d": ("polyline", "polylines"), "mtext": ("text", "texts"), "text": ("text", "texts"), "attdef": ("text", "texts"),
    "insert": ("block", "blocks"), "hatch": ("hatch", "hatches"), "mleader": ("leader", "leaders"), "leader": ("leader", "leaders"), "nurbscurve": ("3D curve", "3D curves"),
    "subdbody": ("subdivision body", "subdivision bodies"), "solid": ("filled shape", "filled shapes"), "xline": ("construction line", "construction lines"), "mline": ("multiline", "multilines"),
    "wipeout": ("wipeout", "wipeouts"), "underlay": ("attached sheet", "attached sheets"), "assoc_array": ("array", "arrays"),
}
MORE = {"FACES": ("coloured face", "coloured faces"), "MESH": ("mesh body", "mesh bodies"), "SOLID": ("solid", "solids"), "PMI": ("3D tolerance or dimension", "3D tolerances and dimensions"), "LAYOUT": ("layout", "layouts"),
        "ELEMENT": ("building element", "building elements"), "FEATURE": ("part feature", "part features"), "LAYER": ("body on a layer", "bodies on layers"), "NAME": ("body name", "body names"), "COLOUR": ("body colour", "body colours"), "PART": ("component", "components")}


def kind_of(name) -> str:
    key = str(name or "").strip().lower().rsplit(".", 1)[-1]
    key = ALIAS.get(key, key)
    if key not in FILES:
        raise InterchangeError('Files of type "%s" are not written here. Choose one of %s.' % (name, ", ".join(FILES)), "unsupported")
    return key


def words(kind: str, n: int) -> str:
    one, many = MORE.get(kind) or ONE_MANY.get(kind) or (kind.replace("_", " "), kind.replace("_", " ") + "s")
    return "%d %s" % (n, one if n == 1 else many)


def rows(d, doc, kind: str, chosen=None) -> list:
    """[{"what", "count", "text", "fate"}], where the fate is "lost" or "changed" and says how."""
    if kind == "fcad":
        return []
    from app.assembly import flat
    from app.part import store as parts
    from app.pmi import store as pmi

    holds, out = HOLDS[kind], []

    def add(what, n, fate="lost", how=""):
        if n:
            out.append({"what": what, "count": n, "text": words(what, n), "fate": fate, "how": how})

    model = [e for e in d.entities("model") if not chosen or e.handle in chosen]
    solids = [e for e in model if e.kind == "solidbody"]
    meshes = [e for e in model if e.kind == "meshbody"]
    placed = len(flat.shown(doc)[0]) if doc is not None and not chosen else 0
    if "drawing" not in holds and not chosen:
        count = {}
        for e in model:
            if e.kind not in ("solidbody", "meshbody"):
                key = {"lwpolyline": "polyline", "polyline2d": "polyline", "polyline3d": "polyline", "mtext": "text", "attdef": "text", "mleader": "leader"}.get(e.kind, e.kind)
                count[key] = count.get(key, 0) + 1
        for key in sorted(count, key=lambda k: (-count[k], k)):
            add(key, count[key])
    if "solids" not in holds:
        many = len(solids) + placed
        if "meshes" in holds:
            add("SOLID", many, "changed", "triangles in place of exact faces")
        else:
            add("SOLID", many)
    if "meshes" not in holds:
        add("MESH", len(meshes))
    bodies = solids + meshes
    if holds & {"solids", "meshes"}:
        if "names" not in holds:
            add("NAME", sum(1 for e in bodies if e.name))
        if "colours" not in holds:
            add("COLOUR", sum(1 for e in bodies if e.rgb))
        if "layers" not in holds:
            add("LAYER", sum(1 for e in bodies if e.layer not in ("", "0")))
        if "faces" not in holds and kind not in MESH_FILES:
            add("FACES", sum(len(e.paint or {}) for e in solids))
        if "structure" not in holds:
            add("PART", placed, "changed", "one body for each, without the tree")
        features = parts.tree(d)["order"] if parts.has_part(d) else ()
        add("FEATURE", len(features), "changed", "a finished solid without its steps")
    if "sizes" not in holds and not chosen:
        add("PMI", len(pmi.items(d)))
    if "layouts" not in holds and not chosen:
        add("LAYOUT", used_layouts(d))
    if kind not in ("dxf", "dwg") and not chosen:
        add("ELEMENT", len((d.header.get("BUILDING") or {}).get("elements") or ()))
    return out


def used_layouts(d) -> int:
    """The layouts that hold more than the viewport every new one is given."""
    from app.doc import layouts
    from app.doc.model import layout_space

    return sum(1 for name in layouts.names(d) if any(e.kind != "viewport" for e in d.entities(layout_space(name))))


def sentences(kind: str, found: list) -> list:
    name = FILES[kind]
    lost = [r["text"] for r in found if r["fate"] == "lost"]
    out = []
    if lost:
        out.append("Not in the %s file: %s. Save the drawing as .fcad to keep them." % (name, ", ".join(lost)))
    for r in found:
        if r["fate"] == "changed":
            out.append("In the %s file %s %s %s." % (name, r["text"], "becomes" if r["count"] == 1 else "become", r["how"]))
    return out


def tell(report, d, doc, kind: str, chosen=None) -> None:
    """Puts what the file leaves out into its report: the losses as a warning, the changes as notes."""
    found = rows(d, doc, kind, {int(h) for h in chosen} if chosen else None)
    for text in sentences(kind, found):
        (report.warn if text.startswith("Not in") else report.note)(text)
    report.extra["left_out"] = found
