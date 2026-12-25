import logging
import os

import pytest

from app.cmd.registry import COMMANDS
from app.doc import container
from app.doc.service import service
from app.interchange import dxf_write
from app.output import plot
from tests.interchange.common import cmd, metric, ok
from tests.interchange.test_failed_writes import breaks_halfway, check_message, dirty, live, old_bytes, work  # noqa: F401

KINDS = [".pdf", ".png", ".svg"]


def broken(*args, **kwargs):
    raise AttributeError("'NoneType' object has no attribute 'handle'")


def plotted(engine, doc, way, path):
    kind = path.suffix[1:]
    if way == "route":
        job = doc.post("/plot", {"kind": kind, "request": {"layouts": ["Model"], "path": str(path)}})
        assert job["state"] == "failed"
        return job["message"]
    name = way if way == "export" else {"pdf": "exportpdf", "png": "pngout", "svg": "svgout"}[kind]
    return cmd(doc, name, path=str(path))["error"]


@pytest.mark.parametrize("ext", [".dxf", ".dwg"])
def test_the_check_before_a_save_lets_the_save_tell_what_is_wrong(engine, work, tmp_path, monkeypatch, caplog, ext):  # noqa: F811
    path = tmp_path / ("plan" + ext)
    work.save(path)
    before = path.read_bytes()
    ok(work, "circle", center=[5, 5], radius=2)
    monkeypatch.setattr(dxf_write, "write_file", broken)
    r = engine.raw("GET", work.url("/save-check"))
    assert r.status_code == 200
    assert r.json()["dropped"] == {} and r.json()["backup"] == "kept" and r.json()["dirty"]
    assert "Traceback" in caplog.text
    check_message(cmd(work, "save")["error"], path.name)
    assert dirty(work) and path.read_bytes() == before and os.listdir(tmp_path) == [path.name]


def test_one_drawing_that_cannot_be_autosaved_does_not_stop_the_others(docs, monkeypatch, caplog):
    bad, good = metric(docs()), metric(docs())
    for doc in (bad, good):
        ok(doc, "line", points=[[0, 0], [30, 40]])
    encode = container.encode
    monkeypatch.setattr(container, "encode", lambda drawing, *a: broken() if drawing is live(bad).drawing else encode(drawing, *a))
    for doc in (bad, good):
        live(doc).dirty_since = 1.0
    service.saver.run_once()
    assert live(bad).autosave_file == "" and live(bad).autosaved_state != live(bad).state_id and live(bad).dirty_since > 1.0
    assert "Traceback" in caplog.text and "autosaved" in caplog.text
    drawing, _ = container.load(live(good).autosave_file)
    assert [e.kind for e in drawing.entities("model")] == ["line"]
    ok(good, "circle", center=[5, 5], radius=2)
    assert service.saver.save_now() >= 1
    drawing, _ = container.load(live(good).autosave_file)
    assert len(list(drawing.entities("model"))) == 2
    monkeypatch.undo()
    service.saver.save_now()
    assert os.path.isfile(live(bad).autosave_file)


@pytest.mark.parametrize("ext", KINDS)
@pytest.mark.parametrize("way", ["command", "route", "export"])
def test_a_plot_that_fails_halfway_keeps_the_old_file(engine, work, tmp_path, monkeypatch, ext, way):  # noqa: F811
    path = tmp_path / ("sheet" + ext)
    path.write_bytes(old_bytes(ext))
    with monkeypatch.context() as m:
        m.setattr(plot, "open", breaks_halfway(0), raising=False)
        check_message(plotted(engine, work, way, path), path.name)
    assert path.read_bytes() == old_bytes(ext) and os.listdir(tmp_path) == [path.name]
    with monkeypatch.context() as m:
        m.setattr(plot.build.SheetBuilder, "__init__", broken)
        check_message(plotted(engine, work, way, path), path.name)
    assert path.read_bytes() == old_bytes(ext) and os.listdir(tmp_path) == [path.name]
    job = work.post("/plot", {"kind": ext[1:], "request": {"layouts": ["Model"], "path": str(path)}})
    assert job["state"] == "done" and job["path"] == str(path)
    assert path.stat().st_size == job["size"] and os.listdir(tmp_path) == [path.name]


@pytest.mark.parametrize("typed", [False, True])
def test_a_command_that_trips_leaves_its_trace_in_the_log(work, monkeypatch, caplog, typed):  # noqa: F811
    spec = COMMANDS["circle"]
    monkeypatch.setattr(spec, "fn" if typed else "execute", broken)
    with caplog.at_level(logging.ERROR):
        out = work.run("circle") if typed else work.command("circle", center=[0, 0], radius=1)
    assert out["error"].startswith("Internal error in CIRCLE")
    assert "CIRCLE" in caplog.text and "Traceback" in caplog.text and "in broken" in caplog.text


def test_a_refusal_is_not_logged_as_a_fault(work, caplog):  # noqa: F811
    assert work.command("saveas", path="/no/such/folder/a.fcad")["error"]
    assert "Traceback" not in caplog.text
