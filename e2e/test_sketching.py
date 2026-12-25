import math

import pytest

from helpers import idle, type_in, until, zoom_to


def corners(api):
    return [v["p"][:2] for v in api.entities("lwpolyline")[-1]["vertices"]]


def square(pts) -> bool:
    for a, b, c in zip(pts, pts[1:] + pts[:1], pts[2:] + pts[:2]):
        u, v = [b[k] - a[k] for k in (0, 1)], [c[k] - b[k] for k in (0, 1)]
        if abs(u[0] * v[0] + u[1] * v[1]) > 1e-6 * math.hypot(*u) * math.hypot(*v):
            return False
    return True


def test_a_rectangle_drawn_dragged_sized_and_rounded_with_the_mouse_keeps_its_shape(page, api):
    page.evaluate("async () => { await window.formcadShell.docStore.create('part'); }")
    page.evaluate("() => { window.formcadShell.commands.run('pt-sketch'); }")
    page.locator(".pt-planes [role=menuitem]", has_text="Top plane").click()
    page.locator(".pt-sketchbar.is-on").wait_for(timeout=10000)
    page.wait_for_function("() => document.querySelector('.pt-sk-rel').getAttribute('aria-pressed') === 'true'")
    view = zoom_to(page, api, 60, 40, 140)
    type_in(page, "OSMODE", "0")
    type_in(page, "SNAPMODE", "0")

    def click(x, y):
        page.mouse.move(*view.screen(x, y), steps=3)
        page.mouse.click(*view.screen(x, y))
        page.wait_for_timeout(150)

    type_in(page, "RECTANG")
    click(20, 15)
    click(80, 55)
    idle(api)
    assert square(corners(api))
    page.wait_for_function("() => document.querySelector('.pt-sk-state').textContent.includes('4')")

    click(50, 15)
    until(lambda: api.state()["selection"], what="the rectangle selected")
    page.wait_for_timeout(300)
    before = corners(api)
    top = max(before, key=lambda p: p[0] + p[1])
    page.mouse.move(*view.screen(*top), steps=4)
    page.mouse.down()
    page.mouse.move(*view.screen(95, 60), steps=6)
    page.mouse.up()
    until(lambda: max(p[0] for p in corners(api)) > 90, what="the dragged corner")
    pts = corners(api)
    assert square(pts)
    page.keyboard.press("Escape")

    low = min(p[1] for p in pts)
    left = min(p[0] for p in pts)
    type_in(page, "SKETCHDIM")
    click(left + 25, low)
    page.keyboard.press("Enter")
    page.wait_for_timeout(200)
    type_in(page, "70")
    idle(api)
    type_in(page, "SKETCHDIM")
    click(min(p[0] for p in corners(api)), low + 12)
    page.keyboard.press("Enter")
    page.wait_for_timeout(200)
    type_in(page, "40")
    idle(api)
    pts = corners(api)
    assert square(pts) and sorted((round(math.dist(pts[0], pts[1]), 6), round(math.dist(pts[1], pts[2]), 6))) == [40, 70]
    x, y = max(p[0] for p in pts), max(p[1] for p in pts)
    type_in(page, "FILLET", "R", "6")
    click(x - 15, y)
    click(x, y - 12)
    idle(api)
    rows = {p["type"]: p["value"] for p in api.get("/api/docs/%s/parameters" % api.active())["parameters"]}
    assert rows["radius"] == pytest.approx(6)
    vs = [v["p"] for v in api.entities("lwpolyline")[-1]["vertices"]]
    assert len(vs) == 5
    assert max(p[0] for p in vs) - min(p[0] for p in vs) == pytest.approx(70, abs=1e-7)
    page.locator(".pt-sk-rel").click()
    page.wait_for_function("() => document.querySelector('.pt-sk-rel').getAttribute('aria-pressed') === 'false'")
    count = len(api.get("/api/docs/%s/constraints" % api.active())["constraints"])
    type_in(page, "RECTANG", "100,70", "115,80")
    idle(api)
    assert len(api.get("/api/docs/%s/constraints" % api.active())["constraints"]) == count
