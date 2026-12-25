import json
import os
import sys
import threading
import time

import pytest

from app.core import busy
from app.doc import container
from app.doc.service import service
from app.services import bim as bim_service
from app.services import kernel as kernel_service
from app.services import mesher as mesher_service

PYTHON = getattr(sys, "_base_executable", "") or sys.executable
STUB = """import json, sys, time
for line in sys.stdin:
    ask = json.loads(line)
    if ask["method"] == "hello":
        print(json.dumps({"id": ask["id"], "result": {"occt": "0", "does": [], "methods": []}}), flush=True)
    elif ask["method"] == "shutdown":
        break
    else:
        time.sleep(600)
"""


@pytest.fixture()
def silent(tmp_path, monkeypatch, engine):
    """Workers that start and then never answer."""
    stub = tmp_path / "silent-worker"
    stub.write_text(STUB)
    services = (kernel_service, mesher_service, bim_service)
    for s in services:
        monkeypatch.setattr(s, "resolve", lambda: ([PYTHON, str(stub)], str(stub), "env"))
        s.stop()
        gate = getattr(s, "_starting", None) or kernel_service._turn
        with gate:
            s._drop()
        monkeypatch.setattr(s, "_failed_at", 0.0)
    yield stub
    for s in services:
        s.stop()
        s._failed_at = 0.0


def quick(fn, limit=5.0):
    began = time.monotonic()
    out = fn()
    took = time.monotonic() - began
    assert took < limit, "it took %.2f s" % took
    return out


def until(fn, limit=30.0):
    end = time.monotonic() + limit
    while time.monotonic() < end:
        got = fn()
        if got:
            return got
        time.sleep(0.02)
    raise AssertionError("it did not happen within %g s" % limit)


class Hanging:
    """A command that adds a circle and then waits for a worker, as a rebuild does."""

    def __init__(self, doc_id, worker=kernel_service):
        self.doc, self.error = service.docs[doc_id], None
        self.worker = worker
        self.thread = threading.Thread(target=self.work, daemon=True)
        self.thread.start()
        until(lambda: self.doc.lock.lends and worker._serving_now())

    def work(self):
        from app.doc.entities import entity_from_dict

        try:
            with self.doc.lock, self.doc.transaction("FILLET"):
                d = self.doc.drawing
                first = next(iter(d.ents))
                d.modify(first).end = [999.0, 999.0, 0.0]
                d.add_entity(entity_from_dict({"kind": "circle", "center": [1, 2, 0], "radius": 3.0, "layer": "0"}))
                self.worker.call("think", {}, 60.0)
        except Exception as err:
            self.error = err

    def stop(self, engine):
        assert engine.post("/api/busy/%s/stop" % self.doc.id)["stopping"] is True
        self.thread.join(5.0)
        assert not self.thread.is_alive()


@pytest.fixture(autouse=True)
def _serving(monkeypatch):
    monkeypatch.setattr(kernel_service, "_serving_now", lambda: kernel_service._serving is not None, raising=False)
    monkeypatch.setattr(bim_service, "_serving_now", lambda: bim_service._serving is not None, raising=False)
    monkeypatch.setattr(mesher_service, "_serving_now", lambda: mesher_service._owner is not None, raising=False)


@pytest.mark.parametrize("worker", [kernel_service, mesher_service, bim_service], ids=["kernel", "mesher", "bim"])
def test_while_a_worker_hangs_the_rest_answers_and_a_stop_puts_the_drawing_back(engine, docs, silent, tmp_path, worker):
    doc, other = docs("Hung"), docs("Second")
    doc.type("LINE", "0,0", "30,40", "")
    before = doc.snapshot()["entities"]
    job = Hanging(doc.id, worker)

    row = quick(lambda: engine.get("/api/busy"))["items"][0]
    assert (row["id"], row["what"]) == (doc.id, "Fillet")
    assert quick(lambda: engine.get("/api/health"))["ok"]
    assert quick(worker.status)["available"] is True
    quick(lambda: other.type("LINE", "0,0", "5,0", ""))
    quick(lambda: other.save(tmp_path / "second.fcad"))

    def at_rest():
        with job.doc.settled() as drawing:
            return container.encode(drawing, "Hung", job.doc.created)

    (tmp_path / "rest.fcad").write_bytes(quick(at_rest))
    job.stop(engine)
    assert "stopped" in str(job.error)
    assert doc.snapshot()["entities"] == before
    assert docs.open(tmp_path / "rest.fcad").only("line")["end"][:2] == [30.0, 40.0]
    assert not engine.get("/api/busy")["items"]
    doc.type("CIRCLE", "0,0", "7")
    assert doc.kinds() == {"line": 1, "circle": 1}


def test_a_worker_that_hangs_is_ended_in_time_and_the_next_call_gets_a_fresh_one(silent):
    with pytest.raises(kernel_service.KernelError, match=r"did not answer think in time \(1 seconds\).*starts again"):
        quick(lambda: kernel_service.call("think", {}, 1.0), 8.0)
    first = kernel_service.serial()
    assert first and kernel_service._worker.alive()
    big = {"text": "x" * (4 << 20)}
    kernel_service._worker.process.send_signal(19) if os.name != "nt" else None
    with pytest.raises(kernel_service.KernelError, match="did not answer think"):
        quick(lambda: kernel_service.call("think", big, 1.0), 15.0)
    assert kernel_service.serial() == first + 1


def test_a_worker_that_does_not_even_start_leaves_the_status_and_the_window_alone(silent, engine):
    silent.write_text("import time\ntime.sleep(600)\n")
    kernel_service.stop()
    assert quick(lambda: kernel_service.soon(0.3)) is None
    state = quick(kernel_service.status)
    assert state["available"] is False and "starting" in state["message"]
    quick(lambda: engine.get("/api/health"))
    quick(kernel_service.stop, 8.0)


def test_saving_a_drawing_that_other_work_holds_says_so_at_once(engine, docs, tmp_path):
    doc = docs("Occupied")
    doc.type("LINE", "0,0", "1,0", "")
    held, go = threading.Event(), threading.Event()

    def hold():
        with service.docs[doc.id].lock, service.docs[doc.id].transaction("HATCH"):
            held.set()
            go.wait(10.0)

    thread = threading.Thread(target=hold, daemon=True)
    thread.start()
    held.wait(5.0)
    reply = quick(lambda: engine.raw("POST", doc.url("/save"), json={"path": str(tmp_path / "a.fcad")}))
    go.set()
    thread.join(5.0)
    assert reply.status_code == 423 and reply.headers["X-FormCAD-Busy"] == doc.id
    assert reply.json()["detail"].startswith("Hatch is still running in Occupied")
    doc.save(tmp_path / "a.fcad")
    assert container.load(str(tmp_path / "a.fcad"))[0].ents


def test_a_stop_is_heeded_at_the_end_of_work_that_waits_for_no_worker(engine, docs):
    doc = docs("Counting")
    doc.type("LINE", "0,0", "1,0", "")
    live = service.docs[doc.id]
    rev = live.state_id
    from app.doc.document import CommandFailed

    with pytest.raises(CommandFailed, match="stopped"):
        with live.lock, live.transaction("ERASE"):
            live.drawing.erase_entity(next(iter(live.drawing.ents)))
            assert engine.post("/api/busy/%s/stop" % doc.id)["stopping"] is True
    assert doc.kinds() == {"line": 1} and live.state_id == rev
    doc.type("LINE", "0,0", "2,0", "")
    assert doc.kinds() == {"line": 2}


def test_a_crowd_of_waiting_requests_leaves_threads_for_everyone_else(engine, docs):
    doc = docs("Crowded")
    live = service.docs[doc.id]
    told = []
    with live.lock:
        crowd = [threading.Thread(target=lambda: told.append(engine.raw("GET", doc.url("/snapshot")).status_code), daemon=True) for _ in range(100)]
        for t in crowd:
            t.start()
        until(lambda: told.count(423) >= 60, 20.0)
        quick(lambda: engine.get("/api/health"))
    for t in crowd:
        t.join(10.0)
    assert set(told) <= {200, 423} and told.count(200) >= 1


def test_the_window_hears_which_drawing_is_busy_and_when_it_is_free(docs):
    from app.doc import events

    doc = docs("Told")
    said = []
    events.subscribe(said.append)
    try:
        live = service.docs[doc.id]
        with live.lock, live.transaction("REBUILD"):
            with busy.lent():
                row = until(lambda: next((m for m in said if m.get("doc") == doc.id and m.get("type") == "job"), None), 15.0)
        until(lambda: next((m for m in said if m.get("doc") == doc.id and m["type"] == "job" and m["state"] == "done"), None), 15.0)
    finally:
        events.unsubscribe(said.append)
    assert row["doc"] == doc.id and row["label"] == "Told: Part rebuild" and row["stop"] is True
    assert json.dumps(row)


def test_an_import_and_an_edit_at_the_same_time_stay_two_steps(engine, docs, tmp_path):
    from app.doc.entities import entity_from_dict

    doc = docs("TwoAtOnce")
    live = service.docs[doc.id]
    started, go = threading.Event(), threading.Event()

    def importing():
        with live.transaction("IMPORT"):
            live.drawing.add_entity(entity_from_dict({"kind": "circle", "center": [1, 2, 0], "radius": 3.0, "layer": "0"}))
            started.set()
            go.wait(20.0)

    job = threading.Thread(target=importing, daemon=True)
    job.start()
    started.wait(10.0)
    typed = threading.Thread(target=lambda: doc.command("line", points=[[0, 0], [5, 0]]), daemon=True)
    typed.start()
    typed.join(0.5)
    go.set()
    job.join(10.0)
    typed.join(10.0)
    assert doc.kinds() == {"circle": 1, "line": 1}
    doc.undo()
    assert doc.kinds() == {"circle": 1}


def test_a_change_from_a_panel_while_a_command_waits_reaches_the_window(docs):
    doc = docs("PanelMeanwhile")
    doc.type("CIRCLE", "0,0", "5")
    circle = doc.handles()[0]
    doc.type("TEXT", "10,10", "2.5", "0", "hi")
    assert doc.state()["active"]
    rev = doc.rev()
    doc.put("/properties", {"handles": [circle], "changes": {"color": 3}})
    news = doc.snapshot(rev)["entities"]
    assert (circle, 3) in [(e["handle"], e["color"]) for e in news]


def test_a_read_of_the_window_gives_its_connection_back_while_the_drawing_is_busy(engine, docs):
    doc = docs("ReadAgain")
    with service.docs[doc.id].lock:
        reply = quick(lambda: engine.raw("GET", doc.url("/snapshot"), headers={"X-FormCAD-Comes-Back": "1"}))
        assert reply.status_code == 423
    assert engine.raw("GET", doc.url("/snapshot"), headers={"X-FormCAD-Comes-Back": "1"}).status_code == 200
