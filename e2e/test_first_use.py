import io

from PIL import Image, ImageChops

from helpers import new_drawing, type_in, until

SET = ".cv-ts:not([hidden])"
NAMELESS = """
() => {
  const seen = (e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(e).visibility !== 'hidden' && !e.closest('[hidden], [aria-hidden=true]'); };
  const name = (e) => [e.getAttribute('aria-label'), e.title, e.textContent, e.placeholder, ...Array.from(e.labels || [], (l) => l.textContent)].some((t) => t && t.trim());
  return Array.from(document.querySelectorAll('button, select, textarea, input:not([type=hidden])')).filter((e) => seen(e) && !name(e)).map((e) => e.className);
}
"""


def _workspace(page) -> str:
    return page.locator(".cv-dd-btn.cv-tt-select .cv-dd-label").inner_text()


def _tab(page, name: str):
    return page.locator(".cv-tab", has_text=name)


def test_the_named_tools_of_a_new_user_start_their_command_and_every_control_on_screen_has_a_name(page, api):
    new_drawing(page, api)
    page.locator(SET + " .cv-ts-tool", has_text="Circle").click()
    until(lambda: "circle" in str(api.state().get("command", "")).lower(), 5, what="the circle command")
    page.keyboard.press("Escape")
    assert not page.locator(".cv-rail").is_visible()
    assert page.evaluate(NAMELESS) == []


def test_the_workspace_follows_the_document_unless_it_is_locked(page, api):
    new_drawing(page, api)
    api.post("/api/docs", {"template": "assembly", "name": "Vise"})
    until(lambda: _workspace(page) == "Assembly", 5, what="the assembly workspace")
    _tab(page, "Drawing").click()
    until(lambda: _workspace(page) == "Drafting", 5, what="the drafting workspace")
    page.get_by_role("button", name="Keep this workspace for every document").click()
    _tab(page, "Vise").click()
    page.wait_for_timeout(400)
    assert _workspace(page) == "Drafting"


def _panels(page) -> list:
    return page.evaluate("() => Array.from(document.querySelectorAll('.cv-dock-column > .cv-group')).filter((e) => e.offsetHeight > 0).map((e) => e.dataset.panel)")


def test_the_side_panels_fit_the_document_and_an_empty_building_takes_a_first_wall_of_real_size(page, api):
    new_drawing(page, api)
    until(lambda: _panels(page) == ["properties", "layers"], 5, what="the drafting panels")
    api.post("/api/docs", {"template": "bim", "name": "House"})
    until(lambda: _panels(page)[:1] == ["bimbuild"], 8, what="the building model panel on top")
    hint = page.locator(".bim-start")
    until(lambda: hint.is_visible() and "first wall" in hint.inner_text(), 8, what="the line on the first wall")
    page.locator("[data-tool=p16-draw-wall]").click()
    for x, y in ((400, 600), (700, 560)):
        page.mouse.move(x, y, steps=3)
        page.mouse.click(x, y)
    walls = lambda: [e for e in api.get(f"/api/docs/{api.active()}/building")["elements"] if e["kind"] == "wall"]
    until(lambda: len(walls()) == 1, 8, what="the wall")
    assert 1.0 < walls()[0]["length_m"] < 30.0
    until(lambda: "first wall" not in hint.inner_text(), 5, what="the line on the first wall to go")


def test_a_guided_session_goes_on_only_when_the_document_has_the_step_and_can_be_left(page, api):
    page.locator("[data-cmd=guide-plan]").click()
    title = page.locator(".cv-guide-title")
    until(lambda: title.is_visible() and title.inner_text().startswith("Draw the outside"), 8, what="the first step")
    page.wait_for_function("() => { const i = document.querySelector('.cv-cmd-input'); return i && i.placeholder === 'Type a command'; }", timeout=15000)
    type_in(page, "LINE", "0,0", "100,0", "")
    assert title.inner_text().startswith("Draw the outside")
    type_in(page, "RECTANG", "0,0", "6000,4000")
    until(lambda: title.inner_text().startswith("Give the walls"), 5, what="the second step")
    page.get_by_role("button", name="Leave this session").click()
    assert not page.locator(".cv-guide").is_visible()
    assert len(api.docs()) == 1


def test_a_large_drawing_looks_the_same_after_a_pan_as_when_it_is_drawn_afresh(page, api, tmp_path):
    path = tmp_path / "many.dxf"
    rows = ["0\nSECTION\n2\nENTITIES"]
    for i in range(3000):
        x, y = (i * 37) % 1000, (i * 91) % 600
        rows.append("0\nLINE\n8\n0\n10\n%d\n20\n%d\n11\n%d\n21\n%d" % (x, y, x + 40 - i % 80, y + i % 50))
    path.write_text("\n".join(rows + ["0\nENDSEC\n0\nEOF\n"]))
    api.post("/api/docs/open", {"path": str(path)})
    page.wait_for_function("() => window.formcadCanvas && window.formcadCanvas.stats().items === 3000", timeout=15000)
    page.wait_for_timeout(300)
    box = page.locator(".cv-canvas-scene").bounding_box()
    x, y = box["x"] + 300, box["y"] + 200

    def shot() -> Image.Image:
        page.mouse.move(1300, 886)
        page.wait_for_timeout(300)
        return Image.open(io.BytesIO(page.screenshot(clip={"x": x, "y": y, "width": 400, "height": 250}))).convert("L")

    before = shot()
    page.mouse.move(x, y)
    page.mouse.down(button="middle")
    for i in range(12):
        page.mouse.move(x + 9 * i, y + 4 * i)
        page.wait_for_timeout(20)
    page.mouse.up(button="middle")
    panned = shot()
    page.set_viewport_size({"width": 1440, "height": 901})
    page.set_viewport_size({"width": 1440, "height": 900})
    fresh = shot()
    lit = sum(fresh.histogram()[100:])
    assert lit > 2000
    assert sum(ImageChops.difference(before, fresh).histogram()[60:]) > lit * 0.5
    assert sum(ImageChops.difference(panned, fresh).histogram()[60:]) < lit * 0.01


def test_a_second_browser_is_told_where_the_app_is_open_and_shows_nothing_that_cannot_work(page, browser):
    other = browser.new_context()
    second = other.new_page()
    second.goto(page.url)
    said = second.locator(".cv-locked")
    until(lambda: said.is_visible() and "open in another browser" in said.inner_text(), 10, what="the page that says where FormCAD is open")
    assert second.locator(".cv-app").count() == 0
    other.close()
    assert page.get_by_text("Start a drawing or open a model").is_visible()
