import os

import pytest

from app.doc import container
from app.doc.service import service
from app.services import kernel as kernel_service
from tests.core.test_nothing_blocks_saving import Hanging, _serving, quick, silent  # noqa: F401


def test_save_and_autosave_write_the_drawing_as_it_was_while_a_worker_hangs(engine, docs, silent, tmp_path):  # noqa: F811
    doc, other = docs("SavedWhileHung"), docs("OtherWhileHung")
    doc.type("LINE", "0,0", "30,40", "")
    other.type("LINE", "0,0", "5,0", "")
    job = Hanging(doc.id, kernel_service)
    quick(lambda: engine.post("/api/docs/autosave/now"))
    for d in (doc, other):
        kept = service.docs[d.id].autosave_file
        assert [e.kind for e in container.load(kept)[0].ents.values()] == ["line"], d.id
    saved = quick(lambda: doc.save(tmp_path / "hung.fcad"))
    assert saved["dirty"] is False
    refused = quick(lambda: engine.raw("POST", doc.url("/save"), json={"path": str(tmp_path / "hung.dxf")}))
    assert refused.status_code == 423 and "Fillet is still running" in refused.json()["detail"]
    job.stop(engine)
    assert docs.open(tmp_path / "hung.fcad").only()["end"][:2] == [30.0, 40.0]
    doc.save(tmp_path / "hung.dxf")
    doc.undo()
    assert doc.kinds() == {}


def test_what_the_command_did_after_the_save_counts_as_unsaved(engine, docs, tmp_path):
    from app.core import busy

    doc = docs("Finishes")
    doc.type("LINE", "0,0", "30,40", "")
    live = service.docs[doc.id]
    import threading

    lent, go = threading.Event(), threading.Event()

    def work():
        with live.lock, live.transaction("ERASE"):
            live.drawing.erase_entity(next(iter(live.drawing.ents)))
            with busy.lent():
                lent.set()
                go.wait(20)

    t = threading.Thread(target=work, daemon=True)
    t.start()
    lent.wait(10)
    doc.save(tmp_path / "half.fcad")
    go.set()
    t.join(10)
    assert doc.kinds() == {} and engine.get(doc.url())["dirty"] is True
    doc.undo()
    assert doc.kinds() == {"line": 1} and engine.get(doc.url())["dirty"] is False


def test_autosave_keeps_the_work_of_a_drawing_with_a_command_open(engine, docs):
    doc = docs("CommandOpen")
    doc.type("CIRCLE", "0,0", "7")
    doc.type("LINE", "0,0", "5,5")
    engine.post("/api/docs/autosave/now")
    kept = service.docs[doc.id].autosave_file
    assert kept and "circle" in {e.kind for e in container.load(kept)[0].ents.values()}


def test_a_hanging_drawing_can_be_closed(engine, docs, silent):  # noqa: F811
    doc = docs("ClosedWhileHung")
    doc.type("LINE", "0,0", "30,40", "")
    job = Hanging(doc.id, kernel_service)
    assert quick(lambda: doc.close(True))["closed"] is True
    job.thread.join(10)
    assert not job.thread.is_alive()


def test_a_slow_file_does_not_stop_other_drawings_from_opening(engine, docs, tmp_path, monkeypatch):
    import threading

    from app.interchange import files

    started, go = threading.Event(), threading.Event()
    real = files.read_any

    def slow(*a, **k):
        started.set()
        go.wait(20)
        return real(*a, **k)

    src = docs("Slow")
    src.type("LINE", "0,0", "1,0", "")
    src.save(tmp_path / "slow.dxf")
    src.close()
    monkeypatch.setattr(files, "read_any", slow)
    got = []
    ts = [threading.Thread(target=lambda: got.append(engine.open_doc(tmp_path / "slow.dxf")), daemon=True) for _ in range(2)]
    for t in ts:
        t.start()
    started.wait(10)
    quick(lambda: docs("Meanwhile").close())
    go.set()
    for t in ts:
        t.join(20)
    assert len(got) == 2 and got[0].id == got[1].id
    got[0].close()
