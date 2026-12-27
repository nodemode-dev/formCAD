import json
import signal

import pytest

from helpers import type_in, until
from test_recovery import ROWS, Own, ask, draw, window

SHOWN = ".ll-box.is-shown"
WATCH = """() => { window.__seen = []; const b = document.querySelector('.ll-box');
  new MutationObserver(() => { const on = b.classList.contains('is-shown'); if (window.__seen.at(-1) !== on) window.__seen.push(on); }).observe(b, { attributes: true, attributeFilter: ['class'] }); }"""


@pytest.fixture()
def own(tmp_path, servers):
    engine = Own(tmp_path / "data")
    yield engine
    if engine.proc and engine.proc.poll() is None:
        engine.proc.send_signal(signal.SIGCONT)
        engine.kill()


def test_a_page_whose_engine_died_says_so_refuses_changes_keeps_the_typing_and_goes_on_with_the_next_engine(browser, own, tmp_path):
    seen: list = []
    own.start()
    page = window(browser, own, seen)
    draw(page, own, "Plan", "LINE", "0,0", "30,40", "", path=tmp_path / "Plan.fcad")
    clean = ask(page, "POST", "/api/docs", {"name": "Clean"})
    ask(page, "POST", "/api/docs/%s/save" % clean["id"], {"path": str(tmp_path / "Clean.fcad")})
    until(lambda: own.copies("Plan"), 30, what="the copy")
    line = page.locator(".cv-cmd-input")
    line.fill("CIRC")
    page.evaluate(WATCH)
    asked: list = []
    page.on("request", lambda r: asked.append(r.method + " " + r.url))
    own.kill()
    page.locator(SHOWN).wait_for(timeout=3000)
    assert "stopped" in page.locator(SHOWN).inner_text() and not page.locator(SHOWN + " button").is_visible(), "a reload while no engine runs leaves an empty page"
    asked.clear()
    page.locator(".cv-canvas-host").first.click(position={"x": 200, "y": 200}, force=True)
    line.press("Enter")
    page.keyboard.press("Control+s")
    assert line.input_value() == "CIRC" and page.evaluate("document.activeElement.className").startswith("cv-cmd-input")
    page.keyboard.type("LE")
    assert line.input_value() == "CIRCLE"
    page.wait_for_timeout(6000)
    assert not [a for a in asked if not a.startswith("GET")] and len(asked) <= 6, asked
    assert page.locator(SHOWN).count() == 1 and page.evaluate("window.__seen") == [True]

    own.start()
    page.locator(ROWS).first.wait_for(timeout=8000)
    assert page.locator(SHOWN).count() == 0 and page.evaluate("window.__seen") == [True, False]
    until(lambda: page.locator(".cv-tab-strip", has_text="Clean").count() == 1, 5, what="the saved drawing opened again")
    assert page.get_by_text("You were typing: CIRCLE").count() == 1
    page.locator(ROWS + " [data-act='open']").first.click()
    page.locator(".cv-tab-strip", has_text="Plan").wait_for(timeout=8000)
    page.token = (own.data / "session.token").read_text(encoding="utf-8").strip()
    page.wait_for_function("() => document.querySelector('.cv-cmd-input')?.placeholder === 'Type a command'", timeout=15000)
    type_in(page, "CIRCLE", "5,5", "2")
    active = ask(page, "GET", "/api/docs")["active"]
    until(lambda: sorted(e["kind"] for e in ask(page, "GET", "/api/docs/%s/snapshot" % active)["entities"]) == ["circle", "line"], 8, what="work going on")
    assert not seen, seen


def test_a_connection_that_breaks_for_a_moment_shows_nothing_and_keeps_the_drawing(browser, own):
    own.start()
    page = window(browser, own, [])
    doc = draw(page, own, "Plan", "LINE", "0,0", "30,40", "")
    page.evaluate(WATCH)
    own.proc.send_signal(signal.SIGSTOP)
    page.wait_for_timeout(1500)
    own.proc.send_signal(signal.SIGCONT)
    page.wait_for_timeout(1500)
    assert page.evaluate("window.__seen") == [] and ask(page, "GET", "/api/docs")["active"] == doc


def test_the_desktop_window_keeps_the_notice_and_never_asks_for_a_key(browser, own, tmp_path):
    """The shell hands its key to the page and starts the app anew itself; another engine at the same place must not get this page."""
    own.start()
    page = window(browser, own, [])
    draw(page, own, "Plan", "LINE", "0,0", "30,40", "")
    asked: list = []
    page.on("request", lambda r: asked.append(r.method + " " + r.url.split("/", 3)[3]))
    page.context.route("**/api/window/key", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps({"claimed": False, "secondClaim": False, "packaged": True, "held": False})))
    own.kill()
    page.locator(SHOWN).wait_for(timeout=3000)
    own.start()
    page.wait_for_timeout(4000)
    assert page.locator(SHOWN).count() == 1
    assert not [a for a in asked if a.startswith("POST")]


def test_changes_that_no_copy_holds_are_named_as_lost_and_the_saved_file_opens_again(browser, own, tmp_path):
    own.start()
    page = window(browser, own, [])
    draw(page, own, "Plan", "LINE", "0,0", "30,40", "", path=tmp_path / "Plan.fcad")
    active = ask(page, "GET", "/api/docs")["active"]
    ask(page, "POST", "/api/docs/%s/save" % active, {"path": str(tmp_path / "Plan.fcad")})
    until(lambda: not own.copies("Plan"), 10, what="no copy left of saved work")
    type_in(page, "CIRCLE", "5,5", "2")
    page.wait_for_function("() => window.formcadShell.docStore.docs[0].dirty", timeout=4000, polling=20)
    own.kill()
    assert not own.copies("Plan"), "the copy came first, so this run shows nothing"
    page.locator(SHOWN).wait_for(timeout=3000)
    own.start()
    page.get_by_text("The last changes in Plan are lost").wait_for(timeout=20000)
    assert page.locator(ROWS).count() == 0 and page.get_by_text("Open the recovered copy").count() == 0
    page.locator(".cv-tab-strip", has_text="Plan").wait_for(timeout=8000)
    page.token = (own.data / "session.token").read_text(encoding="utf-8").strip()
    active = ask(page, "GET", "/api/docs")["active"]
    assert [e["kind"] for e in ask(page, "GET", "/api/docs/%s/snapshot" % active)["entities"]] == ["line"]
