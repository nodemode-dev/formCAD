"""One everyday mill job: outline, pocket, bore, thread, chamfer, engraving and the four ways of drilling."""
from tests.manufacture.helpers import Mill, box_triangles, open_mesh

RADII = {1: 3.0, 2: 2.0, 3: 2.5, 4: 4.0, 5: 0.1}


def everyday_job(docs, tmp_path, slot=1, compensation=True):
    doc = open_mesh(docs, tmp_path, box_triangles((0, 0, -20), (100, 100, 0)), "block")
    m = Mill(doc, slot=slot)
    m.tool(1, "flat", 6.0, coolant="flood")
    m.tool(2, "flat", 4.0)
    m.tool(3, "drill", 5.0, coolant="mist")
    m.tool(4, "chamfer", 8.0)
    fd = {"rpm": 3183.1, "vf_cut": 120, "vf_plunge": 120}
    ops = {}
    ops["face"] = m.op("face", 1, None, {"depth": 0.5}, heights={"bottom": -0.5})
    ops["outside"] = m.op("contour", 1, {"kind": "rect", "min": [10, 10], "max": [90, 90]}, {"side": "outside", "stepdown": 2.5}, heights={"top": -0.5, "bottom": -5.0})
    ops["pocket"] = m.op("pocket", 1, {"kind": "polygons", "paths": [[[20, 20], [50, 20], [50, 45], [35, 50], [20, 45]]]}, {"stepdown": 2.0}, heights={"top": -0.5, "bottom": -4.0})
    ops["adaptive"] = m.op("adaptive", 2, {"kind": "rect", "min": [60, 60], "max": [80, 80]}, {"stepdown": 6.0, "optimal_load": 1.5}, heights={"top": -0.5, "bottom": -6.0})
    ops["bore"] = m.op("bore", 2, {"kind": "points", "points": [[70, 30]]}, {"diameter": 12.0, "pitch": 1.0}, heights={"top": -0.5, "bottom": -8.0})
    for i, (cycle, more) in enumerate((("drill", {}), ("dwell", {"dwell": 0.5}), ("peck", {"peck": 2.0}), ("chip", {"peck": 2.0}))):
        ops[cycle] = m.op("drill", 3, {"kind": "points", "points": [[15 + 8 * i, 60], [15 + 8 * i, 75]]}, dict(more, cycle=cycle), fd, {"top": -0.5, "bottom": -10.0})
    if compensation:
        ops["comp"] = m.op("contour", 2, {"kind": "rect", "min": [55, 10], "max": [85, 45]}, {"side": "outside", "stepdown": 3.0, "compensation": "control"}, heights={"top": -5.0, "bottom": -6.0})
    return m, ops
