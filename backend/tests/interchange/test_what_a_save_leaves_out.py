import time

import pytest

from app.doc.model import SPACE_MODEL
from app.doc.service import service
from app.interchange import dxf_write
from tests.interchange.common import cmd, metric, ok

KINDS = {"solidbody": 1, "meshbody": 1, "nurbscurve": 1, "subdbody": 1}


def check(doc, path):
    return doc.engine.call("GET", doc.url("/save-check"), params={"path": str(path)})


def save_as(doc, path, version=""):
    return doc.post("/interchange/saveas", {"path": str(path), "version": version})


def bodies(doc):
    metric(doc)
    ok(doc, "circle", center=[0, 0], radius=3)
    ok(doc, "box", corner=[0, 0, 0], size=[10, 20, 30])
    ok(doc, "meshfromsolid", handles=[doc.only("solidbody")["handle"]])
    ok(doc, "crvinterp", points=[[0, 100], [10, 110], [20, 100]])
    ok(doc, "subdbox", corner=[100, 0, 0], size=[10, 10, 10])
    return doc


@pytest.mark.kernel
@pytest.mark.parametrize("name", ["a.dwg", "a.dxf"])
def test_a_drawing_with_bodies_stays_unsaved_after_a_save_that_leaves_them_out_until_agreed(engine, docs, tmp_path, name):
    d, path = bodies(docs()), tmp_path / name
    before = check(d, path)
    assert before["dropped"] == KINDS and not before["agreed"]
    saved = save_as(d, path)
    assert saved["dirty"] and saved["path"] == str(path) and saved["notes"]["dropped"] == KINDS
    assert saved["notes"]["warnings"][0] == "Not in the file: meshes (1), 3D curves (1), solids and surfaces (1), subdivision bodies (1). Save the drawing as .fcad to keep them."
    assert d.post("/close", {}) == {"closed": False, "dirty": True}
    assert engine.post("/api/docs/autosave/now")["saved"] >= 1
    d.post("/save-check/agree", {"path": str(path)})
    assert check(d, path)["agreed"]
    assert not d.post("/save", {})["dirty"]
    ok(d, "circle", center=[9, 9], radius=1)
    assert check(d, path)["agreed"] and not d.post("/save", {})["dirty"]
    ok(d, "box", corner=[50, 0, 0], size=[1, 1, 1])
    assert not check(d, path)["agreed"] and d.post("/save", {})["dirty"]
    assert not d.post("/save", {"path": str(tmp_path / "all.fcad")})["dirty"]


def test_a_drawing_that_fits_is_saved_without_a_question_or_a_mark(docs, tmp_path):
    d = metric(docs())
    ok(d, "circle", center=[0, 0], radius=3)
    path = tmp_path / "plain.dwg"
    assert check(d, path)["dropped"] == {} and check(d, path)["agreed"]
    saved = save_as(d, path)
    assert not saved["dirty"] and saved["notes"]["dropped"] == {} and saved["notes"]["warnings"] == []


def test_the_check_uses_the_version_the_save_will_write(docs, tmp_path):
    d = metric(docs())
    ok(d, "circle", center=[0, 0], radius=5)
    ok(d, "hatch", points=[[0, 0]], pattern="SOLID")
    ok(d, "ray", base=[0, 0], through=[1, 1])
    path = tmp_path / "old.dxf"
    assert check(d, path)["dropped"] == {}
    d.set_var("SAVEASVERSION", "R12")
    try:
        found = check(d, path)["dropped"]
        assert found["hatch"] == found["ray"] == 1
        assert save_as(d, path)["notes"]["dropped"] == found
    finally:
        d.set_var("SAVEASVERSION", "R2018")


@pytest.mark.parametrize("fixture", ["part-core", "drawing-views", "linkage", "assembly", "analysis", "leaders-tables", "text", "blocks"])
def test_the_check_and_the_save_count_the_same_objects(docs, repo, tmp_path, fixture):
    d = docs.open(repo / "fixtures" / (fixture + ".fcad"))
    found = check(d, tmp_path / "x.dwg")["dropped"]
    notes = d.post("/interchange/export", {"path": str(tmp_path / "x.dwg"), "options": {"solids": "leave"}})["notes"]
    assert notes["dropped"] == found
    if fixture in ("part-core", "drawing-views"):
        assert found == {"solidbody": 1, "sketch": 4}
        assert "sketches (4)" in notes["warnings"][0] and "solids and surfaces (1)" in notes["warnings"][0]
    if fixture == "drawing-views":
        assert notes["converted"]["drawing view to simple geometry"] == 6
    if fixture == "linkage":
        assert found == {"solidbody": 5} and not any(w.startswith("Not in the file") for w in notes["warnings"])


def test_an_object_that_fails_to_be_written_is_asked_about_at_the_next_save(docs, tmp_path, monkeypatch):
    d = metric(docs())
    ok(d, "circle", center=[0, 0], radius=5)

    def broken(self, e, lay):
        raise ValueError("no such circle")

    monkeypatch.setattr(dxf_write.Writer, "w_circle", broken)
    path = tmp_path / "f.dxf"
    assert check(d, path)["dropped"] == {}
    assert save_as(d, path)["dirty"]
    found = check(d, path)
    assert found["dropped"] == {"circle": 1} and not found["agreed"]
    d.post("/save-check/agree", {"path": str(path)})
    assert not d.post("/save", {})["dirty"]


def test_the_check_of_a_large_drawing_does_not_write_its_lines(docs, repo, tmp_path, monkeypatch):
    d = docs.open(repo / "fixtures" / "lines-100k.fcad")
    written = []
    monkeypatch.setattr(dxf_write.Writer, "write_entity", lambda self, e, lay: written.append(e.kind))
    count = len(service.get(d.id).drawing.spaces[SPACE_MODEL])
    start = time.monotonic()
    assert check(d, tmp_path / "big.dwg")["dropped"] == {}
    assert written == [] and time.monotonic() - start < 10
    assert len(service.get(d.id).drawing.spaces[SPACE_MODEL]) == count >= 100000


@pytest.mark.kernel
def test_the_typed_commands_name_what_is_left_out_and_do_not_close_over_it(docs, tmp_path):
    d, path = metric(docs()), tmp_path / "t.dwg"
    ok(d, "box", corner=[0, 0, 0], size=[1, 2, 3])
    ok(d, "save", path=str(path))
    assert "Not saved in the file: solids and surfaces (1)." in d.output()
    assert "The drawing stays marked as unsaved until it is saved as .fcad." in d.output()
    refused = cmd(d, "close", save=True)["error"]
    assert "cannot hold: solids and surfaces (1)" in refused and "stays open" in refused
    assert d.state() is not None
    d.type("save")
    said = " ".join(d.output())
    assert "The FormCAD format (.fcad) keeps them." in said and "DXF keeps them" not in said
    d.type("Save Anyway")
    assert not d.get("")["dirty"]


def test_a_building_in_a_drawing_file_leaves_the_drawing_unsaved(docs, tmp_path):
    d = metric(docs())
    ok(d, "circle", center=[0, 0], radius=3)
    ok(d, "bwall", start=[0, 0], end=[4000, 0])
    found = check(d, tmp_path / "b.dwg")["dropped"]
    assert found == {"building": 1}
    saved = save_as(d, tmp_path / "b.dwg")
    assert saved["dirty"] and saved["notes"]["dropped"] == found
