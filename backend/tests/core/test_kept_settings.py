import json
import os

import pytest

from app.core import config
from app.sysvars import registry as sv


@pytest.fixture()
def settings(engine):
    """The settings file of this test only; the ones before come back afterwards."""
    path = config.data_dir() / "sysvars.json"
    before = path.read_bytes() if path.is_file() else None

    def start_again(text: str | None = None) -> None:
        if text is not None:
            path.write_text(text, encoding="utf-8")
        elif path.is_file() and text is None and not start_again.ran:
            path.unlink()
        start_again.ran = True
        sv._loaded = False
        sv._kept.clear()

    start_again.ran = False
    start_again()
    yield start_again
    if before is None:
        path.unlink(missing_ok=True)
    else:
        path.write_bytes(before)
    sv._loaded = False
    sv._kept.clear()


def _units(engine) -> tuple:
    doc = engine.new_doc()
    try:
        return doc.var("INSUNITS"), doc.var("MEASUREMENT"), doc.summary["metric"]
    finally:
        doc.close()


def test_the_units_of_new_drawings_are_still_there_after_a_restart(engine, settings):
    assert engine.get("/api/capabilities")["newDrawings"] == {"chosen": False, "metric": False}
    engine.put("/api/sysvars/MEASUREINIT", {"value": 1})
    settings()
    assert engine.get("/api/capabilities")["newDrawings"] == {"chosen": True, "metric": True}
    assert _units(engine) == (4, 1, True)


@pytest.mark.parametrize("name, value", [("OSMODE", 35), ("GRIPSIZE", 9), ("CURSORSIZE", 42), ("ORTHOMODE", 1), ("ZOOMFACTOR", 20), ("PICKADD", 0), ("DYNMODE", 0), ("POLARADDANG", "12;33")])
def test_a_drafting_setting_is_still_there_after_a_restart(engine, settings, name, value):
    engine.put("/api/sysvars/%s" % name, {"value": value})
    settings()
    assert engine.get("/api/sysvars/%s" % name)["value"] == value


def test_a_measured_result_is_not_a_setting(engine, settings):
    sv.set_var(None, "DISTANCE", 12.5)
    sv.set_var(None, "GRIDMAJOR", 7)
    kept = json.loads((config.data_dir() / "sysvars.json").read_text(encoding="utf-8"))
    assert kept == {"GRIDMAJOR": 7}


def test_a_setting_nobody_chose_is_not_written_as_chosen_and_a_wrong_one_is_left_out(engine, settings):
    settings(json.dumps({"SAVETIME": 5, "GRIPSIZE": 5000, "OSMODE": "many"}))
    assert engine.get("/api/capabilities")["newDrawings"]["chosen"] is False
    assert engine.get("/api/sysvars/SAVETIME")["value"] == 5
    assert engine.get("/api/sysvars/GRIPSIZE")["value"] == 5
    assert engine.get("/api/sysvars/OSMODE")["value"] == 4133


def test_new_drawings_start_with_the_chosen_angles_and_decimals_and_files_keep_their_own(engine, settings, tmp_path):
    old = engine.new_doc()
    old.command("line", points=[[0, 0], [5, 5]])
    old.save(tmp_path / "old.fcad")
    old.close()
    engine.put("/api/sysvars/AUNITSINIT", {"value": 3})
    engine.put("/api/sysvars/LUPRECINIT", {"value": 2})
    for template in ("", "drawing-mm-a3", "part"):
        doc = engine.new_doc(template=template)
        assert (doc.var("AUNITS"), doc.var("LUPREC")) == (3, 2), template
        assert len(doc.get("/snapshot")["tables"]["layouts"]) == len({r["name"] for r in doc.get("/snapshot")["tables"]["layouts"]})
        doc.close()
    back = engine.open_doc(tmp_path / "old.fcad")
    assert (back.var("AUNITS"), back.var("LUPREC")) == (0, 4)
    back.close()


def test_recent_lists_what_was_opened_last_first_and_every_kind_of_model(engine, docs, tmp_path):
    first, second, model = tmp_path / "first.fcad", tmp_path / "second.fcad", tmp_path / "third.stl"
    for path in (first, second):
        d = docs()
        d.command("line", points=[[0, 0], [5, 5]])
        d.save(path)
    os.utime(first, (1e9, 1e9))
    model.write_text("solid a\nfacet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 1 0 0\nvertex 0 1 0\nendloop\nendfacet\nendsolid a\n", encoding="ascii")
    from app.doc.service import service

    service.add_recent(str(model))
    service.add_recent(str(first))
    items = [i for i in engine.get("/api/recent")["items"] if str(tmp_path) in i["path"]]
    assert [i["name"] for i in items] == ["first.fcad", "third.stl", "second.fcad"]
