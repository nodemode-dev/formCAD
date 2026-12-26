"""Layers, a form, true removal, a signed file and two whole issues, done with the mouse on the sheet."""
import os
import re
import sys
from pathlib import Path

import pypdfium2
from pypdf import PdfReader

from helpers import until
from review_set import write_set
from test_review_daily import desk, twelve, window  # noqa: F401

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from tests.review import pdfs  # noqa: E402
from tests.review.test_pdf_workspace import signed_file  # noqa: E402

PICTURE = "() => document.querySelector('.rvw-sheets > .rvw-view .bim-page-img').src"


def shoot(page, name):
    if os.environ.get("REVIEW_SHOTS"):
        page.screenshot(path=os.path.join(os.environ["REVIEW_SHOTS"], name + ".png"))


def load(desk, path) -> str:
    sid = desk.api.post("/api/docs/%s/review/sets" % desk.doc, {"path": str(path)})["result"]["id"]
    desk.page.wait_for_function("(s) => window.formcadP16.bim.review.sets.some((x) => x.id === s)", arg=sid)
    desk.page.evaluate("(s) => window.formcadP16.bim.setPage(s, 1)", sid)
    desk.page.wait_for_function("(s) => { const i = document.querySelector('.rvw-sheets > .rvw-view .bim-page-img'); return window.formcadP16.bim.rset === s && !i.classList.contains('is-off') && i.naturalWidth > 0; }", arg=sid)
    return sid


def layered_form(path):
    w = b"/Type /Annot /Subtype /Widget /P 3 0 R /F 4 "
    more = [b"<< /Type /OCG /Name (Walls) >>", b"<< /Type /OCG /Name (Grid) >>", b"<< %s /FT /Tx /T (Job) /TU (Job number) /DA (/Helv 0 Tf 0 g) /Rect [700 500 900 530] >>" % w, b"<< %s /FT /Btn /T (Seen) /Rect [700 440 730 470] >>" % w]
    data = pdfs.sheets(1, page=b"/Annots [8 0 R 9 0 R]", catalog=b"/OCProperties << /OCGs [6 0 R 7 0 R] /D << /Order [6 0 R 7 0 R] >> >> /AcroForm << /Fields [8 0 R 9 0 R] >>", more=more)
    data = data.replace(b"/Resources << /Font", b"/Resources << /Properties << /A 6 0 R /B 7 0 R >> /Font")
    old = data[data.index(b"stream\n") + 7:data.index(b"\nendstream")]
    body = old + b" /OC /A BDC 200 300 200 100 re f EMC /OC /B BDC 450 300 100 100 re f EMC"
    path.write_bytes(data.replace(old, body).replace(b"/Length %d" % len(old), b"/Length %d" % len(body)))


def test_layers_and_a_form_on_the_sheet(desk):  # noqa: F811
    page = desk.page
    src = desk.folder / "form.pdf"
    layered_form(src)
    sid = load(desk, src)
    state = lambda: next(s for s in desk.sets() if s["id"] == sid)
    page.locator(".rvw-side-tabs button", has_text="Layers").click()
    box = page.locator(".rvw-part", has_text="Walls").locator("input")
    until(box.is_checked, what="the layer as the file has it")
    first = page.evaluate(PICTURE)
    box.uncheck()
    until(lambda: state().get("layers") == {"6": False}, what="the layer off")
    until(lambda: page.evaluate(PICTURE) != first, what="the sheet without the layer")
    shoot(page, "layers")
    page.locator(".rvw-parts button", has_text="As the file has them").first.click()
    until(lambda: not state().get("layers"), what="the layers of the file")
    until(box.is_checked, what="the tick again")

    k = 25.4 / 72
    until(lambda: page.locator(".rv-formfield").count() == 2, what="two fields on the sheet")
    desk.click(715 * k, 297 - 455 * k)
    until(lambda: state().get("form") == {"Seen": "Yes"}, what="the tick in the form")
    desk.click(800 * k, 297 - 515 * k)
    page.locator(".rvw-typer").wait_for()
    page.keyboard.type("4711")
    page.keyboard.press("Enter")
    until(lambda: state().get("form") == {"Seen": "Yes", "Job": "4711"}, what="the job number")
    page.locator(".rvw-side-tabs button", has_text=re.compile("^Form$")).click()
    until(lambda: page.locator(".rvw-field", has_text="Job number").locator("input").input_value() == "4711", what="the same value in the list")
    page.wait_for_timeout(400)
    shoot(page, "form")
    out = desk.folder / "filled.pdf"
    page.locator("[aria-label='Save a PDF with the markups as...']").click()
    desk.path(out)
    until(out.is_file, what="the filled copy")
    until(lambda: PdfReader(str(out)).get_form_text_fields() == {"Job": "4711"}, what="the value in the file")
    page.locator(".rvw-side-tabs button", has_text="Sheets").click()


def test_words_and_a_box_are_taken_out_for_good(desk):  # noqa: F811
    page = desk.page
    page.locator(".bim-panel .cv-field", has_text="Words to find").last.locator("input").fill("Ground floor plan, Room 1.01")
    page.locator(".bim-panel button", has_text="Mark the words").click()
    marked = lambda: [m for m in desk.marks() if m["subject"] == "Remove for good"]
    until(lambda: len(marked()) == 2, what="the marked words")
    page.wait_for_function("() => window.formcadP16.bim.review.marks.length === 2")
    page.locator(".rvw-sheets > .rvw-view").focus()
    page.keyboard.press("y")
    desk.drag((90, 480), (150, 520))
    until(lambda: len(marked()) == 3, what="the box")
    page.wait_for_timeout(200)
    shoot(page, "remove")
    out = desk.folder / "cleared.pdf"
    page.locator(".bim-panel button", has_text="Remove the marked places...").click()
    desk.path(out)
    desk.dialog().locator("button", has_text="Remove").click()
    until(lambda: desk.sets()[0]["path"] == str(out), 30, what="the cleared file on the desk")
    until(lambda: marked() == [], what="no boxes left")
    pdf = pypdfium2.PdfDocument(str(out))
    said = pdf[0].get_textpage().get_text_range()
    assert "Room 1.01" not in said and "Room 1.02" in said and all("Ground floor plan" not in pdf[i].get_textpage().get_text_range() for i in range(len(pdf)))
    page.locator(".bim-panel .u8-sec", has_text="Remove for good").locator("text=places cleared and checked").wait_for()
    shoot(page, "removed")


def test_a_signed_file_asks_first(desk):  # noqa: F811
    page = desk.page
    src = desk.folder / "signed.pdf"
    data = signed_file(src, 2)
    load(desk, src)
    page.locator(".rvw-sheets > .rvw-view").focus()
    page.keyboard.press("r")
    desk.drag((100, 100), (200, 160))
    until(lambda: len(desk.marks()) == 1, what="the box")
    page.locator("[aria-label='Save the markups into the PDF']").click()
    page.locator(".rvw-sealed", has_text="Ann Engineer").wait_for()
    shoot(page, "signed")
    desk.dialog().locator("button", has_text="Save a copy...").click()
    out = desk.folder / "copy.pdf"
    desk.path(out)
    until(out.is_file, what="the copy")
    assert src.read_bytes() == data and out.read_bytes().startswith(data)


def test_two_issues_compared_whole_with_markups_taken_over_and_an_own_stamp(desk):  # noqa: F811
    page = desk.page
    page.locator(".rvw-sheets > .rvw-view").focus()
    page.keyboard.press("r")
    desk.drag((300, 300), (400, 360))
    desk.wait(1)
    later = desk.api.post("/api/docs/%s/review/sets" % desk.doc, {"path": str(write_set(desk.folder / "later.pdf", 5, 20, moved=3))})["result"]["id"]
    page.wait_for_function("() => window.formcadP16.bim.review.sets.length === 2")
    part = page.locator(".bim-panel .u8-sec", has_text="Compare two issues")
    part.locator("button", has_text="Compare the sets").click()
    until(lambda: "1 changed" in part.inner_text() and "4 without a change" in part.inner_text(), 60, what="the result for the whole set")
    row = part.locator(".rvw-pairs .bim-row", has_text="A-103")
    row.click()
    until(lambda: (page.evaluate("() => window.formcadP16.bim.rcompare") or {}).get("a_page") == 3, what="both sheets over each other")
    page.wait_for_timeout(1500)
    shoot(page, "issues")
    if os.environ.get("REVIEW_SHOTS"):
        page.mouse.click(1140, 20)
        page.wait_for_timeout(400)
        shoot(page, "issues-light")
    part.locator("button", has_text="Take the markups over").click()
    until(lambda: [m["page"] for m in desk.marks() if m["set"] == later] == [1], 30, what="the markup on the new issue")

    page.evaluate("(s) => window.formcadP16.bim.setPage(s, 1)", later)
    page.locator(".rvw-sheets > .rvw-view").focus()
    page.keyboard.press("s")
    page.locator(".rvw-bar .cv-dd-btn[aria-label='Stamp']").click()
    page.get_by_text("Own stamp...", exact=True).last.click()
    desk.dialog().locator("textarea").fill("Checked\nSheet {sheet}\n{?Checked by}")
    shoot(page, "stamp-dialog")
    desk.dialog().locator("button", has_text="Use the stamp").click()
    desk.click(500, 100)
    page.locator(".rvw-typer").wait_for()
    page.keyboard.type("Kim")
    page.keyboard.press("Enter")
    until(lambda: any(m["text"] == "Checked\nSheet A-101\nKim" for m in desk.marks()), what="the filled stamp")
    page.wait_for_timeout(300)
    shoot(page, "stamp")




def test_save_marked_pdf_in_the_main_bar_is_the_careful_save(desk):  # noqa: F811
    page = desk.page
    page.locator(".rvw-sheets > .rvw-view").focus()
    page.keyboard.press("y")
    desk.drag((90, 480), (150, 520))
    desk.wait(1)
    page.keyboard.press("Escape")
    page.locator("button", has_text="Save Marked PDF").first.click()
    field = desk.dialog().locator("input[type=text]").last
    assert field.input_value() == str(desk.folder / "daily-reviewed.pdf"), "beside the file it comes from"
    page.keyboard.press("Enter")
    desk.dialog().locator("text=only marked for removal").wait_for()
    desk.dialog().locator("button", has_text="Cancel").click()
    page.wait_for_timeout(300)
    assert not (desk.folder / "daily-reviewed.pdf").exists()

    src = desk.folder / "signed.pdf"
    data = signed_file(src)
    load(desk, src)
    page.locator("button", has_text="Save Marked PDF").first.click()
    desk.path(src)
    replace = desk.dialog().locator("button", has_text="Replace")
    page.wait_for_timeout(500)
    if replace.count():
        replace.click()
    page.locator(".rvw-sealed", has_text="Ann Engineer").wait_for()
    desk.dialog().locator("button", has_text="Cancel").click()
    assert src.read_bytes() == data
