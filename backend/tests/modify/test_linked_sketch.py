import pytest

from tests.support.engine import Refused


def test_a_staircase_of_100_linked_lines_follows_a_new_dimension_and_refuses_a_second_one(doc):
    steps = [(10 * ((k + 1) // 2), 10 * (k // 2)) for k in range(101)]
    doc.type("LINE", *["%d,%d" % p for p in steps], "")
    lines = doc.handles()
    doc.command("autoconstrain", handles=lines, types=["coincident", "horizontal", "vertical"])
    made = doc.post("/constraints", {"kind": "distance", "refs": [[lines[0], "whole"]], "value": 10})
    doc.put("/parameters/%s" % made["label"], {"expr": "25"})

    got = doc.entities("line")
    assert abs(got[0]["end"][0] - got[0]["start"][0]) == pytest.approx(25.0, abs=1e-6)
    for k, line in enumerate(got):
        flat = 1 if k % 2 == 0 else 0
        assert line["start"][flat] == pytest.approx(line["end"][flat], abs=1e-6)
        if k:
            assert line["start"][:2] == pytest.approx(got[k - 1]["end"][:2], abs=1e-6)

    with pytest.raises(Refused):
        doc.post("/constraints", {"kind": "distance", "refs": [[lines[0], "whole"]], "value": 40})
