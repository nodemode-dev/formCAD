"""NC1 files that are short of a value are read, and a member that cannot be made does not stop the files of the others."""
import pytest

from tests.building.test_nc1_read import FILE
from tests.support.engine import Refused

STEEL = "/building/steel/"


def test_a_hole_without_a_depth_is_a_hole_through_the_piece(doc, tmp_path):
    f = tmp_path / "a.nc1"
    f.write_text(FILE.replace("      95.00      22.00       0.00", "      95.00      22.00"))
    seen = doc.post(STEEL + "nc1/view", {"path": str(f)})
    assert seen["summary"]["holes"] == 4 and seen["svg"].count("nc-hole") == 4
    made = doc.post(STEEL + "nc1/import", {"path": str(f)})["result"]["made"][0]
    assert made["holes"] == 4 and made["different"] == []


@pytest.mark.parametrize("line", ["  v 42.300", "  v 100.00s", "  v 1 2 x"])
def test_a_line_that_is_no_hole_is_named_and_not_guessed(doc, tmp_path, line):
    f = tmp_path / "a.nc1"
    f.write_text(FILE.replace("BO\n", "BO\n%s\n" % line))
    with pytest.raises(Refused, match="could not be read"):
        doc.post(STEEL + "nc1/view", {"path": str(f)})


def test_a_member_that_cannot_be_cut_is_named_and_the_others_are_written(doc, tmp_path):
    good = doc.post("/building/elements", {"kind": "beam", "start": [0, 0], "end": [3000, 0], "z": 3000, "profile": "IPE200"})["result"]["id"]
    short = doc.post("/building/elements", {"kind": "beam", "start": [0, 900], "end": [12, 900], "z": 3000, "profile": "IPE300", "cuts": [{"type": "angle", "end": "start", "web": 30}, {"type": "angle", "end": "end", "web": -30}, {"type": "cope", "end": "end", "flange": "bottom", "length": 900, "depth": 190}]})["result"]["id"]
    bare = doc.post("/building/elements", {"kind": "beam", "start": [0, 1800], "end": [2000, 1800], "z": 3000, "profile": {"kind": "i", "w": 100, "d": 200, "tw": 6, "tf": 9}})["result"]["id"]
    out = doc.post(STEEL + "nc1", {"folder": str(tmp_path / "nc")})
    assert [p.split("/")[-1] for p in out["files"]] == [good + ".nc1"]
    assert {x["piece"] for x in out["left"]} == {short, bare} and all(x["why"] for x in out["left"])
    with pytest.raises(Refused, match="nothing of its"):
        doc.post(STEEL + "nc1", {"folder": str(tmp_path / "nc"), "ids": [short]})
    (tmp_path / "file").write_text("x")
    for tail in ("nc1", "plates/dxf", "package"):
        with pytest.raises(Refused) as err:
            doc.post(STEEL + tail, {"folder": str(tmp_path / "file")})
        assert err.value.status < 500
