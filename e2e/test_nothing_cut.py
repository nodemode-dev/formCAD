import json

import pytest
from helpers import open_menu, path_dialog, until
from test_first_start import _speak

CUT = """(sel) => { const bad = [];
  for (const row of document.querySelectorAll(sel)) {
    const w = row.getBoundingClientRect();
    if (!w.width || !w.height) continue;
    for (const b of row.querySelectorAll('button, select, input, output')) {
      const e = b.getBoundingClientRect();
      if (!e.width || getComputedStyle(b).visibility === 'hidden') continue;
      if (e.right > w.right + 1 || e.left < w.left - 1 || b.scrollWidth > b.clientWidth + 2 && b.matches('.bim-tab, .bim-btn')) bad.push((b.title || b.textContent || b.className).trim().slice(0, 40));
    }
  }
  return bad; }"""
NAMES = "(sel) => [...document.querySelectorAll(sel)].filter((b) => b.offsetWidth && !b.hidden).map((b) => b.title || b.textContent.trim())"
WIDTHS = (1440, 1280, 1024)


def _open(page, api, template: str) -> str:
    doc = api.post("/api/docs", {"template": template, "name": "Rows"})["id"]
    page.wait_for_function("(id) => window.formcadShell.docStore.activeId === id", arg=doc, timeout=8000)
    page.locator(".bim-root .bim-tabs").wait_for(state="attached", timeout=10000)
    page.wait_for_timeout(500)
    return doc


def _pdf(path) -> str:
    from pypdf import PdfWriter

    w = PdfWriter()
    w.add_blank_page(width=842, height=595)
    w.write(str(path))
    return str(path)


def _all_seen(page, rows: str, inside: str) -> set:
    """Everything a person can reach: in the row, and in the panel under its last button."""
    seen = set(page.evaluate(NAMES, "%s %s" % (rows, inside)))
    for more in page.locator("%s .row-more:visible" % rows).all():
        more.click()
        seen |= set(page.evaluate(NAMES, ".row-more-panel:not([hidden]) %s" % inside))
        page.keyboard.press("Escape")
    return seen


@pytest.mark.parametrize("lang", ["en", "de", "ar"])
def test_the_rows_of_a_review_and_a_building_are_whole_at_every_width(page, api, tmp_path, lang):
    _speak(page, api, lang)
    page.set_viewport_size({"width": 1920, "height": 860})
    doc = _open(page, api, "review")
    api.post("/api/docs/%s/review/sets" % doc, {"path": _pdf(tmp_path / "a.pdf")})
    page.locator(".rvw-bar").first.wait_for(state="visible", timeout=10000)
    until(lambda: page.locator(".rvw-bar .rvw-ink").count() > 3, 8, what="the review rows")
    page.wait_for_timeout(600)
    whole = _all_seen(page, ".rvw-bar", ".rvw-btn")
    assert len(whole) > 25
    for width in WIDTHS:
        page.set_viewport_size({"width": width, "height": 860})
        page.wait_for_timeout(300)
        assert page.evaluate(CUT, ".rvw-bar, .bim-head") == [], (lang, width)
        assert whole - _all_seen(page, ".rvw-bar", ".rvw-btn") == set(), (lang, width)
    page.set_viewport_size({"width": 1920, "height": 860})
    _open(page, api, "bim")
    tabs = _all_seen(page, ".bim-head", ".bim-tab")
    for width in WIDTHS:
        page.set_viewport_size({"width": width, "height": 860})
        page.wait_for_timeout(300)
        assert page.evaluate(CUT, ".bim-modelbar, .bim-head, .bim-plan-bar") == [], (lang, width)
        assert tabs - _all_seen(page, ".bim-head", ".bim-tab") == set(), (lang, width)
        assert page.locator(".bim-modelbar .bim-tool:visible").count() >= 1 and page.locator(".bim-modelbar [data-a=all]").is_visible()
        assert page.locator(".bim-tool[data-tool=wall]").is_visible()


def test_a_tool_in_the_panel_of_a_row_works_and_the_tool_in_hand_stays_in_sight(page, api, tmp_path):
    page.set_viewport_size({"width": 1024, "height": 860})
    doc = _open(page, api, "review")
    api.post("/api/docs/%s/review/sets" % doc, {"path": _pdf(tmp_path / "a.pdf")})
    more = page.locator(".rvw-tools .row-more")
    more.wait_for(state="visible", timeout=10000)
    page.wait_for_timeout(600)
    more.click()
    last = page.locator(".row-more-panel:visible .rvw-btn[data-tool^='mark:']").last
    tool = last.get_attribute("data-tool")
    last.click()
    mine = page.locator(".rvw-tools [data-tool='%s']" % tool)
    until(lambda: mine.is_visible() and "is-on" in mine.get_attribute("class"), 4, what="the chosen tool in the row")
    assert page.locator(".row-more-panel:visible").count() == 0
    assert page.evaluate(CUT, ".rvw-bar") == []
    page.locator(".rvw-bar:not(.rvw-tools) .row-more").click()
    panel = page.locator(".row-more-panel:visible")
    panel.locator(".rvw-opt .cv-dd-btn, .rvw-opt select").first.wait_for(state="visible")


def test_a_file_that_is_there_is_replaced_only_after_a_yes_and_a_bare_name_lies_beside_the_drawing(page, api, tmp_path):
    doc = api.post("/api/docs", {"name": "Plate"})["id"]
    api.post("/api/docs/%s/command" % doc, {"command": "line", "args": {"points": [[0, 0], [50, 50]]}})
    api.post("/api/docs/%s/save" % doc, {"path": str(tmp_path / "Plate.fcad")})
    page.wait_for_function("(p) => window.formcadShell.docStore.current()?.path === p", arg=str(tmp_path / "Plate.fcad"), timeout=8000)
    foreign = tmp_path / "Plate.dxf"
    foreign.write_text("somebody else's work")

    def export(name=None):
        open_menu(page, "File").get_by_role("menuitem", name="Export...", exact=True).click()
        box = path_dialog(page).get_by_label("File path")
        assert box.input_value() == str(foreign)
        if name:
            box.fill(name)
        box.press("Enter")

    export()
    ask = page.get_by_role("dialog", name="Replace the file?")
    ask.wait_for(timeout=5000)
    assert str(foreign) in ask.inner_text()
    ask.get_by_role("button", name="Cancel").click()
    box = page.get_by_role("dialog", name="Export").get_by_label("File path")
    box.wait_for(timeout=5000)
    page.keyboard.press("Escape")
    page.wait_for_timeout(400)
    assert foreign.read_text() == "somebody else's work"
    export("beside.dxf")
    until(lambda: (tmp_path / "beside.dxf").is_file(), 15, what="the file beside the drawing")
    export()
    page.get_by_role("dialog", name="Replace the file?").get_by_role("button", name="Replace").click()
    until(lambda: "somebody" not in foreign.read_text(), 15, what="the replaced file")


def test_a_drawing_without_a_file_goes_to_the_projects_folder(page, api, data_dir):
    api.post("/api/docs", {"name": "Loose"})
    page.wait_for_function("() => window.formcadShell.docStore.current()?.name === 'Loose'", timeout=8000)
    page.keyboard.press("Control+Shift+s")
    assert path_dialog(page).get_by_label("File path").input_value() == str(data_dir / "Projects" / "Loose.fcad")


@pytest.mark.parametrize("template, unit", [("drawing-mm-a3", "mm"), ("drawing-inch-ansi-b", "in")])
def test_the_status_bar_shows_the_unit_of_the_drawing(page, api, template, unit):
    doc = api.post("/api/docs", {"template": template, "name": "U"})["id"]
    page.wait_for_function("(id) => window.formcadShell.docStore.activeId === id", arg=doc, timeout=8000)
    for width in (1440, 1024):
        page.set_viewport_size({"width": width, "height": 860})
        until(lambda: page.locator(".cv-st-units").is_visible() and page.locator(".cv-st-units").inner_text() == unit, 5, what="the unit")
        box = page.locator(".cv-st-units").bounding_box()
        assert box["x"] + box["width"] < width


def test_a_project_without_steel_types_draws_the_profile_that_the_panel_shows(page, api):
    doc = _open(page, api, "bim")
    page.locator(".bim-tabs .bim-tab[data-area=steel]").click()
    shown = page.locator('.cv-group[data-panel="bimsteel"] .cv-field:visible', has=page.locator("span", has_text="Profile")).locator("select").first
    until(lambda: shown.locator("option").count() > 500, 10, what="the section table")
    page.evaluate("() => window.formcadShell.commands.run('tr-column')")
    page.wait_for_timeout(500)
    name = shown.input_value()
    assert name and page.locator(".bim-opts input[list=bim-profiles]").input_value() == name
    box = page.locator(".cv-stage").bounding_box()
    page.mouse.click(box["x"] + box["width"] * 0.75, box["y"] + box["height"] * 0.6)
    made = until(lambda: api.snapshot(doc)["header"].get("BUILDING", {}).get("elements"), 8, what="the column")
    column = next(iter(made.values()))
    assert column["kind"] == "column" and column["profile"]["name"] == name, json.dumps(column)[:300]


def test_german_and_arabic_show_no_english_where_the_check_found_some(page, api):
    for lang, section, item in (("de", "Schnitt an Ebene", "Position"), ("ar", "مقطع عند مستوى", "البند")):
        _speak(page, api, lang)
        _open(page, api, "takeoff")
        assert page.locator('.cv-group[data-panel="bimtakeoff"] input').evaluate_all("(n, v) => n.some((x) => x.value === v)", item)
        assert page.evaluate("async () => (await Promise.resolve(window.formcadShell.commands.all().find((c) => c.id === 'v3-section'))).label") == "Section at Plane"
        page.evaluate("() => window.formcadShell.commands.run('command-palette')")
        page.locator(".cv-palette-input").fill(section)
        until(lambda: section in page.locator(".cv-palette-list").inner_text(), 5, what="the translated name")
        page.keyboard.press("Escape")
