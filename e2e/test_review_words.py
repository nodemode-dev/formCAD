"""Words typed straight after a markup, the way back from a comparison, and requests that are in reach."""
import review_set
from helpers import until
from test_review_daily import desk, twelve, window  # noqa: F401

TYPER = ".rvw-typer"


def texts(desk) -> list:
    return [m["text"] for m in desk.marks()]


def test_words_typed_straight_after_a_shape_belong_to_it(desk):  # noqa: F811
    page = desk.page
    page.keyboard.press("c")
    desk.drag((100, 100), (200, 160))
    page.keyboard.type("Rail missing")
    page.keyboard.press("Enter")
    until(lambda: texts(desk) == ["Rail missing"], what="the words of the cloud")
    assert page.evaluate("() => window.formcadP16.bim.rtool") == ""

    shapes = {"r": "Box", "e": "Ellipse", "l": "Line", "a": "Arrow", "h": "Highlight", "p": "Pen"}
    for i, (key, word) in enumerate(shapes.items()):
        page.keyboard.press(key)
        desk.drag((250 + 60 * i, 200), (290 + 60 * i, 240))
        page.keyboard.type("%s one" % word)
        page.keyboard.press("Enter")
        until(lambda: texts(desk)[-1] == "%s one" % word, what="the words of the %s" % word)
    page.keyboard.press("g")
    for p in ((100, 300), (160, 300), (160, 340)):
        desk.click(*p)
    page.keyboard.press("Enter")
    page.keyboard.type("Two")
    page.keyboard.press("Shift+Enter")
    page.keyboard.type("rows")
    desk.click(300, 400)
    until(lambda: texts(desk)[-1] == "Two\nrows", what="the words kept by a click beside them")
    assert len(desk.marks()) == 8


def test_a_shape_without_words_stays_and_the_keys_still_work(desk):  # noqa: F811
    page = desk.page
    page.keyboard.press("c")
    desk.drag((100, 100), (200, 160))
    page.locator(TYPER).wait_for()
    b, top = page.locator(TYPER).bounding_box(), desk.at(100, 100)[1]
    assert b["y"] + b["height"] <= top, "the shape stays in view"
    page.keyboard.type("no")
    page.keyboard.press("Escape")
    assert [m["text"] for m in desk.wait(1)] == [""]

    page.keyboard.press("r")
    desk.drag((300, 100), (400, 160))
    desk.wait(2)
    page.keyboard.press("ArrowRight")
    until(lambda: 300.5 < desk.marks()[1]["pts"][0][0] < 301.5, what="the box one millimetre to the right")
    page.keyboard.press("Delete")
    desk.wait(1)

    page.keyboard.press("r")
    desk.drag((300, 100), (400, 160))
    desk.wait(2)
    page.keyboard.press("Control+z")
    desk.wait(1)

    page.locator(".rvw-tools [aria-label='Keep the tool after each markup']").click()
    page.keyboard.press("c")
    for x in (300, 450, 600):
        desk.drag((x, 200), (x + 80, 260))
    assert len(desk.wait(4)) == 4
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    page.locator(".rvw-tools [aria-label='Keep the tool after each markup']").click()

    page.keyboard.press("c")
    desk.drag((100, 300), (200, 360))
    desk.wait(5)
    field = page.locator("[data-panel=bimreview] .cv-field:visible", has_text="Subject").locator("input")
    field.click()
    page.keyboard.type("Stairs")
    page.keyboard.press("Tab")
    until(lambda: desk.marks()[4]["subject"] == "Stairs", what="the words typed in the panel")
    page.keyboard.press("Escape")


def test_no_mark_of_a_comparison_stays_on_the_sheet(desk, monkeypatch):  # noqa: F811
    page = desk.page
    monkeypatch.setattr(review_set, "TITLES", tuple("Section A-B" if x == "Section A-A" else x for x in review_set.TITLES))
    review_set.write_set(desk.folder / "later.pdf", 5, 20)
    desk.api.post("/api/docs/%s/review/sets" % desk.doc, {"path": str(desk.folder / "later.pdf")})
    page.wait_for_function("() => window.formcadP16.bim.review.sets.length === 2")
    seen = lambda: page.locator(".rvw-sheets > .rvw-view .rv-lit").count()
    part = page.locator(".bim-panel .u8-sec", has_text="Compare two issues")
    part.locator("button", has_text="Compare the sets").click()
    row = part.locator(".rvw-pairs .bim-row", has_text="A-103")
    until(lambda: "1 text" in row.inner_text(), 60, what="the compared sheet")
    for back in ("button", "key"):
        row.click()
        until(lambda: seen() == 1, what="the changed words lit in the comparison")
        if back == "button":
            page.get_by_role("button", name="Back to the sheet").click()
        else:
            page.keyboard.press("Escape")
        until(lambda: page.evaluate("() => window.formcadP16.bim.rcompare") is None, what="the sheet again")
        page.wait_for_timeout(100)
        assert seen() == 0, "marks of the comparison stayed after the %s" % back


def test_requests_are_one_click_away_when_the_review_opens(desk):  # noqa: F811
    page = desk.page
    page.evaluate("() => { document.querySelector('.cv-dock-column').scrollTop = 0; }")
    col = page.locator(".cv-dock-column").bounding_box()

    def in_view(loc):
        loc.wait_for()
        b = loc.bounding_box()
        assert col["y"] <= b["y"] and b["y"] + b["height"] <= col["y"] + col["height"] - 32, "%s in %s" % (b, col)

    review = page.locator("[data-panel=bimreview]")
    way, new = (review.get_by_role("button", name=n, exact=True) for n in ("Requests and rounds", "Request"))
    in_view(way)
    in_view(new)
    way.click(timeout=3000)
    in_view(page.locator("[data-panel=bimrequests] .rfi-list"))

    page.locator(".rvw-sheets > .rvw-view").focus()
    page.keyboard.press("c")
    desk.drag((100, 100), (200, 160))
    page.keyboard.type("Rail missing")
    page.keyboard.press("Enter")
    until(lambda: texts(desk) == ["Rail missing"], what="the words of the cloud")
    page.evaluate("() => { document.querySelector('.cv-dock-column').scrollTop = 0; }")
    new.click(timeout=3000)
    title = page.locator(".rfi-new input").first
    in_view(title)
    page.keyboard.type("Rail")
    assert title.input_value() == "Rail"
    page.locator(".rfi-new textarea:visible").first.fill("Which rail?")
    page.locator(".rfi-new .cv-field:visible", has_text="Who answers").locator("input").fill("Anna")
    page.locator(".rfi-new").get_by_role("button", name="Send", exact=True).click()
    until(lambda: [x["links"][0]["place"]["mark"] for x in desk.api.get("/api/docs/%s/requests" % desk.doc)["items"]] == [desk.marks()[0]["id"]], what="the request about the cloud")
