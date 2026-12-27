import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

import pytest
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect

BACKEND = Path(__file__).resolve().parents[2]
DEVICE = """
import json, sys, time
import formcad_android as device
import uvicorn

class Bare(device._Stand):
    pass

sys.meta_path.insert(0, Bare())
real = uvicorn.Config
uvicorn.Config = lambda *a, **k: real(*a, **{**k, "ws": "auto"})
print(json.dumps(device.start(sys.argv[1], sys.argv[2], "").split()), flush=True)
time.sleep(300)
"""


class Device:
    def __init__(self, tmp: Path, kernel: bool) -> None:
        dist = tmp / "dist"
        (dist / "kernel-web").mkdir(parents=True)
        (dist / "index.html").write_text("<!doctype html><title>FormCAD</title>")
        if kernel:
            (dist / "kernel-web" / "kernel-manifest.json").write_text("{}")
        home = tmp / "home"
        home.mkdir()
        env = {k: v for k, v in os.environ.items() if not k.startswith("FORMCAD_")}
        self.process = subprocess.Popen([sys.executable, "-c", DEVICE, str(home), str(dist)], cwd=BACKEND, env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        for line in self.process.stdout:
            if line.startswith("["):
                self.address, self.key, self.token = json.loads(line)
                return
        raise AssertionError("the engine did not start")

    def ask(self, method: str, path: str, body=None):
        headers = {"X-FormCAD-Token": self.token, "X-FormCAD-Window-Key": self.key, "Content-Type": "application/json"}
        request = urllib.request.Request(self.address + path, data=None if body is None else json.dumps(body).encode(), method=method, headers=headers)
        with urllib.request.urlopen(request, timeout=60) as got:
            return json.loads(got.read())

    def run(self, doc: str, command: str, **args) -> dict:
        return self.ask("POST", "/api/docs/%s/command" % doc, {"command": command, "args": args})

    def close(self) -> None:
        self.process.kill()
        self.process.wait(10)


@pytest.fixture()
def device(tmp_path, request):
    made = Device(tmp_path, request.param)
    yield made
    made.close()


def sketch(device) -> str:
    doc = device.ask("POST", "/api/docs", {"template": "part"})["id"]
    said = device.run(doc, "facedraw", plane={"origin": [0, 0, 0], "normal": [0, 0, 1], "x": [1, 0, 0]},
                      shapes=[{"type": "poly", "points": [[0, 0, 0], [40, 0, 0], [40, 30, 0], [0, 30, 0]]}])
    assert not said["error"], said["error"]
    return doc


@pytest.mark.live
@pytest.mark.parametrize("device", [True], indirect=True)
def test_the_kernel_of_the_page_is_asked_for_at_the_first_solid_and_a_failed_start_leaves_2d(device):
    state = "/api/kernel/page/state"
    drawing = device.ask("POST", "/api/docs", {})["id"]
    assert not device.run(drawing, "line", points=[[0, 0], [10, 0]])["error"]
    offer = device.ask("GET", "/api/kernel/status")
    assert offer["available"] and not offer["running"] and not offer["removable"]
    assert device.ask("GET", state) == {"wanted": True, "asked": False, "attached": False, "folder": "kernel-web"}
    assert device.ask("POST", "/api/kernel/page/begin", {}) == {"go": False}

    socket = "%s/api/kernel/page/socket?token=%s&key=%s" % (device.address.replace("http", "ws"), device.token, device.key)
    begun = []

    def window():
        while not device.ask("GET", state)["asked"]:
            time.sleep(0.05)
        begun.append(device.ask("POST", "/api/kernel/page/begin", {})["go"])
        with connect(socket) as line:
            line.send(json.dumps({"trouble": "WebAssembly is missing"}))
            with pytest.raises(ConnectionClosed):
                line.recv(10)

    page = threading.Thread(target=window, daemon=True)
    page.start()
    doc = sketch(device)
    page.join(10)
    said = device.run(doc, "facepull", sketch="F1", at=[20, 15, 0], distance=10, result="auto")
    assert begun == [True]
    assert "Drawing in 2D works as before. The reason: WebAssembly is missing." in json.dumps(said) + json.dumps(device.ask("GET", "/api/kernel/status"))
    assert not device.ask("GET", "/api/kernel/status")["available"] and not device.ask("GET", state)["asked"]
    assert not device.run(drawing, "circle", center=[0, 0], radius=5)["error"]


@pytest.mark.live
@pytest.mark.parametrize("device", [False], indirect=True)
def test_a_package_without_the_kernel_draws_in_2d_and_says_so(device):
    doc = sketch(device)
    status = device.ask("GET", "/api/kernel/status")
    assert not status["available"] and "desktop" in status["message"]
    assert "desktop" in json.dumps(device.run(doc, "facepull", sketch="F1", at=[20, 15, 0], distance=10, result="auto"))
