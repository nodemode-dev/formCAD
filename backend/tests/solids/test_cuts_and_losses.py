import math

import pytest

from tests.solids import kit

pytestmark = pytest.mark.kernel
HOLE = math.pi * 9 * 20


@pytest.fixture()
def block(doc):
    kit.metric(doc)
    return doc, kit.box(doc, 60, 40, 20)


def on_top(doc, base, *drawing):
    label = kit.sketch(doc, "XY", *drawing, face=kit.face_ref(base, "cap:end"))
    return label, kit.tree(doc)["features"][-1]["id"]


def said(out):
    return " ".join(out["state"]["warnings"])


def test_a_cut_from_a_sketch_on_a_face_goes_into_the_material(block):
    doc, base = block
    label, _fid = on_top(doc, base, ("RECTANG", "10,10", "30,30"))
    fid = kit.cut(doc, label, 5)
    assert kit.status(doc, fid) == "ok"
    assert kit.volume(doc) == pytest.approx(48000 - 20 * 20 * 5, rel=1e-9)
    assert kit.centroid(doc)[2] < 10


def test_a_cut_from_a_plane_above_the_part_turns_towards_it(block):
    doc, _base = block
    kit.cut(doc, kit.rectangle(doc, 10, 10, 30, 30, offset=20), 5)
    assert kit.volume(doc) == pytest.approx(46000, rel=1e-9)


def test_a_direction_that_was_asked_for_is_kept_even_when_it_misses(block):
    doc, base = block
    label, _fid = on_top(doc, base, ("RECTANG", "10,10", "30,30"))
    assert doc.command("featcut", sketch=label, depth1=5, flip=False)["result"]["state"]["status"] == "error"


def test_holes_beside_the_part_are_counted_and_told(block):
    doc, base = block
    _label, fid = on_top(doc, base, ("POINT", "10,10"), ("POINT", "30,20"), ("POINT", "200,20"))
    out = kit.add(doc, "hole", {"diameter": 6, "end": "through"}, {"sketch": {"id": fid}})
    assert out["state"]["status"] == "warning" and "1 of the 3 points" in said(out)
    assert kit.volume(doc) == pytest.approx(48000 - 2 * HOLE, rel=1e-6)


def test_copies_of_a_pattern_beside_the_part_are_told_and_a_fitting_pattern_is_not(block):
    doc, base = block
    _label, fid = on_top(doc, base, ("POINT", "10,10"))
    hole = kit.add(doc, "hole", {"diameter": 6, "end": "through"}, {"sketch": {"id": fid}})
    row = kit.add(doc, "pattern", {"directions": [{"vector": [1, 0, 0], "count": 5, "spacing": 20}]}, {"seed": {"id": hole["id"]}})
    assert row["state"]["status"] == "warning" and "2 of the 4 copies" in said(row)
    fits = doc.patch("/part/features/%s" % row["id"], {"params": {"directions": [{"vector": [1, 0, 0], "count": 5, "spacing": 10}]}})
    assert fits["state"]["status"] == "ok"
    assert kit.volume(doc) == pytest.approx(48000 - 5 * HOLE, rel=1e-6)


def test_an_area_beside_the_part_and_a_part_cut_in_two_are_told(block):
    doc, base = block
    label, _fid = on_top(doc, base, ("RECTANG", "10,10", "20,20"), ("RECTANG", "100,10", "120,20"))
    first = doc.command("featcut", sketch=label, depth1=5)["result"]
    assert first["state"]["status"] == "warning" and "1 of the 2 areas" in said(first)
    second = doc.command("featcut", sketch=kit.rectangle(doc, 30, -5, 40, 50), depth1=50)["result"]
    assert "2 separate pieces" in said(second)


def test_a_hole_from_a_sketch_under_the_part_turns_towards_it(block):
    doc, _base = block
    kit.sketch(doc, "XY", ("POINT", "10,10"))
    out = kit.add(doc, "hole", {"diameter": 6, "end": "blind", "depth": 5}, {"sketch": {"id": kit.tree(doc)["features"][-1]["id"]}})
    assert out["state"]["status"] == "ok" and out["params"]["flip"] is True
    assert kit.volume(doc) == pytest.approx(48000 - math.pi * 9 * 5, rel=1e-6)


TUBE = {"shape": "rect_tube", "w": 40, "h": 40, "t": 3}
MEMBER = (1600 - 34 * 34) * 500


@pytest.mark.parametrize("given", [{}, {"flip": False}])
def test_a_cut_beside_the_first_body_reaches_the_member_it_lies_on(block, given):
    doc, _base = block
    doc.command("weldframe", lines=[[[200, 0, 0], [200, 0, 500]]], profile=dict(TUBE))
    label = kit.rectangle(doc, 190, -30, 210, 30, offset=100)
    out = doc.command("featcut", sketch=label, depth1=10, **given)["result"]
    assert out["state"]["status"] == "ok", out["state"]
    volumes = sorted(b["volume"] for b in kit.mass(doc)["bodies"])
    assert volumes == pytest.approx(sorted([48000, MEMBER - 2 * 20 * 3 * 10]), rel=1e-6)


def test_a_cut_that_meets_no_body_says_so_and_changes_nothing(block):
    doc, _base = block
    doc.command("weldframe", lines=[[[200, 0, 0], [200, 0, 500]]], profile=dict(TUBE))
    out = doc.command("featcut", sketch=kit.rectangle(doc, 400, 400, 410, 410), depth1=10)["result"]
    assert out["state"]["status"] == "error" and "removes no material" in out["state"]["message"]
    assert sum(b["volume"] for b in kit.mass(doc)["bodies"]) == pytest.approx(48000 + MEMBER, rel=1e-6)
