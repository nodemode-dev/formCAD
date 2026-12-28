"""The older habit: point at the boundary, press Enter, then at what should reach it."""

import pytest

from tests.support import geometry


@pytest.fixture
def pair(doc):
    doc.type("LINE", "50,-20", "50,20", "", "LINE", "0,0", "30,0", "", "LINE", "0,5", "30,5", "")
    return doc, [e["handle"] for e in doc.entities("line")]


def ends(doc, h):
    return next(e["end"] for e in doc.entities("line") if e["handle"] == h)


def test_extend_with_the_boundary_picked_inside_the_command(pair):
    doc, (edge, a, b) = pair
    doc.type("EXTEND")
    doc.pick(handle=edge, point=[50, 15])
    doc.enter()
    assert doc.state()["command"] == "EXTEND"
    doc.pick(handle=a, point=[29, 0])
    doc.pick(handle=b, point=[29, 5])
    doc.enter()
    assert doc.idle()
    assert geometry.close(ends(doc, a)[0], 50) and geometry.close(ends(doc, b)[0], 50)


def test_extend_with_the_boundary_selected_before_the_command(pair):
    doc, (edge, a, _b) = pair
    doc.type("LINE", "40,-20", "40,20", "")
    doc.put("/selection", {"handles": [edge]})
    doc.type("EXTEND")
    doc.pick(handle=a, point=[29, 0])
    doc.enter()
    assert doc.idle() and geometry.close(ends(doc, a)[0], 50)


def test_extend_straight_away_still_works_and_enter_ends(pair):
    doc, (_edge, a, _b) = pair
    doc.type("EXTEND")
    doc.pick(handle=a, point=[29, 0])
    doc.enter()
    assert doc.idle() and geometry.close(ends(doc, a)[0], 50)


@pytest.mark.parametrize("typed", ["1/50XP", "1:50xp", "0.02XP"])
def test_a_viewport_takes_its_scale_as_a_fraction(doc, typed):
    doc.type("LINE", "0,0", "1000,0", "")
    doc.command("layout.set", name="Layout1")
    doc.command("mview", corners=[[10, 10], [200, 150]])
    vp = doc.only("viewport")["handle"]
    doc.command("mspace", handle=vp)
    doc.type("ZOOM", typed)
    assert not doc.error()
    assert geometry.close(doc.only("viewport")["scale"], 50.0)
