import pytest
from test_direct_tools import AT, BOX, GROUND, click, enter, move, part, ready, solids, tool, volume_is  # noqa: F401


def press(page, name):
    page.locator('.dx-bar [data-cmd="dx-%s"]' % name).click()
    page.wait_for_timeout(300)


def current(page):
    return page.evaluate("() => window.formcadDirect.tools.current")


@pytest.fixture()
def empty(page, api):
    page.evaluate("async () => { await window.formcadShell.docStore.create('part'); }")
    page.evaluate("async () => { await window.formcadShell.view3d().with3d(() => {}); }")
    return api.active()


@pytest.mark.parametrize("name,size,area", [("rect", "40x25", 1000.0), ("polygon", "10", 259.8076211353316)])
def test_push_or_pull_pressed_after_a_shape_stays_on_and_takes_the_typed_height(page, api, empty, name, size, area):
    press(page, name)
    click(page, 0, 0, 0)
    move(page, 30, 0, 0) if name == "polygon" else move(page, 30, 20, 0)
    enter(page, size)
    page.wait_for_function("() => window.formcadDirect.tools.current === 'push'")
    page.wait_for_timeout(1500)
    press(page, "push")
    assert current(page) == "push"
    click(page, 4, 3, 0)
    enter(page, "20")
    volume_is(api, empty, area * 20)
    ready(page)
    press(page, "push")
    assert current(page) == ""


def test_push_or_pull_pressed_after_an_offset_or_while_a_picked_face_takes_a_number_stays_on(page, api, part):
    press(page, "offset")
    click(page, 20, 15, 20)
    enter(page, "2.5")
    page.wait_for_function("() => window.formcadDirect.tools.current === 'push'")
    ready(page)
    press(page, "push")
    assert current(page) == "push"
    enter(page, "5")
    volume_is(api, part, BOX + 35 * 25 * 5)
    ready(page)
    press(page, "push")
    click(page, 40, 15, 10)
    page.keyboard.type("7")
    press(page, "push")
    assert current(page) == "push"
    move(page, 40, 15, 10)
    enter(page, "3")
    volume_is(api, part, BOX + 35 * 25 * 5 + 30 * 20 * 3)


def test_a_tool_chosen_while_the_shape_is_still_being_drawn_is_not_taken_away_and_typing_the_command_keeps_it(page, api, empty):
    page.route("**/command", lambda r: (page.wait_for_timeout(700), r.continue_()))
    press(page, "rect")
    click(page, 0, 0, 0)
    move(page, 30, 20, 0)
    enter(page, "40x25")
    press(page, "circle")
    page.wait_for_function("() => window.formcadDirect.store.state?.drawings.length === 1")
    page.wait_for_timeout(500)
    page.unroute("**/command")
    assert current(page) == "circle"
    press(page, "push")
    page.evaluate("() => document.querySelector('.cv-cmd-input').focus()")
    enter(page, "PUSHPULL")
    page.wait_for_timeout(400)
    assert current(page) == "push"
