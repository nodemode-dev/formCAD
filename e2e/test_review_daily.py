"""The daily jobs of a person who reviews drawings, done with the mouse and the keys on a set of twelve sheets."""
import csv
import io
import json
import re

import pypdfium2
import pytest
from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject, TextStringObject

from conftest import open_app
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


    def menu(self, words: str, under: str = ""):
        row = self.page.locator(".cv-menu:not([hidden]) .cv-menu-item")
        if under:
            row.filter(has_text=re.compile("^%s$" % re.escape(under))).hover()
        row.filter(has_text=re.compile("^%s$" % re.escape(words))).last.click()

    def dialog(self):
        return self.page.locator(".cv-scrim:not([hidden]) .cv-dialog")

    def path(self, path):
        """Answers the file dialog that is open."""
        self.dialog().locator("input[type=text]").last.fill(str(path))
        self.page.keyboard.press("Enter")

    def sets(self) -> list:
        return self.api.get("/api/docs/%s/review" % self.doc)["sets"]


@pytest.fixture(scope="module")
def window(browser, api):
    """One window for the whole file: each test opens its own project in it."""
    api.close_all()
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    context.add_init_script("window.__FORMCAD_WINDOW_KEY = %s;" % json.dumps(api.window))
    page = context.new_page()
    errors = open_app(page)
    yield page
    assert not errors, errors
    assert not page.failed, page.failed
    assert not [w for w in page.warnings if "Content Security Policy" in w]
    context.close()
    api.close_all()


@pytest.fixture(scope="module")
def twelve(tmp_path_factory):
    return write_set(tmp_path_factory.mktemp("set") / "daily.pdf", 12, 20).read_bytes()


@pytest.fixture()
def desk(window, api, tmp_path, twelve):
    page, before = window, [d["id"] for d in api.docs()]
    path = tmp_path / "daily.pdf"
    path.write_bytes(twelve)
    doc = api.post("/api/docs", {"template": "bim", "name": "Review"})["id"]
    page.wait_for_function("(id) => window.formcadP16.bim.docId === id && window.formcadP16.bim.loaded", arg=doc, timeout=15000)
    for old in before:
        api.post("/api/docs/%s/close" % old, {"force": True})
    sid = api.post("/api/docs/%s/review/sets" % doc, {"path": str(path)})["result"]["id"]
    page.locator(".bim-tab[role=tab][data-area=review]").click()
    page.wait_for_function(SHOT, timeout=15000)
    if not page.locator(".rvw-list").is_visible():
        page.locator(".rvw-bar [aria-label='Markup list']").click()
    page.evaluate("() => { const v = window.formcadReview; v.hand = false; v.zoom.fit(); }")
    page.locator(".rvw-sheets > .rvw-view").focus()
    out = Desk(page, api, doc, sid)
    out.file, out.folder = path, tmp_path
    return out


def test_paging_zooming_panning_two_sheets_together_and_a_sharp_close_up(desk):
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
    page.keyboard.press("f")
    desk.go(1)
    two_sheets_and_deep_zoom(desk)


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
    page.locator("[aria-label='Export the list...']").click()
    out = desk.folder / "marks.csv"
    desk.path(out)
    until(out.is_file, what="the table")
    rows = list(csv.DictReader(io.StringIO(out.read_text(encoding="utf-8-sig"))))
    assert [(r["Kind"], r["Sheet"], r["Status"]) for r in rows] == [("arrow", "A-108", "Accepted")], "only the rows that the filter shows"


def two_sheets_and_deep_zoom(desk):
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


    page.locator("[aria-label='Two sheets side by side']").click()
    desk.go(1)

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
    page.wait_for_timeout(900)
    ms = page.evaluate("""async () => { const b = window.formcadP16.bim, i = document.querySelector('.bim-page-img'), t = performance.now(); b.setPage(b.rset, 3);
      while (i.classList.contains('is-off')) await new Promise((r) => requestAnimationFrame(r)); return performance.now() - t; }""")
    assert ms < 400


def test_markups_go_into_the_file_come_back_from_it_and_flat_into_a_copy(desk):
    page = desk.page
    page.keyboard.press("r")
    desk.drag((100, 100), (200, 160))
    desk.wait(1)
    page.locator("[aria-label='Save the markups into the PDF']").click()
    desk.dialog().locator("button", has_text="Save").click()
    notes = lambda path: [a.get_object() for a in PdfReader(str(path)).pages[0].get("/Annots") or []]
    until(lambda: [a["/Subtype"] for a in notes(desk.file)] == ["/Square"], what="the square in the set's own file")

    page.wait_for_timeout(300)
    writer = PdfWriter(clone_from=str(desk.file))
    writer.pages[0]["/Annots"][0].get_object()[NameObject("/Contents")] = TextStringObject("Said by Ann")
    writer.write(str(desk.file))
    page.evaluate("() => window.dispatchEvent(new Event('focus'))")
    page.locator(".rvw-stale:not(.is-off) button").click()
    until(lambda: desk.marks()[0]["text"] == "Said by Ann", what="the change of the other program")
    page.locator(".rvw-stale").wait_for(state="hidden")

    flat = desk.folder / "flat.pdf"
    page.locator("[aria-label='Save flattened PDF...']").click()
    desk.path(flat)
    until(flat.is_file, what="the flattened copy")
    until(lambda: notes(flat) == [], what="a copy without annotations")
    picture = pypdfium2.PdfDocument(str(flat))[0].render(scale=1).to_pil().convert("RGB")
    k = 72 / 25.4
    ink = [picture.getpixel((round(100 * k) + dx, round(130 * k))) for dx in range(-3, 4)]
    assert any(r > 180 and g < 140 and b < 140 for r, g, b in ink), "the red line is part of the sheet"

    writer = PdfWriter(clone_from=str(write_set(desk.folder / "open.pdf", 2, 5)))
    writer.encrypt("sesame", algorithm="RC4-128")
    writer.write(str(desk.folder / "locked.pdf"))
    page.locator(".bim-panel button", has_text="Add a set...").first.click()
    desk.path(desk.folder / "locked.pdf")
    word = page.locator(".cv-scrim:not([hidden]) input[type=password]")
    word.fill("sesame")
    page.keyboard.press("Enter")
    until(lambda: [len(s["pages"]) for s in desk.sets()] == [12, 2], what="the locked set")
    until(lambda: page.evaluate("() => window.formcadP16.bim.rset") == desk.sets()[1]["id"], what="the new set on the desk")
    page.wait_for_function(SHOT)


def test_sheets_are_inserted_moved_removed_and_sets_combined(desk):
    page = desk.page
    more = write_set(desk.folder / "more.pdf", 2, 5)
    labels = lambda: [p["label"] for p in desk.sets()[0]["pages"]]
    was = labels()
    desk.api.post("/api/docs/%s/review/marks/batch" % desk.doc, {"ops": [{"op": "add", "set": desk.sid, "page": 2, "kind": "rect", "pts": [[50, 40], [150, 90]]}]})
    desk.wait(1)

    def sheet(n: int, words: str, *paths):
        page.locator(".rvw-thumb[data-n='%d']" % n).click(button="right")
        desk.menu(words)
        for path in paths:
            desk.path(path)
            page.wait_for_timeout(150)

    sheet(1, "Insert Sheets from a PDF...", more, desk.folder / "a.pdf")
    until(lambda: labels() == was[:1] + ["A-101", "A-102"] + was[1:], what="the two sheets after the first")
    until(lambda: desk.marks()[0]["page"] == 4, what="the markup with its sheet")
    page.wait_for_function("() => window.formcadP16.bim.reviewSet().pages.length === 14")
    sheet(1, "Move Down", desk.folder / "b.pdf")
    until(lambda: desk.sets()[0]["path"].endswith("b.pdf") and labels()[:4] == ["A-101", "A-101", "A-102", "A-102"], what="the moved sheet")
    page.wait_for_function("() => window.formcadP16.bim.reviewSet().path.endsWith('b.pdf')")
    sheet(4, "Turn to the Right", desk.folder / "t.pdf")
    until(lambda: [round(desk.sets()[0]["pages"][3][k]) for k in ("w", "h")] == [594, 841], what="the sheet on its side")
    (x0, y0), (x1, y1) = desk.marks()[0]["pts"]
    assert sorted(round(v) for v in (x0, x1)) == [594 - 90, 594 - 40] and sorted(round(v) for v in (y0, y1)) == [50, 150]
    page.wait_for_function("() => window.formcadP16.bim.reviewSet().path.endsWith('t.pdf')")
    sheet(4, "Remove the Sheet", desk.folder / "c.pdf")
    desk.dialog().locator("button", has_text="Remove").click()
    until(lambda: labels()[:4] == ["A-101", "A-101", "A-102", "A-103"] and desk.marks() == [], what="the sheet and its work gone")
    page.locator(".rvw-sheets > .rvw-view").focus()
    page.keyboard.press("Control+z")
    until(lambda: len(labels()) == 14 and len(desk.marks()) == 1, what="the sheet and its work back")

    desk.api.post("/api/docs/%s/review/sets" % desk.doc, {"path": str(more)})
    page.wait_for_function("() => window.formcadP16.bim.review.sets.length === 2")
    both = desk.folder / "both.pdf"
    sheet(1, "Combine the Sets into One PDF...", both)
    until(both.is_file, what="the combined file")
    until(lambda: len(PdfReader(str(both)).pages) == 16, what="all sheets in one file")


def test_image_stamp_link_count_volume_and_tools_of_ones_own(desk):
    page = desk.page
    picture = desk.folder / "photo.png"
    Image.new("RGB", (40, 30), (20, 160, 60)).save(picture)
    page.keyboard.press("i")
    desk.path(picture)
    page.wait_for_function("() => window.formcadP16.bim.rtool === 'mark:image'")
    desk.drag((300, 100), (380, 160))
    assert desk.wait(1)[0]["kind"] == "image"
    x, y = desk.at(340, 130)
    look = lambda: Image.open(io.BytesIO(page.screenshot(clip={"x": x - 2, "y": y - 2, "width": 4, "height": 4}))).convert("RGB").getpixel((2, 2))
    until(lambda: abs(look()[1] - 160) < 12 and look()[0] < 60, what="the picture on the sheet")
    page.keyboard.press("s")
    desk.click(450, 100)
    assert desk.wait(2)[1]["text"] == "Approved"
    page.keyboard.press("k")
    desk.drag((300, 200), (380, 230))
    page.locator(".rvw-typer").fill("https://example.com/detail")
    page.keyboard.press("Enter")
    assert desk.wait(3)[2]["url"] == "https://example.com/detail"
    page.keyboard.press("o")
    for x0 in (500, 540, 580):
        desk.click(x0, 200)
        page.wait_for_timeout(60)
    page.keyboard.press("Enter")
    m = desk.wait(4)[3]
    assert (m["kind"], m["value"], m["text"]) == ("count", 3, "3")
    page.keyboard.press("u")
    for p in ((100, 494), (200, 494), (200, 544), (100, 544)):
        desk.click(*p)
        page.wait_for_timeout(120)
    page.keyboard.press("Enter")
    page.locator(".rvw-typer").wait_for()
    page.keyboard.type("0.2 m")
    page.keyboard.press("Enter")
    m = desk.wait(5)[4]
    assert m["kind"] == "volume" and abs(m["value"] - 10 * 5 * 0.2) < 0.3

    before = len(desk.api.get("/api/review/tools")["tools"])
    page.keyboard.press("t")
    desk.click(600, 300)
    page.locator(".rvw-typer").wait_for()
    page.keyboard.type("See detail 4")
    page.keyboard.press("Enter")
    desk.wait(6)
    desk.click(605, 304, button="right")
    desk.menu("Add to My Tools")
    page.locator(".rvw-own", has_text="See detail 4").wait_for()
    page.keyboard.press("Escape")
    page.keyboard.press(str(before + 1))
    desk.click(600, 400)
    assert desk.wait(7)[6]["text"] == "See detail 4"


def test_lock_group_line_up_and_a_status_for_many_rows(desk):
    page = desk.page
    add = lambda x, y: {"op": "add", "set": desk.sid, "page": 1, "kind": "rect", "pts": [[x, y], [x + 40, y + 30]]}
    desk.api.post("/api/docs/%s/review/marks/batch" % desk.doc, {"ops": [add(100, 100), add(230, 170), add(380, 260)]})
    desk.wait(3)
    lefts = lambda: [m["pts"][0][0] for m in desk.marks()]
    desk.click(100, 115)
    page.keyboard.down("Shift")
    desk.click(230, 185)
    page.keyboard.up("Shift")
    until(lambda: page.locator(".rv-picked").count() == 2, what="two picked")
    desk.click(230, 185, button="right")
    desk.menu("Left edges", under="Line up")
    until(lambda: lefts() == [100, 100, 380], what="the left edges on one line")
    page.keyboard.press("Control+g")
    until(lambda: desk.marks()[0].get("group") and desk.marks()[0]["group"] == desk.marks()[1]["group"], what="the group")
    page.wait_for_timeout(200)
    page.keyboard.press("Escape")
    desk.click(100, 115)
    until(lambda: page.locator(".rv-picked").count() == 2, what="the whole group picked by one of it")
    desk.click(100, 115, button="right")
    desk.menu("Lock")
    until(lambda: [bool(m.get("locked")) for m in desk.marks()] == [True, True, False], what="the lock")
    page.wait_for_timeout(300)
    desk.drag((100, 115), (160, 115))
    page.keyboard.press("Delete")
    page.wait_for_timeout(400)
    assert lefts() == [100, 100, 380]

    rows = page.locator(".rvw-rows .rvw-row")
    rows.nth(0).click()
    page.keyboard.down("Shift")
    rows.nth(2).click()
    page.keyboard.up("Shift")
    rows.nth(2).click(button="right")
    desk.menu("Completed", under="Status")
    until(lambda: {m["status"] for m in desk.marks()} == {"Completed"}, what="the status of all three")


def test_a_drawing_file_as_a_set_and_two_issues_laid_over_each_other(desk):
    page = desk.page
    later = desk.api.post("/api/docs/%s/review/sets" % desk.doc, {"path": str(write_set(desk.folder / "later.pdf", 4, 20, moved=3))})["result"]["id"]
    page.wait_for_function("() => window.formcadP16.bim.review.sets.length === 2")
    desk.go(3)
    compare = page.locator(".bim-panel .u8-sec", has_text="Compare sheets")
    compare.locator("button", has_text=re.compile("^Compare$")).click()
    until(lambda: (page.evaluate("() => window.formcadP16.bim.rcompare") or {}).get("b_set") == later, 15, what="the two issues over each other")
    page.wait_for_function("() => { const n = document.querySelector('.rvw-sheets > .rvw-view .bim-sheet-note'); return n.textContent.startsWith('Red'); }", timeout=15000)
    assert compare.locator(".rv-hits .bim-row").count() >= 2
    view = page.locator(".rvw-sheets > .rvw-view").bounding_box()
    shot = Image.open(io.BytesIO(page.screenshot(clip=view))).convert("RGB")
    colours = shot.getcolors(1 << 20)
    assert any(r > g + 60 and r > b + 60 for _n, (r, g, b) in colours) and any(b > r + 60 for _n, (r, g, b) in colours), "red for the first, blue for the second"
    page.locator(".rvw-sheets > .rvw-view").focus()
    page.keyboard.press("Escape")
    until(lambda: page.evaluate("() => window.formcadP16.bim.rcompare") is None, what="the sheet again")

    lines = [(0, 0, 8000, 0), (8000, 0, 8000, 5000), (8000, 5000, 0, 5000), (0, 5000, 0, 0)]
    body = "".join("0\nLINE\n8\n0\n10\n%d\n20\n%d\n11\n%d\n21\n%d\n" % r for r in lines)
    (desk.folder / "survey.dxf").write_text("0\nSECTION\n2\nENTITIES\n%s0\nENDSEC\n0\nEOF\n" % body, encoding="ascii")
    drawing = desk.api.post("/api/docs/%s/review/sets" % desk.doc, {"path": str(desk.folder / "survey.dxf")})["result"]["id"]
    page.wait_for_function("() => window.formcadP16.bim.review.sets.length === 3")
    page.locator(".bim-rsets .bim-row", has_text="survey").click()
    until(lambda: page.evaluate("() => window.formcadP16.bim.rset") == drawing, what="the drawing on the desk")
    page.wait_for_function(SHOT, timeout=15000)
    page.keyboard.press("c")
    w, h = [float(v) for v in desk.sheet.get_attribute("viewBox").split()][2:]
    desk.drag((w * 0.3, h * 0.3), (w * 0.6, h * 0.6))
    assert desk.wait(1)[0]["set"] == drawing
    assert page.locator("[aria-label='Save the markups into the PDF']").is_disabled()


