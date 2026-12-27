import time

import pytest

from helpers import idle, type_in, until, zoom_to


def open_sketch(page):
    page.evaluate("async () => { await window.formcadShell.docStore.create('part'); }")
    page.evaluate("() => { window.formcadShell.commands.run('pt-sketch'); }")
    page.locator(".pt-planes [role=menuitem]", has_text="Top plane").click()
    page.locator(".pt-sketchbar.is-on").wait_for(timeout=10000)


def lines_drawn(page) -> int:
    return page.evaluate("""() => { const c = document.querySelector('.pm-dim-lines'); const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
        let n = 0; for (let i = 3; i < d.length; i += 4) if (d[i] > 60) n++; return n; }""")


def test_a_plate_with_round_corners_and_holes_is_fully_sized_in_under_a_minute(page, api):
    open_sketch(page)
    began = time.monotonic()
    view = zoom_to(page, api, 60, 40, 140)
    type_in(page, "RECTANG", "0,0", "@120,80")
    page.wait_for_function("() => document.querySelector('.pt-sk-state').classList.contains('is-fully')")
    assert page.locator(".pt-sk-rest").is_disabled()
    type_in(page, "FILLET", "R", "10", "P")
    page.mouse.click(*view.screen(60, 0))
    idle(api)
    for x, y in ((20, 20), (100, 20), (100, 60), (20, 60)):
        type_in(page, "CIRCLE", "%d,%d" % (x, y), "5")
    page.wait_for_function("() => /8$/.test(document.querySelector('.pt-sk-state').textContent)")
    page.locator(".pt-sk-rest").click()
    page.wait_for_function("() => document.querySelector('.pt-sk-state').classList.contains('is-fully')")
    assert time.monotonic() - began < 60
    names = {p["type"]: p for p in api.get("/api/docs/%s/parameters" % api.active())["parameters"]}
    assert names["radius"]["value"] in (5, 10)
    assert [c["center"][:2] for c in api.entities("circle")] == [pytest.approx(p, abs=1e-7) for p in ([20, 20], [100, 20], [100, 60], [20, 60])]
    until(lambda: lines_drawn(page) > 500, what="dimension lines")
    bar = page.locator(".pt-sketchbar").bounding_box()
    assert bar["height"] <= 38 and all(page.locator(".pt-sketchbar > %s" % s).bounding_box()["height"] <= 30 for s in (".pt-sk-name", ".pt-sk-plane", ".pt-sk-state"))
    d1 = next(p for p in api.get("/api/docs/%s/parameters" % api.active())["parameters"] if p["value"] == 120)
    type_in(page, "PARAMETERS")
    page.locator(".pm-table").wait_for()
    row = page.locator(".pm-row", has=page.locator("input.pm-name")).filter(has_text=d1["type"]).first
    assert row.is_visible()


def test_a_small_circle_is_sized_after_zooming_with_the_wheel_and_the_status_bar_shows_the_number(page, api):
    open_sketch(page)
    view = zoom_to(page, api, 0, 0, 297)
    page.mouse.move(*view.screen(0, 0))
    for _ in range(4):
        page.mouse.wheel(0, -240)
        page.wait_for_timeout(80)
    page.wait_for_timeout(500)
    x, y = view.screen(0, 0)
    type_in(page, "CIRCLE")
    page.mouse.click(x, y)
    page.wait_for_timeout(300)
    page.mouse.move(x + 40, y + 9, steps=3)
    page.mouse.click(x + 40, y + 9)
    idle(api)
    assert api.entities("circle")[0]["radius"] < 12
    page.keyboard.press("Escape")
    type_in(page, "SKETCHDIM")
    page.mouse.click(x, y - 41)
    page.wait_for_timeout(300)
    page.keyboard.press("Enter")
    page.wait_for_timeout(300)
    type_in(page, "3")
    idle(api)
    assert api.entities("circle")[0]["radius"] == pytest.approx(1.5)
    page.keyboard.press("Escape")
    chip = page.locator(".cv-st-cons-text")
    page.wait_for_function("() => /: \\d+$/.test(document.querySelector('.cv-st-cons-text').textContent)")
    assert chip.evaluate("(n) => n.scrollWidth <= n.clientWidth")
