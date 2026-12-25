import math

import pytest

from tests.solids.test_direct_modelling import CLOSE, GROUND, block, face, labels, ok, volumes

pytestmark = pytest.mark.kernel


def test_the_outline_of_a_face_offset_inward_and_pushed_down_leaves_a_wall_of_that_width(doc):
    h = block(doc, 0, 0, 40, 30, 20)
    top = face(doc, h, [0, 0, 1])
    shown = doc.post("/direct/offset", {"body": h, "face": top, "distance": -3})["points"]
    assert {tuple(round(v, 9) for v in p) for p in shown} == {(x, y, 20.0) for x in (3.0, 37.0) for y in (3.0, 27.0)}
    drawn = ok(doc, "faceoffset", body=h, face=top, distance=-3)
    before = labels(doc)
    ok(doc, "facepull", sketch=drawn["id"], at=drawn["at"], distance=-15)
    assert volumes(doc)[h] == pytest.approx(40 * 30 * 20 - 34 * 24 * 15, **CLOSE)
    doc.undo()
    assert volumes(doc)[h] == pytest.approx(40 * 30 * 20, **CLOSE) and labels(doc) == before
    doc.undo()
    assert not doc.get("/direct")["drawings"]


def test_a_drawn_circle_offsets_to_a_ring_and_an_offset_that_eats_the_outline_is_refused(doc):
    drawn = ok(doc, "facedraw", plane=GROUND, shapes=[{"type": "circle", "c": [10, 5, 0], "r": 8}])
    again = ok(doc, "faceoffset", sketch=drawn["id"], at=[10, 5, 0], distance=2)
    assert again["id"] == drawn["id"]
    areas = [r["area"] for r in doc.get("/direct")["drawings"][0]["regions"]]
    assert sorted(areas) == pytest.approx([math.pi * (100 - 64), math.pi * 64], **CLOSE)
    out = doc.command("faceoffset", sketch=drawn["id"], at=[10, 5, 0], distance=-9)
    assert "too small" in out["error"]


def test_a_copy_around_a_point_repeats_by_its_own_step(doc):
    h = block(doc, 10, 0, 4, 4, 4)
    ok(doc, "patterncirc", handles=[h], count=3, center=[0, 0, 0], axis=[0, 0, 1], step=30)
    centres = [doc.get("/solids/%d/massprops" % k)["centroid"] for k in volumes(doc)]
    angles = sorted(math.degrees(math.atan2(c[1], c[0])) for c in centres)
    first = math.degrees(math.atan2(2, 12))
    assert angles == pytest.approx([first, first + 30, first + 60])


def test_the_areas_drawn_on_a_face_follow_every_edit_of_the_lines_and_of_the_face(doc):
    h = block(doc, 0, 0, 40, 30, 20)
    ok(doc, "facedraw", body=h, face=face(doc, h, [0, 0, 1]), shapes=[{"type": "line", "a": [12, 0, 20], "b": [12, 30, 20]}])

    def areas():
        return sorted(r["area"] for r in doc.get("/direct")["drawings"][0]["regions"])

    assert areas() == areas() == pytest.approx([12 * 30, 28 * 30], **CLOSE)
    ok(doc, "facedraw", body=h, face=face(doc, h, [0, 0, 1]), shapes=[{"type": "line", "a": [30, 0, 20], "b": [30, 30, 20]}])
    assert areas() == pytest.approx([10 * 30, 12 * 30, 18 * 30], **CLOSE)
    doc.undo()
    assert areas() == pytest.approx([12 * 30, 28 * 30], **CLOSE)
    ok(doc, "pushpull", body=h, faces=[face(doc, h, [0, 0, 1])], distance=5)
    assert {round(p[2], 6) for r in doc.get("/direct")["drawings"][0]["regions"] for p in r["ring"]} <= {20.0, 25.0}
