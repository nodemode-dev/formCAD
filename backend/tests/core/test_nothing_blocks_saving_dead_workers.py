"""The worker dies at every stage: idle, while it starts, in the middle of a call, with several calls waiting."""

import sys
import threading
import time

import pytest

from app.core import busy
from app.doc.service import service
from app.services import bim as bim_service
from app.services import kernel as kernel_service
from app.services import mesher as mesher_service

PYTHON = getattr(sys, "_base_executable", "") or sys.executable
STUB = """import json, os, sys, time
folder = %r
def times(name):
    path = os.path.join(folder, name)
    with open(path, "a") as f:
        f.write("x")
    return os.path.getsize(path)
if times("starts") == 1 and os.path.exists(os.path.join(folder, "die-at-start")):
    os._exit(9)
for line in sys.stdin:
    ask = json.loads(line)
    if ask["method"] == "die-once" and times("asked") == 1:
        os._exit(9)
    if ask["method"] == "die":
        os._exit(9)
    if ask["method"] == "wait" and times("waits") == 1:
        time.sleep(600)
    if ask["method"] == "shutdown":
        break
    print(json.dumps({"id": ask["id"], "result": {"occt": "0", "does": [], "methods": [], "pid": os.getpid()}}), flush=True)
"""
SERVICES = (kernel_service, mesher_service, bim_service)
EACH = pytest.mark.parametrize("worker", SERVICES, ids=["kernel", "mesher", "bim"])
ERRORS = (kernel_service.KernelError, mesher_service.MesherError, bim_service.BimError)


@pytest.fixture()
def stub(tmp_path, monkeypatch, engine):
    file = tmp_path / "worker"
    file.write_text(STUB % str(tmp_path))
    for s in SERVICES:
        s.stop()
        with getattr(s, "_starting", None) or s._turn:
            s._drop()
        monkeypatch.setattr(s, "resolve", lambda: ([PYTHON, str(file)], str(file), "env"))
        monkeypatch.setattr(s, "_failed_at", 0.0)
    yield tmp_path
    for s in SERVICES:
        s.stop()


def timed(fn, limit=8.0):
    began = time.monotonic()
    try:
        return fn()
    finally:
        assert time.monotonic() - began < limit


@EACH
def test_a_worker_that_died_while_idle_is_replaced_before_the_next_call(stub, worker):
    first = worker.call("ping", {}, 300.0)["pid"]
    worker._worker.process.kill()
    assert timed(lambda: worker.call("ping", {}, 300.0))["pid"] != first


@EACH
def test_a_worker_that_dies_while_it_starts_gets_a_second_start(stub, worker):
    (stub / "die-at-start").touch()
    assert timed(lambda: worker.call("ping", {}, 300.0))["pid"]
    assert (stub / "starts").stat().st_size == 2


@EACH
def test_a_death_in_the_middle_of_a_call_is_told_at_once_and_waiting_calls_are_served(stub, worker):
    first = worker.call("ping", {}, 300.0)["pid"]
    out = {}

    def ask(key, method):
        try:
            out[key] = worker.call(method, {"model": "s1", "id": "s1"}, 300.0)["pid"]
        except ERRORS as err:
            out[key] = str(err)

    threads = [threading.Thread(target=ask, args=("long", "wait"), daemon=True)]
    threads[0].start()
    while (worker._owner if worker is mesher_service else worker._serving) is None:
        time.sleep(0.01)
    time.sleep(0.1)
    threads += [threading.Thread(target=ask, args=(i, "ping"), daemon=True) for i in range(5)]
    for t in threads[1:]:
        t.start()
    long_call = worker._worker.process
    long_call.kill()

    def all_in():
        for t in threads:
            t.join(20.0)
            assert not t.is_alive()

    timed(all_in, 15.0)
    assert out["long"] == worker._worker.process.pid if worker is mesher_service else "exited" in out["long"]
    assert {out[i] for i in range(5)} == {worker._worker.process.pid} != {first}


def test_the_mesher_is_asked_again_when_it_dies_and_only_once(stub):
    assert timed(lambda: mesher_service.call("die-once", {}, 300.0))["pid"]
    with pytest.raises(mesher_service.MesherError, match="exited"):
        timed(lambda: mesher_service.call("die", {}, 300.0))


def test_work_that_lost_its_worker_keeps_nothing_even_if_the_error_is_swallowed(stub, docs):
    from app.doc.document import CommandFailed

    doc = docs("Swallowed")
    doc.type("LINE", "0,0", "1,0", "")
    live = service.docs[doc.id]
    with pytest.raises(CommandFailed, match="once more"):
        with live.transaction("FILLET"):
            live.drawing.erase_entity(next(iter(live.drawing.ents)))
            kernel_service.call("ping", {}, 300.0)
            with pytest.raises(kernel_service.KernelError):
                kernel_service.call("die", {"id": "s1"}, 300.0)
            with pytest.raises(kernel_service.KernelError):
                kernel_service.call("ping", {}, 300.0)
    assert doc.kinds() == {"line": 1}
    with live.transaction("FILLET"):
        assert kernel_service.call("ping", {}, 300.0)["pid"]


@pytest.mark.kernel
def test_an_edit_that_loses_the_kernel_in_the_middle_is_done_on_the_second_try(kernel, docs, monkeypatch):
    doc = docs("SecondTry")
    doc.set_var("INSUNITS", 4)
    box = doc.command("box", corner=[0, 0, 0], size=[20, 20, 20])["result"]["handle"]
    tool = doc.command("box", corner=[0, 0, 0], size=[10, 20, 30])["result"]["handle"]
    real, killed = kernel_service.Worker.call, []

    def call(self, method, params=None, timeout=30.0):
        if method != "shape_free" and kernel_service.names_shapes(params) and not killed:
            killed.append(self.process.pid)
            self.process.kill()
        return real(self, method, params, timeout)

    monkeypatch.setattr(kernel_service.Worker, "call", call)
    out = timed(lambda: doc.post("/bodies/combine", {"op": "subtract", "handles": [box, tool]}), 60.0)
    monkeypatch.undo()
    assert killed and killed[0] != kernel_service._worker.process.pid
    assert doc.post("/bodies/massprops", {"handles": [out["handle"]]})["volume"] == pytest.approx(4000.0, rel=1e-9)
    doc.undo()
    assert sorted(doc.handles()) == sorted([box, tool])


def test_a_request_is_not_repeated_once_it_changed_a_drawing():
    import asyncio

    runs, sent = [], []

    async def app(_scope, receive, send):
        runs.append((await receive())["body"])
        busy.ERRAND.get().gone = True if len(runs) == 1 else busy.ERRAND.get() and False
        busy.ERRAND.get().committed = changed
        await send({"type": "http.response.start", "status": 200 + len(runs)})
        await send({"type": "http.response.body", "body": b""})

    async def once():
        return {"type": "http.request", "body": b"{}", "more_body": False}

    async def out(message):
        sent.append(message.get("status"))

    scope = {"type": "http", "path": "/api/docs/D/command", "headers": []}
    changed = True
    asyncio.run(busy.SecondTry(app)(scope, once, out))
    assert (runs, sent) == ([b"{}"], [201, None])
