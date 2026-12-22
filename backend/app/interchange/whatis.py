import os

NATIVE = ".fcad"
STEP = "Save it as STEP (.step) in the program that made it, and open that file here."
DRAWING = "Save it as DXF or DWG in the program that made it, and open that file here."
IFC = "Export it as IFC (.ifc) from the program that made it, and open that file here."
MESH = "Export it as STL, OBJ, 3MF, PLY or glTF, and open that file here."
UNDERLAY = "Attach it to an open drawing instead, with PDFATTACH or IMAGEATTACH."

KNOWN = {
    ".x_t": ("a Parasolid text model", STEP),
    ".xmt_txt": ("a Parasolid text model", STEP),
    ".x_b": ("a Parasolid binary model", STEP),
    ".xmt_bin": ("a Parasolid binary model", STEP),
    ".sat": ("an ACIS text model", STEP),
    ".sab": ("an ACIS binary model", STEP),
    ".sldprt": ("a SolidWorks part", STEP),
    ".sldasm": ("a SolidWorks assembly", STEP),
    ".slddrw": ("a SolidWorks drawing", DRAWING),
    ".ipt": ("an Inventor part", STEP),
    ".iam": ("an Inventor assembly", STEP),
    ".idw": ("an Inventor drawing", DRAWING),
    ".f3d": ("a Fusion archive", STEP),
    ".prt": ("a part file of another CAD program", STEP),
    ".par": ("a Solid Edge part", STEP),
    ".psm": ("a Solid Edge sheet metal part", STEP),
    ".catpart": ("a CATIA part", STEP),
    ".catproduct": ("a CATIA assembly", STEP),
    ".jt": ("a JT model", STEP),
    ".brep": ("a BREP model", STEP),
    ".fcstd": ("an FCStd model", STEP),
    ".scad": ("an SCAD script", MESH),
    ".rvt": ("a Revit project", IFC),
    ".rfa": ("a Revit family", IFC),
    ".pln": ("an Archicad project", IFC),
    ".skp": ("a SketchUp model", MESH),
    ".blend": ("a Blender scene", MESH),
    ".fbx": ("an FBX scene", MESH),
    ".dae": ("a Collada scene", MESH),
    ".max": ("a 3ds Max scene", MESH),
    ".gh": ("a Grasshopper definition", "Bake its result and save it as 3DM or STEP, and open that file here."),
    ".ghx": ("a Grasshopper definition", "Bake its result and save it as 3DM or STEP, and open that file here."),
    ".dgn": ("a DGN drawing", DRAWING),
    ".dwf": ("a DWF publication", DRAWING),
    ".pdf": ("a PDF document", UNDERLAY),
    ".png": ("a PNG picture", UNDERLAY),
    ".jpg": ("a JPEG picture", UNDERLAY),
    ".jpeg": ("a JPEG picture", UNDERLAY),
    ".kicad_pcb": ("a KiCad board", "Save its board outline as DXF, or the board as STEP, and open that file here."),
    ".kicad_sch": ("a KiCad schematic", "Save its board outline as DXF, or the board as STEP, and open that file here."),
    ".zip": ("a zip archive", "Unpack it, and open the drawing or model inside."),
}
BY_HEAD = (
    (b"%PDF-", ".pdf"),
    (b"\x89PNG", ".png"),
    (b"\xff\xd8\xff", ".jpg"),
    (b"BLENDER", ".blend"),
    (b"Kaydara FBX Binary", ".fbx"),
    (b"ACIS BinaryFile", ".sab"),
    (b"**ABCDEFGHIJKLMNOPQRSTUVWXYZ", ".x_t"),
    (b"\xff\xfe\xff\x0eS\x00k\x00e\x00t\x00c\x00h\x00U\x00p\x00", ".skp"),
)
OPENS = (
    (b"ISO-10303-21", "a STEP model", ".step"),
    (b"3D Geometry File Format", "a 3DM model", ".3dm"),
    (b"AC10", "a DWG drawing", ".dwg"),
    (b"AutoCAD Binary DXF", "a DXF drawing", ".dxf"),
    (b"glTF", "a glTF model", ".glb"),
)


def _head(path: str) -> bytes:
    try:
        with open(path, "rb") as fh:
            return fh.read(256)
    except OSError:
        return b""


def refusal(path: str) -> str:
    """What a file FormCAD cannot open is, and what to do instead. Empty for a file that is missing, or that looks like
    FormCAD's own, whose own reader gives the better answer."""
    if not os.path.isfile(path):
        return ""
    name = os.path.basename(path)
    ext = os.path.splitext(name)[1].lower()
    head = _head(path)
    if ext == NATIVE and head.startswith(b"PK"):
        return ""
    if not head:
        return '"%s" is empty.' % name
    for mark, what, right in OPENS:
        if head.lstrip().startswith(mark):
            return '"%s" holds %s. Change the end of its name to %s, and open it again.' % (name, what, right)
    known = KNOWN.get(ext) or next((KNOWN[e] for mark, e in BY_HEAD if mark in head), None)
    if known is not None:
        return '"%s" is %s, which FormCAD does not open. %s' % (name, known[0], known[1])
    if ext == NATIVE:
        return '"%s" is not a FormCAD drawing: its content is damaged or belongs to another program.' % name
    return '"%s" is not a file type FormCAD opens. It opens FCAD, DXF, DWG, SVG, STEP, IGES, 3DM, IFC, STL, OBJ, 3MF, PLY and glTF.' % name
