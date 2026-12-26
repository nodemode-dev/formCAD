import base64
import json
import zipfile

import pytest

from conftest import READY, throttle
from helpers import ONLINE, until

DROP = """([name, data]) => {
  const files = new DataTransfer();
  files.items.add(new File([Uint8Array.from(atob(data), (c) => c.charCodeAt(0))], name));
  for (const type of ['dragenter', 'dragover', 'drop']) document.querySelector('.cv-stage').dispatchEvent(new DragEvent(type, { dataTransfer: files, bubbles: true, cancelable: true }));
}"""
SHEET = "() => { const i = document.querySelector('.bim-page-img'); return !!i && !i.classList.contains('is-off') && i.naturalWidth > 100 && i.getBoundingClientRect().width > 300; }"
SHIFTS = "window.__shifts = []; new PerformanceObserver((l) => { for (const e of l.getEntries()) window.__shifts.push(e.value); }).observe({ type: 'layout-shift', buffered: true });"


def _type_path(page, path) -> None:
    box = page.locator('.cv-scrim:not([hidden]) input[aria-label="File path"]')
    box.wait_for(state="visible", timeout=5000)
    box.fill(str(path))
    box.press("Enter")


def _tool(page, name: str):
    return page.locator(".tr-ts:not([hidden]) [data-tool=%s]" % name)


def _panels(page) -> list:
    return page.evaluate("() => Array.from(document.querySelectorAll('.cv-dock-column > .cv-group')).filter((e) => e.offsetHeight > 0).map((e) => e.dataset.panel)")


def test_review_opens_a_pdf_with_the_markup_tools_and_a_dropped_one_joins_it(page, api, fixtures):
    pdf = fixtures / "plot" / "mechanism-drawing.pdf"
    page.locator(".cv-way", has_text="Review a PDF").click()
    page.locator(".cv-scrim:not([hidden]) .cv-dialog").wait_for(state="visible", timeout=5000)
    page.keyboard.press("Escape")
    page.wait_for_timeout(200)
    assert api.docs() == [] and page.locator(".cv-home").is_visible()
    page.locator(".cv-way", has_text="Review a PDF").click()
    _type_path(page, pdf)
    page.wait_for_function(SHEET, timeout=20000)
    assert [d["name"] for d in api.docs()] == ["mechanism-drawing"] and _panels(page)[0] == "bimreview"
    review = lambda: api.get("/api/docs/%s/review" % api.active())
    sheet = page.locator(".bim-page-svg").bounding_box()
    until(lambda: _tool(page, "tr-cloud").get_attribute("aria-disabled") != "true", 5, what="the markup tools")
    _tool(page, "tr-cloud").click()
    page.mouse.click(sheet["x"] + 100, sheet["y"] + 200)
    page.mouse.click(sheet["x"] + 300, sheet["y"] + 280)
    until(lambda: [m["kind"] for m in review()["marks"]] == ["cloud"], 8, what="the cloud")
    _tool(page, "tr-text").click()
    page.mouse.click(sheet["x"] + 0.7 * sheet["width"], sheet["y"] + 0.8 * sheet["height"])
    page.locator(".rvw-typer").wait_for()
    page.keyboard.type("Check this")
    page.keyboard.press("Enter")
    until(lambda: [m["text"] for m in review()["marks"]] == ["", "Check this"], 8, what="the text")
    page.evaluate(DROP, ["A-102.pdf", base64.b64encode((fixtures / "plot" / "sheet-layout1.pdf").read_bytes()).decode()])
    until(lambda: [s["name"] for s in review()["sets"]] == ["mechanism-drawing", "A-102"], 10, what="the second set")
    assert len(api.docs()) == 1


def test_a_pdf_dropped_on_the_start_page_opens_for_review_and_takeoff_measures_it(page, api, fixtures):
    page.evaluate(DROP, ["A-101.pdf", base64.b64encode((fixtures / "plot" / "mechanism-drawing.pdf").read_bytes()).decode()])
    page.wait_for_function(SHEET, timeout=20000)
    doc = api.active()
    assert api.get("/api/docs/%s/bim" % doc)["area"] == "review"
    _tool(page, "tr-to-takeoff").click()
    _tool(page, "tr-scale").click()
    ratio = page.locator(".tr-pop:not([hidden]) [data-f=ratio] input")
    ratio.fill("50")
    ratio.press("Enter")
    page_of = lambda: api.get("/api/docs/%s/review" % doc)["sets"][0]["pages"][0]
    until(lambda: page_of().get("scale") == 50, 8, what="the scale")
    sheet = page.locator(".bim-page-svg").bounding_box()
    _tool(page, "tr-length").click()
    page.mouse.click(sheet["x"] + 0.7 * sheet["width"], sheet["y"] + 0.70 * sheet["height"])
    page.mouse.click(sheet["x"] + 0.9 * sheet["width"], sheet["y"] + 0.70 * sheet["height"])
    page.keyboard.press("Enter")
    items = until(lambda: api.get("/api/docs/%s/review" % doc)["takeoff"]["items"], 8, what="the length")
    assert items[0]["quantity"] == pytest.approx(0.2 * page_of()["w"] * 50 / 1000.0, rel=0.03)
    _tool(page, "tr-scale").click()
    known = page.locator(".tr-pop:not([hidden]) [data-f=known]")
    known.locator("select").select_option("m")
    known.locator("input").fill("5")
    known.locator("input").press("Enter")
    page.mouse.click(sheet["x"] + 0.5 * sheet["width"], sheet["y"] + 0.70 * sheet["height"])
    page.mouse.click(sheet["x"] + 0.9 * sheet["width"], sheet["y"] + 0.70 * sheet["height"])
    until(lambda: page_of().get("scale") != 50, 8, what="the scale from a known length")
    assert page_of()["scale"] == pytest.approx(5000 / (0.4 * page_of()["w"]), rel=0.03)


def test_civil_offers_the_ground_first_and_reads_points_in_feet(page, api, tmp_path):
    points = tmp_path / "ground.csv"
    points.write_text("\n".join("%d,%d,%d,%d,GS" % (i * 6 + j + 1, i * 100, j * 100, 50 + i) for i in range(6) for j in range(6)), encoding="utf-8")
    page.locator(".cv-way", has_text="Civil").click()
    card = page.locator(".tr-first section[data-kind=site]")
    card.wait_for(state="visible", timeout=15000)
    assert _panels(page) == ["bimsite"]
    card.locator("select").select_option("Feet")
    card.locator("[data-a=survey]").click()
    _type_path(page, points)
    surface = until(lambda: api.get("/api/docs/%s/site" % api.active())["surfaces"], 15, what="the ground")[0]
    assert surface["points"] == 36 and [z / 304.8 for z in surface["z"]] == pytest.approx([50, 55], abs=0.01)
    card.wait_for(state="hidden", timeout=8000)


def test_steel_starts_on_a_grid_even_with_a_locked_workspace_and_its_file_comes_back_as_steel(page, api, data_dir):
    page.get_by_role("button", name="Keep this workspace for every document").click()
    page.locator(".cv-way", has_text="Steel and rebar").click()
    page.locator(".tr-first [data-a=column]").click(timeout=15000)
    assert _panels(page)[0] == "bimsteel"
    page.wait_for_timeout(600)
    at = page.evaluate("() => { const v = window.formcadP16.vp, r = v.canvas.getBoundingClientRect(), s = v.project([6000, 6000, 0]); return [r.left + s.x, r.top + s.y]; }")
    page.mouse.move(at[0] + 3, at[1] + 2, steps=3)
    page.mouse.click(at[0] + 3, at[1] + 2)
    building = lambda: api.get("/api/docs/%s/building" % api.active())
    until(lambda: building()["elements"], 8, what="the column")
    page.keyboard.press("Escape")
    path = data_dir / "Projects" / "Frame.fcad"
    path.parent.mkdir(parents=True, exist_ok=True)
    api.post("/api/docs/%s/save" % api.active(), {"path": str(path)})
    with zipfile.ZipFile(path) as z:
        saved = json.loads(z.read("document.json"))
    column = next(iter(saved["header"]["BUILDING"]["elements"].values()))
    assert column["at"] == [6000, 6000] and column["profile"]["name"] == "HEA200"
    until(lambda: "Frame.fcad" in (page.evaluate("() => localStorage.getItem('formCAD.fileKinds')") or ""), 8, what="the kind of the file")
    api.close_all()
    page.reload()
    page.wait_for_selector(READY, timeout=60000)
    row = page.locator("[data-page=start] .cv-hf-item", has_text="Frame.fcad")
    row.wait_for(state="visible", timeout=10000)
    assert row.locator(".cv-hf-kind").inner_text() == "Steel"
    row.locator("button").click()
    until(lambda: _panels(page)[:1] == ["bimsteel"], 10, what="the steel panel")
    path.unlink()


def test_the_bracket_lesson_offers_the_missing_kernel_and_carries_on(page, api):
    state = {"available": False, "installing": False, "progress": 0.0, "version": None, "message": "No kernel is installed."}

    def caps(route):
        got = route.fetch()
        body = got.json()
        body["kernel"] = {**body["kernel"], "available": state["available"]}
        route.fulfill(response=got, json=body)

    def install(route):
        state.update(installing=True, progress=0.4)
        route.fulfill(json=state)

    page.route("**/api/capabilities", caps)
    page.route("**/api/kernel/status", lambda route: route.fulfill(json=state))
    page.route("**/api/kernel/install", install)
    page.reload()
    page.wait_for_selector(READY, timeout=60000)
    page.evaluate(ONLINE)
    page.locator("[data-cmd=guide-bracket]").click()
    need = page.locator(".cv-guide-need")
    need.wait_for(state="visible", timeout=15000)
    size = page.locator(".cv-guide").bounding_box()
    need.get_by_role("button", name="Install kernel").click()
    until(lambda: "40%" in need.inner_text(), 6, what="the progress")
    state.update(available=True, installing=False, progress=1.0, version="8")
    until(lambda: "Carry on" in need.inner_text(), 6, what="the kernel")
    assert page.locator(".cv-guide").bounding_box() == size
    assert page.locator(".cv-guide-title").inner_text() == "Start a sketch" and len(api.docs()) == 1


def test_the_start_page_does_not_move_while_it_loads(page, api):
    page.add_init_script(SHIFTS)
    throttle(page, 4)
    page.reload()
    page.locator(".cv-way").first.wait_for(state="visible", timeout=30000)
    page.wait_for_timeout(1200)
    assert page.evaluate("() => window.__shifts") == []
    assert page.locator(".cv-way").all_inner_texts()[4:] and [t.split("\n")[0] for t in page.locator(".cv-way").all_inner_texts()] == ["2D drawing", "Part", "Assembly", "Building", "Review a PDF", "Takeoff", "Civil", "Steel and rebar"]
