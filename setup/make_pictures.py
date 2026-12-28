"""Takes the pictures of the README and the manual from the running app: python setup/make_pictures.py [name ...] [--large FOLDER]

Needs the built interface (./formCAD build), Playwright with Chromium and Pillow (backend/requirements-test.txt), and for solids
the 3D kernel. Starts an engine of its own with an empty data folder and writes docs/images/<name>-<light|dark>.webp.
--large also writes each picture at full size (2880 x 1720, PNG and WebP) into FOLDER, for a website."""
import json
import math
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
FIXTURES = ROOT / "fixtures"
SHOWN = 1800
M = 1000.0


def theme_script(choice, prefs=None):
    kept = "localStorage.setItem('formCAD.prefs', JSON.stringify({ ...JSON.parse(localStorage.getItem('formCAD.prefs') ?? '{}'), ...%s }));" % json.dumps(prefs) if prefs else ""
    return "localStorage.setItem('nodemode_ui_settings', %s); %s" % (json.dumps(json.dumps(choice)), kept)


class Engine:
    def __init__(self, folder):
        self.folder = Path(folder)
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

    def send(self, method, path, body=None):
        request = urllib.request.Request(self.url + path, json.dumps(body or {}).encode(), self.headers, method=method)
        with urllib.request.urlopen(request, timeout=180) as answer:
            return json.load(answer)

    def post(self, path, body=None):
        return self.send("POST", path, body)

    def get(self, path):
        with urllib.request.urlopen(urllib.request.Request(self.url + path, headers=self.headers), timeout=60) as answer:
            return json.load(answer)


def demo(name):
    return lambda engine: engine.post("/api/docs/open", {"path": str(DEMOS / (name + ".fcad"))})


def sample(name):
    return lambda engine: engine.post("/api/docs/open", {"path": str(FIXTURES / (name + ".fcad"))})


def lesson(course, name, step):
    return lambda engine: engine.post("/api/demos/courses/%s/%s/start" % (course, name), {"step": step, "beside": 0})


def paper(engine, name):
    """A project with the floor plan of the demo as a PDF sheet; gives its address and the sheet."""
    path = engine.folder / "Ground floor plan.pdf"
    plan = demo("drafting")(engine)["id"]
    engine.post("/api/docs/%s/plot" % plan, {"kind": "pdf", "request": {"layout": "Model", "path": str(path), "area": "extents", "fit": True, "center": True, "paper": "A4", "landscape": True, "style_table": "monochrome.ctb"}})
    engine.post("/api/docs/%s/close" % plan, {"force": True})
    base = "/api/docs/%s/review" % engine.post("/api/docs", {"template": "bim", "name": name})["id"]
    engine.post(base + "/sets", {"path": str(path)})
    sid = engine.get(base)["sets"][0]["id"]
    engine.post(base + "/sets/%s/pages/1/calibrate" % sid, {"scale": 57.15})
    return base, {"set": sid, "page": 1}


def review(engine):
    base, sheet = paper(engine, "Drawing review")
    for kind, pts, text, more in (
        ("cloud", [[148, 84], [172, 110]], "", {}),
        ("callout", [[166, 86], [196, 62]], "Door swings into the desk. Turn it round.", {}),
        ("cloud", [[262, 78], [280, 122]], "", {}),
        ("callout", [[262, 100], [206, 142]], "Fire-rated glass", {}),
        ("highlight", [[66, 63], [96, 78]], "", {}),
        ("dimension", [[34, 150], [133.8, 150]], "", {}),
        ("arrow", [[100, 100], [131, 135]], "", {}),
    ):
        engine.post(base + "/marks", {**sheet, "kind": kind, "pts": pts, "text": text, **more})


def takeoff(engine):
    base, sheet = paper(engine, "Takeoff")
    box = lambda x0, y0, x1, y1: [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
    for kind, name, pts, more in (
        ("area", "Oak floor, studio", box(33.8, 35, 133.8, 164.6), {"unit_cost": 68, "waste": 8}),
        ("area", "Carpet, office", box(136.4, 35, 268.4, 88.5), {"unit_cost": 42, "waste": 5}),
        ("area", "Epoxy, workshop", box(136.4, 91.1, 268.4, 164.6), {"unit_cost": 35, "waste": 3}),
        ("length", "Outer wall", [[28.8, 29.7], [273.7, 29.7], [273.7, 169.6], [28.8, 169.6], [28.8, 29.7]], {"unit_cost": 210}),
        ("count", "Windows", [[81, 32], [204, 32], [271, 100]], {"unit_cost": 890}),
        ("count", "Doors", [[71, 157], [159, 99], [144, 144]], {"unit_cost": 460}),
    ):
        engine.post(base + "/takeoff/items", {**sheet, "kind": kind, "name": name, "pts": pts, **more})


def ground(engine):
    base = "/api/docs/%s/site" % engine.post("/api/docs", {"template": "bim", "name": "Access road"})["id"]
    level = lambda x, y: 50 + 0.05 * x + 0.03 * y + 1.6 * math.sin(x / 26) * math.cos(y / 30)
    made = engine.post(base + "/surfaces", {"name": "Ground", "points": [[x * M, y * M, level(x, y) * M] for x in range(0, 121, 4) for y in range(0, 85, 4)]})
    engine.post(base + "/show", {"contour": 500, "contours": True})
    corners = [{"x": 4 * M, "y": 14 * M}, {"x": 66 * M, "y": 22 * M, "radius": 40 * M}, {"x": 108 * M, "y": 78 * M}]
    engine.post(base + "/do/alignment_save", {"name": "Access road", "corners": corners})
    line = engine.get(base)["alignments"][0]
    engine.post(base + "/do/alignment_save", {"id": line["id"], "name": line["name"], "corners": corners, "profile": [[0, (level(4, 14) + 1.2) * M], [line["stations"][-1] / 2, (level(58, 30) + 1.8) * M], [line["stations"][-1], (level(108, 78) + 1.2) * M]]})
    engine.post(base + "/do/corridor_make", {"alignment": line["id"], "assembly": {"lane": 3500, "lanes": 2, "shoulder": 1000, "side_slope": 2}, "step": 4000})
    surface = engine.get(base)["surfaces"][0]["id"]
    engine.post(base + "/pads", {"type": "pad", "name": "House", "outline": [[24 * M, 42 * M], [50 * M, 42 * M], [50 * M, 64 * M], [24 * M, 64 * M]], "z": (level(37, 53) + 0.6) * M,"surface": surface})
    return made


def frame(engine):
    base = "/api/docs/%s/building" % engine.post("/api/docs", {"template": "bim", "name": "Steel frame"})["id"]
    xs, ys, high = (0, 6000, 12000, 18000), (0, 6000, 12000), (3600, 7200)
    rows = [{"kind": "column", "at": [x, y], "height": high[1], "profile": "HEB240", "rotation": 90} for x in xs for y in ys]
    for z in high:
        rows += [{"kind": "beam", "start": [a, y], "end": [b, y], "z": z, "profile": "IPE360"} for y in ys for a, b in zip(xs, xs[1:], strict=False)]
        rows += [{"kind": "beam", "start": [x, a], "end": [x, b], "z": z, "profile": "IPE300"} for x in xs for a, b in zip(ys, ys[1:], strict=False)]
        rows += [{"kind": "beam", "start": [a + 3000, c], "end": [a + 3000, d], "z": z, "profile": "IPE240"} for a in xs[:-1] for c, d in zip(ys, ys[1:], strict=False)]
    for r in rows:
        engine.post(base + "/elements", r)
    engine.post(base + "/steel/autopilot", {"rules": {}})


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


def button(name):
    return lambda page: page.get_by_role("button", name=name, exact=True).first.click()


def area(name):
    def go(page):
        page.locator(".bim-tab[role=tab][data-area=%s]" % name).click()
        page.wait_for_timeout(4000)
    return go


def typed(name):
    def go(page):
        page.keyboard.type(name)
        page.keyboard.press("Enter")
        page.wait_for_timeout(1500)
    return go


def panel(name):
    return lambda page: page.evaluate("(id) => { document.dispatchEvent(new CustomEvent('formcad:ui', { detail: { action: 'panel:reveal:' + id } })); }", name)


def second_sheet(page):
    area("sheets")(page)
    page.get_by_text("A-102", exact=False).first.click()
    page.wait_for_timeout(2500)


PICTURES = {
    "formCAD-start": (lambda engine: None, None), "formCAD-drafting": (lambda engine: plan(engine), None), "formCAD-guided": (lambda engine: plan(engine),typed("MOVE")), "formCAD-part": (demo("part"), None),
    "formCAD-pushpull": (lesson("pushpull", "house", 6), None), "formCAD-assembly": (sample("mechanism"), None), "formCAD-graph": (demo("graph"), button("Graph Editor")),
    "formCAD-building": (house, area("model")), "formCAD-sheets": (lesson("building", "sheets", 3), second_sheet), "formCAD-review": (review, area("review")), "formCAD-takeoff": (takeoff, area("takeoff")),
    "formCAD-civil": (ground, area("site")), "formCAD-steel": (frame, area("steel")), "formCAD-machining": (sample("cam/pocket-part"), panel("cam")),
    "formCAD-electronics": (sample("ecad/board"), None),
}
CLOSER = {"formCAD-civil": 1}
PREFS = {"formCAD-guided": {"guided": "new", "toolLook": "labelled"}}
DARKER = {2: 34, 3: 94, 4: 134, 6: 214}


def plan(engine):
    """The floor plan; on a light background with the darker shades of its bright layer colours."""
    doc = demo("drafting")(engine)["id"]
    if engine.light:
        layers = engine.get("/api/docs/%s/layers" % doc)["layers"]
        ops = [{"op": "set", "name": r["name"], "props": {"color": DARKER[r["color"]]}} for r in layers if r["color"] in DARKER]
        engine.send("PUT", "/api/docs/%s/layers" % doc, {"ops": ops})


def take(browser, name, choice):
    prepare, after = PICTURES[name]
    with tempfile.TemporaryDirectory(prefix="formcad-pictures-") as folder:
        engine = Engine(folder)
        engine.light = choice == THEMES["light"]
        try:
            context = browser.new_context(viewport=SIZE, device_scale_factor=2)
            context.add_init_script("window.__FORMCAD_WINDOW_KEY = %s; %s" % (json.dumps(engine.key), theme_script(choice, PREFS.get(name))))
            page = context.new_page()
            page.goto(engine.url)
            page.wait_for_selector(".cv-app", timeout=60000)
            page.wait_for_timeout(3000)
            prepare(engine)
            page.wait_for_timeout(8000)
            if after and name != "formCAD-guided":
                after(page)
            fit = page.get_by_role("button", name="Zoom to Fit", exact=True)
            if fit.count() and fit.first.is_visible() and fit.first.is_enabled():
                fit.first.click()
            if after and name == "formCAD-guided":
                after(page)
            if name in CLOSER:
                page.wait_for_timeout(1500)
                page.mouse.move(610, 400)
                for _ in range(CLOSER[name]):
                    page.mouse.wheel(0, -120)
                    page.wait_for_timeout(80)
            page.mouse.move(5, SIZE["height"] - 5)
            page.wait_for_timeout(2500)
            picture = Image.open(BytesIO(page.screenshot())).convert("RGB")
            context.close()
            return picture
        finally:
            engine.process.terminate()
            engine.process.wait(15)


def main():
    names, large = sys.argv[1:], None
    if "--large" in names:
        at = names.index("--large")
        large = Path(names[at + 1])
        large.mkdir(parents=True, exist_ok=True)
        del names[at:at + 2]
    names = names or list(PICTURES)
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
                picture = take(browser, name, choice)
                if large:
                    picture.save(large / ("%s-%s.png" % (name, theme)))
                    picture.save(large / ("%s-%s.webp" % (name, theme)), "WEBP", quality=88, method=6)
                picture.resize((SHOWN, round(SHOWN * picture.height / picture.width)), Image.Resampling.LANCZOS).save(target, "WEBP", quality=80, method=6)
                print("%s %d KB" % (target.relative_to(ROOT), target.stat().st_size // 1024))
        browser.close()


if __name__ == "__main__":
    main()
