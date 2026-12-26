import json
import re

import pytest
from conftest import open_app
from helpers import new_drawing, open_menu, path_dialog, until

ROW = ".cv-palette-row:not([hidden])"


def _search(page, words: str) -> list:
    if not page.locator(".cv-palette-input").is_visible():
        page.get_by_role("button", name="Search commands").click()
    page.locator(".cv-palette-input").fill(words)
    return page.locator(ROW + " .cv-list-name").all_inner_texts()


def _answer(page, url: str, change) -> None:
    def handle(route):
        got = route.fetch()
        body = got.json()
        change(body)
        route.fulfill(response=got, body=json.dumps(body))
    page.route(url, handle)


@pytest.fixture()
def fresh(browser, api):
    made = []

    def start(zone: str, change=lambda body: None):
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, timezone_id=zone, locale="en-US")
        ctx.add_init_script("window.__FORMCAD_WINDOW_KEY = %s;" % json.dumps(api.window))
        made.append(ctx)
        pg = ctx.new_page()
        _answer(pg, "**/api/capabilities", change)
        assert open_app(pg) == []
        return pg

    api.close_all()
    yield start
    for ctx in made:
        ctx.close()
    api.close_all()
    api.call("PUT", "/api/sysvars/MEASUREINIT", {"value": 0})


def _units(page) -> str:
    return page.locator(".cv-home-units [aria-checked=true]").inner_text()


def test_the_first_drawing_has_the_units_of_the_country_and_one_click_changes_them(fresh, api):
    page = fresh("Europe/Berlin", lambda body: body.update(newDrawings={"chosen": False, "metric": False}))
    until(lambda: page.locator(".cv-home-units [aria-checked=true]").count() == 1 and _units(page) == "Millimetres", 8, what="millimetres by country")
    page.locator(".cv-way", has_text="2D drawing").click()
    doc = until(lambda: api.docs(), 8, what="the first drawing")[0]
    assert doc["metric"] is True and api.snapshot(doc["id"])["header"]["INSUNITS"] == 4
    page.locator(".cv-brand").click()
    page.locator(".cv-home-units").get_by_role("radio", name="Inches").click()
    until(lambda: _units(page) == "Inches", 5, what="inches")
    page.locator(".cv-way", has_text="2D drawing").click()
    second = until(lambda: next((d for d in api.docs() if d["id"] != doc["id"]), None), 8, what="the second drawing")
    assert second["metric"] is False


def test_units_somebody_chose_are_left_alone(fresh, api):
    api.call("PUT", "/api/sysvars/MEASUREINIT", {"value": 0})
    page = fresh("Europe/Berlin")
    until(lambda: page.locator(".cv-home-units [aria-checked=true]").count() == 1, 8, what="the units on the start page")
    page.wait_for_timeout(300)
    assert _units(page) == "Inches"


@pytest.mark.parametrize("words, first", [
    ("undo", "Undo"), ("export ifc", "Export IFC"), ("line", "Line"), ("save as pdf", "Export to PDF"), ("dark mode", "Dark"), ("print", "Print"), ("measure distance", "Distance"),
    ("delete", "Erase"), ("manual", "Manual"), ("lost backup", "Drawing Recovery Manager"), ("crosshair size", "Crosshair size (%)"), ("OPTIONS", "Preferences"), ("3d print", "Print Preparation"),
])
def test_the_search_puts_what_people_mean_first(page, api, words, first):
    if not api.docs():
        new_drawing(page, api)
    found = _search(page, words)
    assert found[-1] == 'Search the manual for "%s"' % words
    assert found[0] == first, found


def test_a_command_that_is_not_possible_now_says_why_and_a_setting_is_opened_and_shown(page, api):
    assert _search(page, "undo")[0] == "Undo"
    page.keyboard.press("Enter")
    assert page.locator(".cv-palette-say").inner_text() == "Open or start a drawing first."
    _search(page, "crosshair size")
    page.keyboard.press("Enter")
    row = page.locator(".cv-prefs-dlg .is-looked-for")
    row.wait_for(state="visible", timeout=4000)
    page.wait_for_timeout(300)
    assert "Crosshair" in row.inner_text()
    inside = page.evaluate("() => { const r = document.querySelector('.is-looked-for').getBoundingClientRect(), p = document.querySelector('.cv-prefs-pages').getBoundingClientRect(); return r.top >= p.top && r.bottom <= p.bottom; }")
    assert inside


def test_a_building_goes_out_as_ifc_from_the_export_dialog(page, api, data_dir):
    doc = api.post("/api/docs", {"template": "bim", "name": "House"})["id"]
    api.post("/api/docs/%s/building/elements" % doc, {"kind": "wall", "storey": "L0", "start": [0, 0], "end": [5000, 0]})
    page.wait_for_function("(id) => window.formcadShell.docStore.activeId === id", arg=doc, timeout=8000)
    until(lambda: page.evaluate("() => document.querySelector('.cv-app').dataset.workspace") == "bim", 8, what="the building workspace")
    target = data_dir / "house-out.ifc"
    open_menu(page, "File").get_by_role("menuitem", name="Export...", exact=False).first.click()
    dialog = path_dialog(page)
    assert dialog.locator("input[type=text]").input_value().endswith(".ifc")
    assert re.search(r"\*\.ifc\b", dialog.locator("select option").first.inner_text())
    dialog.locator("input[type=text]").fill(str(target))
    dialog.locator("input[type=text]").press("Enter")
    text = until(lambda: target.is_file() and target.stat().st_size and target.read_text(encoding="utf-8"), 60, what="the IFC file")
    assert text.startswith("ISO-10303-21") and len(re.findall(r"=\s*IFCWALL", text)) == 1


def test_the_manual_opens_from_the_help_menu_and_finds_a_word(page, api):
    open_menu(page, "Help").get_by_role("menuitem", name="Manual", exact=True).click()
    window = page.locator(".mn-window")
    window.wait_for(state="visible", timeout=10000)
    assert window.locator(".mn-item").count() > 27
    window.locator(".mn-find").fill("contour")
    window.locator(".mn-item", has=page.locator(".mn-line:not([hidden])")).first.click()
    found = window.locator(".mn-page .is-found")
    assert "contour" in found.inner_text().lower()
    assert page.evaluate("() => { const r = document.querySelector('.is-found').getBoundingClientRect(), p = document.querySelector('.mn-page').getBoundingClientRect(); return r.top >= p.top && r.top < p.bottom; }")


def test_the_start_page_keeps_the_keyboard_from_the_drawing_behind_it(page, api):
    doc = new_drawing(page, api)
    api.post("/api/docs/%s/command" % doc, {"command": "line", "args": {"points": [[0, 0], [5, 5]]}})
    page.locator(".cv-brand").click()
    page.locator(".cv-home").wait_for(state="visible")
    for key in ("Control+z", "Control+w", "Control+a", "Delete", "l", "Enter"):
        page.keyboard.press(key)
    page.wait_for_timeout(400)
    assert [d["id"] for d in api.docs()] == [doc] and len(api.entities("line", doc)) == 1 and not api.state(doc)["active"]
    assert page.locator(".cv-cmd-input").input_value() == ""
    for _ in range(60):
        page.keyboard.press("Tab")
        place = page.evaluate("() => { const a = document.activeElement; return a === document.body || !!a.closest('.cv-home, .cv-titlebar'); }")
        assert place, page.evaluate("() => document.activeElement.outerHTML.slice(0, 200)")


def test_tab_stays_inside_an_open_dialog(page, api):
    page.keyboard.press("F1")
    page.locator(".cv-ref-filter").wait_for(state="visible")
    for key in ["Tab"] * 5 + ["Shift+Tab"] * 5:
        page.keyboard.press(key)
        assert page.evaluate("() => !!document.activeElement.closest('.cv-dialog')")


def test_the_last_session_comes_back_and_the_switch_turns_it_off(page, api, data_dir):
    paths = [str(data_dir / "Projects" / n) for n in ("session one.fcad", "session two.fcad")]
    for p in paths:
        doc = api.post("/api/docs", {"name": "x"})["id"]
        api.post("/api/docs/%s/command" % doc, {"command": "line", "args": {"points": [[0, 0], [5, 5]]}})
        api.post("/api/docs/%s/save" % doc, {"path": p})
    until(lambda: page.evaluate("() => JSON.parse(localStorage.getItem('formCAD.session') || '{}').open?.length") == 2, 8, what="the session on record")

    def again(new_engine: bool = True) -> list:
        kept = page.evaluate("() => localStorage.getItem('formCAD.session')")
        page.goto("about:blank")
        api.close_all()
        if new_engine:
            page.add_init_script("if (location.port) localStorage.setItem('formCAD.session', %s);" % json.dumps(json.dumps({**json.loads(kept), "engine": "an earlier run"})))
        open_app(page)
        page.wait_for_timeout(1200)
        return sorted(d["path"] or "" for d in api.docs())

    assert again(new_engine=False) == []
    page.evaluate("(p) => localStorage.setItem('formCAD.session', JSON.stringify({ open: p, active: p[0], engine: '' }))", paths)
    assert again() == paths
    assert page.evaluate("() => window.formcadShell.docStore.current().path") == paths[0]
    assert page.locator(".cv-home").is_hidden()
    page.evaluate("() => { const p = JSON.parse(localStorage.getItem('formCAD.prefs') || '{}'); localStorage.setItem('formCAD.prefs', JSON.stringify({ ...p, restoreSession: false, recentFileCount: 1 })); }")
    assert again() == []
    until(lambda: page.locator("[data-slot=start] .cv-hf-item").count() == 1, 5, what="one recent file as set")


def test_a_failed_kernel_download_says_so_and_offers_another_try(fresh, api):
    page = fresh("UTC", lambda body: body["kernel"].update(available=False, version=None, newer=""))
    why = "The kernel could not be installed (the server answered 404). Nothing was installed."
    page.route("**/api/kernel/install", lambda r: r.fulfill(json={"available": False, "version": None, "installing": False, "progress": 0, "message": why}))
    new_drawing(page, api)
    page.locator(".cv-st-kernel").click()
    toast = page.locator(".cv-toast.is-error", has_text="404")
    toast.wait_for(state="visible", timeout=5000)
    assert toast.get_by_role("button", name="Try again").count() == 1
    assert page.locator(".cv-st-kernel-text").inner_text() == "Kernel not installed: try again"
    page.context.set_offline(True)
    page.locator(".cv-st-kernel").click()
    page.locator(".cv-toast.is-error", has_text="offline").wait_for(state="visible", timeout=5000)
    page.context.set_offline(False)
