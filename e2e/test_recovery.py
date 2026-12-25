import json
import os
import signal
import socket
import subprocess
import time
import urllib.request
import zipfile

import pytest

from conftest import BACKEND, BUILD, _engine_python
from helpers import new_drawing, path_dialog, type_in, until

ROWS = ".cv-scrim:not([hidden]) .rc-row"


class Own:
    """An engine of its own that serves the built app itself, as an installed FormCAD does, so that it can be killed."""

    def __init__(self, data):
        self.data = data
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.url = "http://127.0.0.1:%d/" % s.getsockname()[1]
        self.proc = None

    def start(self, shell=None):
        env = {**os.environ, "FORMCAD_DATA_DIR": str(self.data), "FORMCAD_LIBRARY_DIR": str(self.data / "Projects"), "FORMCAD_DIST": str(BUILD), "FORMCAD_PORT": self.url.split(":")[2].strip("/")}
        env.pop("FORMCAD_SHELL_PID", None)
        if shell:
            env["FORMCAD_SHELL_PID"] = str(shell)
        self.proc = subprocess.Popen([_engine_python(), "formcad_engine.py"], cwd=BACKEND, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        until(self.up, 90, 0.2, "the engine")

    def up(self):
        try:
            with urllib.request.urlopen(self.url + "api/health", timeout=2) as r:
                return r.status == 200
        except OSError:
            return False

    def kill(self):
        self.proc.send_signal(signal.SIGKILL)
        self.proc.wait(timeout=20)

    def copies(self, name):
        return list((self.data / "Autosave").glob(name + "_*.sv$"))


@pytest.fixture()
def own(tmp_path, servers):
    engine = Own(tmp_path / "data")
    yield engine
    if engine.proc and engine.proc.poll() is None:
        engine.kill()


def window(browser, own, seen):
    ctx = browser.new_context(viewport={"width": 1280, "height": 820})
    page = ctx.new_page()
    page.token = (own.data / "session.token").read_text(encoding="utf-8").strip()
    page.on("pageerror", lambda e: seen.append(str(e)))
    page.goto(own.url)
    page.wait_for_selector(".cv-app", timeout=60000)
    page.wait_for_function("() => document.body.classList.contains('app-ready')", timeout=20000)
    return page


def ask(page, method, path, body=None):
    """Through the page's own fetch, which carries its key."""
    return page.evaluate("async ([m, p, b, key]) => (await fetch(p, { method: m, headers: { 'Content-Type': 'application/json', 'X-FormCAD-Token': key }, body: b })).json()",
                         [method, path, None if body is None else json.dumps(body), page.token])


def draw(page, own, name, *lines, path=None):
    doc = ask(page, "POST", "/api/docs", {"name": name})
    page.locator(".cv-tab-strip", has_text=name).wait_for(timeout=10000)
    page.wait_for_function("() => document.querySelector('.cv-cmd-input')?.placeholder === 'Type a command'", timeout=15000)
    if path:
        ask(page, "POST", "/api/docs/%s/save" % doc["id"], {"path": str(path)})
    type_in(page, *lines)
    return doc["id"]


def entities(path):
    with zipfile.ZipFile(path) as zf:
        return json.loads(zf.read("document.json"))["entities"]


def test_after_a_crash_the_window_offers_the_unsaved_drawings_and_each_goes_back_to_its_place(browser, own, tmp_path):
    seen: list = []
    house = tmp_path / "House.fcad"
    own.start()
    page = window(browser, own, seen)
    draw(page, own, "House", "LINE", "0,0", "30,40", "", path=house)
    draw(page, own, "Sketchy", "CIRCLE", "5,5", "2")
    draw(page, own, "Unwanted", "CIRCLE", "1,1", "9")
    until(lambda: all(own.copies(n) for n in ("House", "Sketchy", "Unwanted")), 30, what="copies without being asked")
    own.kill()
    page.context.close()
    own.start()

    page = window(browser, own, seen)
    rows = page.locator(ROWS)
    rows.first.wait_for(timeout=15000)
    text = {r.locator(".rc-name").inner_text(): r.locator(".rc-meta").inner_text() for r in rows.all()}
    assert set(text) == {"House", "Sketchy", "Unwanted"}
    assert str(house) in text["House"] and "Never saved" in text["Sketchy"] and str(time.localtime().tm_year) in text["Sketchy"]

    page.get_by_role("button", name="Later").click()
    page.reload()
    page.wait_for_function("() => document.body.classList.contains('app-ready')", timeout=20000)
    page.wait_for_timeout(1500)
    assert page.locator(ROWS).count() == 0 and len(own.copies("*")) == 3
    page.locator(".cv-menubar .cv-menu-btn", has_text="File").first.click()
    page.locator(".cv-menu:not([hidden]) [role=menuitem]", has_text="Drawing Utilities").first.hover()
    page.locator(".cv-menu:not([hidden]) [role=menuitem]", has_text="Drawing Recovery Manager").first.click()
    rows.first.wait_for(timeout=5000)

    page.get_by_role("button", name="Discard Unwanted").click()
    page.get_by_role("button", name="Keep", exact=True).click()
    assert rows.count() == 3 and own.copies("Unwanted")
    page.get_by_role("button", name="Discard Unwanted").click()
    page.locator(".cv-scrim:not([hidden]) .cv-btn-danger").click()
    until(lambda: rows.count() == 2 and not own.copies("Unwanted"), what="one discarded")

    page.get_by_role("button", name="Open All").click()
    until(lambda: page.locator(ROWS).count() == 0, what="all opened")
    docs = {d["name"]: d for d in ask(page, "GET", "/api/docs")["docs"]}
    assert set(docs) == {"House", "Sketchy"} and all(d["dirty"] for d in docs.values())
    assert docs["House"]["path"] == str(house) and docs["Sketchy"]["untitled"]
    assert entities(house) == []
    page.locator(".cv-tab-strip [role=tab]", has_text="House").first.click()
    page.keyboard.press("Control+s")
    until(lambda: [e["end"] for e in entities(house)] == [[30.0, 40.0, 0.0]], what="saved to its old place")
    until(lambda: not own.copies("House") and own.copies("Sketchy"), what="only the saved one is settled")
    assert not seen, seen
    page.context.close()


def test_when_only_the_tab_or_the_desktop_window_dies_nothing_is_lost(browser, own):
    seen: list = []
    shell = subprocess.Popen(["sleep", "300"])
    own.start(shell.pid)
    page = window(browser, own, seen)
    draw(page, own, "Tab", "LINE", "0,0", "30,40", "")
    page.context.close()
    until(lambda: own.copies("Tab"), 20, what="the copy")
    shell.kill()
    shell.wait()
    own.proc.wait(timeout=20)
    assert [e["end"] for e in entities(own.copies("Tab")[0])] == [[30.0, 40.0, 0.0]]
    own.start()
    page = window(browser, own, seen)
    page.locator(ROWS, has_text="Tab").wait_for(timeout=15000)
    page.locator(ROWS).get_by_role("button", name="Open Tab").click()
    until(lambda: [d["name"] for d in ask(page, "GET", "/api/docs")["docs"]] == ["Tab"], what="the drawing back")
    assert not seen, seen
    page.context.close()


def test_a_file_changed_by_somebody_else_is_not_overwritten_without_asking(page, api, tmp_path):
    path = tmp_path / "Shared.fcad"
    doc = new_drawing(page, api)
    api.post("/api/docs/%s/save" % doc, {"path": str(path)})
    type_in(page, "CIRCLE", "0,0", "2")
    page.locator(".cv-tab.is-dirty").wait_for(timeout=5000)
    path.write_bytes(path.read_bytes() + b"\n")
    theirs = path.read_bytes()
    page.keyboard.press("Control+s")
    dialog = path_dialog(page)
    assert dialog.locator(".cv-dialog-title").inner_text() == "File Changed" and "Shared.fcad was changed on" in dialog.inner_text()
    dialog.get_by_role("button", name="Cancel", exact=True).click()
    dialog.wait_for(state="hidden")
    assert path.read_bytes() == theirs and api.docs()[0]["dirty"]
    page.keyboard.press("Control+s")
    path_dialog(page).get_by_role("button", name="Replace", exact=True).click()
    until(lambda: not api.docs()[0]["dirty"], what="replaced after the answer")
    assert [e["radius"] for e in entities(path)] == [2.0]
