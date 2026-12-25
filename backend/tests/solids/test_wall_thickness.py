import math

import pytest

from tests.solids import kit

pytestmark = pytest.mark.kernel


@pytest.fixture()
def part(doc):
    return kit.metric(doc)


def molded(doc, **rule):
    doc.put("/plastic/rule", {"nominal_wall": 2.0, **rule})
    return doc


def wall(doc, **ask):
    return doc.post("/plastic/wall", ask)["wall"]


def lines(findings, kind="wall"):
    return [f for f in findings if f.get("kind") == kind]


def test_the_molding_check_answers_on_an_ordinary_part_and_names_no_thin_wall_on_a_block(part):
    molded(part)
    kit.box(part, 50, 30, 20)
    out = part.get("/costing/dfm", process="molding")
    parts = out.get("parts") or [out]
    found = [f for p in parts for f in p["findings"]]
    assert any(f["rule"].startswith("plastic:") for f in found)
    assert not any("thinner" in f["message"] for f in found)


def test_the_walls_of_a_solid_block_are_its_smallest_size(part):
    kit.box(part, 50, 30, 20)
    got = wall(molded(part))
    assert got["min"] == pytest.approx(20) and got["max"] == pytest.approx(20) and got["median"] == pytest.approx(20)


def test_a_hollow_box_measures_its_walls_and_not_their_height_from_the_rim(part):
    fid = kit.box(part, 60, 40, 30)
    kit.add(part, "shell", {"thickness": 2.0}, {"faces": [kit.face_ref(fid, "cap:end")]})
    out = molded(part, wall_min=1.9, wall_max=2.4).post("/plastic/checks", {})
    got = out["wall"]
    assert got["min"] == pytest.approx(2) and got["median"] == pytest.approx(2) and got["used"] > 500
    assert got["max"] <= 2 * (4 - 2 * math.sqrt(2)) + 1e-6
    assert not any("than the" in f["message"] for f in lines(out["findings"]))


def test_a_thin_box_wall_is_found(part):
    fid = kit.box(part, 60, 40, 30)
    kit.add(part, "shell", {"thickness": 1.2}, {"faces": [kit.face_ref(fid, "cap:end")]})
    out = molded(part, wall_min=1.5).post("/plastic/checks", {})
    thin = [f for f in lines(out["findings"]) if "thinner" in f["message"]]
    assert thin and all(f["value"] == pytest.approx(1.2) for f in thin)


def test_a_tapered_wall_runs_from_its_thin_end_to_its_thick_end(part):
    kit.extrude(part, kit.sketch(part, "XZ", ("PLINE", "0,0", "40,0", "40,1", "0,3", "C")), 50)
    got = wall(molded(part))
    assert 1.0 <= got["min"] <= 1.05
    assert 2.85 <= got["max"] <= 3.0 / math.cos(math.atan(0.05)) + 1e-6
    assert got["median"] == pytest.approx(2.0, abs=0.06)


def test_a_wall_with_ribs_measures_the_wall_the_ribs_and_the_thicker_place_behind_a_rib(part):
    kit.extrude(part, kit.sketch(part, "XZ", ("PLINE", "0,0", "60,0", "60,2", "31.5,2", "31.5,12", "28.5,12", "28.5,2", "0,2", "C")), 50)
    got = wall(molded(part), samples=3000)
    assert got["min"] == pytest.approx(2) and got["median"] == pytest.approx(2)
    behind = 2 + 1.5 ** 2 / 2
    assert 2.2 < got["max"] <= behind + 1e-3


def test_rounded_edges_give_no_thin_walls(part):
    fid = kit.box(part, 50, 30, 20)
    kit.add(part, "fillet", {"radius": 1.0}, {"faces": [kit.face_ref(fid, "cap:end")]})
    assert wall(molded(part))["min"] > 18.0


def test_the_machining_check_reports_a_thin_wall_and_none_on_a_block(part):
    fid = kit.box(part, 50, 30, 20)
    asked = lambda: [f["message"] for f in part.get("/costing/dfm", process="machining")["findings"] if "wall" in f["message"].lower()]
    assert asked() == []
    kit.add(part, "shell", {"thickness": 0.5}, {"faces": [kit.face_ref(fid, "cap:end")]})
    assert ["0.5 mm" in m for m in asked()] == [True]
