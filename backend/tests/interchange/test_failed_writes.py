import errno
import logging
import os

import pytest

from app.doc import container, xref
from app.doc.service import service
from app.interchange import dwg, dxf_write
from app.interchange.dwgcodec import writer as dwg_writer
from app.interchange.xt import export as xt_export
from app.meshes import files as mesh_files
from app.meshes import exchange
from app.output import plot
from app.interchange import stepio, threedm
from tests.interchange.common import cmd, metric, model, ok

HALF = b"half of a file"
OLD = {".dwg": b"AC1032 old drawing", ".3mf": b"PK old", ".pdf": b"%PDF-old", ".png": b"\x89PNG\r\n\x1a\nold", ".glb": b"glTF\x00old", ".fcad": b"PK old"}


def old_bytes(ext):
    return OLD.get(ext, b"old file\n")


def breaks_halfway(path_at):
    def write(*args, **kwargs):
        with open(args[path_at], "wb") as fh:
            fh.write(HALF)
        raise AttributeError("'NoneType' object has no attribute 'handle'")

    return write


@pytest.fixture()
def work(docs):
    doc = metric(docs())
    ok(doc, "line", points=[[0, 0], [30, 40]])
    return doc


@pytest.fixture()
def native(monkeypatch):
    monkeypatch.setattr(dwg, "year_of", lambda version: 2018)


def live(doc):
    return service.docs[doc.id]


def check_message(text, name):
    assert "Internal" not in text
    assert "was not" in text
    assert "The file %s on disk is unchanged." % name in text
    assert ".fcad" in text or "export it as DXF" in text
    assert text.endswith("Reason: AttributeError: 'NoneType' object has no attribute 'handle'.")


def refused(engine, doc, tail, body, status=500):
    r = engine.raw("POST", doc.url(tail), json=body)
    assert r.status_code == status, r.text
    return r.json()["detail"]


def dirty(doc):
    return doc.get("")["dirty"]


def test_a_dwg_writer_that_fails_halfway_leaves_the_file_and_the_unsaved_state(engine, work, tmp_path, monkeypatch, native, caplog):
    path = tmp_path / "plan.dwg"
    ok(work, "saveas", path=str(path))
    work.save()
    kept = sorted(os.listdir(tmp_path))
    before = {n: (tmp_path / n).read_bytes() for n in kept}
    ok(work, "circle", center=[5, 5], radius=2)
    assert dirty(work)
    service.saver.write(live(work))
    recovery = live(work).autosave_file
    assert os.path.isfile(recovery)
    monkeypatch.setattr(dwg_writer, "write_dwg", breaks_halfway(1))
    for tail, body in (("/save", {}), ("/save", {"path": str(path)}), ("/interchange/saveas", {"path": str(path)}), ("/interchange/export", {"path": str(path)})):
        check_message(refused(engine, work, tail, body), "plan.dwg")
        assert dirty(work)
        assert {n: (tmp_path / n).read_bytes() for n in os.listdir(tmp_path)} == before
    for name in ("save", "saveas", "export"):
        check_message(cmd(work, name, path=str(path))["error"], "plan.dwg")
        assert dirty(work)
    assert {n: (tmp_path / n).read_bytes() for n in os.listdir(tmp_path)} == before
    assert live(work).autosave_file == recovery and os.path.isfile(recovery)
    assert "plan.dwg could not be written" in caplog.text
    monkeypatch.undo()
    work.save()
    assert not dirty(work)
    assert len(engine.open_doc(path).entities("circle")) == 1


def test_the_log_holds_the_whole_trace_of_a_failed_dxf(engine, work, tmp_path, monkeypatch, caplog):
    path = tmp_path / "plan.dxf"
    path.write_bytes(old_bytes(".dxf"))
    monkeypatch.setattr(dxf_write, "write_file", breaks_halfway(1))
    with caplog.at_level(logging.ERROR):
        check_message(refused(engine, work, "/save", {"path": str(path)}), "plan.dxf")
    assert "Traceback" in caplog.text and "test_failed_writes.py" in caplog.text
    assert path.read_bytes() == old_bytes(".dxf")
    assert os.listdir(tmp_path) == ["plan.dxf"]
    summary = work.get("")
    assert summary["dirty"] and summary["untitled"] and summary["name"] != "plan"


def test_a_failure_the_dxf_writer_reports_itself_is_no_disk_error(engine, work, tmp_path, monkeypatch):
    from ezdxf.document import Drawing

    path = tmp_path / "plan.dxf"
    path.write_bytes(old_bytes(".dxf"))
    monkeypatch.setattr(Drawing, "saveas", breaks_halfway(1))
    check_message(refused(engine, work, "/save", {"path": str(path)}), "plan.dxf")
    assert os.listdir(tmp_path) == ["plan.dxf"] and path.read_bytes() == old_bytes(".dxf")


def test_a_new_file_that_fails_is_not_made(engine, work, tmp_path, monkeypatch):
    monkeypatch.setattr(dxf_write, "write_file", breaks_halfway(1))
    text = refused(engine, work, "/interchange/export", {"path": str(tmp_path / "new.dxf")})
    assert "No file new.dxf was made." in text and "unchanged" not in text
    assert os.listdir(tmp_path) == []


def test_a_full_disk_is_named_as_such(engine, work, tmp_path, monkeypatch):
    def full(*args, **kwargs):
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC), args[1])

    path = tmp_path / "plan.dxf"
    path.write_bytes(old_bytes(".dxf"))
    monkeypatch.setattr(dxf_write, "write_file", full)
    text = refused(engine, work, "/save", {"path": str(path)}, 400)
    assert "plan.dxf on disk is unchanged" in text and text.endswith("Reason: No space left on device.")
    assert "fault" not in text and dirty(work)


def test_a_project_that_cannot_be_encoded_stays_unsaved(engine, work, tmp_path, monkeypatch):
    path = tmp_path / "plan.fcad"
    work.save(path)
    before = path.read_bytes()
    ok(work, "circle", center=[5, 5], radius=2)
    good = container.build_manifest

    def broken(*args, **kwargs):
        raise AttributeError("'NoneType' object has no attribute 'handle'")

    monkeypatch.setattr(container, "build_manifest", broken)
    check_message(refused(engine, work, "/save", {}), "plan.fcad")
    check_message(cmd(work, "saveas", path=str(path))["error"], "plan.fcad")
    assert dirty(work) and path.read_bytes() == before and os.listdir(tmp_path) == ["plan.fcad"]
    monkeypatch.setattr(container, "build_manifest", good)
    work.save()
    assert not dirty(work) and path.read_bytes() != before


@pytest.mark.parametrize("ext,module,name,path_at", [
    (".step", stepio, "write_file", 1), (".iges", stepio, "write_file", 1), (".x_t", xt_export, "write_file", 1), (".3dm", threedm, "write", 1),
    (".stl", mesh_files, "write_file", 1), (".obj", mesh_files, "write_file", 1), (".3mf", exchange, "write_new", 1), (".glb", exchange, "write_new", 1), (".ply", exchange, "write_new", 1),
])
def test_every_export_that_fails_halfway_keeps_the_old_file(engine, work, tmp_path, monkeypatch, ext, module, name, path_at):
    path = tmp_path / ("part" + ext)
    path.write_bytes(old_bytes(ext))
    monkeypatch.setattr(module, name, breaks_halfway(path_at))
    check_message(cmd(work, "export", path=str(path))["error"], path.name)
    check_message(refused(engine, work, "/interchange/export", {"path": str(path)}), path.name)
    assert path.read_bytes() == old_bytes(ext) and os.listdir(tmp_path) == [path.name]


@pytest.mark.parametrize("ext", [".pdf", ".png", ".svg"])
def test_a_picture_export_that_fails_halfway_keeps_the_old_file(work, tmp_path, monkeypatch, ext):
    path = tmp_path / ("sheet" + ext)
    path.write_bytes(old_bytes(ext))
    with monkeypatch.context() as m:
        m.setattr(plot, "export_svg" if ext == ".svg" else "run", lambda doc, raw, output=None: breaks_halfway(0)(raw["path"]))
        check_message(cmd(work, "export", path=str(path))["error"], path.name)
    assert path.read_bytes() == old_bytes(ext) and os.listdir(tmp_path) == [path.name]
    out = ok(work, "export", path=str(path))
    assert out["path"] == str(path) and path.read_bytes() != old_bytes(ext)
    assert os.listdir(tmp_path) == [path.name]


def test_an_obj_and_its_materials_arrive_together_and_keep_the_file_mode(engine, docs, tmp_path):
    doc = metric(docs())
    source = tmp_path / "in" / "tri.obj"
    source.parent.mkdir()
    source.with_suffix(".mtl").write_text("newmtl Red\nKd 1 0 0\n")
    source.write_text("mtllib tri.mtl\no tri\nv 0 0 0\nv 10 0 0\nv 0 10 0\nv 0 0 10\nusemtl Red\nf 1 3 2\nf 1 2 4\nf 2 3 4\nf 1 4 3\n")
    ok(doc, "import", path=str(source))
    folder = tmp_path / "out"
    folder.mkdir()
    path = folder / "part.obj"
    path.write_bytes(b"old\n")
    path.chmod(0o640)
    out = ok(doc, "export", path=str(path))
    assert out["notes"]["extra"]["mesh"]["path"] == str(path)
    assert path.read_text().count("\nf ") == 4 and path.stat().st_mode & 0o777 == 0o640
    beside = [line.split(" ", 1)[1] for line in path.read_text().splitlines() if line.startswith("mtllib ")]
    assert len(beside) == 1 and sorted(os.listdir(folder)) == sorted(["part.obj", *beside])
    assert "newmtl" in (folder / beside[0]).read_text()


def test_a_template_saved_as_dwt_leaves_the_recovery_copy(work, tmp_path):
    service.saver.write(live(work))
    recovery = live(work).autosave_file
    ok(work, "saveas", path=str(tmp_path / "base.dwt"))
    assert dirty(work) and live(work).autosave_file == recovery and os.path.isfile(recovery)


def test_a_file_that_trips_the_engine_while_opening_is_refused_in_plain_words(engine, work, tmp_path, monkeypatch):
    paths = [tmp_path / "plan.fcad", tmp_path / "plan.dxf"]
    for path in paths:
        ok(work, "saveas", path=str(path))
    engine.raw("POST", work.url("/close"), json={"force": True})
    opened = [d["id"] for d in engine.docs()]
    host = engine.new_doc()

    def broken(*args, **kwargs):
        raise AttributeError("'NoneType' object has no attribute 'handle'")

    monkeypatch.setattr(xref, "resolve_all", broken)
    for path in paths:
        before = path.read_bytes()
        for url in ("/api/docs/open", "/api/interchange/open"):
            r = engine.raw("POST", url, json={"path": str(path)})
            assert r.status_code == 500
            text = r.json()["detail"]
            assert text.startswith("The file %s was not opened" % path.name) and "unchanged" in text and "Reason: AttributeError" in text
        assert cmd(host, "open", path=str(path))["error"] == text
        assert path.read_bytes() == before
    host.close()
    assert [d["id"] for d in engine.docs()] == opened


def test_an_import_that_fails_halfway_brings_nothing_in(engine, docs, work, tmp_path, monkeypatch):
    path = tmp_path / "more.dxf"
    source = metric(docs())
    ok(source, "line", points=[[0, 0], [1, 1]])
    ok(source, "circle", center=[0, 0], radius=4)
    ok(source, "export", path=str(path))
    drawing = live(work).drawing
    good, seen = drawing.add_entity, []

    def second_fails(e, *args, **kwargs):
        seen.append(e)
        if len(seen) % 2 == 0:
            raise AttributeError("'NoneType' object has no attribute 'handle'")
        return good(e, *args, **kwargs)

    before = (work.rev(), model(work))
    monkeypatch.setattr(drawing, "add_entity", second_fails, raising=False)
    texts = [refused(engine, work, "/interchange/import", {"path": str(path)}), cmd(work, "import", path=str(path))["error"], cmd(work, "import", inputs=[str(path)])["error"]]
    for text in texts:
        assert text.startswith("Nothing was imported from more.dxf") and "Reason: AttributeError" in text
    assert len(seen) == 6
    assert (work.rev(), model(work)) == before
