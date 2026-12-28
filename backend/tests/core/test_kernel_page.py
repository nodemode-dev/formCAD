import json
import threading
import time

import pytest
import uvicorn
from fastapi import FastAPI
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect

from app.services import kernel
from app.web import kernel_page


class Window(threading.Thread):
    """Plays the page: takes jobs from the socket as the worker of the window does and answers with what `does` gives."""

    def __init__(self, client, does, first="{}"):
        super().__init__(daemon=True)
        self.client, self.does, self.first = client, does, first
        self.ready = threading.Event()
        self.start()

    def run(self):
        with connect(self.client, open_timeout=10) as line:
            line.send(self.first)
            self.ready.set()
            try:
                while True:
                    job = json.loads(line.recv())
                    files = []
                    for f in job["files"]:
                        data = b""
                        while len(data) < f["size"]:
                            data += line.recv()
                        files.append(data)
                    answer = self.does(job, files)
                    if answer is None:
                        return
                    for n, data in answer.pop("files", {}).items():
                        line.send(json.dumps({"id": job["id"], "file": n, "size": len(data)}))
                        for at in range(0, len(data), 700_000):
                            line.send(data[at:at + 700_000])
                    line.send(json.dumps({"id": job["id"], **answer}))
            except ConnectionClosed:
                return


@pytest.fixture()
def desk(monkeypatch, tmp_path):
    dist = tmp_path / "dist"
    (dist / "kernel-web").mkdir(parents=True)
    (dist / "kernel-web" / "kernel-manifest.json").write_text("{}")
    monkeypatch.setattr(kernel_page, "DESK", kernel_page.Desk())
    monkeypatch.setattr(kernel_page, "ATTACH_WAIT", 5.0)
    for name in ("config", "resolve", "started", "start_install", "triple","_worker", "_info", "_failed_at", "_message", "_found"):
        monkeypatch.setattr(kernel, name, getattr(kernel, name))
    kernel._worker, kernel._info, kernel._failed_at = None, None, 0.0
    assert kernel_page.install(dist)
    app = FastAPI()
    app.include_router(kernel_page.router)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error", lifespan="off"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.01)
    yield "ws://127.0.0.1:%d/api/kernel/page/socket" % server.servers[0].sockets[0].getsockname()[1]
    kernel_page.DESK.leave(kernel_page.DESK.page)
    server.should_exit = True
    thread.join(10)
    for left in threading.enumerate():
        if left.name == "formcad-kernel-page":
            left.join(10)


def hello(job, files, more=lambda job, files: {"error": "Unknown"}):
    return {"result": {"occt": "7.9.3", "does": []}} if job["method"] == "hello" else more(job, files)


def test_calls_reach_the_page_and_files_travel_both_ways(desk, tmp_path):
    big = bytes(range(256)) * 10_000
    given, made = tmp_path / "in.step", tmp_path / "out.step"
    given.write_bytes(big)
    seen = {}

    def work(job, files):
        seen.update(job, got=files)
        return {"result": {"parts": 2}, "files": {1: big[::-1]}}

    Window(desk, lambda j, f: hello(j, f, work))
    assert kernel.call("convert", {"path": str(given), "to": [str(made)], "name": "/not a file"}, 10) == {"parts": 2}
    assert seen["got"] == [big, b""] and [f["size"] for f in seen["files"]] == [len(big), -1]
    assert str(tmp_path) not in json.dumps(seen["params"]) and seen["params"]["name"] == "/not a file"
    assert made.read_bytes() == big[::-1] and not list(tmp_path.glob("*.part"))
    assert kernel.status()["available"] and "7.9.3" in kernel.status()["message"]


def test_an_error_in_the_page_is_told_and_the_kernel_stays(desk):
    Window(desk, lambda j, f: hello(j, f, lambda job, files: {"error": "The fillet is too large."} if job["method"] == "fillet" else {"result": 7}))
    with pytest.raises(kernel.KernelError, match="too large"):
        kernel.call("fillet", {}, 5)
    assert kernel.call("again", {}, 5) == 7


def test_a_page_that_goes_away_is_replaced_by_the_next_one(desk):
    first = Window(desk, lambda j, f: hello(j, f, lambda job, files: None))
    assert kernel.probe()["occt"] == "7.9.3"
    second = threading.Timer(0.5, lambda: Window(desk, lambda j, f: hello(j, f, lambda job, files: {"result": "second"})))
    second.start()
    assert kernel.call("volume", {}, 10) == "second"
    first.join(5)
    assert not first.is_alive()


def test_a_page_that_cannot_start_the_kernel_says_why(desk):
    Window(desk, hello, json.dumps({"trouble": "The 3D kernel could not start in this window: too little memory"}))
    with pytest.raises(kernel.KernelError, match="too little memory"):
        kernel.call("volume", {}, 5)


def test_a_call_that_takes_too_long_ends(desk):
    release = threading.Event()
    Window(desk, lambda j, f: hello(j, f, lambda job, files: release.wait(5) and None))
    with pytest.raises(kernel.KernelError, match="in time"):
        kernel_page.started([], "", 5)[0].call("slow", {}, 0.4)
    assert kernel_page.DESK.page is None
    release.set()


def test_a_window_that_is_lost_while_it_loads_does_not_try_for_ever(desk, monkeypatch):
    told = []

    def ask():
        try:
            kernel_page.started([], "", 5)
        except kernel.KernelError as err:
            told.append(str(err))

    monkeypatch.setattr(kernel_page, "ATTACH_WAIT", 20.0)
    assert kernel_page.begin() == {"go": False}
    asking = threading.Thread(target=ask, daemon=True)
    asking.start()
    while not kernel_page.DESK.asked:
        time.sleep(0.01)
    assert [kernel_page.begin()["go"] for _ in range(4)] == [True, True, True, False]
    asking.join(5)
    assert "ran out of memory" in told[0] and "2D works" in told[0]


def test_asking_to_install_tries_the_start_again_and_downloads_nothing(desk, monkeypatch):
    monkeypatch.setattr(kernel_page, "ATTACH_WAIT", 0.2)
    monkeypatch.setattr(kernel, "run_install", lambda *a: pytest.fail("a download was started"))
    assert kernel.probe() is None and not kernel.status()["available"]
    monkeypatch.setattr(kernel_page, "ATTACH_WAIT", 10.0)
    assert not kernel.start_install()["installing"]
    while not kernel_page.DESK.asked:
        time.sleep(0.01)
    Window(desk, hello)
    until = time.monotonic() + 10
    while not kernel.status()["running"] and time.monotonic() < until:
        time.sleep(0.02)
    assert kernel.status()["running"] and kernel.status()["available"]


def test_without_the_files_of_the_kernel_nothing_changes(tmp_path):
    before = kernel.resolve
    assert not kernel_page.install(tmp_path)
    assert kernel.resolve is before
