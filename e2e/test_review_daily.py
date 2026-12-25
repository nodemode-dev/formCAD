"""The daily jobs of a person who reviews drawings, done with the mouse and the keys on a set of twelve sheets."""
import csv
import io

import pytest
from PIL import Image

from helpers import until
from review_set import write_set

SHOT = "() => { const i = document.querySelector('.rvw-sheets > .rvw-view .bim-page-img'); return !!i && !i.classList.contains('is-off') && i.naturalWidth > 0; }"
MARKS = "() => window.formcadP16.bim.review.marks.map((m) => m.id)"


class Desk:
    def __init__(self, page, api, doc, sid):
        self.page, self.api, self.doc, self.sid = page, api, doc, sid
        self.sheet = page.locator(".rvw-sheets > .rvw-view .bim-page-svg")

    def marks(self) -> list:
        return self.api.get("/api/docs/%s/review" % self.doc)["marks"]

    def wait(self, count: int) -> list:
        until(lambda: len(self.marks()) == count, 8, what="%d markups in the engine" % count)
        until(lambda: len(self.page.evaluate(MARKS)) == count, 8, what="%d markups in the window" % count)
        return self.marks()

    def at(self, x: float, y: float) -> tuple:
        """Where a point in sheet millimetres is on the screen."""
        b, box = self.sheet.bounding_box(), [float(v) for v in self.sheet.get_attribute("viewBox").split()]
        return b["x"] + x / box[2] * b["width"], b["y"] + y / box[3] * b["height"]

    def drag(self, a, b, button="left"):
        m = self.page.mouse
        m.move(*self.at(*a))
        m.down(button=button)
        m.move(*self.at((a[0] + b[0]) / 2, (a[1] + b[1]) / 2))
        m.move(*self.at(*b))
        m.up(button=button)

    def click(self, x, y, **more):
        self.page.mouse.click(*self.at(x, y), **more)

    def label(self) -> str:
        return self.page.locator(".rvw-go").input_value()

    def go(self, n: int):
        self.page.evaluate("(n) => { const b = window.formcadP16.bim; b.setPage(b.rset, n); }", n)
        self.page.wait_for_function(SHOT)


@pytest.fixture()
def desk(page, api, data_dir):
    path = write_set(data_dir / "daily.pdf", 12, 20)
    doc = api.post("/api/docs", {"template": "bim", "name": "Review"})["id"]
    page.wait_for_selector(".bim-tab[data-area=review]", timeout=15000)
    sid = api.post("/api/docs/%s/review/sets" % doc, {"path": str(path)})["result"]["id"]
    page.locator(".bim-tab[role=tab][data-area=review]").click()
    page.wait_for_function(SHOT, timeout=15000)
    page.locator(".rvw-sheets > .rvw-view").focus()
    return Desk(page, api, doc, sid)


def test_paging_zooming_and_panning_with_the_keys_and_the_mouse(desk):
    page = desk.page
    assert desk.label() == "A-101"
    page.keyboard.press("PageDown")
    until(lambda: desk.label() == "A-102", what="the next sheet")
    page.keyboard.press("End")
    until(lambda: desk.label() == "A-112", what="the last sheet")
    page.locator(".rvw-go").fill("A-103")
    page.locator(".rvw-go").press("Enter")
    until(lambda: page.evaluate("() => window.formcadP16.bim.rpage") == 3, what="the sheet asked for by its number")
    page.wait_for_timeout(100)
    page.keyboard.press("Home")
    until(lambda: desk.label() == "A-101", what="the first sheet")
    page.wait_for_timeout(300)

    spot = desk.at(300, 200)
    page.mouse.move(*spot)
    page.mouse.wheel(0, -400)
    page.wait_for_timeout(150)
    for a, b in zip(desk.at(300, 200), spot):
        assert abs(a - b) < 1.5, "the point under the pointer moved"
    before = desk.at(300, 200)
    x, y = spot
    page.mouse.down(button="middle")
    page.mouse.move(x + 40, y + 30, steps=3)
    page.mouse.up(button="middle")
    after = desk.at(300, 200)
    assert abs(after[0] - before[0] - 40) < 1.5 and abs(after[1] - before[1] - 30) < 1.5
    page.keyboard.press("c")
    page.keyboard.down(" ")
    page.mouse.down()
    page.mouse.move(x, y, steps=3)
    page.mouse.up()
    page.keyboard.up(" ")
    assert abs(desk.at(300, 200)[0] - before[0]) < 1.5
    page.keyboard.press("Escape")
    assert desk.marks() == []
    page.keyboard.press("w")
    view, sheet = page.locator(".rvw-sheets > .rvw-view").bounding_box(), desk.sheet.bounding_box()
    assert abs(view["width"] - sheet["width"] - 32) < 2
    page.keyboard.press("PageDown")
    page.wait_for_timeout(300)
    assert abs(view["width"] - desk.sheet.bounding_box()["width"] - 32) < 2, "the next sheet keeps the sheet width"


def test_markup_by_key_then_move_copy_to_another_sheet_and_one_undo_for_each_step(desk):
    page = desk.page
    page.keyboard.press("c")
    desk.drag((100, 100), (200, 160))
    m = desk.wait(1)[0]
    assert m["kind"] == "cloud" and all(abs(a - b) < 1.5 for p, w in zip(m["pts"], ((100, 100), (200, 160))) for a, b in zip(p, w))
    assert page.locator(".rvw-tools .is-on").count() == 0, "the tool goes back to Select"
    page.keyboard.press("q")
    desk.click(300, 300)
    desk.click(400, 250)
    page.locator(".rvw-typer").wait_for()
    page.keyboard.type("Check the fire rating")
    page.keyboard.press("Enter")
    assert desk.wait(2)[1]["text"] == "Check the fire rating"

    page.locator("[aria-label=Blue]").click()
    until(lambda: desk.marks()[1]["colour"] == "blue", what="the picked callout in blue")
    page.keyboard.press("q")
    desk.click(500, 300)
    desk.click(560, 250)
    page.keyboard.type("Again")
    page.keyboard.press("Enter")
    assert desk.wait(3)[2]["colour"] == "blue", "the last look is remembered"

    page.keyboard.press("Control+a")
    until(lambda: page.locator(".rv-picked").count() == 3, what="three picked markups")
    was = [k["pts"] for k in desk.marks()]
    desk.drag((150, 100), (170, 130))
    until(lambda: desk.marks()[0]["pts"] != was[0], what="the move")
    now = [k["pts"] for k in desk.marks()]
    by = [now[0][0][0] - was[0][0][0], now[0][0][1] - was[0][0][1]]
    assert abs(by[0] - 20) < 2 and abs(by[1] - 30) < 2
    for a, b in zip(was, now):
        for p, q in zip(a, b):
            assert abs(q[0] - p[0] - by[0]) < 0.01 and abs(q[1] - p[1] - by[1]) < 0.01
    until(lambda: page.evaluate("() => window.formcadP16.bim.review.marks[0].pts[0][0]") > 110, what="the move in the window")
    page.keyboard.press("Control+c")
    page.keyboard.press("Control+z")
    until(lambda: [k["pts"] for k in desk.marks()] == was, what="one undo for the whole move")
    page.keyboard.press("PageDown")
    page.wait_for_timeout(300)
    page.keyboard.press("Control+v")
    pasted = desk.wait(6)[3:]
    assert {k["page"] for k in pasted} == {2} and [k["pts"] for k in pasted] == now, "the same place on the other sheet"
    page.keyboard.press("Control+z")
    desk.wait(3)


def test_calibrate_by_a_known_length_and_measure(desk):
    page = desk.page
    page.keyboard.press("z")
    desk.click(100, 494)
    desk.click(200, 494)
    page.locator(".rvw-typer").wait_for()
    page.keyboard.type("5 m")
    page.keyboard.press("Enter")
    sheet = lambda n: desk.api.get("/api/docs/%s/review" % desk.doc)["sets"][0]["pages"][n - 1]
    until(lambda: abs(sheet(1)["scale"] - 50) < 0.5, what="the scale 1:50")
    assert sheet(2)["scale"] == 100, "the other sheets keep their scale"
    page.wait_for_timeout(300)
    page.keyboard.press("x")
    for p in ((100, 494), (200, 494), (200, 544), (100, 544)):
        desk.click(*p)
        page.wait_for_timeout(120)
    assert "m" in page.locator(".rvw-chip").inner_text()
    page.keyboard.press("Enter")
    m = desk.wait(1)[0]
    assert m["kind"] == "area" and abs(m["value"] - 12.5) < 0.3
    page.keyboard.press("j")
    for p in ((200, 494), (100, 494), (100, 544)):
        desk.click(*p)
        page.wait_for_timeout(120)
    a = desk.wait(2)[1]
    assert a["kind"] == "angle" and abs(a["value"] - 90) < 1


def test_the_list_sorts_filters_jumps_and_takes_status_and_reply(desk):
    page, api = desk.page, desk.api
    add = lambda n, kind, text: {"op": "add", "set": desk.sid, "page": n, "kind": kind, "pts": [[50, 50], [120, 90]], "text": text}
    api.post("/api/docs/%s/review/marks/batch" % desk.doc, {"ops": [add(5, "rect", "Beam"), add(1, "cloud", "Door"), add(8, "arrow", "Anchor")]})
    rows = page.locator(".rvw-rows .rvw-row")
    until(lambda: rows.count() == 3, what="three rows")
    first = lambda: page.locator(".rvw-rows .rvw-row").evaluate_all("(r) => r.sort((a, b) => a.offsetTop - b.offsetTop).map((x) => x.children[0].textContent + ' ' + x.children[3].textContent)")
    assert first() == ["A-101 Door", "A-105 Beam", "A-108 Anchor"]
    page.locator(".rvw-heads button", has_text="Text").click()
    assert [r.split()[1] for r in first()] == ["Anchor", "Beam", "Door"]
    page.locator(".rvw-list-head input").fill("anch")
    until(lambda: rows.count() == 1, what="the filtered row")
    rows.first.click()
    until(lambda: desk.label() == "A-108", what="the sheet of the markup")
    page.locator(".bim-panel .cv-field", has_text="Reply").locator("input").fill("Moved 50 mm")
    page.keyboard.press("Enter")
    until(lambda: any(r["text"] == "Moved 50 mm" for r in desk.marks()[2]["replies"]), what="the reply")
    rows.first.click(button="left")
    page.mouse.click(*desk.at(85, 70), button="right")
    page.locator(".cv-menu:not([hidden]) .cv-menu-sub", has_text="Status").hover()
    page.locator(".cv-menu:not([hidden]) .cv-menu-item", has_text="Accepted").click()
    until(lambda: desk.marks()[2]["status"] == "Accepted", what="the status")


def test_two_sheets_move_together_and_a_sheet_change_keeps_the_nodes(desk):
    page = desk.page
    page.evaluate("() => { window.__kept = ['.rvw-bar', '.rvw-side', '.rvw-list', '.rvw-sheets > .rvw-view .bim-page-img', '.bim-page-svg'].map((s) => document.querySelector(s)); }")
    page.locator("[aria-label='Two sheets side by side']").click()
    page.locator(".rvw-twin:not(.is-off)").wait_for()
    page.wait_for_timeout(300)
    desk.click(300, 200)
    page.mouse.wheel(0, -500)
    page.wait_for_timeout(200)
    twin = page.locator(".rvw-twin-art")
    size = [float(v) for v in twin.get_attribute("viewBox").split()]
    a, b = desk.sheet.bounding_box(), twin.bounding_box()
    assert abs(a["width"] - b["width"] * 841 / size[2]) < 2
    views = [page.locator(s).bounding_box() for s in (".rvw-sheets > .rvw-view", ".rvw-twin .rvw-view")]
    off = [(v["x"] + v["width"] / 2 - s["x"]) / s["width"] for v, s in zip(views, (a, b))]
    assert abs(off[0] - off[1]) < 0.01, "both show the same part of the sheet"
    desk.go(3)
    assert page.evaluate("() => window.__kept.every((n) => n.isConnected)")


def test_turning_a_sheet_from_its_thumbnail_takes_its_markups_along(desk, data_dir):
    page = desk.page
    desk.api.post("/api/docs/%s/review/marks/batch" % desk.doc, {"ops": [{"op": "add", "set": desk.sid, "page": 2, "kind": "rect", "pts": [[50, 40], [150, 90]]}]})
    desk.wait(1)
    page.locator(".rvw-thumb").nth(1).click(button="right")
    page.locator(".cv-menu:not([hidden]) .cv-menu-item", has_text="Turn to the Right").click()
    page.locator(".cv-scrim:not([hidden]) .cv-dialog input[type=text]").last.fill(str(data_dir / "turned.pdf"))
    page.keyboard.press("Enter")
    size = lambda: [round(desk.api.get("/api/docs/%s/review" % desk.doc)["sets"][0]["pages"][1][k]) for k in ("w", "h")]
    until(lambda: size() == [594, 841], what="the sheet on its side")
    (x0, y0), (x1, y1) = desk.marks()[0]["pts"]
    assert sorted(round(v) for v in (x0, x1)) == [594 - 90, 594 - 40] and sorted(round(v) for v in (y0, y1)) == [50, 150]


def test_deep_zoom_is_drawn_sharp_and_a_known_sheet_shows_at_once(desk):
    page = desk.page
    page.evaluate("() => { const z = window.formcadReview.zoom; z.look([100, 519], 20); }")
    page.locator(".rvw-near").wait_for(state="attached", timeout=8000)
    page.wait_for_timeout(200)
    view = page.locator(".rvw-sheets > .rvw-view").bounding_box()
    clip = {"x": view["x"], "y": view["y"] + 100, "width": view["width"], "height": 4}
    row = Image.open(io.BytesIO(page.screenshot(clip=clip))).convert("L")
    dark = [i for i in range(row.width) if row.getpixel((i, 2)) < 90]
    edge = [i for i in range(1, row.width) if abs(row.getpixel((i, 2)) - row.getpixel((i - 1, 2))) > 120]
    assert dark and edge, "a line at 20 pixels for each millimetre has sharp edges"
    page.keyboard.press("f")
    desk.go(2)
    page.wait_for_timeout(1500)
    ms = page.evaluate("""async () => { const b = window.formcadP16.bim, i = document.querySelector('.bim-page-img'), t = performance.now(); b.setPage(b.rset, 3);
      while (i.classList.contains('is-off')) await new Promise((r) => requestAnimationFrame(r)); return performance.now() - t; }""")
    assert ms < 400


def test_the_list_goes_to_a_table_and_the_markups_into_a_pdf(desk, data_dir):
    page = desk.page
    page.keyboard.press("r")
    desk.drag((100, 100), (160, 140))
    desk.wait(1)
    page.locator("[aria-label='Export the list...']").click()
    out = data_dir / "marks.csv"
    page.locator(".cv-scrim:not([hidden]) .cv-dialog input[type=text]").last.fill(str(out))
    page.keyboard.press("Enter")
    until(out.is_file, what="the table")
    rows = list(csv.DictReader(io.StringIO(out.read_text(encoding="utf-8-sig"))))
    assert [(r["Kind"], r["Sheet"]) for r in rows] == [("rect", "A-101")]
    page.locator("[aria-label='Save a PDF with the markups as...']").click()
    pdf = data_dir / "marked.pdf"
    page.locator(".cv-scrim:not([hidden]) .cv-dialog input[type=text]").last.fill(str(pdf))
    page.keyboard.press("Enter")
    until(pdf.is_file, what="the PDF")
    until(lambda: b"/Square" in pdf.read_bytes(), what="a square annotation")
