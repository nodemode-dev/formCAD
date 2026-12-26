"""NC1 files that are short of a value are read, and a member that cannot be made does not stop the files of the others."""
import math
from pathlib import Path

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
    assert [Path(p).name for p in out["files"]] == [good + ".nc1"]
    assert {x["piece"] for x in out["left"]} == {short, bare} and all(x["why"] for x in out["left"])
    with pytest.raises(Refused, match="nothing of its"):
        doc.post(STEEL + "nc1", {"folder": str(tmp_path / "nc"), "ids": [short]})
    (tmp_path / "file").write_text("x")
    for tail in ("nc1", "plates/dxf", "package"):
        with pytest.raises(Refused) as err:
            doc.post(STEEL + tail, {"folder": str(tmp_path / "file")})
        assert err.value.status < 500


HEADER = ["  7", "  12", "  1", "  B7", "  S355", "  1", "  IPE200", "  I", "    400.00", "    200.00", "    100.00", "      8.50", "      5.60", "     12.00", "    22.400", "     0.768"]


@pytest.mark.parametrize("change", [
    lambda s: s[:1] + ["  "] + s[2:], lambda s: [""] + s, lambda s: s[:4] + [""] + s[4:], lambda s: s[1:], lambda s: s[:8] + ["    400.00,    410.00"] + s[9:], lambda s: s[:8] + ["    400,00"] + s[9:], lambda s: s])
def test_the_length_is_read_from_its_line_however_the_header_is_filled(change):
    from app.building import nc1 as NC

    got = NC.parse("ST\n" + "\n".join(change(HEADER)) + "\nBO\n  v 200.00s 100.00 18.00\nEN\n")["header"]
    assert (got["code"], got["length"], got["height"], got["web"]) == ("I", 400.0, 200.0, 5.6) and got["profile"] == "IPE200"


def test_a_fold_line_in_another_form_is_kept_aside_and_the_rest_is_read(doc, tmp_path):
    f = tmp_path / "a.nc1"
    f.write_text(FILE.replace("EN\n", "KA\n  v  2000.00 0.00 0.00\n  v  2000.00 190.00 45.00\nEN\n"))
    assert doc.post(STEEL + "nc1/view", {"path": str(f)})["summary"]["holes"] == 4
    assert "folds" in doc.post(STEEL + "nc1/import", {"path": str(f)})["result"]["made"][0]["different"][0]


@pytest.mark.parametrize("profile", ["SHS100X5", "RHS200X100X8", "L150X75X10", "L100X10"])
@pytest.mark.parametrize("flange", ["top", "bottom"])
def test_the_cope_of_a_hollow_section_or_an_angle_is_in_the_file(profile, flange):
    from app.building import model as M
    from app.building import nc1 as NC
    from app.building import ncread
    from app.building import steel as S
    from tests.building.test_nc1_read import volume

    h = M.blank()
    cut = {"type": "cope", "end": "start", "flange": flange, "length": 80, "depth": 45}
    e = M.add(h, {"kind": "beam", "start": [0, 0], "end": [2000, 0], "z": 3000, "profile": profile, "cuts": [cut, {"type": "angle", "end": "end", "web": 20}]})
    text = NC.member(h, e)
    side = "v" if "HS" in profile else "u"
    rings = {c["face"]: ncread._ring_area(c["pts"]) for c in NC.parse(text)["contours"]}
    d, w, t = (e["profile"][k] for k in ("d", "w", "t"))
    slant = d * math.tan(math.radians(20)) / 2.0
    assert rings[side] == pytest.approx(2000 * d - 80 * 45 - slant * d, abs=0.5)
    assert set(rings) == ({"v", "h", "o", "u"} if "HS" in profile else {"v", "u"})
    k = M.blank()
    made = ncread.bring(k, [("a.nc1", text)])["made"][0]
    assert made["different"] == [] and volume(k, made["member"]) == pytest.approx(volume(h, e["id"]), rel=2e-4)


def test_a_cut_that_the_file_cannot_hold_is_named():
    from app.building import model as M
    from app.building import nc1 as NC

    h = M.blank()
    a = M.add(h, {"kind": "beam", "start": [0, 0], "end": [2000, 0], "z": 3000, "profile": "SHS100X5", "cuts": [{"type": "notch", "end": "start", "flange": "top", "length": 80}]})["id"]
    b = M.add(h, {"kind": "beam", "start": [0, 500], "end": [2000, 500], "z": 3000, "profile": "CHS168.3X8", "cuts": [{"type": "cope", "end": "start", "flange": "top", "length": 80, "depth": 40}]})["id"]
    left: list = []
    assert NC.pieces(h, left=left) == [] and {x["piece"] for x in left} == {a, b} and all("cannot be written" in x["why"] for x in left)
