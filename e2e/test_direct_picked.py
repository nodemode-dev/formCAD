import pytest
from test_direct_tools import AT, BOX, click, enter, move, part, ready, solids, tool, volume_is  # noqa: F401

LOOK = "() => window.formcadView3d.vp.getCamera().position.map((v) => Math.round(v * 1000) / 1000)"


def says(page, text):
    page.wait_for_function("(t) => document.querySelector('.dx-read').textContent === t", arg=text)


def near(page, p, dx, dy):
    x, y = page.evaluate(AT, list(p))
    page.mouse.move(x + dx, y + dy, steps=2)
    page.wait_for_timeout(120)
    page.mouse.down()
    page.mouse.up()


def test_a_line_between_two_edge_middles_is_dragged_up_and_a_flat_roof_is_a_gable(page, api, part):
    tool(page, "line")
    near(page, (20, 0, 20), 4, 3)
    near(page, (20, 30, 20), -4, 3)
    page.wait_for_function("() => window.formcadDirect.tools.current === 'push'")
    ready(page)
    x, y = page.evaluate(AT, [20, 12, 20])
    page.mouse.move(x, y, steps=3)
    page.mouse.down()
    page.mouse.move(x, y - 40, steps=5)
    page.keyboard.type("8")
    page.keyboard.press("Enter")
    page.mouse.up()
    volume_is(api, part, BOX + 40 * 30 * 8 / 2)
    ready(page)
    says(page, "40 x 30 x 28 mm · 28.8 cm³")
    x, y = page.evaluate(AT, [20, 12, 28])
    page.mouse.move(x, y, steps=3)
    page.mouse.down()
    page.mouse.up()
    enter(page, "2")
    volume_is(api, part, BOX + 40 * 30 * 10 / 2)
    assert len(api.get("/api/docs/%s/part" % part)["features"]) == 3


def test_a_picked_face_shows_its_size_takes_a_typed_distance_and_has_an_arrow_to_drag(page, api, part):
    click(page, 25, 12, 20)
    says(page, "Face 12 cm² · 40 x 30 x 20 mm · 24 cm³")
    was = page.evaluate(LOOK)
    enter(page, "2000")
    volume_is(api, part, 40 * 30 * 2020)
    assert page.evaluate(LOOK) == was
    page.wait_for_function("() => window.formcadView3d.vp.sel.faces.length === 1 && !window.formcadDirect.tools.tool")
    enter(page, "-2000")
    volume_is(api, part, BOX)
    page.wait_for_function("() => window.formcadView3d.vp.sel.faces.length === 1 && !window.formcadDirect.tools.tool")
    ready(page)
    x, y = page.evaluate(AT, [20, 15, 20])
    page.mouse.move(x, y - 30, steps=3)
    page.mouse.down()
    page.mouse.move(x, y - 60, steps=4)
    page.keyboard.type("5")
    page.keyboard.press("Enter")
    page.mouse.up()
    volume_is(api, part, 40 * 30 * 25)


def test_a_number_typed_in_the_3d_view_reaches_the_command_line_whole_and_one_digit_turns_the_view(page, api, part):
    was = page.evaluate(LOOK)
    page.evaluate("() => window.formcadView3d.vp.canvas.focus()")
    page.keyboard.type("2000")
    assert page.locator(".cv-cmd-input").input_value() == "2000"
    page.wait_for_timeout(800)
    assert page.evaluate(LOOK) == was
    page.keyboard.press("Escape")
    page.evaluate("() => window.formcadView3d.vp.canvas.focus()")
    page.keyboard.press("5")
    page.wait_for_function("(p) => { const c = window.formcadView3d.vp.getCamera(); return c.position[2] - c.target[2] > 5 && Math.abs(c.position[0] - c.target[0]) < 0.01 * c.position[2]; }", arg=was)


def test_the_ridge_button_raises_the_middle_of_a_flat_roof_with_one_number(page, api, part):
    tool(page, "push")
    page.locator('.dx-strip [data-chip="ridge"]').click()
    move(page, 28, 12, 20)
    enter(page, "10")
    volume_is(api, part, BOX + 40 * 30 * 10 / 2)


def test_a_box_is_hollowed_from_its_open_side_and_gets_a_lid(page, api, part):
    tool(page, "push")
    page.locator('.dx-strip [data-chip="hollow"]').click()
    move(page, 28, 12, 20)
    enter(page, "2")
    walls = BOX - 36 * 26 * 18
    volume_is(api, part, walls)
    ready(page)
    tool(page, "rect")
    near(page, (0, 0, 20), 3, 2)
    near(page, (40, 30, 20), -3, 2)
    page.wait_for_function("() => window.formcadDirect.tools.current === 'push'")
    page.locator('.dx-strip [data-chip="new"]').click()
    enter(page, "3")
    volume_is(api, part, walls + 40 * 30 * 3)
    assert len(solids(api, part)) == 2


def test_a_guide_beside_an_edge_is_as_long_as_the_edge_however_the_pointer_leaves_it(page, api, part):
    tool(page, "tape")
    near(page, (20, 0, 20), 2, 1)
    move(page, 31, 7, 20)
    enter(page, "5")
    ready(page)
    [guide] = api.get("/api/docs/%s/direct" % part)["guides"]
    ends = sorted([guide["from"], guide["to"]])
    assert ends[0] == pytest.approx([0, 5, 20], abs=1e-6) and ends[1] == pytest.approx([40, 5, 20], abs=1e-6)


def test_a_line_from_the_middle_of_an_edge_starts_exactly_there_in_a_new_part(page, api, part):
    tool(page, "line")
    page.mouse.move(*(v + d for v, d in zip(page.evaluate(AT, [20, 0, 20]), (3, 3))), steps=2)
    page.wait_for_function("() => window.formcadDirect.tools.layer.found?.label === 'Midpoint'")
    assert page.evaluate("() => window.formcadDirect.tools.layer.found.p") == pytest.approx([20, 0, 20], abs=1e-6)
