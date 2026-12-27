import json
import re

import pytest
from conftest import open_app
from helpers import ONLINE, new_drawing, open_menu, path_dialog, until

TRADE = ("New Civil Site", "Ground", "Land", "New Steel Structure", "Shop and Site")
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


CUT = """(r) => { const w = r.getBoundingClientRect(); const out = [];
  for (const b of r.querySelectorAll('button')) { const e = b.getBoundingClientRect(); if (!b.hidden && e.width && (e.right > w.right + 1 || e.left < w.left - 1)) out.push(b.textContent); }
  return out; }"""


def _speak(page, api, lang: str) -> None:
    api.close_all()
    page.evaluate("(l) => { const p = JSON.parse(localStorage.getItem('formCAD.prefs') || '{}'); localStorage.setItem('formCAD.prefs', JSON.stringify({ ...p, languageAuto: false, language: l })); }", lang)
    page.reload()
    page.wait_for_function("(l) => !!window.formcadShell && document.documentElement.lang === l", arg=lang, timeout=20000)


@pytest.fixture()
def fresh(browser, api):
    made = []

    def start(zone: str, change=lambda body: None, quiet: bool = False):
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, timezone_id=zone, locale="en-US")
        ctx.add_init_script("window.__FORMCAD_WINDOW_KEY = %s;" % json.dumps(api.window))
        made.append(ctx)
        pg = ctx.new_page()
        _answer(pg, "**/api/capabilities", change)
        if quiet:
            pg.route_web_socket("**/api/events*", lambda ws: None)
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


MEANT = [
    ("undo", "Undo"), ("export ifc", "Export IFC"), ("line", "Line"), ("save as pdf", "Export to PDF"), ("dark mode", "Dark"), ("print", "Print"), ("measure distance", "Distance"),
    ("delete", "Erase"), ("manual", "Manual"), ("lost backup", "Drawing Recovery Manager"), ("crosshair size", "Crosshair size (%)"), ("OPTIONS", "Preferences"), ("3d print", "3D printing"), ("cut and fill", None), ("estimate", "Takeoff from a PDF"), ("parcel", None), ("shop drawing", None), ("rounded corner", "Fillet"), ("bevel", "Chamfer"), ("smart dimension", "Sketch Dimension"),
]


def test_the_search_puts_what_people_mean_first(page, api):
    new_drawing(page, api)
    for words, first in MEANT:
        found = _search(page, words)
        assert found[-1] == 'Search the manual for "%s"' % words
        assert found[0] == first if first else found[0] in TRADE, (words, found)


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
    page = fresh("UTC", lambda body: body["kernel"].update(available=False, version=None, newer=""), quiet=True)
    why = "The kernel could not be installed (the server answered 404). Nothing was installed."
    page.route("**/api/kernel/install", lambda r: r.fulfill(json={"available": False, "version": None, "installing": False, "progress": 0, "message": why}))
    page.evaluate(ONLINE)
    new_drawing(page, api)
    page.locator(".cv-st-kernel").click()
    page.locator(".cv-dialog:visible").get_by_role("button", name="Download", exact=True).click()
    toast = page.locator(".cv-toast.is-error", has_text="404")
    toast.wait_for(state="visible", timeout=5000)
    assert toast.get_by_role("button", name="Try again").count() == 1
    assert page.locator(".cv-st-kernel-text").inner_text() == "Kernel not installed: try again"
    page.evaluate("() => { delete navigator.onLine; }")
    page.context.set_offline(True)
    page.locator(".cv-st-kernel").click()
    page.locator(".cv-toast.is-error", has_text="offline").wait_for(state="visible", timeout=5000)
    page.context.set_offline(False)


@pytest.mark.parametrize("area, template", [("review", "review"), ("takeoff", "takeoff"), ("site", "civil"), ("steel", "steel")])
def test_the_tools_of_a_trade_fold_into_their_groups_instead_of_being_cut(page, api, area, template):
    bar = page.locator(".tr-ts:not([hidden])")
    for lang in ("de", "en"):
        _speak(page, api, lang)
        doc = api.post("/api/docs", {"template": template, "name": "Trade"})["id"]
        page.wait_for_function("(id) => window.formcadShell.docStore.activeId === id", arg=doc, timeout=8000)
        bar.wait_for(state="visible", timeout=10000)
        for width in (1440, 1280, 1024):
            page.set_viewport_size({"width": width, "height": 800})
            page.wait_for_timeout(200)
            cut = bar.evaluate(CUT)
            assert cut == [], (lang, width, cut)
            assert bar.evaluate("(r) => [...r.querySelectorAll('.cv-ts-group')].every((g) => g.querySelector('.cv-ts-tool:not([hidden])'))")
    group = bar.locator(".cv-ts-group").nth(1 if area != "takeoff" else 2)
    names = group.locator(".cv-ts-tool .cv-ts-label").evaluate_all("(n) => n.map((x) => x.textContent)")
    group.locator(".cv-ts-head").click()
    menu = page.locator(".cv-menu[role=menu]:not([hidden]), .cv-ctx:not([hidden])").first
    menu.wait_for(state="visible", timeout=4000)
    listed = menu.inner_text()
    assert [n for n in names if n not in listed] == []
    page.keyboard.press("Escape")


def test_the_status_bar_ends_an_install_even_when_no_message_comes(fresh, api):
    page = fresh("UTC", lambda body: body["kernel"].update(available=False, version=None, newer=""), quiet=True)
    page.route("**/api/kernel/install", lambda r: r.fulfill(json={"available": False, "version": None, "installing": True, "progress": 0.92, "message": "Checking every file."}))
    page.route("**/api/kernel/status", lambda r: r.fulfill(json={"available": True, "version": "8.0.1", "installing": False, "progress": 1, "message": "Kernel installed.", "newer": ""}))
    page.locator(".cv-home").wait_for(state="visible")
    page.evaluate(ONLINE)
    new_drawing(page, api)
    page.locator(".cv-st-kernel").click()
    page.locator(".cv-dialog:visible").get_by_role("button", name="Download", exact=True).click()
    until(lambda: page.locator(".cv-st-kernel-text").inner_text() == "Kernel 8.0.1", 8, what="the installed kernel in the status bar")
    assert page.locator(".cv-toast.is-error").count() == 0


def test_the_language_row_is_shown_when_it_is_asked_for_and_dialogs_have_a_name(page, api):
    open_menu(page, "Edit").get_by_role("menuitem", name="Interface Language").click()
    row = page.locator(".cv-prefs-dlg .is-looked-for")
    row.wait_for(state="visible", timeout=4000)
    box = row.bounding_box()
    assert "Interface language" in row.inner_text() and 0 < box["y"] < 860
    assert page.get_by_role("dialog", name="Preferences").count() == 1


def test_numbers_keep_their_order_in_arabic_and_an_error_can_be_read_in_the_light_theme(page, api):
    _speak(page, api, "ar")
    page.evaluate("() => { window.formcadShell.commands.run('theme-light'); }")
    page.wait_for_function("() => document.documentElement.dir === 'rtl'", timeout=8000)
    where = page.evaluate("""() => { const p = document.createElement('p'); p.innerHTML = '<output>6000, 0</output>'; document.querySelector('.cv-dock').append(p); const n = p.firstChild.firstChild;
      const x = (a, b) => { const r = document.createRange(); r.setStart(n, a); r.setEnd(n, b); return r.getBoundingClientRect().left; }; const out = [x(0, 1), x(6, 7)]; p.remove(); return out; }""")
    assert where[0] < where[1]
    assert page.evaluate("() => { const i = document.createElement('input'); document.querySelector('.cv-dock').append(i); const v = getComputedStyle(i).unicodeBidi; i.remove(); return v; }") == "plaintext"
    ratio = page.evaluate("""() => { const n = document.createElement('div'); n.className = 'cv-toast is-error'; n.textContent = 'x'; document.getElementById('toast-root').append(n); const s = getComputedStyle(n);
      const c = document.createElement('canvas').getContext('2d'); const light = (v) => { c.fillStyle = v; c.fillRect(0, 0, 1, 1); return [...c.getImageData(0, 0, 1, 1).data].slice(0, 3).map((x) => x / 255).map((x) => x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4).reduce((a, x, i) => a + x * [0.2126, 0.7152, 0.0722][i], 0); };
      const a = light(s.color), b = light(s.backgroundColor); n.remove(); return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05); }""")
    assert ratio >= 4.5
