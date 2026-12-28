"""A number outside the range of a slider is brought back into it, and the answer says so."""
from tests.automation.test_graph import chain, run


def test_a_clamped_input_is_named_in_the_answer(engine):
    said = [m for m in run(engine, chain().definition(), inputs={"k": 1e9})["messages"] if m["code"] == "CLAMPED"]
    assert said and said[0]["node"] == "k" and "clamped" in said[0]["text"]
    assert not [m for m in run(engine, chain().definition(), inputs={"k": 5})["messages"] if m["code"] == "CLAMPED"]
