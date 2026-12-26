"""What an exported building holds, read back by IfcOpenShell in a process of its own and measured against figures worked out by hand."""
import json
import math
import os
import re
import subprocess
import zipfile

import pytest

pytestmark = pytest.mark.bim
BOX = [[0, 0], [10000, 0], [10000, 8000], [0, 8000]]
FOREIGN = "2O2Fr$t4X7Zf8NOew3FNr2"

READER = """
import json, sys
import numpy as np
import ifcopenshell, ifcopenshell.geom, ifcopenshell.validate, ifcopenshell.util.element as ue, ifcopenshell.util.placement as up, ifcopenshell.util.classification as uc
f = ifcopenshell.open(sys.argv[1])
log = ifcopenshell.validate.json_logger(); ifcopenshell.validate.validate(f, log)
s = ifcopenshell.geom.settings(); s.set("use-world-coords", True)
def shape(x, k=1.0):
    g = ifcopenshell.geom.create_shape(s, x).geometry
    V = np.array(g.verts).reshape(-1, 3); T = np.array(g.faces).reshape(-1, 3)
    a, b, c = (V[T[:, i]] for i in range(3))
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum()) / 6, float(np.linalg.norm(np.cross(b - a, c - a), axis=1).sum()) / 2, [V.min(0).tolist(), V.max(0).tolist()]
out = {"faults": [str(x.get("message"))[:200] + str(x.get("instance"))[:160] for x in log.statements], "elements": {}, "bounds": [], "units": sorted(u.UnitType for u in f.by_type("IfcUnitAssignment")[0].Units)}
for e in [*f.by_type("IfcElement"), *f.by_type("IfcSpace")]:
    row = {"guid": e.GlobalId, "class": e.is_a(), "tag": getattr(e, "Tag", None), "sets": ue.get_psets(e, psets_only=True), "sizes": ue.get_psets(e, qtos_only=True), "parts": [p.Name for p in ue.get_parts(e)],
           "whole": getattr(ue.get_aggregate(e), "Name", None), "predefined": ue.get_predefined_type(e), "codes": [r[1] for r in uc.get_references(e)]}
    if e.Representation:
        row["volume"], row["area"], row["box"] = shape(e)
    out["elements"][e.Name or e.GlobalId] = row
for r in f.by_type("IfcRelSpaceBoundary"):
    g = r.ConnectionGeometry.SurfaceOnRelatingElement
    m = up.get_local_placement(r.RelatingSpace.ObjectPlacement)
    if g.is_a("IfcSurfaceOfLinearExtrusion"):
        P = [p.Coordinates for p in g.SweptCurve.Curve.Points]; q = up.get_axis2placement(g.Position)
        area = sum(((a[0]-b[0])**2 + (a[1]-b[1])**2) ** .5 for a, b in zip(P, P[1:])) * g.Depth / 1e6
        at = (m @ q @ [*P[0], 0, 1])[:3].tolist()
    else:
        ring = lambda c: [p.Coordinates for p in c.Points]
        size = lambda R: abs(sum(a[0]*b[1]-b[0]*a[1] for a, b in zip(R, R[1:]))) / 2e6
        q = up.get_axis2placement(g.BasisSurface.Position)
        P = ring(g.OuterBoundary); area = size(P) - sum(size(ring(c)) for c in g.InnerBoundaries)
        at = (m @ q @ [*P[0], 0, 1])[:3].tolist()
    out["bounds"].append({"space": r.RelatingSpace.Name, "element": r.RelatedBuildingElement.Name, "class": r.RelatedBuildingElement.is_a(), "area": area, "at": at, "how": [r.PhysicalOrVirtualBoundary, r.InternalOrExternalBoundary],
                          "parent": r.ParentBoundary.RelatedBuildingElement.Name if getattr(r, "ParentBoundary", None) else None})
print("@@" + json.dumps(out, default=str))
"""


def read(bim, path) -> dict:
    command = bim.resolve()[0]
    apart = os.environ.get("FORMCAD_TEST_IFC_PYTHON")
    if apart:
        command = [apart, ""]
    if len(command) < 2:
        pytest.skip("the worker is a finished program; the file is read by another one only beside its source")
    got = subprocess.run([command[0], "-c", READER, str(path)], capture_output=True, text=True, timeout=120)
    assert got.returncode == 0, got.stderr[-1500:]
    return json.loads(got.stdout.split("@@", 1)[1])


def add(doc, **what):
    return doc.post("/building/elements", what)["result"]["id"]


def house(doc) -> dict:
    ids = {}
    for i, (a, b) in enumerate(zip(BOX, BOX[1:] + BOX[:1])):
        ids["w%d" % i] = add(doc, kind="wall", start=a, end=b, thickness=300, height=3000, name="Wall %d" % i, external=i > 0)
    ids["inner"] = add(doc, kind="wall", start=[5000, 0], end=[5000, 8000], thickness=100, height=3000, name="Inner")
    add(doc, kind="door", host=ids["w0"], at=2000, width=1000, height=2100, name="Front door")
    add(doc, kind="door", host=ids["inner"], at=2000, width=900, height=2100, name="Inner door")
    add(doc, kind="window", host=ids["w2"], at=7500, width=1500, height=1200, sill=900, name="Window")
    ids["floor"] = add(doc, kind="slab", outline=BOX, thickness=200, name="Floor")
    add(doc, kind="opening", host=ids["floor"], outline=[[7000, 1000], [8000, 1000], [8000, 2000], [7000, 2000]])
    add(doc, kind="column", at=[7500, 6000], height=3000, profile={"kind": "rect", "w": 300, "d": 400}, name="Column")
    add(doc, kind="beam", start=[5000, 4000], end=[10000, 4000], z=2900, z2=2900, profile={"kind": "rect", "w": 200, "d": 300}, name="Beam")
    add(doc, kind="roof", outline=BOX, roof="gable", slope=30, offset=3000, thickness=250, name="Roof")
    add(doc, kind="stair", start=[6000, 1000], name="Stair")
    ids["glass"] = add(doc, kind="curtain", start=[12000, 0], end=[16000, 3000], height=3000, rows=2, cols=4, mullion=60, name="Glass front")
    rooms = doc.post("/building/spaces", {"storey": "L0"})
    assert rooms
    return ids


@pytest.mark.parametrize("schema", ["IFC2X3", "IFC4", "IFC4X3"])
def test_an_export_is_valid_and_its_quantities_are_those_of_its_bodies(docs, bim, tmp_path, schema):
    doc = docs()
    ids = house(doc)
    doc.post("/building/elements/%s/pset" % ids["w1"], {"pset": "Identity", "values": {"IfcGlobalId": FOREIGN}})
    path = tmp_path / "house.ifc"
    out = doc.post("/building/export", {"path": str(path), "schema_name": schema})
    assert out["elements"] == 16 and out["parts"] == 5 + 12 + 8 and out["left_out"] == []
    assert out["notes"] == ["One wall stands on the outside of the building but is not marked external: Wall 0."]
    text = path.read_text()
    assert "FILE_NAME('house.ifc'" in text
    got = read(bim, path)
    assert got["faults"] == []
    assert {"AREAUNIT", "LENGTHUNIT", "MASSUNIT", "PLANEANGLEUNIT", "VOLUMEUNIT"} <= set(got["units"])
    E = got["elements"]
    assert E["Wall 1"]["guid"] == FOREIGN and E["Wall 2"]["guid"] != FOREIGN
    checked = 0
    for name, e in E.items():
        for sizes in e["sizes"].values():
            if "NetVolume" in sizes and e["class"] != "IfcStair":
                assert sizes["NetVolume"] == pytest.approx(e["volume"], abs=2e-4), name
                checked += 1
    assert checked >= 5 + 1 + 1 + 1 + 1 + 2 + 25
    assert E["Floor"]["sizes"]["Qto_SlabBaseQuantities"] | {"id": 0} == pytest.approx({"Depth": 200, "Perimeter": 36000, "GrossArea": 80, "NetArea": 79, "GrossVolume": 16, "NetVolume": 15.8, "id": 0})
    assert E["Beam"]["sizes"]["Qto_BeamBaseQuantities"]["Length"] == 5000 and E["Column"]["volume"] == pytest.approx(0.36, abs=1e-6)
    walls = [E["Wall %d" % i]["sizes"]["Qto_WallBaseQuantities"] for i in range(4)]
    assert sum(w["GrossSideArea"] - w["NetSideArea"] for w in walls) == pytest.approx(2.1 + 1.8, abs=1e-3)
    pane = E["Glass front P1-1"]
    assert pane["sizes"]["Qto_PlateBaseQuantities"]["NetArea"] == pytest.approx((1.25 - 0.06) * (1.5 - 0.06), abs=1e-6)


@pytest.mark.parametrize("schema", ["IFC2X3", "IFC4"])
def test_a_curtain_wall_is_a_whole_of_posts_rails_and_panels(docs, bim, tmp_path, schema):
    doc = docs()
    house(doc)
    path = tmp_path / "house.ifc"
    doc.post("/building/export", {"path": str(path), "schema_name": schema})
    E = read(bim, path)["elements"]
    front = E["Glass front"]
    assert "volume" not in front and len(front["parts"]) == 25 and front["sets"]["Pset_CurtainWallCommon"]["IsExternal"] is False
    parts = [E[n] for n in front["parts"]]
    assert sorted({p["class"] for p in parts}) == ["IfcMember", "IfcPlate"] and all(p["whole"] == "Glass front" for p in parts)
    if schema == "IFC4":
        assert {p["predefined"] for p in parts} == {"MULLION", "CURTAIN_PANEL"}
    posts = 5 * 0.06 * 0.15 * 3.0
    rails = 3 * 4 * (1.25 - 0.06) * 0.06 * 0.15
    panes = 2 * 4 * (1.25 - 0.06) * (1.5 - 0.06) * 0.024
    assert sum(p["volume"] for p in parts) == pytest.approx(posts + rails + panes, rel=1e-6)


@pytest.mark.parametrize("schema", ["IFC2X3", "IFC4", "IFC4X3"])
def test_rooms_know_the_faces_that_enclose_them(docs, bim, tmp_path, schema):
    doc = docs()
    house(doc)
    path = tmp_path / "house.ifc"
    doc.post("/building/export", {"path": str(path), "schema_name": schema})
    got = read(bim, path)
    left = next(n for n, e in got["elements"].items() if e["class"] == "IfcSpace" and e["box"][0][0] < 1)
    mine = {b["element"]: b for b in got["bounds"] if b["space"] == left}
    assert set(mine) == {"Wall 0", "Wall 2", "Wall 3", "Inner", "Front door", "Inner door", "Window", "Floor"}
    w, d = 4.8, 7.7
    want = {"Wall 0": w * 3, "Wall 2": w * 3, "Wall 3": d * 3, "Inner": d * 3, "Front door": 2.1, "Inner door": 0.9 * 2.1, "Window": 1.8, "Floor": w * d}
    for name, area in want.items():
        assert mine[name]["area"] == pytest.approx(area, rel=2e-3), name
    assert mine["Floor"]["at"][2] == pytest.approx(0, abs=0.1) and mine["Window"]["at"][2] == pytest.approx(900, abs=0.1)
    assert mine["Window"]["how"] == ["PHYSICAL", "EXTERNAL"] and mine["Inner door"]["how"] == ["PHYSICAL", "INTERNAL"]
    if schema != "IFC2X3":
        assert mine["Window"]["parent"] == "Wall 2" and mine["Wall 2"]["parent"] is None
    E = got["elements"]
    outer = {n: E[n]["sets"]["Pset_%sCommon" % k]["IsExternal"] for n, k in (("Front door", "Door"), ("Inner door", "Door"), ("Window", "Window"), ("Wall 0", "Wall"), ("Wall 2", "Wall"))}
    assert outer == {"Front door": True, "Inner door": False, "Window": True, "Wall 0": False, "Wall 2": True}


def test_two_rooms_open_to_each_other_share_a_side_without_a_wall(docs, bim, tmp_path):
    doc = docs()
    add(doc, kind="space", name="Kitchen", number="1", outline=[[0, 0], [4000, 0], [4000, 3000], [0, 3000]], height=2700)
    add(doc, kind="space", name="Dining", number="2", outline=[[4000, 0], [7000, 0], [7000, 3000], [4000, 3000]], height=2700)
    path = tmp_path / "open.ifc"
    doc.post("/building/export", {"path": str(path)})
    got = read(bim, path)
    assert got["faults"] == [] and len(got["bounds"]) == 2
    assert all(b["class"] == "IfcVirtualElement" and b["how"] == ["VIRTUAL", "INTERNAL"] and b["area"] == pytest.approx(8.1) for b in got["bounds"])


def test_a_round_wall_bounds_its_room_with_one_curved_face(docs, bim, tmp_path):
    doc = docs()
    for a, b in (([0, 0], [6000, 0]), ([6000, 0], [0, 0])):
        add(doc, kind="wall", start=a, end=b, bulge=1.0, thickness=200, height=3000)
    doc.post("/building/spaces", {"storey": "L0"})
    path = tmp_path / "round.ifc"
    doc.post("/building/export", {"path": str(path)})
    got = read(bim, path)
    assert got["faults"] == [] and len(got["bounds"]) in (2, 3)
    assert sum(b["area"] for b in got["bounds"]) == pytest.approx(2 * math.pi * 2.9 * 3.0, rel=0.01)


def test_one_bad_object_is_named_and_the_rest_is_written(docs, bim, tmp_path, monkeypatch):
    from app.building import data, export

    doc = docs()
    ids = house(doc)
    real = data.qto

    def breaks(h, e, made=None):
        if e["id"] == ids["inner"]:
            raise ValueError("no such parameter hieght")
        return real(h, e, made)

    monkeypatch.setattr(data, "qto", breaks)
    path = tmp_path / "house.ifc"
    out = doc.post("/building/export", {"path": str(path)})
    assert out["left_out"] == [{"id": ids["inner"], "name": "Inner", "reason": "no such parameter hieght"}] and "Inner" in out["note"]
    assert out["elements"] == 15 and read(bim, path)["faults"] == []
    monkeypatch.setattr(data, "qto", real)
    row = export._row
    monkeypatch.setattr(export, "_row", lambda h, sh, e, edge: [{**r, "class": "IfcNonsense"} if r["id"] == ids["w3"] else r for r in row(h, sh, e, edge)])
    out = doc.post("/building/export", {"path": str(path)})
    assert [r["id"] for r in out["left_out"]] == [ids["w3"]] and out["elements"] == 15 and path.stat().st_size > 1000


def test_a_failed_export_leaves_the_old_file_alone(docs, bim, tmp_path, monkeypatch):
    from app.building import finish

    doc = docs()
    house(doc)
    path = tmp_path / "house.ifczip"
    doc.post("/building/export", {"path": str(path)})
    with zipfile.ZipFile(path) as z:
        assert z.namelist() == ["house.ifc"] and z.read("house.ifc").startswith(b"ISO-10303-21;")
    before = path.read_bytes()
    monkeypatch.setattr(finish, "complete", lambda *a: (_ for _ in ()).throw(ValueError("stopped")))
    with pytest.raises(Exception):
        doc.post("/building/export", {"path": str(path)})
    assert path.read_bytes() == before and [p.name for p in tmp_path.iterdir()] == ["house.ifczip"]


def test_values_of_a_step_line_are_split_and_words_go_there_and_back():
    from app.building import spf

    for word in ("O'Brien", "Größe 5 \\ 7", "窓", "a\U0001F3E0b"):
        assert spf.plain(spf.text(word)) == word and re.fullmatch(r"[ -~]+", spf.text(word))
    assert spf.split("'a,(b',(#1,#2),$,.T.,IFCLABEL('x''),')") == ["'a,(b'", "(#1,#2)", "$", ".T.", "IFCLABEL('x''),')"]
    assert [spf.num(v) for v in (3000, 0.5, 1e-7, 0, -2.25, 1e16)] == ["3000.", "0.5", "1.E-7", "0.", "-2.25", "1.E16"]


@pytest.mark.parametrize("schema", ["IFC2X3", "IFC4", "IFC4X3"])
def test_a_building_of_types_zones_classes_bars_and_joints_is_valid(docs, bim, tmp_path, schema):
    doc = docs()
    ids = house(doc)
    doc.post("/building/types/starters", {})
    types = doc.get("/building/types")["types"]
    first = lambda kind: next(t["id"] for t in types if t["kind"] == kind)
    for k in ("w1", "w2"):
        doc.post("/building/types/assign", {"elements": [ids[k]], "type": first("wall")})
        doc.patch("/building/elements/%s" % ids[k], {"classification": {"system": "Uniclass 2015", "code": "EF_25_10", "title": "Walls"}})
    E = {e["name"]: e["id"] for e in doc.get("/building")["elements"]}
    doc.post("/building/types/assign", {"elements": [E["Window"]], "type": first("window")})
    doc.post("/building/types/assign", {"elements": [E["Front door"]], "type": first("door")})
    doc.post("/building/zones", {"name": "Fire A", "kind": "fire", "spaces": [e["id"] for e in doc.get("/building")["elements"] if e["kind"] == "space"]})
    doc.post("/building/steel/mesh", {"slab": ids["floor"], "spacing": 1000, "diameter": 12, "cover": 30})
    i = {"kind": "i", "w": 200, "d": 200, "tw": 9, "tf": 15}
    post = add(doc, kind="column", at=[20000, 0], height=4000, profile=i, name="Steel post", material="Steel")
    beam = add(doc, kind="beam", start=[20000, 0], end=[25000, 0], z=3500, z2=3500, profile=i, name="Steel beam", material="Steel")
    doc.post("/building/steel/connections", {"type": "endplate", "members": [beam, post]})
    doc.post("/building/grids", {"name": "A", "axis": "x", "offset": 0})
    doc.post("/building/grids", {"name": "1", "axis": "y", "offset": 0})
    path = tmp_path / "all.ifc"
    out = doc.post("/building/export", {"path": str(path), "schema_name": schema})
    assert out["left_out"] == [] and out["types"] == 3 and out["zones"] == 1 and out["grids"] == 2
    got = read(bim, path)
    assert got["faults"] == []
    assert got["elements"]["Wall 1"]["codes"] == ["EF_25_10"]
    assert {"IfcReinforcingBar", "IfcPlate", "IfcMechanicalFastener"} <= set(out["counts"])
