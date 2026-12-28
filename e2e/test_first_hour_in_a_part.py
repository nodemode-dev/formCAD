"""What people click in their first hour with a part, as they click it: by the buttons, with the mouse in the fields."""
import math

from helpers import until
from test_direct_tools import AT, BOX, part, solids  # noqa: F401
from test_what_beginners_run_into import EDITOR, number

RUN = "(id) => window.formcadShell.commands.run(id)"


def box_part(page, api):
    page.evaluate("async () => { await window.formcadShell.docStore.create('part'); }")
    doc = api.active()
    api.post("/api/docs/%s/command" % doc, {"command": "box", "args": {"corner": [0, 0, 0], "size": [40, 30, 20]}})
    page.evaluate("async () => { await window.formcadShell.view3d().with3d(() => {}); }")
    page.wait_for_function("() => window.formcadView3d.vp.bodyViews.size === 1", timeout=60000)
    page.evaluate("() => window.formcadView3d.vp.zoomExtents(false)")
    page.wait_for_timeout(300)
    return doc


def edge(page, *p):
    x, y = page.evaluate(AT, list(p))
    page.mouse.move(x, y, steps=3)
    page.wait_for_timeout(200)
    page.mouse.click(x, y)


def test_a_typed_radius_replaces_the_shown_one_after_the_button_and_after_an_edge(page, api):
    page.set_default_timeout(60000)
    box_part(page, api)
    page.locator("[data-cmd='pt-fillet']:visible, [data-tool='pt-fillet']:visible").first.click()
    field = number(page)
    field.wait_for()
    field.click()
    page.keyboard.type("5")
    assert field.input_value() == "5"
    page.locator(EDITOR + " .pp-cancel, " + EDITOR + " button:has-text('Cancel')").first.click()
    page.locator("[data-cmd='pt-fillet']:visible, [data-tool='pt-fillet']:visible").first.click()
    field = number(page)
    field.wait_for()
    edge(page, 20, 0, 20)
    page.wait_for_function("(css) => [...document.querySelectorAll(css)].some((x) => /Edge/.test(x.textContent))", arg=EDITOR + " .pp-chips *", timeout=8000)
    field.click()
    page.wait_for_timeout(100)
    page.keyboard.type("4")
    assert field.input_value() == "4"


def test_picked_edges_reach_the_panel_while_a_tool_of_the_view_runs(page, api):
    page.set_default_timeout(60000)
    box_part(page, api)
    page.evaluate(RUN, "dx-tape")
    page.wait_for_timeout(300)
    page.evaluate(RUN, "pt-fillet")
    number(page).wait_for()
    edge(page, 20, 0, 20)
    page.wait_for_function("(css) => [...document.querySelectorAll(css)].some((x) => /Edge/.test(x.textContent))", arg=EDITOR + " .pp-chips *", timeout=8000)


def test_the_size_field_of_the_bar_takes_what_is_typed(page, api):
    page.set_default_timeout(60000)
    page.evaluate("async () => { await window.formcadShell.docStore.create('part'); }")
    doc = api.active()
    page.evaluate("async () => { await window.formcadShell.view3d().with3d(() => {}); }")
    page.evaluate(RUN, "dx-rect")
    page.wait_for_timeout(400)
    page.mouse.click(*page.evaluate(AT, [0, 0, 0]))
    field = page.locator(".dx-strip.is-on .dx-input")
    field.click()
    page.keyboard.type("60 x 40")
    assert field.input_value() == "60 x 40"
    page.keyboard.press("Enter")
    page.wait_for_function("() => document.querySelector('.dx-strip.is-on .dx-label')?.textContent !== 'Sizes'", timeout=20000)
    field.click()
    page.keyboard.type("20")
    page.keyboard.press("Enter")
    until(lambda: solids(api, doc) and abs(solids(api, doc)[0]["volume"] - 48000) < 1e-3, 40, what="a block of 60 x 40 x 20")


def test_two_edges_are_rounded_in_one_step(page, api):
    page.set_default_timeout(60000)
    doc = box_part(page, api)
    page.evaluate(RUN, "dx-round")
    page.wait_for_timeout(300)
    edge(page, 20, 0, 20)
    page.wait_for_timeout(300)
    edge(page, 40, 15, 20)
    page.wait_for_timeout(300)
    page.keyboard.type("2")
    page.keyboard.press("Enter")
    until(lambda: solids(api, doc)[0]["volume"] < BOX - 40, 40, what="the rounded edges")
    lost, each = BOX - solids(api, doc)[0]["volume"], 4 * (1 - math.pi / 4)
    assert each * 66 < lost < each * 70
