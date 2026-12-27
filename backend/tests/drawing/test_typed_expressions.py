import math

import pytest

from tests.support import geometry


@pytest.fixture
def sized(doc):
    doc.command("parameters", action="set", name="w", expr="40")
    assert not doc.error()
    return doc


def test_a_parameter_drives_a_length_while_drawing(sized):
    sized.type("CIRCLE", "0,0", "w/2")
    assert not sized.error() and sized.only("circle")["radius"] == 20.0
    sized.type("LINE", "0,0", "@w,w/4", "w*2", "")
    a, b = sized.entities("line")
    assert a["end"][:2] == [40.0, 10.0]
    assert geometry.close(math.dist(b["start"][:2], b["end"][:2]), 80.0)


def test_an_option_goes_before_a_name_and_an_unknown_name_is_refused(sized):
    sized.type("RECTANG", "W", "3", "0,0", "w,w/2")
    r = sized.only("lwpolyline")
    assert r["const_width"] == 3.0 and max(v["p"][0] for v in r["vertices"]) == 40.0
    sized.type("CIRCLE", "0,0", "nope/2")
    assert sized.error() and sized.state()["active"]
