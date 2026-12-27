"""Steel frames in IFC: equal bolts, plates and members once in the file, with the volumes and places of the bodies in the 3D view."""
import json
import os
import re
import subprocess

import numpy as np
import pytest

from tests.building.test_ifc_complete import BOX, add, read

pytestmark = pytest.mark.bim

READER = """
import json, sys
import numpy as np
import ifcopenshell, ifcopenshell.geom, ifcopenshell.util.element as ue
f = ifcopenshell.open(sys.argv[1])
s = ifcopenshell.geom.settings(); s.set("use-world-coords", True)
out = {}
it = ifcopenshell.geom.iterator(s, f, 2)
it.initialize()
while True:
    x = it.get(); e = f.by_id(x.id)
    V = np.array(x.geometry.verts).reshape(-1, 3); T = np.array(x.geometry.faces).reshape(-1, 3)
    a, b, c = (V[T[:, i]] for i in range(3))
    d = x.geometry.materials[0].diffuse if x.geometry.materials else (0, 0, 0)
    out[getattr(e, "Tag", None) or e.Name] = [float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum()) / 6, V.min(0).tolist(), V.max(0).tolist(), [round(v, 2) for v in ((d.r(), d.g(), d.b()) if hasattr(d, "r") else tuple(d)[:3])]]
    if not it.next(): break
print("@@" + json.dumps(out))
"""


def frame(doc, turn=(1.0, 0.0)) -> None:
    c, s = turn
    at = lambda x, y: [x * c - y * s, x * s + y * c]
    for i in range(2):
        for j in range(2):
            add(doc, kind="column", at=at(i * 6000, j * 5000), height=4000, profile="HEB240", rotation=float(np.degrees(np.arctan2(s, c))))
            if not i:
                add(doc, kind="beam", start=at(i * 6000, j * 5000), end=at((i + 1) * 6000, j * 5000), z=3800, z2=3800, profile="IPE330")
            if not j:
                add(doc, kind="beam", start=at(i * 6000, 0), end=at(i * 6000, 5000), z=3800, z2=3800, profile="IPE300")
    doc.post("/building/steel/autopilot", {"rules": {}})


@pytest.mark.parametrize("schema,turn", [("IFC2X3", (0.8, 0.6)), ("IFC4", (0.8, 0.6)), ("IFC4X3", (1.0, 0.0))])
def test_a_frame_is_small_and_every_body_is_the_one_of_the_view(docs, bim, tmp_path, schema, turn):
    from app.building import detailing, solids
    from app.building import model as M
    from app.doc.service import service

    doc = docs()
    frame(doc, turn)
    path = tmp_path / "frame.ifc"
    out = doc.post("/building/export", {"path": str(path), "schema_name": schema})
    assert out["left_out"] == [] and read(bim, path)["faults"] == []
    text = path.read_text()
    bodies = len(re.findall("=IFCTRIANGULATEDFACESET|=IFCFACETEDBREP|=IFCEXTRUDEDAREASOLID", text))
    assert bodies < 30 and len(re.findall("=IFCMAPPEDITEM", text)) > 40 and path.stat().st_size < 1.0e6
    command = bim.resolve()[0]
    python = os.environ.get("FORMCAD_TEST_IFC_PYTHON") or command[0]
    got = subprocess.run([python, "-c", READER, str(path)], capture_output=True, text=True, timeout=120)
    assert got.returncode == 0, got.stderr[-1500:]
    found = json.loads(got.stdout.split("@@", 1)[1])
    h = M.header(service.get(doc.id).drawing)
    sh = solids.Shapes(h)
    want = {}
    for e in h["elements"].values():
        if e["kind"] != "connection":
            want[e["id"]] = sh.solid(e)
            continue
        want[e["id"]] = detailing.solid(h, e, bolts=False)
        for i in range(len(detailing.all_parts(h)[e["id"]]["bolts"])):
            want["%s-F%d" % (e["id"], i + 1)] = detailing.solid(h, e, plates=False, group=i)
    assert set(found) == set(want) and len(want) > 30
    for tag, s in want.items():
        v, lo, hi, colour = found[tag]
        assert v == pytest.approx(s.volume() / 1e9, rel=2e-4), tag
        assert [1000 * c for c in (*lo, *hi)] == pytest.approx(s.bounding_box(), abs=0.05), tag
        assert colour != [0.7, 0.7, 0.7] and max(colour) < 0.9, tag


def test_equal_doors_share_one_body_and_stand_in_their_walls(docs, bim, tmp_path):
    from app.building import solids
    from app.building import model as M
    from app.doc.service import service

    doc = docs()
    for a, b in zip(BOX, BOX[1:] + BOX[:1]):
        w = add(doc, kind="wall", start=a, end=b, thickness=300, height=3000)
        for at in (2000, 4500):
            add(doc, kind="door", host=w, at=at, width=900, height=2100)
    path = tmp_path / "doors.ifc"
    doc.post("/building/export", {"path": str(path)})
    got = read(bim, path)
    assert got["faults"] == [] and len(re.findall("=IFCREPRESENTATIONMAP", path.read_text())) == 1
    h = M.header(service.get(doc.id).drawing)
    sh = solids.Shapes(h)
    by = {e["tag"]: e for e in got["elements"].values()}
    doors = [e for e in h["elements"].values() if e["kind"] == "door"]
    assert len(doors) == 8
    for e in doors:
        box = [1000 * c for q in by[e["id"]]["box"] for c in q] if e["id"] in by else None
        if box:
            assert box == pytest.approx(sh.box(e), abs=0.05)


def test_flat_faces_keep_holes_and_give_the_area_back():
    from app.building import ifcshapes, shapes

    s = shapes.prism([[0, 0], [400, 0], [400, 300], [0, 300]], 0, 20)
    for x in (100, 300):
        s = s - shapes.prism([[x + 15 * np.cos(k), 150 + 15 * np.sin(k)] for k in np.linspace(0, 2 * np.pi, 20, endpoint=False)], -1, 21)
    one = ifcshapes.faces(*ifcshapes.arrays(s))
    faces = ifcshapes.flat_faces(one["verts"], one["tris"])
    assert len(faces) == 6 + 40 and sorted(len(f) for f in faces)[-2:] == [3, 3]
    again = ifcshapes.faces(*ifcshapes.arrays(s.rotate([0, 0, 90]).translate([5000, 70, 3])), ifcshapes.matrix((0, 1, 0), (-1, 0, 0), (0, 0, 1), (5000, 70, 3)))
    assert again["key"] == one["key"]


def test_formcad_reads_the_shared_bodies_of_a_frame_back_with_their_volumes(docs, bim, tmp_path):
    from app.building import detailing, solids
    from app.building import model as M
    from app.doc.service import service
    from tests.building.test_ifc_there_and_back import parts

    source, target = docs(), docs()
    frame(source, (0.8, 0.6))
    path = tmp_path / "frame.ifc"
    source.post("/building/export", {"path": str(path)})
    got = parts(target, target.post("/bim/models", {"path": str(path)})["result"]["model"]["id"])
    h = M.header(service.get(source.id).drawing)
    sh = solids.Shapes(h)
    for kind, cls in (("beam", "IfcBeam"), ("column", "IfcColumn"), ("connection", "IfcPlate")):
        want = sorted((detailing.solid(h, e, bolts=False) if kind == "connection" else sh.solid(e)).volume() / 1e9 for e in h["elements"].values() if e["kind"] == kind)
        assert got[cls] == pytest.approx(want, rel=1e-3), cls
    want = sorted(detailing.solid(h, e, plates=False, group=i).volume() / 1e9 for e in h["elements"].values() if e["kind"] == "connection" for i in range(len(detailing.all_parts(h)[e["id"]]["bolts"])))
    assert got["IfcMechanicalFastener"] == pytest.approx(want, rel=2e-3)
