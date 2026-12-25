import math

from helpers import idle, lines, new_drawing, type_in, until, zoom_to


def _sheet(page, api, height: float = 338):
    new_drawing(page, api)
    type_in(page, "OSMODE", "0")
    type_in(page, "SNAPMODE", "0")
    return zoom_to(page, api, 0, 0, height)


def _move(page, view, x, y):
    page.mouse.move(*view.screen(x, y))
    page.wait_for_timeout(80)


def _click(page, view, x, y):
    _move(page, view, x, y)
    page.mouse.down()
    page.mouse.up()
    page.wait_for_timeout(150)


def _type(page, text: str, key: str = "Enter"):
    page.keyboard.type(text)
    page.wait_for_timeout(60)
    page.keyboard.press(key)
    page.wait_for_timeout(150)


def _near(a, b, tol: float = 0.01) -> bool:
    return math.dist(a, b) <= tol


def _has(api, a, b, tol: float = 0.01) -> bool:
    return any((_near(s, a, tol) and _near(e, b, tol)) or (_near(s, b, tol) and _near(e, a, tol)) for s, e in lines(api))


def _clear(page, api):
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    idle(api)
    type_in(page, "ERASE", "ALL", "")
    until(lambda: not api.entities(), what="an empty drawing")


def test_sizes_typed_in_feet_and_inches_follow_the_direction_of_the_pointer(page, api):
    view = _sheet(page, api)
    _move(page, view, 0, 0)
    _type(page, "l", "Space")
    _click(page, view, -50, 0)
    _move(page, view, -50, 60)
    _type(page, "30")
    _type(page, "2'6\"")
    page.keyboard.press("Enter")
    idle(api)
    [first, second] = lines(api)
    assert _near(first[1], (-50, 30)) and _near(second[1], (-50, 60))


def test_space_repeats_the_last_command_and_fast_typing_loses_nothing(page, api):
    view = _sheet(page, api)
    _move(page, view, 40, 40)
    page.keyboard.type("l 10,10 30,10  l 0,0 0,20  ", delay=0)
    until(lambda: len(lines(api)) == 2 and not api.state()["active"], what="two lines")
    assert _has(api, (10, 10), (30, 10)) and _has(api, (0, 0), (0, 20))
    page.keyboard.press("Space")
    until(lambda: api.state()["command"] == "LINE", what="the repeated command")


def test_a_suggestion_starts_its_command_and_a_shaky_click_is_still_a_click(page, api):
    view = _sheet(page, api)
    _move(page, view, 0, 0)
    page.keyboard.type("lin")
    page.locator(".cv-cmd-ac-row").first.click()
    until(lambda: api.state()["command"] == "LINE", what="the suggested command")
    x, y = view.screen(-60, -20)
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 8, y + 3)
    page.mouse.up()
    _click(page, view, 0, -20)
    page.keyboard.press("Enter")
    idle(api)
    assert _has(api, (-60, -20), (0, -20), 0.5)


def test_grips_take_typed_lengths_angles_copies_and_a_base_point(page, api):
    view = _sheet(page, api)

    def held(grip):
        _clear(page, api)
        type_in(page, "LINE", "0,0", "40,0", "")
        _click(page, view, 10, 0.2)
        _click(page, view, *grip)

    held((40, 0))
    _move(page, view, 60, 0)
    _type(page, "50")
    until(lambda: _has(api, (0, 0), (50, 0)), what="the typed length")

    held((0, 0))
    page.keyboard.press("Space")
    page.keyboard.press("Space")
    _move(page, view, 20, 20)
    _type(page, "90")
    until(lambda: _has(api, (0, 0), (0, 40)), what="the typed angle")

    held((20, 0))
    _type(page, "c")
    _click(page, view, 20, 10)
    _click(page, view, 20, 20)
    page.keyboard.press("Enter")
    until(lambda: len(lines(api)) == 3, what="two copies")
    assert not api.state()["active"] and _has(api, (0, 20), (40, 20), 0.5)

    held((40, 0))
    _type(page, "b")
    _click(page, view, 0, 0)
    _type(page, "@10,5")
    until(lambda: _has(api, (0, 0), (50, 5)), what="the shift from the base point")


def test_trim_takes_shift_and_a_line_drawn_across_the_waste(page, api):
    view = _sheet(page, api)
    for y in (0, 5, 10):
        type_in(page, "LINE", "0,%d" % y, "60,%d" % y, "")
    type_in(page, "LINE", "20,-20", "20,20", "")
    type_in(page, "LINE", "40,-20", "40,20", "")
    type_in(page, "TRIM")
    _move(page, view, 30, -8)
    page.mouse.down()
    for k in range(1, 9):
        page.mouse.move(*view.screen(30, -8 + 3 * k))
    page.mouse.up()
    until(lambda: len(lines(api)) == 8, what="three trimmed lines")
    page.keyboard.press("Enter")
    _clear(page, api)
    type_in(page, "LINE", "0,0", "15,0", "")
    type_in(page, "LINE", "40,-20", "40,20", "")
    type_in(page, "TRIM")
    page.keyboard.down("Shift")
    _click(page, view, 12, 0)
    page.keyboard.up("Shift")
    page.keyboard.press("Enter")
    until(lambda: _has(api, (0, 0), (40, 0)), what="the line extended with Shift")


def test_a_double_click_puts_the_text_into_the_command_line_to_correct_it(page, api):
    view = _sheet(page, api)
    type_in(page, "TEXT", "0,0", "10", "0", "Kitchn", "")
    idle(api)
    page.mouse.dblclick(*view.screen(3, 4))
    box = page.locator(".cv-cmd-input")
    until(lambda: box.input_value() == "Kitchn", what="the text in the command line")
    page.keyboard.press("End")
    page.keyboard.press("Backspace")
    _type(page, "en")
    until(lambda: [e["text"] for e in api.entities("text")] == ["Kitchen"], what="the corrected text")
