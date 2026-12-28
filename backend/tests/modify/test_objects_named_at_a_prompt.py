"""L, Last, P, Previous and #handle name the object where a command asks for one, as they do where it asks for several."""
import pytest

from tests.modify.draw import circle, line, pline
from tests.support import geometry


@pytest.mark.parametrize("word", ["L", "Last", "_l", "#"])
def test_offset_takes_the_last_object_or_a_handle(doc, word):
    line(doc, "0,50", "10,50")
    a = line(doc, "0,0", "30,0")
    doc.type("OFFSET", "5", "#%x" % a if word == "#" else word, "0,10", "")
    made = max(doc.entities("line"), key=lambda e: e["handle"])
    assert geometry.same_point(made["start"], (0, 5)) and geometry.same_point(made["end"], (30, 5))


def test_a_radius_is_measured_on_the_last_circle(doc):
    circle(doc, "50,50", 7)
    doc.type("DIMRADIUS", "L", "70,70")
    assert doc.only("dimension")["measurement"] == pytest.approx(7)


def test_pedit_takes_the_last_and_the_previous_object(doc):
    pline(doc, "0,0", "10,0", "10,10")
    doc.type("PEDIT", "L", "C", "")
    assert doc.only("lwpolyline")["closed"]
    doc.type("MOVE", "L", "", "0,0", "5,5")
    doc.type("PEDIT", "P", "O", "")
    assert not doc.only("lwpolyline")["closed"]


def test_an_option_with_the_same_letter_goes_first_and_an_unknown_handle_is_refused(doc):
    circle(doc, "0,0", 5)
    doc.type("OFFSET", "2", "#fffff")
    assert len(doc.entities("circle")) == 1
    assert doc.state()["active"]
