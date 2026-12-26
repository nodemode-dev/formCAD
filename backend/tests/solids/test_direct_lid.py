import pytest

from tests.solids.test_direct_openings import CLOSE, face, ok, slab, volume

pytestmark = pytest.mark.kernel


def ring(x0, y0, x1, y1, z):
    return [{"type": "poly", "points": [[x0, y0, z], [x1, y0, z], [x1, y1, z], [x0, y1, z]]}]


@pytest.fixture()
def box(doc):
    doc.set_var("INSUNITS", 4)
    h = slab(doc, [[0, 0], [100, 0], [100, 60], [0, 60]], 40)
    ok(doc, "facedraw", body=h, face=face(doc, h, [0, 0, 1]), shapes=ring(2, 2, 98, 58, 40), pull=-38)
    assert volume(doc, h) == pytest.approx(100 * 60 * 40 - 96 * 56 * 38, **CLOSE)
    return doc, h


def drawings(doc):
    return doc.get("/direct")["drawings"]


@pytest.mark.parametrize("sizes, area", [((0, 0, 100, 60), 6000), ((2, 2, 98, 58), 96 * 56)])
def test_a_rectangle_over_the_rim_of_a_hollow_box_is_an_area_that_makes_a_lid(box, sizes, area):
    doc, h = box
    before = volume(doc, h)
    made = ok(doc, "facedraw", body=h, face=face(doc, h, [0, 0, 1]), shapes=ring(*sizes, 40))
    assert [r["area"] for d in drawings(doc) for r in d["regions"]] == [pytest.approx(area)]
    lid = ok(doc, "facepull", sketch=made["id"], at=[50, 30, 40], distance=3)["handle"]
    assert lid != h and volume(doc, lid) == pytest.approx(area * 3, **CLOSE)
    assert volume(doc, h) == pytest.approx(before, **CLOSE)


def test_a_lid_is_made_in_one_step_by_an_agent(box):
    doc, h = box
    lid = ok(doc, "facedraw", body=h, face=face(doc, h, [0, 0, 1]), shapes=ring(0, 0, 100, 60, 40), pull=3)["handle"]
    assert lid != h and volume(doc, lid) == pytest.approx(18000, **CLOSE)


def test_an_outline_that_makes_no_area_is_refused_and_leaves_no_sketch(doc):
    doc.set_var("INSUNITS", 4)
    h = slab(doc, [[0, 0], [100, 0], [100, 60], [0, 60]], 40)
    count = len(doc.get("/part")["features"])
    top = face(doc, h, [0, 0, 1])
    assert "no new area" in doc.command("facedraw", body=h, face=top, shapes=ring(0, 0, 100, 60, 40)).get("error", "")
    assert len(doc.get("/part")["features"]) == count and not drawings(doc)
    ok(doc, "facedraw", body=h, face=top, shapes=ring(10, 10, 50, 60, 40))
    assert len(drawings(doc)[0]["regions"]) == 2, "the area and the rest of the face"
    ok(doc, "facedraw", body=h, face=top, shapes=ring(50, 10, 90, 60, 40))
    assert len(drawings(doc)[0]["regions"]) == 3
    assert "no new area" in doc.command("facedraw", body=h, face=top, shapes=ring(50, 10, 90, 60, 40)).get("error", "")
    assert len(drawings(doc)[0]["curves"]) == 2


def test_the_whole_top_can_still_be_drawn_and_pulled_in_one_step(doc):
    doc.set_var("INSUNITS", 4)
    h = slab(doc, [[0, 0], [100, 0], [100, 60], [0, 60]], 40)
    ok(doc, "facedraw", body=h, face=face(doc, h, [0, 0, 1]), shapes=ring(0, 0, 100, 60, 40), pull=5)
    assert volume(doc, h) == pytest.approx(100 * 60 * 45, **CLOSE)
