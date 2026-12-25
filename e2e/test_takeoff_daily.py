import os
import re

import pytest

from helpers import path_dialog, until

W, H = 420.0, 297.0
MM = 72.0 / 25.4


def plan(path, pages=2):
    """A PDF set whose every sheet holds one 280 x 160 mm room."""
    body = b"0.5 w %.3f %.3f %.3f %.3f re S" % (60 * MM, (H - 220) * MM, 280 * MM, 160 * MM)
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(b"%d 0 R" % (4 + i) for i in range(pages)), pages), b"<< /Length %d >>\nstream\n%s\nendstream" % (len(body), body)]
    objs += [b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.3f %.3f] /Contents 3 0 R /Resources << >> >>" % (W * MM, H * MM)] * pages
    data, at = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        at.append(len(data))
        data += b"%d 0 obj\n%s\nendobj\n" % (i, o)
    data += b"xref\n0 %d\n0000000000 65535 f \n%s" % (len(objs) + 1, b"".join(b"%010d 00000 n \n" % a for a in at)) + b"trailer << /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, len(data))
    path.write_bytes(data)
    return str(path)


class Desk:
    """The takeoff area as an estimator sees it, with the sheet in millimetres."""

    def __init__(self, page, api, doc):
        self.page, self.api, self.doc = page, api, doc
        self.panel = page.locator('[data-panel="bimtakeoff"]')

    def items(self):
        return self.api.get("/api/docs/%s/review" % self.doc)["takeoff"]["items"]

    def sheet(self, n=1):
        return self.api.get("/api/docs/%s/review" % self.doc)["sets"][0]["pages"][n - 1]

    def open(self, title):
        head = self.panel.locator(".u8-sec-title", has_text=re.compile("^%s$" % title))
        if head.get_attribute("aria-expanded") != "true":
            head.click()
        return head.locator("xpath=..")

    def tool(self, name):
        b = self.panel.locator(".bim-tool", has_text=re.compile("^%s$" % name))
        b.click()
        self.page.wait_for_function("(n) => [...document.querySelectorAll('.bim-tool.is-on')].some((b) => b.textContent === n)", arg=name)

    def at(self, x, y):
        r = self.page.locator("svg.bim-page-svg").bounding_box()
        return r["x"] + x / W * r["width"], r["y"] + y / H * r["height"]

    def click(self, *points, **more):
        for x, y in points:
            self.page.mouse.click(*self.at(x, y), **more)
            self.page.wait_for_timeout(330)

    def wait(self, count):
        return until(lambda: (lambda v: v if len(v) == count else None)(self.items()), what="%d items" % count)


@pytest.fixture()
def desk(page, api, tmp_path):
    doc = api.post("/api/docs", {"name": "Takeoff", "template": "bim"})["id"]
    api.post("/api/docs/%s/review/sets" % doc, {"path": plan(tmp_path / "set.pdf")})
    page.wait_for_selector(".bim-tab[data-area=takeoff]", timeout=20000)
    page.locator(".bim-tab[role=tab][data-area=takeoff]").click()
    page.wait_for_selector("img.bim-page-img:not(.is-off)", timeout=20000)
    page.set_default_timeout(10000)
    yield Desk(page, api, doc)
    shot(page, "end")


_n = []


def shot(page, name):
    _n.append(name)
    name = "%02d-%s" % (len(_n), name)
    folder = os.environ.get("FORMCAD_SHOTS")
    if folder:
        page.screenshot(path=os.path.join(folder, name + ".png"))


def typed(box, text):
    box.fill(text)
    box.press("Enter")


def test_an_estimator_scales_measures_corrects_and_sums_up(desk, page, api):
    measure = desk.open("Measure")
    desk.tool("Area")
    assert "no scale yet" in page.locator(".cv-toast", has_text="scale").first.inner_text()
    page.keyboard.press("Escape")

    scale = desk.open("Scale")
    typed(scale.locator("label", has_text="Known distance").locator("input"), "28m")
    desk.tool("Pick two points")
    desk.click((61, 61), (339, 61))
    until(lambda: desk.sheet(1).get("scale"), what="a scale from two points")
    assert desk.sheet(1)["scale"] == pytest.approx(100, abs=0.05) and not desk.sheet(2).get("scale")

    typed(measure.locator("label", has_text=re.compile("^Item")).locator("input"), "Floor")
    typed(measure.locator("label", has_text="Unit cost").locator("input"), "10")
    desk.tool("Area")
    desk.click((61, 61), (200, 140), (339, 61))
    page.keyboard.press("Control+z")
    page.keyboard.press("Backspace")
    desk.click((339, 61), (339, 219), (300, 200))
    page.keyboard.press("Control+z")
    page.mouse.move(*desk.at(70, 200))
    page.wait_for_function("() => /m²/.test(document.querySelector('.take-draft-said')?.textContent ?? '')")
    shot(page, "draft")
    desk.click((61, 219), (61, 61))
    floor = desk.wait(1)[0]
    assert floor["quantity"] == pytest.approx(28 * 16, abs=0.05) and floor["total"] == pytest.approx(4480, abs=1)
    assert len(floor["pts"]) == 4

    page.keyboard.press("r")
    desk.click((80, 80), (120, 110))
    small = desk.wait(2)[1]
    assert small["quantity"] == pytest.approx(4 * 3, abs=0.2)
    page.keyboard.press("Escape")

    desk.click((61, 150))
    desk.click((70, 60))
    more = desk.open("More about the picked item")
    page.locator(".take-items tr", has_text="Floor").first.click()
    typed(more.locator("label", has_text="Times").locator("input"), "3")
    until(lambda: desk.items()[0]["quantity"] == pytest.approx(28 * 16 * 3, abs=0.2), what="three storeys")
    more.locator("label", has_text="Pattern").locator("select").select_option("cross")
    more.locator("label", has_text="Colour").locator("select").select_option("6")
    until(lambda: (desk.items()[0]["colour"], desk.items()[0]["pattern"]) == ("6", "cross"), what="its look")
    page.wait_for_function("(id) => { const n = document.querySelector(`.rv-item[data-item=\"${id}\"] .rv-take-fill`); return n && getComputedStyle(n).fill.includes('take-cross-6'); }", arg=floor["id"])
    shot(page, "look-dark")

    summary = desk.open("Summary")
    total = api.get("/api/docs/%s/review" % desk.doc)["takeoff"]["total"]
    until(lambda: ("Total %.2f USD" % total) in summary.inner_text(), what="the total in the summary")
    summary.scroll_into_view_if_needed()
    shot(page, "summary")
    if os.environ.get("FORMCAD_SHOTS"):
        page.locator("[aria-label='Light or dark']").click()
        page.wait_for_timeout(600)
        shot(page, "look-light")


def test_a_wall_with_openings_goes_to_the_next_sheet_and_into_a_workbook(desk, page, api, tmp_path):
    api.post("/api/docs/%s/review/takeoff/scale" % desk.doc, {"set": desk.api.get("/api/docs/%s/review" % desk.doc)["sets"][0]["id"], "pages": [1, 2], "scale": 100})
    measure = desk.open("Measure")
    typed(measure.locator("label", has_text=re.compile("^Item")).locator("input"), "Block wall")
    measure.locator("label", has_text="What to work out").locator("select").select_option("area")
    typed(measure.locator("label", has_text="Depth or height").locator("input"), "2.5m")
    desk.tool("Length")
    desk.click((61, 61), (339, 61))
    page.keyboard.press("Enter")
    wall = desk.wait(1)[0]
    assert (wall["unit"], wall["quantity"]) == ("m2", pytest.approx(28 * 2.5, abs=0.01))
    page.keyboard.press("Escape")

    page.locator(".take-items tr", has_text="Block wall").first.click()
    more = desk.open("More about the picked item")
    typed(more.locator("label", has_text="Openings to deduct").locator("input"), "900x2100x2, 1.2m x 1.2m")
    net = 28 * 2.5 - 2 * 0.9 * 2.1 - 1.44
    until(lambda: desk.items()[0]["quantity"] == pytest.approx(net, abs=0.01), what="the openings taken off")
    more.locator("label", has_text="Copy to").locator("select").select_option(index=1)
    typed(more.locator("label", has_text="Storey of the copies").locator("input"), "Upper")
    more.locator("button", has_text=re.compile("^Copy$")).click()
    copy = desk.wait(2)[1]
    assert (copy["page"], copy["storey"], copy["quantity"]) == (2, "Upper", pytest.approx(net, abs=0.01))

    summary = desk.open("Summary")
    summary.locator("label", has_text="Group by").locator("select").select_option("storey")
    until(lambda: "Upper" in summary.inner_text(), what="the storeys in the summary")
    summary.locator("button", has_text="Export...").click()
    path_dialog(page).locator("input").first.fill(str(tmp_path / "wall.pdf"))
    page.keyboard.press("Enter")
    until(lambda: (tmp_path / "wall.pdf").is_file(), what="the coloured pdf")
    assert (tmp_path / "wall.pdf").read_bytes()[:5] == b"%PDF-"
