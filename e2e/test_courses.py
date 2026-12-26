"""The courses in the real window: a lesson done with the hand and with help, the list of lessons, the place that is kept, and the pointer that shows a move."""
import os

from conftest import READY
from helpers import type_in, until


def card(page):
    return page.locator(".cv-guide")


def title(page) -> str:
    return page.locator(".cv-guide-title").inner_text()


def help_me(page) -> None:
    before = title(page)
    page.get_by_role("button", name="Do it for me").click()
    until(lambda: title(page) != before, 15, what="the step after '%s'" % before)


def begin(page, course: str, first: str) -> None:
    page.locator(".cv-home [data-cmd=guide-%s]" % course).click()
    until(lambda: card(page).is_visible() and title(page).startswith(first), 20, what="the first step")


def shot(page, name: str) -> None:
    if os.environ.get("FORMCAD_SHOTS"):
        page.wait_for_timeout(700)
        page.screenshot(path=os.path.join(os.environ["FORMCAD_SHOTS"], name + ".png"))


def test_a_course_is_done_by_hand_and_with_help_and_goes_on_where_it_was_left(page, api):
    assert page.locator(".cv-home .cv-guide-card").count() == 10
    begin(page, "plan", "Draw the outside")
    page.wait_for_function("() => { const i = document.querySelector('.cv-cmd-input'); return i && i.placeholder === 'Type a command'; }", timeout=15000)
    size = card(page).bounding_box()
    until(lambda: abs(page.evaluate("() => window.formcadCanvas.view.scale * 6400 / document.querySelector('.cv-canvas-scene').getBoundingClientRect().height") - 1) < 0.01, 5, what="the view of the lesson")
    right = page.evaluate("() => document.querySelector('.cv-canvas-scene').getBoundingClientRect().left + window.formcadCanvas.screenFromWorld(6000, 0)[0]")
    assert right < size["x"], "the card covers the plan"
    type_in(page, "RECTANG", "0,0", "6000,4000")
    until(lambda: title(page).startswith("Give the walls"), 8, what="the second step")
    help_me(page)
    help_me(page)
    assert title(page) == "Dimension the long side" and card(page).bounding_box() == size
    page.get_by_role("button", name="Show me").click()
    pointer = page.locator(".cv-guide-pointer")
    pointer.wait_for(state="visible", timeout=3000)
    assert page.locator(".cv-tool-pulse").inner_text().strip() == "Linear Dimension"
    corner = page.evaluate("() => { const c = document.querySelector('.cv-canvas-scene').getBoundingClientRect(), p = window.formcadCanvas.screenFromWorld(0, 0); return [c.left + p[0], c.top + p[1]]; }")
    until(lambda: (lambda b: abs(b["x"] - corner[0]) < 3 and abs(b["y"] - corner[1]) < 3)(pointer.bounding_box()), 4, 0.05, "the pointer at the corner")
    shot(page, "pointer")
    api.close_all()
    until(lambda: page.locator(".cv-home").is_visible() and not card(page).is_visible(), 8, what="the start page")
    page.reload()
    page.wait_for_selector(READY, timeout=60000)
    begin(page, "plan", "Dimension the long side")
    assert sorted(e["kind"] for e in api.entities()) == ["line", "lwpolyline", "lwpolyline"]
    for _ in range(4):
        help_me(page)
    assert title(page) == "Finished"
    page.get_by_role("button", name="Next lesson").click()
    until(lambda: title(page).startswith("Round all corners"), 10, what="the next lesson")
    page.get_by_role("button", name="Lessons").click()
    rows = page.locator(".cv-guide-row")
    assert rows.count() == 4 and "is-done" in rows.first.get_attribute("class") and "is-current" in rows.nth(1).get_attribute("class")
    shot(page, "lessons")
    rows.nth(2).click()
    until(lambda: title(page).startswith("Make a layer"), 10, what="the picked lesson")


def test_a_review_and_a_steel_lesson_open_in_their_trade_and_show_the_buttons_of_their_panels(page, api):
    begin(page, "review", "Draw a cloud")
    page.wait_for_selector("img.bim-page-img:not(.is-off)", timeout=20000)
    help_me(page)
    page.locator(".tr-ts:not([hidden]) [data-tool=tr-callout]").wait_for(state="visible", timeout=5000)
    page.get_by_role("button", name="Show me").click()
    page.locator(".cv-guide-pointer").wait_for(state="visible", timeout=3000)
    shot(page, "review")
    api.close_all()
    until(lambda: page.locator(".cv-home").is_visible(), 8, what="the start page")
    begin(page, "steel", "Place four columns")
    help_me(page)
    help_me(page)
    page.get_by_role("button", name="Show me").click()
    until(lambda: page.locator(".cv-tool-pulse").inner_text().strip() == "Connect every joint", 5, what="the button of the panel")
    assert page.locator(".cv-tool-pulse").is_visible()
    shot(page, "steel")
    help_me(page)
    assert title(page) == "Finished"
    assert sum(e["kind"] == "connection" for e in api.get("/api/docs/%s/building" % api.active())["elements"]) >= 8
