import math

import pytest


def segments(doc, *rows):
    for a, b in rows:
        doc.type("LINE", a, b, "")


def circle(doc) -> tuple:
    c = doc.only("circle")
    return c["center"][0], c["center"][1], c["radius"]


def test_three_tangent_picks_draw_the_circle_inside_the_triangle(doc):
    segments(doc, ("0,0", "10,0"), ("0,0", "0,10"), ("0,10", "10,0"))
    doc.type("CIRCLE", "3P", "TAN", "3,0", "TAN", "0,3", "TAN", "5,5")
    r = 10 - 5 * math.sqrt(2)
    assert circle(doc) == pytest.approx((r, r, r))


def test_three_tangent_snaps_from_the_canvas_give_the_same_circle(doc):
    segments(doc, ("0,0", "10,0"), ("0,0", "0,10"), ("0,10", "10,0"))
    a, b, c = doc.handles()
    doc.type("CIRCLE", "3P")
    for h, at in ((a, [3, 0]), (b, [0, 3]), (c, [5, 5])):
        doc.point(*at, snap={"mode": "tan", "handle": h, "at": at})
    r = 10 - 5 * math.sqrt(2)
    assert circle(doc) == pytest.approx((r, r, r))


def test_a_circle_through_two_points_and_tangent_to_a_line(doc):
    segments(doc, ("0,0", "10,0"))
    doc.type("CIRCLE", "3P", "TAN", "5,0", "2,3", "8,3")
    x, y, r = circle(doc)
    assert (x, y, r) == pytest.approx((5, 3, 3))


def test_a_typed_point_after_a_snap_name_is_snapped(doc):
    segments(doc, ("0,0", "10,0"))
    doc.type("LINE", "5,5", "PER", "3,0", "")
    assert doc.entities("line")[1]["end"][:2] == pytest.approx([5, 0])
    doc.type("LINE", "0,8", "MID", "5.05,0", "")
    assert doc.entities("line")[2]["end"][:2] == pytest.approx([5, 0])
