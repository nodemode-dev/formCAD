import math

import pytest

from tests.modify.draw import corners, ends, ent, line, newest
from tests.support import geometry


def test_a_fillet_between_parallel_lines_closes_the_slot_with_a_half_circle(doc):
    a = line(doc, "0,0", "10,0")
    b = line(doc, "0,4", "12,4")
    doc.type("FILLET", "9,0", "11,4")
    arc = doc.only("arc")
    assert arc["center"][:2] == pytest.approx([10, 2]) and arc["radius"] == pytest.approx(2)
    middle = arc["start_angle"] + ((arc["end_angle"] - arc["start_angle"]) % (2 * math.pi)) / 2
    assert math.cos(middle) == pytest.approx(1)
    assert geometry.same_point(ends(ent(doc, a))[1], (10, 0)) and geometry.same_point(ends(ent(doc, b))[1], (10, 4))
    doc.type("FILLET", "1,0", "1,4")
    assert sorted(round(e["center"][0], 6) for e in doc.entities("arc")) == [0, 10]


@pytest.mark.parametrize("pick", ["1,0", "7,0"])
def test_a_single_segment_polyline_meets_a_line_wherever_it_is_picked(doc, pick):
    doc.type("PLINE", "0,0", "8,0", "")
    line(doc, "10,2", "10,10")
    doc.type("FILLET", "R", "0", pick, "10,9")
    [e] = doc.entities()
    assert corners(e) in ([(0, 0), (10, 0), (10, 10)], [(10, 10), (10, 0), (0, 0)])


def sizes(doc) -> list:
    return [round(e["measurement"], 6) for e in doc.entities("dimension")]


def test_overall_dimensions_keep_their_size_when_a_corner_of_the_outline_is_rounded(doc):
    doc.type("RECTANG", "0,0", "10,20")
    doc.type("DIMLINEAR", "0,0", "10,0", "5,-5")
    doc.type("DIMLINEAR", "10,0", "10,20", "15,5")
    assert sizes(doc) == [10, 20]
    doc.type("FILLET", "R", "2", "5,0", "10,5")
    assert sizes(doc) == [10, 20]


def test_a_dimension_away_from_the_rounded_corner_still_follows_the_outline(doc):
    doc.type("RECTANG", "0,0", "10,20")
    doc.type("DIMLINEAR", "10,20", "0,20", "5,25")
    doc.type("CHAMFER", "D", "2", "2", "5,0", "10,5")
    doc.type("STRETCH", "C", "8,-1", "12,21", "", "0,0", "5,0")
    assert sizes(doc) == [15]


def test_a_dimension_follows_the_polyline_made_by_joining_its_lines(doc):
    line(doc, "0,0", "10,0")
    line(doc, "10,0", "10,5")
    doc.type("DIMLINEAR", "0,0", "10,0", "5,-5")
    doc.type("PEDIT", "M", "0,0", "10,3", "", "Y", "J", "0", "")
    assert doc.kinds() == {"lwpolyline": 1, "dimension": 1}
    doc.type("STRETCH", "C", "9,-1", "11,6", "", "0,0", "5,0")
    assert sizes(doc) == [15]
