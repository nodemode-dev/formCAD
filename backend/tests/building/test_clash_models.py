import pytest

from tests.building.ifc_files import guid, write

pytestmark = pytest.mark.bim
WALL = {"cls": "IfcWall", "name": "Wall", "at": (0, 0, 0), "size": (10000, 200, 3000)}
CASE = [(1000, 0.0), (3000, 0.4), (5000, 30.0), (7000, 1000.0)]


def beam(name, x, y, z=2000, size=(200, 2000, 300), **more):
    return {"cls": "IfcBeam", "name": name, "at": (x, y, z), "size": size, **more}


@pytest.fixture()
def project(docs, tmp_path):
    d = docs()

    def add(items, **how):
        n = len(list(tmp_path.glob("*.ifc")))
        return d.post("/bim/models", {"path": str(write(tmp_path / ("m%d.ifc" % n), items, **how))})["result"]["model"]["id"]

    def run(a, b="", mode="intersection", **how):
        got = d.post("/bim/clash", {"a": a, "b": b, "mode": mode, "topics": False, **how})["result"]
        assert got["count"] == len(got["clashes"])
        return [(c["a_name"], c["b_name"], round(c["distance"], 2)) for c in got["clashes"]]

    d.add, d.run_clash = add, run
    return d


def test_a_crossing_pair_counts_once_in_either_order(project):
    a, b = project.add([WALL]), project.add([beam("Cross", 1000, -1000)])
    assert project.run_clash(a, b) == [("Wall", "Cross", 200.0)]
    assert project.run_clash(b, a) == [("Cross", "Wall", 200.0)]
    c = project.add([{**WALL, "guid": "w2"}, beam("Cross", 1000, -1000, guid="c2")])
    assert len(project.run_clash(c)) == 1


def test_clearance_is_the_gap_between_the_faces_not_between_corners(project):
    a, b = project.add([WALL]), project.add([beam("G%g" % g, x, 200 + g) for x, g in CASE])
    for one, two in ((a, b), (b, a)):
        got = project.run_clash(one, two, "clearance", clearance=1200)
        assert sorted((min(n, m), d) for n, m, d in got) == [("G0", 0.0), ("G0.4", 0.4), ("G1000", 1000.0), ("G30", 30.0)]
    assert [r[2] for r in project.run_clash(a, b, "clearance", clearance=50)] == [0.0, 0.4, 30.0]


def test_touching_finds_what_meets_and_leaves_out_what_overlaps(project):
    a, b = project.add([WALL]), project.add([beam("G%g" % g, x, 200 + g) for x, g in CASE] + [beam("In", 8500, 100)])
    assert project.run_clash(a, b, "collision", tolerance=0.1) == [("Wall", "G0", 0.0)]
    assert project.run_clash(a, b, "collision", tolerance=2) == [("Wall", "G0", 0.0), ("Wall", "G0.4", 0.4)]
    assert project.run_clash(a, b) == [("Wall", "In", 100.0)]
    assert project.run_clash(a, b, tolerance=120) == []


def test_models_in_feet_and_metres_with_their_own_site_origin_meet_in_one_place(project):
    far = (500000000, 0, 0)
    a = project.add([WALL], unit="mm", origin=far)
    b = project.add([{"cls": "IfcPipeSegment", "name": "Pipe", "at": (2000, 100, -500), "size": (110, 110, 5000), "round": True}], unit="m", origin=far)
    c = project.add([beam("Joist", 4000, 230)], unit="ft", origin=far, schema="IFC2X3")
    d = project.add([beam("Bracket", 6000, 150)], unit="m", schema="IFC4X3_ADD2")
    assert project.run_clash(a, b) == [("Wall", "Pipe", pytest.approx(110.0, abs=1.5))]
    assert project.run_clash(a, c, "clearance") == [("Wall", "Joist", 30.0)]
    assert project.run_clash(a, d) == []
    project.post("/bim/models/%s/position" % d, {"mode": "manual", "at": list(far), "turn": 0})
    assert project.run_clash(a, d) == [("Wall", "Bracket", 50.0)]


def test_categories_take_in_the_kinds_below_them(project):
    a = project.add([WALL, {"cls": "IfcSlab", "name": "Slab", "at": (0, 0, 1000), "size": (10000, 4000, 200)}])
    b = project.add([{"cls": "IfcDuctSegment", "name": "Duct", "at": (1000, -500, 900), "size": (400, 3000, 400)}, beam("Beam", 5000, -500, 900)])
    assert {r[:2] for r in project.run_clash(a, b)} == {("Wall", "Duct"), ("Slab", "Duct"), ("Wall", "Beam"), ("Slab", "Beam")}
    assert {r[:2] for r in project.run_clash(a, b, a_classes=["IfcSlab"], b_classes=["IfcFlowSegment"])} == {("Slab", "Duct")}
    assert {r[:2] for r in project.run_clash(a, b, b_classes=["IfcBuildingElement"])} == {("Wall", "Beam"), ("Slab", "Beam")}


def test_joined_walls_and_the_parts_of_a_whole_do_not_clash_with_each_other(project):
    pair = [{**WALL, "name": "W1"}, {**WALL, "name": "W2", "at": (100, 0, 0), "x": (0, 1, 0)}]
    assert len(project.run_clash(project.add(pair))) == 1
    assert project.run_clash(project.add(pair, joined=[("W1", "W2")])) == []
    stair = [{"cls": "IfcStair", "name": "Stair", "at": (0, 0, 0), "size": (1000, 3000, 3000)}, {"cls": "IfcSlab", "name": "Landing", "at": (0, 0, 1500), "size": (1000, 1000, 200)}]
    assert len(project.run_clash(project.add(stair))) == 1
    assert project.run_clash(project.add(stair, parts=[("Stair", ["Landing"])])) == []


def test_a_clash_set_keeps_its_states_between_runs(project, tmp_path):
    a = project.add([WALL, {**WALL, "name": "High", "storey": "First"}], storeys=(("Ground", 0), ("First", 3000)))
    path = write(tmp_path / "services.ifc", [beam("B1", 1000, 100), beam("B2", 3000, 100), beam("B3", 5000, 100, 5000)])
    b = project.post("/bim/models", {"path": str(path)})["result"]["model"]["id"]
    sid = project.post("/bim/clash/sets", {"name": "Beams", "a": a, "b": b, "group_by": "storey", "topics": True})["result"]["id"]
    run = lambda: project.post("/bim/clash/sets/%s/run" % sid)["result"]
    items = lambda: {i["b_name"]: i for i in project.get("/bim/clash/sets/%s/items" % sid)["items"]}
    first = run()
    assert (first["found"], first["new"], first["resolved"]) == (3, 3, 0)
    assert {n: i["group"] for n, i in items().items()} == {"B1": "Ground", "B2": "Ground", "B3": "First"}
    project.patch("/bim/clash/sets/%s/items/%s" % (sid, items()["B2"]["key"]), {"status": "Approved", "assignee": "Ann"})
    write(path, [beam("B1", 1000, 230), beam("B2", 3000, 100), beam("B3", 5000, 100, 5000), beam("B4", 7000, 100)])
    second = run()
    assert (second["found"], second["new"], second["resolved"]) == (3, 1, 1)
    assert {n: i["status"] for n, i in items().items()} == {"B1": "Resolved", "B2": "Approved", "B3": "Active", "B4": "New"}
    assert items()["B2"]["assignee"] == "Ann"
    write(path, [beam("B1", 1000, 150), beam("B2", 3000, 100)])
    assert run()["resolved"] == 2 and items()["B1"]["status"] == "Active"
    topics = {t["title"]: t["status"] for t in project.get("/bim")["bcf"]["topics"]}
    assert topics["Clash: Wall Wall with Beam B1"] == "Open" and topics["Clash: Wall High with Beam B3"] == "Resolved"


def test_each_clash_is_seen_from_a_camera_that_looks_at_it(project):
    a, b = project.add([WALL]), project.add([beam("In", 8500, 100)])
    got = project.post("/bim/clash", {"a": a, "b": b})["result"]["clashes"][0]
    assert got["point"] == pytest.approx([8600, 150, 2150], abs=1e-3)
    assert (got["a"], got["b"]) == (guid("Wall"), guid("In"))
    cam = got["camera"]
    far = [t - p for t, p in zip(cam["target"], cam["position"])]
    size = sum(x * x for x in far) ** 0.5
    assert [x / size for x in far] == pytest.approx(cam["direction"], abs=1e-6)


def test_states_follow_elements_that_came_back_under_other_ids():
    from app.bim.clash import carry

    old = {"a": "A1", "b": "B1", "a_class": "IfcWall", "b_class": "IfcBeam", "a_name": "W", "b_name": "Beam", "type": "protrusion", "point": [100.0, 200.0, 300.0]}
    items = {"A1|B1|protrusion": {**old, "key": "A1|B1|protrusion", "status": "Approved", "assignee": "Ann"}}
    here, there = {**old, "a": "A2", "b": "B2", "point": [100.4, 200.0, 300.0]}, {**old, "a": "A3", "b": "B3", "point": [900.0, 200.0, 300.0]}
    assert carry(items, [there, here]) == 1
    assert list(items) == ["A2|B2|protrusion"] and items["A2|B2|protrusion"]["status"] == "Approved" and items["A2|B2|protrusion"]["key"] == "A2|B2|protrusion"
    assert carry(items, [here]) == 0


def test_the_buildings_own_elements_are_named_by_the_ids_its_clashes_use(project):
    made = [project.post("/building/elements", {"kind": "column", "at": [x, 100], "height": 3000, "profile": {"kind": "rect", "w": 300, "d": 300}})["result"]["id"] for x in (1000, 4000)]
    other = project.add([WALL])
    got = project.post("/bim/clash", {"a": "B", "b": other, "topics": False})["result"]["clashes"]
    ids = project.get("/bim/own-ids")["ids"]
    assert sorted(ids[c["a"]] for c in got) == sorted(made)


def test_a_model_far_from_the_others_is_pointed_out(project, tmp_path):
    project.add([WALL])
    post = lambda name, **how: project.post("/bim/models", {"path": str(write(tmp_path / name, [WALL], **how))})["result"]["far_m"]
    assert post("near.ifc", origin=(200000, 0, 0)) == 0
    assert post("far.ifc", origin=(500000000, 0, 0)) == pytest.approx(500000 - 10 - 200, abs=1)
