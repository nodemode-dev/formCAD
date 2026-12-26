"""Takes the pictures of the README and the manual from the running app: python setup/make_pictures.py [name ...]

Needs the built interface (./formCAD build), Playwright with Chromium and Pillow (backend/requirements-test.txt), and for the part
the 3D kernel. Starts an engine of its own with an empty data folder and writes docs/images/<name>-<light|dark>.webp."""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from io import BytesIO
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "images"
DEMOS = ROOT / "backend" / "app" / "data" / "demos"
THEMES = {"light": {"theme": "light", "accentColor": "#9a7bd8", "appearance": 4}, "dark": {"theme": "form-dark", "accentColor": "#9a7bd8", "appearance": 4}}
SIZE = {"width": 1440, "height": 860}


BUTTONS = {"formCAD-graph": "Graph Editor"}


def theme_script(choice):
    return "localStorage.setItem('nodemode_ui_settings', %s);" % json.dumps(json.dumps(choice))


class Engine:
    def __init__(self, folder):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.url = "http://127.0.0.1:%d" % self.port
        env = {**os.environ, "HOME": folder, "XDG_DATA_HOME": folder + "/share", "FORMCAD_DATA_DIR": folder + "/data", "FORMCAD_LIBRARY_DIR": folder + "/data/Projects",
               "FORMCAD_DIST": str(ROOT / "frontend" / "dist"), "PYTHON_KEYRING_BACKEND": "keyring.backends.null.Keyring"}
        self.log = open(folder + "/engine.log", "w+", encoding="utf-8")
        self.process = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(self.port)], cwd=ROOT / "backend", env=env, stdout=self.log, stderr=self.log)
        token = Path(folder) / "data" / "session.token"
        for _ in range(240):
            try:
                with urllib.request.urlopen(self.url + "/api/health", timeout=2):
                    break
            except OSError:
                time.sleep(0.5)
        else:
            sys.exit("the engine did not start: " + (Path(folder) / "engine.log").read_text(encoding="utf-8")[-2000:])
        self.headers = {"X-FormCAD-Token": token.read_text(encoding="utf-8").strip(), "Content-Type": "application/json", "Origin": self.url}
        self.key = self.post("/api/window/key")["key"]
        self.headers["X-FormCAD-Window-Key"] = self.key

    def post(self, path, body=None):
        request = urllib.request.Request(self.url + path, json.dumps(body or {}).encode(), self.headers, method="POST")
        with urllib.request.urlopen(request, timeout=180) as answer:
            return json.load(answer)


def demo(name):
    return lambda engine: engine.post("/api/docs/open", {"path": str(DEMOS / (name + ".fcad"))})


def house(engine):
    doc = engine.post("/api/docs", {"template": "bim", "name": "House"})["id"]
    place = "/api/docs/%s/building/elements" % doc
    corners = [[0, 0], [11000, 0], [11000, 7500], [0, 7500]]
    outer = [{"kind": "wall", "storey": "L0", "start": a, "end": b, "thickness": 300, "height": 2800} for a, b in zip(corners, corners[1:] + corners[:1], strict=True)]
    inner = [{"kind": "wall", "storey": "L0", "start": [6000, 0], "end": [6000, 7500], "thickness": 120, "height": 2800}, {"kind": "wall", "storey": "L0", "start": [6000, 4000], "end": [11000, 4000], "thickness": 120, "height": 2800}]
    ids = engine.post(place + "/batch", {"elements": outer + inner})["result"]
    openings = [("window", 0, 2500, 1800), ("window", 0, 8500, 1400), ("door", 1, 5700, 1000), ("window", 1, 2000, 1400), ("window", 2, 3000, 1600), ("window", 2, 8000, 2200), ("window", 3, 3700, 2400), ("door", 4, 5700, 900), ("door", 5, 1200, 900)]
    for kind, wall, offset, width in openings:
        engine.post(place, {"kind": kind, "host": ids[wall], "at": offset, "width": width, "height": 2100 if kind == "door" else 1300, **({} if kind == "door" else {"sill": 900})})
    engine.post(place, {"kind": "slab", "storey": "L0", "outline": corners, "thickness": 250})
    engine.post("/api/docs/%s/building/from-walls" % doc, {"kind": "roof", "storey": "L0", "roof": "gable", "slope": 30, "thickness": 200, "offset": 2800, "overhang": 500})
    return doc


PICTURES = {"formCAD-start": lambda engine: None, "formCAD-drafting": demo("drafting"), "formCAD-part": demo("part"), "formCAD-graph": demo("graph"), "formCAD-building": house}


def take(browser, prepare, choice, button=""):
    with tempfile.TemporaryDirectory(prefix="formcad-pictures-") as folder:
        engine = Engine(folder)
        try:
            context = browser.new_context(viewport=SIZE, device_scale_factor=1.25)
            context.add_init_script("window.__FORMCAD_WINDOW_KEY = %s; %s" % (json.dumps(engine.key), theme_script(choice)))
            page = context.new_page()
            page.goto(engine.url)
            page.wait_for_selector(".cv-app", timeout=60000)
            page.wait_for_timeout(3000)
            prepare(engine)
            page.wait_for_timeout(8000)
            fit = page.get_by_role("button", name="Zoom to Fit", exact=True)
            if fit.count() and fit.first.is_visible() and fit.first.is_enabled():
                fit.first.click()
                page.mouse.move(5, SIZE["height"] - 5)
            if button:
                page.get_by_role("button", name=button, exact=True).first.click()
            page.wait_for_timeout(2500)
            picture = Image.open(BytesIO(page.screenshot())).convert("RGB")
            context.close()
            return picture
        finally:
            engine.process.terminate()
            engine.process.wait(15)


def main():
    names = sys.argv[1:] or list(PICTURES)
    if set(names) - set(PICTURES):
        sys.exit("pictures: " + " ".join(PICTURES))
    if not (ROOT / "frontend" / "dist" / "index.html").is_file():
        sys.exit("build the interface first: ./formCAD build")
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"])
        for name in names:
            for theme, choice in THEMES.items():
                target = OUT / ("%s-%s.webp" % (name, theme))
                take(browser, PICTURES[name], choice, BUTTONS.get(name, "")).save(target, "WEBP", quality=80, method=6)
                print("%s %d KB" % (target.relative_to(ROOT), target.stat().st_size // 1024))
        browser.close()


if __name__ == "__main__":
    main()
