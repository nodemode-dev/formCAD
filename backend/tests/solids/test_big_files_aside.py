import sys
import threading
import time

import pytest

from app.core import busy
from app.services import kernel as service
from app.services import kernel_side
from tests.solids import kit

pytestmark = pytest.mark.kernel


@pytest.fixture()
def any_size(monkeypatch, kernel):
    monkeypatch.setattr(kernel_side, "BIG", 0)


def step(service, path):
    made = [service.call("primitive", {"kind": "box", "dx": 10.0, "dy": 20.0, "dz": 30.0}), service.call("primitive", {"kind": "cylinder", "radius": 5.0, "height": 8.0, "origin": [100, 0, 0]})]
    service.call("save_step", {"path": str(path), "bodies": [{"id": m["id"], "name": n, "rgb": c} for m, n, c in zip(made, ("Block", "Pin"), ([1.0, 0.0, 0.0], None))]})
    return path


def test_a_file_read_aside_gives_the_same_bodies(any_size, monkeypatch, tmp_path, docs):
    path = step(service, tmp_path / "two.step")
    first = service._worker.process.pid
    aside = service.call("xde_read", {"path": str(path)}, 120.0)["bodies"]
    assert service._worker.process.pid == first
    volumes = [service.call("mass_properties", {"id": b["id"], "density": 1.0})["volume"] for b in aside]
    assert volumes == pytest.approx([6000.0, 628.3185307], rel=1e-8)
    monkeypatch.setattr(kernel_side, "BIG", 1 << 40)
    direct = service.call("xde_read", {"path": str(path)}, 120.0)["bodies"]
    assert [(b["name"], b["rgb"], b["summary"]) for b in aside] == [(b["name"], b["rgb"], b["summary"]) for b in direct]
    monkeypatch.setattr(kernel_side, "BIG", 0)
    doc = docs.open(path)
    assert len(kit.bodies(doc)) == 2


def test_reading_can_be_stopped_and_other_solid_work_goes_on_meanwhile(any_size, engine, tmp_path, monkeypatch):
    path = step(service, tmp_path / "slow.step")
    real = service.started

    def sleeping(command, name, timeout):
        script = tmp_path / "sleeping.py"
        script.write_text("import sys, json, time\nl = json.loads(sys.stdin.readline())\nprint(json.dumps({'id': l['id'], 'result': {}}), flush=True)\ntime.sleep(300)\n")
        return real([sys.executable, str(script)], name, timeout)

    monkeypatch.setattr(service, "started", sleeping)
    said = {}

    def read():
        try:
            service.call("xde_read", {"path": str(path)}, 300.0)
        except service.KernelError as err:
            said["error"] = str(err)

    thread = threading.Thread(target=read)
    thread.start()
    deadline = time.monotonic() + 10
    rows = []
    while not rows and time.monotonic() < deadline:
        time.sleep(0.1)
        rows = [r for r in engine.get("/api/busy")["items"] if r["name"] == "slow.step"]
    assert rows and rows[0]["what"] == "Reading the file"
    began = time.monotonic()
    assert service.call("primitive", {"kind": "box", "dx": 1.0, "dy": 1.0, "dz": 1.0})["summary"]["valid"]
    assert time.monotonic() - began < 5.0
    assert engine.post("/api/busy/%s/stop" % rows[0]["id"])["stopping"]
    thread.join(5.0)
    assert not thread.is_alive() and said["error"] == busy.STOPPED
