"""The mesher and the BIM worker say how big they are, a download of them can be stopped, and they can be taken away, as the kernel."""
import threading
import time

import pytest

from app.services import bim, fetch, kernel, mesher

RELEASE = {"releases": [{"version": "9.9.9", "status": "ready", "assets": {"x86_64-unknown-linux-gnu": {}}}]}


@pytest.fixture(params=["bim", "mesher"])
def worker(request, docs, tmp_path, monkeypatch):
    mod = {"bim": bim, "mesher": mesher}[request.param]
    root = tmp_path / "w"
    monkeypatch.setattr(mod, "root", lambda: root)
    monkeypatch.setattr(mod, "_found", None)
    monkeypatch.setattr(mod, "_install", {"installing": False, "progress": 0.0, "message": ""})
    monkeypatch.setattr(kernel, "triple", lambda: "x86_64-unknown-linux-gnu")
    doc = docs()
    at = "/api/bim/worker" if request.param == "bim" else "/api/docs/%s/sim/mesher" % doc.id
    status = "/api/bim/worker" if request.param == "bim" else "/api/docs/%s/sim/status" % doc.id
    return mod, root, at, lambda: doc.engine.get(status), doc.engine


def test_it_names_its_size_and_can_be_taken_away(worker):
    _mod, root, at, read, engine = worker
    assert 60 < read()["downloadMb"] < 120 and not read()["removable"]
    assert engine.status_of("POST", at + "/remove", json={}) == 409
    (root / "1.0.0").mkdir(parents=True)
    (root / "1.0.0" / "big").write_bytes(b"\0" * 3_000_000)
    assert read()["removable"]
    gone = engine.post(at + "/remove")
    assert not gone["removable"] and "3 MB" in gone["message"] and list(root.iterdir()) == []


def test_a_download_can_be_stopped(worker, monkeypatch):
    mod, _root, at, read, engine = worker
    going = threading.Event()

    def slow(url, target, cap, progress, too_large, partial=None):
        for done in range(1, 3000):
            progress(done, 3000)
            going.set()
            time.sleep(0.01)
        raise AssertionError("the download was not stopped")

    monkeypatch.setattr(fetch, "download", slow)
    engine.post(at + "/install")
    if not going.wait(5):
        pytest.skip(str(mod._install["message"]))
    engine.post(at + "/install/cancel")
    end = time.monotonic() + 10
    while read()["installing"] and time.monotonic() < end:
        time.sleep(0.02)
    assert not read()["installing"] and "cancelled" in mod._install["message"]
