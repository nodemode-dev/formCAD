import math

import pytest

pytestmark = pytest.mark.kernel
CLOSE = dict(rel=1e-7, abs=1e-5)
GROUND = {"origin": [0, 0, 0], "normal": [0, 0, 1], "x": [1, 0, 0]}
WALL = 4000 * 2500 * 200


def ok(doc, name, /, **args):
    out = doc.command(name, **args)
    assert not out.get("error"), out["error"]
    return out["result"]


def volume(doc, h) -> float:
    return doc.get("/solids/%d/massprops" % h)["volume"]


def slab(doc, points, up) -> int:
    return ok(doc, "facedraw", plane=GROUND, shapes=[{"type": "poly", "points": [[*p, 0] for p in points]}], pull=up)["handle"]


def face(doc, h, way) -> int:
    rows = [f for f in doc.get("/direct/topology/%d" % h)["faces"] if f["normal"] and sum(a * b for a, b in zip(f["normal"], way)) > 0.999]
    return max(rows, key=lambda f: sum(a * b for a, b in zip(f["center"], way)))["pid"]


def window(doc, wall) -> tuple:
    ring = [[500, 0, 900], [1500, 0, 900], [1500, 0, 2100], [500, 0, 2100]]
    drawn = ok(doc, "facedraw", body=wall, face=face(doc, wall, [0, -1, 0]), shapes=[{"type": "poly", "points": ring}])
    h = ok(doc, "facepull", sketch=drawn["id"], at=[1000, 0, 1500], distance=30, result="new")["handle"]
    made = ok(doc, "component", handles=[h], name="Window")
    return h, made


@pytest.fixture()
def house(doc):
    doc.set_var("INSUNITS", 4)
    wall = slab(doc, [[0, 0], [4000, 0], [4000, 200], [0, 200]], 2500)
    h, made = window(doc, wall)
    return doc, wall, h, made


def test_a_window_cuts_its_own_opening_and_every_copy_does_when_placed_moved_resized_and_deleted(house, engine, tmp_path):
    doc, wall, h, made = house
    assert volume(doc, wall) == pytest.approx(WALL, **CLOSE)
    ok(doc, "compopening", component="Window")
    hole = 1000 * 1200 * 200
    assert volume(doc, wall) == pytest.approx(WALL - hole, **CLOSE)
    copy = ok(doc, "compplace", component=made["definition"], at=[2800, 0, 900], normal=[0, -1, 0])["handles"][0]
    assert volume(doc, wall) == pytest.approx(WALL - 2 * hole, **CLOSE)
    assert doc.get("/solids/%d/massprops" % copy)["centroid"] == pytest.approx([2800, -15, 1500], abs=1e-4)
    doc.post("/gumball/apply", {"op": {"type": "move", "vector": [300, 0, -200]}, "handles": [copy]})
    assert volume(doc, wall) == pytest.approx(WALL - 2 * hole, **CLOSE)
    x = doc.get("/solids/%d/massprops" % wall)["centroid"][0]
    assert x == pytest.approx((WALL * 2000 - hole * (1000 + 3100)) / (WALL - 2 * hole), abs=1e-3)
    ok(doc, "pushpull", body=h, faces=[face(doc, h, [0, 0, 1])], distance=100)
    wide = 1000 * 1300 * 200
    assert volume(doc, wall) == pytest.approx(WALL - 2 * wide, **CLOSE)
    path = str(tmp_path / "wall.fcad")
    doc.post("/save", {"path": path})
    again = engine.open_doc(path)
    assert volume(again, wall) == pytest.approx(WALL - 2 * wide, **CLOSE)
    ok(again, "bodydelete", handles=[copy])
    assert volume(again, wall) == pytest.approx(WALL - wide, **CLOSE)
    again.undo()
    assert volume(again, wall) == pytest.approx(WALL - 2 * wide, **CLOSE)


def test_the_opening_follows_a_thicker_wall_and_goes_when_the_window_leaves_the_wall_or_is_told_to(house):
    doc, wall, h, made = house
    ok(doc, "compopening", handles=[h])
    ok(doc, "pushpull", body=wall, faces=[face(doc, wall, [0, 1, 0])], distance=100)
    assert volume(doc, wall) == pytest.approx((4000 * 2500 - 1000 * 1200) * 300, **CLOSE)
    doc.post("/gumball/apply", {"op": {"type": "move", "vector": [0, -500, 0]}, "handles": [h]})
    assert volume(doc, wall) == pytest.approx(4000 * 2500 * 300, **CLOSE)
    doc.undo()
    assert volume(doc, wall) == pytest.approx((4000 * 2500 - 1000 * 1200) * 300, **CLOSE)
    ok(doc, "compopening", component="Window", on=False)
    assert volume(doc, wall) == pytest.approx(4000 * 2500 * 300, **CLOSE)
    assert not [f for f in doc.get("/part")["features"] if f["type"] == "opening_cut"]


def test_a_round_window_made_on_the_ground_cuts_one_wall_of_a_hollow_house_when_placed_on_it(doc):
    doc.set_var("INSUNITS", 4)
    room = slab(doc, [[0, 0], [5000, 0], [5000, 4000], [0, 4000]], 3000)
    top = face(doc, room, [0, 0, 1])
    ok(doc, "facedraw", body=room, face=top, shapes=[{"type": "poly", "points": [[250, 250, 3000], [4750, 250, 3000], [4750, 3750, 3000], [250, 3750, 3000]]}], pull=-2800)
    full = volume(doc, room)
    eye = ok(doc, "facedraw", plane=GROUND, shapes=[{"type": "circle", "c": [9000, 0, 0], "r": 400}], pull=60, result="new")["handle"]
    made = ok(doc, "component", handles=[eye], name="Eye")
    ok(doc, "compopening", component="Eye")
    assert volume(doc, room) == pytest.approx(full, **CLOSE)
    ok(doc, "compplace", component=made["definition"], at=[5000, 2000, 1200], normal=[1, 0, 0])
    assert volume(doc, room) == pytest.approx(full - math.pi * 400 ** 2 * 250, **CLOSE)


def test_a_misspelt_name_is_refused_with_the_names_that_work(house):
    doc = house[0]
    assert "component or handles" in doc.command("compopening", componnt="Window")["error"]
    assert "Door" in doc.command("compopening", component="Door")["error"]
