"""Bodies in IFC files, both ways: every section in every version, and models made editable that stay the size they were."""
import math

import pytest

from tests.building import ifc_files as F
from tests.building.test_ifc_complete import add, read
from tests.building.test_ifc_taken_over import older, open_model, take

pytestmark = pytest.mark.bim
SECTIONS = {
    "rect": ({"kind": "rect", "w": 300, "d": 400}, 300 * 400),
    "square tube": ({"kind": "rect", "w": 200, "d": 200, "t": 10}, 200 ** 2 - 180 ** 2),
    "flat tube": ({"kind": "rect", "w": 100, "d": 200, "t": 8}, 100 * 200 - 84 * 184),
    "round": ({"kind": "circle", "w": 300, "d": 300}, math.pi * 150 ** 2),
    "round tube": ({"kind": "circle", "w": 168, "d": 168, "t": 8}, math.pi * (84 ** 2 - 76 ** 2)),
    "i": ({"kind": "i", "w": 200, "d": 300, "tw": 8, "tf": 14}, 2 * 200 * 14 + 272 * 8),
    "channel": ({"kind": "channel", "w": 90, "d": 220, "tw": 8, "tf": 13}, 2 * 90 * 13 + 194 * 8),
    "angle": ({"kind": "angle", "w": 80, "d": 120, "t": 10}, 10 * (80 + 120 - 10)),
    "tee": ({"kind": "tee", "w": 150, "d": 160, "tw": 9, "tf": 14}, 150 * 14 + 146 * 9),
}


def columns(doc) -> None:
    for i, (name, (p, _a)) in enumerate(SECTIONS.items()):
        add(doc, kind="column", at=[i * 1000, 500 * i], height=3000, rotation=30, profile={**p, "name": "S-" + name}, name=name, material="Steel")
        add(doc, kind="beam", start=[i * 1000, 9000], end=[i * 1000, 12000], z=2000, z2=2000, profile=p, name=name + " beam", material="Steel")


@pytest.mark.parametrize("schema", ["IFC2X3", "IFC4", "IFC4X3"])
def test_every_section_has_its_true_volume_and_comes_back(docs, bim, tmp_path, schema):
    source, target = docs(), docs()
    columns(source)
    path = tmp_path / "steel.ifc"
    source.post("/building/export", {"path": str(path), "schema_name": schema})
    h, out = take(target, open_model(target, path))
    E = {e["name"]: e for e in h["elements"].values()}
    assert out["failed"] == [] and set(E) == {n + s for n in SECTIONS for s in ("", " beam")}
    got = read(bim, path)
    assert got["faults"] == []
    from app.building import solids

    sh = solids.Shapes(h)
    for name, (p, a) in SECTIONS.items():
        for n in (name, name + " beam"):
            assert got["elements"][n]["volume"] == pytest.approx(a * 3000 / 1e9, rel=0.012), n
            assert sh.volume(E[n]) / 1e9 == pytest.approx(got["elements"][n]["volume"], rel=0.012), n
            mine = sh.box(E[n])
            assert [*mine] == pytest.approx([c * 1000 for q in got["elements"][n]["box"] for c in q], abs=3), n


@pytest.mark.parametrize("schema", ["IFC2X3", "IFC4", "IFC4X3"])
def test_walls_with_sloping_tops_keep_shape_openings_and_size(docs, bim, tmp_path, schema):
    source, target = docs(), docs()
    slope = add(source, kind="wall", start=[0, 0], end=[4000, 0], thickness=200, height=3500, shape=[[0, 0], [4000, 0], [4000, 2000], [0, 3500]], name="Shed end")
    add(source, kind="window", host=slope, at=1500, width=1000, height=800, sill=900, name="Window")
    add(source, kind="wall", start=[0, 9000], end=[6000, 9000], thickness=300, height=5000, shape=[[0, 0], [6000, 0], [6000, 2500], [3000, 5000], [0, 2500]], name="Gable")
    add(source, kind="wall", start=[9000, 0], end=[9000, 5000], thickness=250, height=2700, offset=300, name="Plain")
    path = tmp_path / "walls.ifc"
    source.post("/building/export", {"path": str(path), "schema_name": schema})
    h, out = take(target, open_model(target, path))
    assert out["failed"] == [] and out["bodies"] == [] and out["note"] == ""
    E = {e["name"]: e for e in h["elements"].values()}
    from app.building import solids

    sh = solids.Shapes(h)
    want = {"Shed end": (4 * 2.75 - 0.8) * 0.2, "Gable": 6 * 3.75 * 0.3, "Plain": 5 * 2.7 * 0.25}
    for name, v in want.items():
        assert sh.volume(E[name]) / 1e9 == pytest.approx(v, rel=2e-3), name
    assert E["Plain"]["offset"] == 300 and "shape" not in E["Plain"]
    if bim.resolve()[2] == "dev":
        assert {E[n]["kind"] for n in want} == {"wall"}
        assert E["Window"]["host"] == E["Shed end"]["id"] and (E["Window"]["at"], E["Window"]["sill"]) == pytest.approx((1500, 900), abs=1)


@pytest.mark.parametrize("schema", ["IFC2X3", "IFC4"])
@pytest.mark.parametrize("worker", ["new", "published"])
def test_a_wall_cut_along_a_slope_by_another_program_does_not_grow(docs, bim, tmp_path, monkeypatch, schema, worker):
    """An upright block of 3000 mm, cut by a sloping plane from 3000 down to 1800: 5 x 0.3 x 2.4 = 3.6 m3, not 4.5."""
    if worker == "published":
        older(monkeypatch)
    path = F.write(tmp_path / "cut.ifc", [{"cls": "IfcWall", "name": "Cut", "at": (0, 0, 0), "size": (5000, 300, 3000)}], schema=schema)
    raw = path.read_text()
    lines = raw.split("\n")
    n = sum(1 for x in lines if x.startswith("#"))
    solid = next(x.split("=")[0] for x in lines if "=IFCEXTRUDEDAREASOLID(" in x)
    raw = raw.replace("'Body','SweptSolid',(%s)" % solid, "'Body','Clipping',(#%d)" % (n + 6))
    k = math.hypot(1200, 5000)
    cut = ["IFCCARTESIANPOINT((0.,0.,3000.))", "IFCDIRECTION((%.12f,0.,%.12f))" % (1200 / k, 5000 / k), "IFCAXIS2PLACEMENT3D(#%d,#%d,$)" % (n + 1, n + 2), "IFCPLANE(#%d)" % (n + 3),
           "IFCHALFSPACESOLID(#%d,.F.)" % (n + 4), "IFCBOOLEANCLIPPINGRESULT(.DIFFERENCE.,%s,#%d)" % (solid, n + 5)]
    path.write_text(raw.replace("\nENDSEC;\nEND-ISO", "\n%s\nENDSEC;\nEND-ISO" % "\n".join("#%d=%s;" % (n + i + 1, x) for i, x in enumerate(cut))))
    assert read(bim, path)["elements"]["Cut"]["volume"] == pytest.approx(3.6, rel=1e-6)
    doc = docs()
    h, out = take(doc, open_model(doc, path))
    from app.building import solids

    (wall,) = h["elements"].values()
    assert wall["kind"] == "wall" and out["bodies"] == []
    assert solids.Shapes(h).volume(wall) / 1e9 == pytest.approx(3.6, rel=1e-3) and wall["start"] == pytest.approx([0, 150], abs=0.1)


FLIGHTS = [
    {"cls": "IfcWall", "name": "Wall", "at": (0, 0, 0), "size": (6000, 200, 3000)},
    {"cls": "IfcStairFlight", "name": "Flight 1", "at": (1000, 1000, 0), "size": (1000, 2500, 1500)},
    {"cls": "IfcStairFlight", "name": "Flight 2", "at": (2200, 1000, 1500), "size": (1000, 2500, 1500)},
    {"cls": "IfcRampFlight", "name": "Ramp", "at": (8000, 1000, 0), "size": (1500, 6000, 200)},
    {"cls": "IfcFooting", "name": "Pad", "at": (0, 0, -500), "size": (800, 800, 500)},
    {"cls": "IfcFlowSegment", "name": "Duct", "at": (0, 2000, 2500), "size": (4000, 300, 300)},
]


@pytest.mark.parametrize("schema", ["IFC2X3", "IFC4"])
@pytest.mark.parametrize("worker", ["new", "published"])
def test_nothing_of_another_program_is_lost_and_it_keeps_its_class(docs, bim, tmp_path, monkeypatch, schema, worker):
    if worker == "published":
        older(monkeypatch)
    doc = docs()
    path = F.write(tmp_path / "flights.ifc", FLIGHTS, schema=schema)
    h, out = take(doc, open_model(doc, path))
    assert out["failed"] == [] and len(out["added"]) == len(FLIGHTS)
    again = tmp_path / "again.ifc"
    doc.post("/building/export", {"path": str(again), "schema_name": schema})
    got = read(bim, again)
    assert got["faults"] == []
    for it in FLIGHTS:
        e = got["elements"][it["name"]]
        w, d, z = it["size"]
        assert e["volume"] == pytest.approx(w * d * z / 1e9, rel=1e-4) and e["class"] == it["cls"] and e["guid"] == F.guid(it["name"]), it["name"]


def test_a_wall_cut_by_something_a_wall_cannot_show_stays_the_body_it_was(docs, bim, tmp_path):
    from app.bim import faithful
    from app.building import shapes

    body = shapes.prism([[0, -100], [4000, -100], [4000, 100], [0, 100]], 0, 3000) - shapes.prism([[1000, -200], [2000, -200], [2000, 200], [1000, 200]], 500, 1500)
    m = body.to_mesh64()
    rec = {"guid": "a", "kind": "wall", "start": [0, 0], "end": [4000, 0], "thickness": 200, "height": 3000, "offset": 0, "name": "Niche"}
    got = {"storeys": [{"guid": "s", "elevation": 0}], "elements": [rec]}
    moved = faithful.settle(got, {"a": (m.vert_properties[:, :3], m.tri_verts)})
    assert got["elements"] == [] and [r["name"] for r in moved] == ["Niche"] and "openings" in moved[0]["reason"]
    off = {**rec, "start": [0, 100], "end": [4000, 100]}
    m = shapes.prism([[0, -100], [4000, -100], [4000, 100], [0, 100]], 0, 3000).to_mesh64()
    got = {"storeys": [{"guid": "s", "elevation": 0}], "elements": [off]}
    assert faithful.settle(got, {"a": (m.vert_properties[:, :3], m.tri_verts)}) == [] and got["elements"][0]["start"] == [0, 0]


@pytest.mark.parametrize("schema", ["IFC2X3", "IFC4", "IFC4X3"])
def test_the_worker_of_this_repository_writes_sections_and_ifc2x3_right_by_itself(docs, bim, tmp_path, schema):
    if bim.resolve()[2] != "dev":
        pytest.skip("this is about the worker beside the app, not an installed one")
    from app.building import export
    from app.building import model as M
    from app.doc.service import service
    from tests.building.test_ifc_complete import house

    doc = docs()
    ids = house(doc)
    columns(doc)
    doc.patch("/building/elements/%s" % ids["w1"], {"classification": {"system": "Uniclass 2015", "code": "EF_25_10", "title": "Walls"}})
    doc.post("/building/steel/mesh", {"slab": ids["floor"], "spacing": 1000, "diameter": 12, "cover": 30})
    path = tmp_path / "worker.ifc"
    p = export.payload(M.header(service.get(doc.id).drawing), str(path), schema)
    raw = {e["id"]: e for e in M.header(service.get(doc.id).drawing)["elements"].values()}

    def see(e):
        c = raw.get(e["id"]) or {}
        own = {"geometry": {"type": "profile", "profile": c["profile"], "at": c["at"], "z": 0.0, "depth": c["height"], "rotation": c["rotation"]}} if c.get("kind") == "column" else {}
        return {**{k: v for k, v in e.items() if k not in export.OURS}, **own, "colour": [*e["colour"][:3], 1.0]}

    bim.call("build_ifc", {**{k: v for k, v in p.items() if k not in export.OURS}, "elements": [see(e) for e in p["elements"]]})
    got = read(bim, path)
    assert got["faults"] == []
    for name, (_p, a) in SECTIONS.items():
        assert got["elements"][name]["volume"] == pytest.approx(a * 3000 / 1e9, rel=0.012), name
    model = bim.call("open", {"path": str(F.write(tmp_path / "flights.ifc", FLIGHTS, schema=schema if schema != "IFC4X3" else "IFC4"))})["model"]
    try:
        assert {r["class"] for r in bim.call("native", {"model": model})["rest"]} == {f["cls"] for f in FLIGHTS} - {"IfcWall"}
    finally:
        bim.call("close", {"model": model})
