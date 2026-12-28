import math

import pytest

from helpers import new_drawing, type_in, until
from test_direct_tools import AT, BOX, part, solids  # noqa: F401
from test_plan_drawing import plan  # noqa: F401
from test_takeoff_daily import desk  # noqa: F401


def test_escape_keeps_what_was_counted(desk, page):  # noqa: F811
    desk.open("Measure")
    desk.tool("Count")
    desk.click((100, 100), (140, 100), (180, 100))
    page.keyboard.press("Escape")
    item = desk.wait(1)[0]
    assert item["quantity"] == 3 and len(item["pts"]) == 3


def test_walls_around_take_two_typed_sides(plan, page):  # noqa: F811
    plan.tool("wallbox")
    plan.tap(0, 0)
    plan.to(3000, 2000)
    page.keyboard.type("6000,4000")
    page.keyboard.press("Enter")
    until(lambda: len(plan.rows("wall")) == 4 and plan.rows("space"), 8, what="four walls and a room")
    assert plan.rows("space")[0]["area_m2"] == pytest.approx(5.6 * 3.6, abs=1e-3)


def test_wall_corners_are_typed_as_places(plan, page):  # noqa: F811
    plan.tool("wall")
    plan.to(2000, 2000)
    for typed in ("0,0", "8000,0", "@0,5000"):
        page.keyboard.type(typed)
        page.keyboard.press("Enter")
        page.wait_for_timeout(250)
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    walls = until(lambda: (lambda r: r if len(r) == 2 else None)(plan.rows("wall")), 8, what="two walls")
    assert sorted(w["length_m"] for w in walls) == [5.0, 8.0]


EDITOR = "aside.pp[aria-hidden=false]"


def number(page):
    return page.locator(EDITOR + " .pp-props input.pp-in[type=text]").first


def test_a_click_into_a_number_field_selects_the_number(page, api, part):  # noqa: F811
    page.evaluate("() => window.formcadShell.commands.run('pt-fillet')")
    field = number(page)
    field.wait_for()
    field.fill("12.5")
    page.locator(EDITOR + " .pp-name input").click()
    field.click()
    page.keyboard.type("3")
    assert field.input_value() == "3"


def test_edges_of_a_plain_box_are_rounded_one_click_after_another(page, api):
    page.set_default_timeout(60000)
    page.evaluate("async () => { await window.formcadShell.docStore.create('part'); }")
    doc = api.active()
    api.post("/api/docs/%s/command" % doc, {"command": "box", "args": {"corner": [0, 0, 0], "size": [40, 30, 20]}})
    page.evaluate("async () => { await window.formcadShell.view3d().with3d(() => {}); }")
    page.wait_for_function("() => window.formcadView3d.vp.bodyViews.size === 1")
    page.evaluate("() => window.formcadView3d.vp.zoomExtents(false)")
    page.wait_for_timeout(300)
    page.evaluate("() => window.formcadShell.commands.run('pt-fillet')")
    field = number(page)
    field.wait_for()
    field.click()
    page.keyboard.type("2")
    page.keyboard.press("Tab")
    for n, p in enumerate(((20, 0, 20), (40, 15, 20)), 1):
        x, y = page.evaluate(AT, list(p))
        page.mouse.move(x, y, steps=3)
        page.wait_for_timeout(200)
        page.mouse.click(x, y)
        page.wait_for_function("([css, n]) => [...document.querySelectorAll(css)].filter((x) => /Edge/.test(x.textContent)).length >= n", arg=[EDITOR + " .pp-refs *", n], timeout=8000)
    page.locator(EDITOR + " .pp-ok").click()
    until(lambda: solids(api, doc) and solids(api, doc)[0]["volume"] < BOX - 40, 40, what="the rounded edges")
    lost, each = BOX - solids(api, doc)[0]["volume"], 4 * (1 - math.pi / 4)
    assert each * 66 < lost < each * 70


def test_a_flat_tool_in_a_part_says_where_it_draws(page, api, part):  # noqa: F811
    type_in(page, "CIRCLE")
    note = page.locator(".cv-toast", has_text="draws in the flat drawing").first
    note.wait_for()
    note.get_by_role("button", name="Start Sketch").click()
    until(lambda: not api.state()["active"] or api.state().get("command") != "CIRCLE", what="the circle to stop")


def test_typed_names_of_windows_open_them(page, api):
    new_drawing(page, api)
    type_in(page, "DSETTINGS")
    page.locator(".cv-prefs-nav").first.wait_for(state="visible", timeout=5000)
    page.keyboard.press("Escape")
    page.locator(".cv-prefs-nav").first.wait_for(state="hidden", timeout=5000)
    type_in(page, "QSELECT")
    page.locator(".cv-scrim:not([hidden]) .cv-dialog, [data-panel]:visible", has_text="Quick Select").first.wait_for(timeout=5000)
    page.keyboard.press("Escape")
    count = len(api.docs())
    box = page.locator(".cv-cmd-input")
    box.fill("NEW")
    box.press("Enter")
    until(lambda: len(api.docs()) == count + 1, what="a new drawing")


def test_escape_can_be_taken_back_while_a_length_is_measured(desk, page):  # noqa: F811
    sheet = desk.api.get("/api/docs/%s/review" % desk.doc)["sets"][0]["id"]
    desk.api.post("/api/docs/%s/review/takeoff/scale" % desk.doc, {"set": sheet, "pages": [1], "scale": 100})
    desk.open("Measure")
    desk.tool("Length")
    desk.click((100, 100), (160, 100), (160, 140))
    page.keyboard.press("Escape")
    page.wait_for_timeout(200)
    assert desk.items() == []
    page.keyboard.press("Control+z")
    page.wait_for_timeout(200)
    page.keyboard.press("Enter")
    assert len(desk.wait(1)[0]["pts"]) == 3


def test_a_word_beside_a_tick_sets_the_tick_and_no_wall(plan, page):  # noqa: F811
    plan.tool("wallbox")
    word = page.locator(".bim-opts label:has(input[type=checkbox])").first
    was = word.locator("input").is_checked()
    r = word.bounding_box()
    page.mouse.click(r["x"] + r["width"] - 6, r["y"] + r["height"] / 2)
    page.wait_for_timeout(300)
    assert word.locator("input").is_checked() is not was and not plan.rows("wall")


def test_a_typed_place_is_shown_as_x_and_y(plan, page):  # noqa: F811
    plan.tool("wall")
    plan.tap(0, 0)
    plan.to(2000, 0)
    page.keyboard.type("4250,5")
    until(lambda: "X 4250 · Y 5" in page.locator(".bim-start").inner_text(), 5, what="the place in words")
    page.keyboard.press("Escape")


def test_an_expression_with_spaces_is_typed_on_the_command_line(page, api):
    new_drawing(page, api)
    box = page.locator(".cv-cmd-input")
    box.click()
    page.keyboard.type("(* 6 7)")
    page.keyboard.press("Enter")
    until(lambda: "42" in str(api.state().get("history", api.state())), 8, what="the answer")
