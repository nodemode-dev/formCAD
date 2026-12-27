"""The whole drawing set of a frame in one step, its letters, and the folder a workshop gets."""
import zipfile

import ezdxf
import pypdf
import pytest

from tests.support.engine import Refused

STEEL = "/building/steel/"


@pytest.fixture
def frame(doc):
    for i in range(3):
        for j in range(2):
            doc.post("/building/elements", {"kind": "column", "at": [i * 6000, j * 5000], "height": 4000, "profile": "HEB200", "rotation": 90})
            if i < 2:
                doc.post("/building/elements", {"kind": "beam", "start": [i * 6000, j * 5000], "end": [i * 6000 + 6000, j * 5000], "z": 4000, "profile": "IPE300"})
    doc.post(STEEL + "autopilot", {"rules": {}})
    return doc


def states(doc):
    return {s["number"]: (s["revision"], s["state"]) for s in doc.get(STEEL + "set")["sheets"]}


def model(doc):
    from app.building import model as M
    from app.doc.service import service

    return M.header(service.get(doc.id).drawing)


def test_one_step_draws_the_frame_and_letters_follow_the_sheets_that_changed(frame):
    made = frame.post(STEEL + "set")["result"]
    marks = frame.get(STEEL + "marks")
    assert marks["numbered"] and made["skipped"] == []
    h = model(frame)
    names = {s["name"] for s in frame.get("/sheets")["sheets"]}
    assert {"Level 0 steel arrangement"} | {"Assembly %s %s" % (a["mark"], h["elements"][a["ids"][0]]["profile"]["name"]) for a in marks["assemblies"]} <= names
    assert frame.post(STEEL + "set")["result"]["made"] == []

    first = frame.post(STEEL + "set/issue", {"text": "For approval"})["result"]["issued"]
    assert {r["revision"] for r in first} == {"A"} and len(first) == made["sheets"]
    assert set(states(frame).values()) == {("A", "issued")}
    with pytest.raises(Refused):
        frame.post(STEEL + "set/issue")

    beam = next(e for e in h["elements"].values() if e["kind"] == "beam")
    frame.patch("/building/elements/%s" % beam["id"], {"profile": "IPE330"})
    frame.post(STEEL + "set")
    now = states(frame)
    assert now["S-001"] == ("A", "changed") and ("A", "issued") in now.values()
    second = {r["number"]: r for r in frame.post(STEEL + "set/issue")["result"]["issued"]}
    assert second["S-001"]["revision"] == "B" and len(second) < len(states(frame))
    assert "IPE330" in second["S-001"]["what"]
    assert {s for _c, s in states(frame).values()} == {"issued"}


def test_the_arrangement_measures_the_frame(frame):
    from app.building import drawings as D

    texts = [p["s"] for p in D.arrangement(model(frame), "L0", 50) if p["k"] == "t"]
    assert texts.count("6000") == 2 and texts.count("12000") == 1 and texts.count("5000") == 1


def test_the_folder_for_the_workshop_holds_every_piece(frame, tmp_path):
    frame.post(STEEL + "set")
    out = frame.post(STEEL + "package", {"folder": str(tmp_path / "shop")})["files"]
    parts = frame.get(STEEL + "marks")["parts"]
    assert len(out["nc1"]) == len(parts) and len(out["dxf"]) == sum(p["what"] == "plate" for p in parts)
    assert len(pypdf.PdfReader(out["pdf"][0]).pages) == len(states(frame))
    with zipfile.ZipFile(out["lists"][0]) as z:
        assert sum(n.startswith("xl/worksheets/") for n in z.namelist()) >= 6
    assert ezdxf.readfile(out["dxf"][0]).modelspace().query("LWPOLYLINE")


@pytest.mark.parametrize("code,then", [("", "A"), ("A", "B"), ("H", "J"), ("N", "P"), ("Z", "AA"), ("AZ", "BA"), ("3", "4")])
def test_letters_follow_each_other_without_i_and_o(code, then):
    from app.building.steelset import after

    assert after(code) == then
