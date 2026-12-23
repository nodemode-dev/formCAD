"""Starts the frozen engine with an empty data folder and does what a person does first: opens the page, draws, saves as DWG,
opens that file again and exports a PDF. Standard library only.

    python3 setup/smoke_engine.py [ENGINE_FOLDER]
"""

import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
START_SECONDS = 90


def stop(text: str) -> None:
    raise SystemExit("[formCAD] smoke check failed: " + text)


class Engine:
    def __init__(self, folder: Path, data: Path) -> None:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.log = data / "smoke-output.txt"
        self.head = {"content-type": "application/json"}
        env = {**os.environ, "FORMCAD_DATA_DIR": str(data), "FORMCAD_LIBRARY_DIR": str(data / "Projects"), "FORMCAD_PORT": str(self.port)}
        for name in ("FORMCAD_DIST", "FORMCAD_LOCKED", "FORMCAD_WINDOW_KEY_STDOUT"):
            env.pop(name, None)
        program = folder / ("formcad-engine.exe" if os.name == "nt" else "formcad-engine")
        self.out = open(self.log, "wb")
        self.proc = subprocess.Popen([str(program)], env=env, stdin=subprocess.DEVNULL, stdout=self.out, stderr=subprocess.STDOUT)

    def said(self) -> str:
        return self.log.read_text(encoding="utf-8", errors="replace")[-3000:]

    def ask(self, method: str, path: str, body=None):
        request = urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path), method=method, headers=self.head, data=None if body is None else json.dumps(body).encode())
        with urllib.request.urlopen(request, timeout=60) as reply:
            data = reply.read()
            return reply.headers, json.loads(data) if reply.headers.get("content-type", "").startswith("application/json") else data

    def call(self, method: str, path: str, body=None):
        try:
            return self.ask(method, path, body)[1]
        except urllib.error.HTTPError as err:
            stop("%s %s answered %d: %s\n%s" % (method, path, err.code, err.read()[:600].decode("utf-8", "replace"), self.said()))

    def wait(self) -> None:
        deadline = time.monotonic() + START_SECONDS
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                stop("the engine ended with exit code %s\n%s" % (self.proc.returncode, self.said()))
            try:
                self.ask("GET", "/api/health")
                return
            except (OSError, urllib.error.URLError):
                time.sleep(0.2)
        stop("the engine did not answer within %d seconds\n%s" % (START_SECONDS, self.said()))

    def open_page(self) -> None:
        headers, page = self.ask("GET", "/")
        html = page.decode("utf-8")
        token = re.search(r'<meta name="formcad-token" content="([^"]+)">', html)
        if not token or "default-src 'none'" not in headers.get("content-security-policy", ""):
            stop("the page came without its session or its content security policy")
        script = re.search(r'<script type="module"[^>]*src="([^"]+)"', html)
        if not script or len(self.ask("GET", "/" + script.group(1).lstrip("./"))[1]) < 1000:
            stop("the page's own script could not be fetched")
        self.head["X-FormCAD-Token"] = token.group(1)
        self.head["Origin"] = "http://127.0.0.1:%d" % self.port
        self.head["X-FormCAD-Window-Key"] = self.call("POST", "/api/window/key", {})["key"]

    def close(self) -> None:
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(20)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(10)
        self.out.close()


def command(engine: Engine, doc: str, name: str, **args) -> None:
    said = engine.call("POST", "/api/docs/%s/command" % doc, {"command": name, "args": args})
    if said.get("error"):
        stop("the command %s says: %s" % (name, said["error"]))


def kinds(engine: Engine, doc: str) -> dict:
    found: dict = {}
    for e in engine.call("GET", "/api/docs/%s/snapshot" % doc)["entities"]:
        found[e["kind"]] = found.get(e["kind"], 0) + 1
    return found


def work(engine: Engine, folder: Path) -> None:
    doc = engine.call("POST", "/api/docs", {"name": "smoke", "template": ""})["id"]
    command(engine, doc, "line", points=[[0, 0], [120, 80]])
    command(engine, doc, "circle", center=[60, 40], radius=25)
    command(engine, doc, "text", point=[10, 90], height=5, text="Smoke check")
    drawn = kinds(engine, doc)
    if drawn != {"line": 1, "circle": 1, "text": 1}:
        stop("a line, a circle and a text were drawn, the drawing holds %s" % drawn)
    dwg, pdf = folder / "smoke.dwg", folder / "smoke.pdf"
    command(engine, doc, "export", path=str(dwg))
    back = engine.call("POST", "/api/interchange/open", {"path": str(dwg)})["id"]
    if dwg.read_bytes()[:2] != b"AC" or kinds(engine, back) != drawn:
        stop("the DWG came back as %s" % kinds(engine, back))
    command(engine, back, "exportpdf", path=str(pdf))
    if not pdf.is_file() or pdf.read_bytes()[:5] != b"%PDF-" or b"%%EOF" not in pdf.read_bytes()[-64:]:
        stop("no whole PDF was written")


def main() -> None:
    folder = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "src-tauri" / "engine"
    t0 = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="formcad smoke ", ignore_cleanup_errors=True) as name:
        engine = Engine(folder, Path(name).resolve())
        try:
            engine.wait()
            up = time.monotonic() - t0
            engine.open_page()
            work(engine, Path(name).resolve())
        finally:
            engine.close()
    print("[formCAD] smoke check passed in %.1f s (engine up after %.1f s): page, drawing, DWG there and back, PDF" % (time.monotonic() - t0, up))


if __name__ == "__main__":
    main()
