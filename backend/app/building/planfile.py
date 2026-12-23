"""What a drawing file without building elements gets of a building: the floor plan of every storey, at true size."""

import copy

from app.building import model as M
from app.building import service
from app.building import sheets as SH
from app.building.drawings import DrawingError
from app.cmd import grips
from app.doc.model import SPACE_MODEL
from app.param.units import mm_per_unit

SCALE = 100.0
LAID = ("A-GRID", "A-GRID-IDEN", "A-DIMS", "A-LEVL", "A-GRND")


def plans(d, report):
    """The drawing with the plans in model space: the lowest one in its place, the others to its right. Without a building it
    is the drawing itself, None when the building has nothing that a plan could show."""
    h = M.header(d)
    if not service.has_geometry(h):
        return d
    x = copy.copy(d)
    x.ents, x.relations = dict(d.ents), {}
    x.tables = {**d.tables, "layers": copy.deepcopy(d.tables["layers"])}
    x.spaces = {**d.spaces, SPACE_MODEL: list(d.spaces.get(SPACE_MODEL, ()))}
    x.recorder = None
    for name, (color, weight, line) in SH.LAYERS.items():
        if not x.tables["layers"].has(name):
            x.tables["layers"].put(SH.T.new_layer(name, color=color, lineweight=weight, linetype=line))
    S = SH.blank()
    size = grips.Xf("scale", [0.0, 0.0], k=SCALE / mm_per_unit(d))
    right, names, empty = None, [], []
    for st in sorted(h["storeys"], key=lambda s: s["elevation"]):
        try:
            v = {**SH.norm_view(h, S, {"type": "plan", "storey": st["id"], "scale": SCALE}), "id": st["id"]}
            prims, box = SH._body(h, v)
        except DrawingError:
            prims = []
        if not any(p["L"] not in LAID for p in prims):
            empty.append(st["name"])
            continue
        shift = 0.0 if right is None else right - box[0]
        right = box[2] + shift + 0.15 * (box[2] - box[0])
        pen = SH._Pen(x, SPACE_MODEL, h, [])
        before = len(x.spaces[SPACE_MODEL])
        pen.emit(prims, (SCALE, [-shift, 0.0], [0.0, 0.0]))
        SH._text(pen, [(box[0] + shift) / SCALE, box[1] / SCALE - 12.0], st["name"], 5.0)
        for n in x.spaces[SPACE_MODEL][before:]:
            grips.transform(x.ents[n], size)
        names.append(st["name"])
    if not names:
        return None
    report.note("The building is in the file as floor plans at true size: %s.%s" % (", ".join(names), "" if len(names) == 1 else " The first stands in its place, the others beside it."))
    report.warn("DXF and DWG hold no building elements: the 3D shape of the building, its data and its other views are not in the file. Choose IFC to keep them.")
    if empty:
        report.warn("These storeys have nothing to draw in plan: %s." % ", ".join(empty))
    return x
