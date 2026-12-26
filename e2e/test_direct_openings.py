from test_direct_tools import AT, click, enter, move, part, ready, solids, tool, volume_is  # noqa: F401

FRONT = 40 * 30 * 20


def test_a_window_drawn_on_a_wall_cuts_its_opening_and_a_second_one_is_placed_with_one_click(page, api, part):
    tool(page, "rect")
    click(page, 6, 0, 5)
    move(page, 14, 0, 12)
    enter(page, "8x6")
    page.wait_for_function("() => window.formcadDirect.tools.current === 'push'")
    page.locator('.dx-strip [data-chip="new"]').click()
    enter(page, "1")
    volume_is(api, part, FRONT + 8 * 6)
    ready(page)
    page.keyboard.press("Escape")
    page.wait_for_function("() => !window.formcadDirect.tools.tool")
    page.locator('.v3-bar [data-cmd="v3-level-body"]').click()
    click(page, 10, -1, 8)
    page.locator(".dx-panel button", has_text="Component").first.click()
    page.wait_for_function("() => window.formcadDirect.store.state.library.length === 1")
    ready(page)
    page.locator(".dx-panel button", has_text="Cut an opening").click()
    volume_is(api, part, FRONT - 8 * 6 * 30 + 8 * 6)
    ready(page)
    page.locator(".dx-panel .is-plain .dx-name", has_text="Component").click()
    page.wait_for_function("() => window.formcadDirect.tools.current === 'place'")
    click(page, 28, 0, 5)
    volume_is(api, part, FRONT + 2 * (8 * 6 - 8 * 6 * 30))
