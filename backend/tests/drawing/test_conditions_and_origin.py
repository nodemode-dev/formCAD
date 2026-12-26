"""Conditions joined by words, and the origin of a coordinate system by its letter."""
import pytest

from app.param import expr as X


@pytest.mark.parametrize("text, value", [
    ("if(a > 1 and b < 2, 10, 20)", 10), ("if(a > 1 and b > 2, 10, 20)", 20), ("if(a < 1 or b < 2, 10, 20)", 10), ("if(a < 1 or b < 2 and a > 9, 10, 20)", 20), ("if((a < 1 or b < 2) and a > 1, 10, 20)", 10),
    ("if(not a < 1, 10, 20)", 10), ("if(not (a > 1), 10, 20)", 20), ("if(not(a > 1) or b = 1, 10, 20)", 10), ("if(and(a > 1, b < 2), 10, 20)", 10), ("if(or(a < 1, b > 2) and a > 1, 10, 20)", 20), ("if(a > 1 AND b < 2, 10, 20)", 10),
])
def test_conditions_are_joined_by_and_or_not(text, value):
    assert X.evaluate(text, None, lambda name, *_: {"a": 3.0, "b": 1.0}[name]) == value


@pytest.mark.parametrize("text", ["a > 1 and", "and b", "a and and b", "if(a > 1 and, 1, 2)"])
def test_half_a_condition_is_refused(text):
    assert X.check(text)


def test_ucs_takes_o_for_origin_and_keeps_its_direction(doc):
    doc.type("UCS", "Z", "90")
    state = doc.type("UCS", "O", "10,0")
    assert not state["error"], state
    doc.type("LINE", "0,0", "5,0", "")
    line = doc.entities("line")[-1]
    assert line["start"][:2] == pytest.approx([0, 10], abs=1e-9) and line["end"][:2] == pytest.approx([0, 15], abs=1e-9)
