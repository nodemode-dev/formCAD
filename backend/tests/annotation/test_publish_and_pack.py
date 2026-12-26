import math
import zipfile

import pypdf
import pytest

from tests.annotation import _read as R
from tests.annotation.test_layouts import new_sheet, viewport

PT = 72.0 / 25.4


@pytest.fixture()
def two_sheets(mm):
    mm.type("LINE", "0,0", "100,0", "")
    for name, scale in (("A-1", "1:1"), ("A-2", "1:2")):
        new_sheet(mm, name)
        viewport(mm, [[20, 20], [270, 190]], scale, [50, 0])
    return mm


def test_each_sheet_goes_to_a_file_of_its_own_at_its_scale(two_sheets, engine, tmp_path):
    job = two_sheets.post("/plot", {"kind": "plot", "request": {"layouts": ["A-1", "A-2"], "path": str(tmp_path / "House.pdf"), "separate": True, "compress": False}})
    assert job["state"] == "done", job
    assert job["files"] == [str(tmp_path / "House-A-1.pdf"), str(tmp_path / "House-A-2.pdf")]
    for path, long in zip(job["files"], (100.0, 50.0)):
        with open(path, "rb") as fh:
            drawn = {round(math.dist(*s) / PT, 1) for s in R.pdf_segments(fh.read())}
        assert long in drawn and 150.0 - long not in drawn


def test_one_sheet_that_fails_does_not_stop_the_others(two_sheets, tmp_path):
    job = two_sheets.post("/plot", {"kind": "plot", "request": {"layouts": ["A-1", "Gone"], "path": str(tmp_path / "House.pdf"), "separate": True}})
    assert job["state"] == "done" and len(job["files"]) == 1
    assert any("Gone" in n for n in job["notes"])


def test_sheets_of_two_drawings_go_into_one_pdf_in_the_order_given(two_sheets, engine, tmp_path):
    two_sheets.save(tmp_path / "first.fcad")
    other = engine.new_doc(template="drawing-mm-a3")
    other.command("layout", action="set", name="Layout1")
    other.type("LINE", "0,0", "200,0", "")
    other.save(tmp_path / "second.fcad")
    other.close()
    path = tmp_path / "all.pdf"
    job = two_sheets.post("/plot", {"kind": "pdf", "request": {"path": str(path), "sheets": [{"layout": "Layout1", "file": str(tmp_path / "second.fcad")}, {"layout": "A-1"}]}})
    assert job["state"] == "done", job
    sizes = [round(float(p.mediabox.width) / PT) for p in pypdf.PdfReader(path).pages]
    assert sizes == [420, 297]


def test_a_packed_drawing_opens_elsewhere_with_what_it_needs(engine, mm, docs, tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    grid = engine.new_doc(template="drawing-mm-a3")
    grid.type("LINE", "0,0", "50,50", "")
    grid.save(home / "grid.fcad")
    grid.close()
    mm.post("/plot/styles", {"action": "save", "args": {"name": "monochrome", "path": str(home / "Office.ctb")}})
    mm.save(home / "plan.fcad")
    state = mm.command("xattach", path=str(home / "grid.fcad"))
    assert not state["error"], state["error"]
    new_sheet(mm, "Sheet")
    mm.put("/layouts/Sheet/pagesetup", {"style_table": "Office.ctb"})
    mm.save()
    mm.type("CIRCLE", "5,5", "3")
    got = mm.command("etransmit", path=str(tmp_path / "plan.zip"))
    assert not got["error"], got["error"]
    assert got["result"]["names"] == ["Office.ctb", "grid.fcad", "plan.fcad"] and got["result"]["missing"] == []
    with zipfile.ZipFile(tmp_path / "plan.zip") as z:
        z.extractall(tmp_path / "moved")
        assert "Office.ctb" in z.read("contents.txt").decode()
    for f in home.iterdir():
        f.unlink()
    again = docs.open(tmp_path / "moved" / "plan.fcad")
    kinds = again.kinds()
    assert kinds.get("circle") == 1
    assert "Office.ctb" in [t["name"] for t in again.get("/plot/styles")["tables"]]
    (tmp_path / "moved" / "grid.fcad").unlink()
    got = again.command("etransmit", path=str(tmp_path / "less.zip"))
    assert [m["path"].endswith("grid.fcad") for m in got["result"]["missing"]] == [True]


def test_a_drawing_that_was_never_saved_cannot_be_packed_and_says_why(mm, tmp_path):
    got = mm.command("etransmit", path=str(tmp_path / "x.zip"))
    assert "Save the drawing first" in got["error"]
    assert not (tmp_path / "x.zip").exists()


def test_a_closer_preview_has_more_pixels(engine, mm):
    mm.type("LINE", "0,0", "100,0", "")
    wide = [int(engine.raw("POST", mm.url("/plot/preview"), json={"layout": "Model", "paper": "ISO A4 (210.00 x 297.00 MM)", **more}).headers["X-Preview-Width"]) for more in ({}, {"long_side": 3000})]
    assert wide[0] == pytest.approx(1600, abs=3) and wide[1] == pytest.approx(3000, abs=3)
