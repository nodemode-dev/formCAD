import math

import numpy as np
import pytest

pytestmark = pytest.mark.kernel
CLOSE = dict(rel=1e-7, abs=1e-6)
GROUND = {"origin": [0, 0, 0], "normal": [0, 0, 1], "x": [1, 0, 0]}


def ok(doc, name, /, **args):
    out = doc.command(name, **args)
    assert not out.get("error"), out["error"]
    return out["result"]


def props(doc, h) -> dict:
    return doc.get("/solids/%d/massprops" % h)


def block(doc, dx, dy, dz, x=0, y=0) -> int:
    ring = [[x, y, 0], [x + dx, y, 0], [x + dx, y + dy, 0], [x, y + dy, 0]]
    return ok(doc, "facedraw", plane=GROUND, shapes=[{"type": "poly", "points": ring}], pull=dz)["handle"]


def summary(doc, h) -> dict:
    return next(b for b in doc.get("/solids")["bodies"] if b["handle"] == h)["summary"]


def face(doc, h, way) -> int:
    rows = [f for f in doc.get("/direct/topology/%d" % h)["faces"] if f["normal"] and np.dot(f["normal"], way) > 0.999]
    return max(rows, key=lambda f: float(np.dot(f["center"], way)))["pid"]


def edge(doc, h, mid) -> int:
    return next(e["pid"] for e in doc.get("/direct/topology/%d" % h)["edges"] if math.dist(e["mid"], mid) < 1e-5)


def feature(doc) -> dict:
    return doc.get("/part")["features"][-1]


def test_a_flat_roof_becomes_a_gable_in_one_step_and_follows_when_the_house_gets_longer(doc):
    h = block(doc, 8000, 5000, 3000)
    ok(doc, "moveedge", body=h, face=face(doc, h, [0, 0, 1]), middle="long", distance=1500)
    got = props(doc, h)
    slope = math.hypot(2500, 1500)
    assert got["volume"] == pytest.approx(8000 * 5000 * 3000 + 8000 * 5000 * 1500 / 2, **CLOSE)
    assert got["area"] == pytest.approx(8000 * 5000 + 2 * 8000 * 3000 + 2 * (5000 * 3000 + 5000 * 750) + 2 * slope * 8000, **CLOSE)
    assert feature(doc)["label"] == "Move Edge1"
    ok(doc, "pushpull", body=h, faces=[face(doc, h, [1, 0, 0])], distance=1000)
    assert props(doc, h)["volume"] == pytest.approx(9000 * 5000 * 3750, **CLOSE)
    ok(doc, "moveedge", body=h, edges=[edge(doc, h, [4500, 2500, 4500])], vector=[0, 500, -300])
    assert props(doc, h)["volume"] == pytest.approx(9000 * 5000 * 3600, **CLOSE)
    doc.undo(), doc.undo(), doc.undo()
    assert props(doc, h)["volume"] == pytest.approx(8000 * 5000 * 3000, **CLOSE)


def test_a_drawn_line_across_a_face_can_be_lifted_and_is_used_up_and_a_second_move_changes_the_same_step(doc):
    h = block(doc, 40, 30, 20)
    drawn = ok(doc, "facedraw", body=h, face=face(doc, h, [0, 0, 1]), shapes=[{"type": "line", "a": [10, 0, 20], "b": [10, 30, 20]}])
    ok(doc, "moveedge", sketch=drawn["id"], drawn=drawn["handles"][0], line=[[10, 0, 20], [10, 30, 20]], distance=6)
    assert props(doc, h)["volume"] == pytest.approx(40 * 30 * 20 + 40 * 30 * 3, **CLOSE)
    assert doc.get("/direct")["drawings"] == []
    steps = len(doc.get("/part")["features"])
    ok(doc, "moveedge", body=h, edges=[edge(doc, h, [10, 15, 26])], vector=[0, 0, 4])
    assert props(doc, h)["volume"] == pytest.approx(40 * 30 * 25, **CLOSE)
    assert len(doc.get("/part")["features"]) == steps and feature(doc)["params"]["distance"] == pytest.approx(10)


def test_an_edge_and_a_corner_of_a_box_move_and_the_faces_fold_only_where_they_must(doc, tmp_path):
    h = block(doc, 40, 30, 20)
    ok(doc, "moveedge", body=h, edges=[edge(doc, h, [40, 15, 20])], vector=[10, 0, 5])
    assert props(doc, h)["volume"] == pytest.approx((40 * 20 + 40 * 5 / 2 + 20 * 10 / 2 + 0) * 30, **CLOSE)
    assert summary(doc, h)["faces"] == 6
    ok(doc, "moveedge", body=h, corners=[[0, 0, 20]], vector=[0, 0, 9])
    base = (40 * 20 + 40 * 5 / 2 + 20 * 10 / 2) * 30
    assert props(doc, h)["volume"] == pytest.approx(base + 9 * (50 * 30 / 2) / 3, **CLOSE)
    assert summary(doc, h)["faces"] == 7
    path = str(tmp_path / "bent.fcad")
    doc.post("/save", {"path": path})
    again = doc.engine.open_doc(path)
    [b] = again.get("/solids")["bodies"]
    ok(again, "moveedge", body=b["handle"], corners=[[0, 0, 29]], vector=[0, 0, -9])
    assert props(again, b["handle"])["volume"] == pytest.approx(base, **CLOSE)


def test_the_roof_of_a_house_with_a_door_and_an_inner_room_is_raised_and_the_openings_stay(doc):
    h = block(doc, 6000, 4000, 2500)
    front = face(doc, h, [0, -1, 0])
    ok(doc, "facedraw", body=h, face=front, shapes=[{"type": "poly", "points": [[2000, 0, 500], [3000, 0, 500], [3000, 0, 2000], [2000, 0, 2000]]}], pull=-4000)
    side = face(doc, h, [1, 0, 0])
    ok(doc, "facedraw", body=h, face=side, shapes=[{"type": "poly", "points": [[6000, 1000, 500], [6000, 2000, 500], [6000, 2000, 1500], [6000, 1000, 1500]]}], pull=-300)
    before = props(doc, h)["volume"]
    ok(doc, "moveedge", body=h, face=face(doc, h, [0, 0, 1]), middle="long", distance=1200)
    assert props(doc, h)["volume"] == pytest.approx(before + 6000 * 4000 * 600, **CLOSE)
    assert summary(doc, h)["valid"]


@pytest.mark.parametrize("vector", [[0, 0, -30], [0, -45, -10], [0, 0, -25]])
def test_a_move_that_would_turn_the_solid_inside_out_is_refused_and_changes_nothing(doc, vector):
    h = block(doc, 40, 30, 20)
    ok(doc, "moveedge", body=h, face=face(doc, h, [0, 0, 1]), middle="long", distance=5)
    was, steps = props(doc, h)["volume"], len(doc.get("/part")["features"])
    out = doc.command("moveedge", body=h, edges=[edge(doc, h, [20, 15, 25])], vector=vector)
    assert out.get("error"), out
    assert props(doc, h)["volume"] == pytest.approx(was, **CLOSE) and len(doc.get("/part")["features"]) == steps


def test_a_copy_of_a_component_that_stands_turned_is_folded_with_the_others(doc):
    h = block(doc, 20, 10, 10)
    made = ok(doc, "component", handles=[h], name="Hut")
    ok(doc, "compplace", component=made["definition"], at=[100, 0, 0], degrees=90)
    other = next(b["handle"] for b in doc.get("/solids")["bodies"] if b["handle"] != h)
    ok(doc, "moveedge", body=other, face=face(doc, other, [0, 0, 1]), middle="long", distance=4)
    assert [props(doc, x)["volume"] for x in (h, other)] == pytest.approx([20 * 10 * 12] * 2, **CLOSE)
    low = sorted(props(doc, other)["centroid"][:2])
    assert low == pytest.approx([0, 100], abs=1e-6)
