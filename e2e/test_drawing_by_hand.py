import pytest

from helpers import focus_canvas, idle, lines, new_drawing, type_in, until, zoom_to

SLOW = """() => {
  const real = window.fetch.bind(window);
  window.fetch = async (url, init) => {
    if (/\\/api\\/docs\\/[^/]+\\/(command|input|cancel)$/.test(String(url))) await new Promise((r) => setTimeout(r, 450));
    return real(url, init);
  };
}"""


@pytest.fixture
def slow_engine(page):
    return lambda: page.evaluate(SLOW)


def _near(got, want, tol=0.6):
    return len(got) == len(want) and all(abs(a - b) <= tol for g, w in zip(got, want) for p, q in zip(g, w) for a, b in zip(p, q))


def test_clicks_made_before_the_prompt_is_on_screen_are_points_of_the_command(page, api, slow_engine):
    new_drawing(page, api)
    type_in(page, "OSMODE", "0")
    view = zoom_to(page, api, 0, 0, 338)
    focus_canvas(page, view)
    slow_engine()
    page.keyboard.type("L")
    page.keyboard.press("Enter")
    for at in ((-100, 0), (50, 0), (50, 60)):
        page.mouse.click(*view.screen(*at))
    until(lambda: len(api.entities("line")) == 2, 12, what="both lines")
    assert _near(lines(api), [((-100, 0), (50, 0)), ((50, 0), (50, 60))])
    page.keyboard.press("Escape")
    idle(api)
    assert api.state()["selection"] == []


def test_a_press_that_moves_and_a_typed_length_wait_for_the_prompt_too(page, api, slow_engine):
    new_drawing(page, api)
    type_in(page, "OSMODE", "0")
    view = zoom_to(page, api, 0, 0, 338)
    focus_canvas(page, view)
    slow_engine()
    page.keyboard.type("L")
    page.keyboard.press("Enter")
    x, y = view.screen(-60, 20)
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 30, y, steps=3)
    page.mouse.up()
    page.mouse.move(*view.screen(80, 20))
    page.keyboard.type("75")
    page.keyboard.press("Enter")
    until(lambda: len(api.entities("line")) == 1, 12, what="the line")
    [(a, b)] = lines(api)
    assert abs(a[0] + 60) < 0.6 and abs(a[1] - 20) < 0.6
    assert abs(b[0] - a[0] - 75) < 1e-6 and abs(b[1] - a[1]) < 1e-6
    page.keyboard.press("Escape")
    idle(api)


def test_escape_throws_away_the_clicks_that_still_wait(page, api, slow_engine):
    new_drawing(page, api)
    type_in(page, "OSMODE", "0")
    view = zoom_to(page, api, 0, 0, 338)
    focus_canvas(page, view)
    slow_engine()
    page.keyboard.type("L")
    page.keyboard.press("Enter")
    page.mouse.click(*view.screen(-100, 0))
    page.mouse.click(*view.screen(50, 0))
    page.keyboard.press("Escape")
    page.wait_for_timeout(2500)
    idle(api)
    assert api.entities("line") == []


def _command(api, name, /, **args):
    state = api.post("/api/docs/%s/command" % api.active(), {"command": name, "args": args})
    assert not state.get("error"), state
    return state


def _desk(page, api):
    """One reference at the origin of a desk of 100 by 40 that can be made longer, turned over and shown plain."""
    new_drawing(page, api)
    type_in(page, "OSMODE", "0")
    view = zoom_to(page, api, 60, 20, 200)
    type_in(page, "RECTANG", "0,0", "100,40")
    type_in(page, "CIRCLE", "20,20", "5")
    ids = {e["kind"]: e["handle"] for e in api.entities()}
    _command(api, "block", name="DESK", handles=list(ids.values()), base=[0, 0])
    inner = {e["kind"]: e["handle"] for e in api.entities() if e["owner"] == "block:DESK"}
    _command(api, "dynblock.define", name="DESK", data={
        "parameters": [
            {"type": "linear", "name": "Length", "base": [0, 0], "end": [100, 0], "min": 60, "max": 200, "increment": 10},
            {"type": "flip", "name": "Side", "base": [50, 40], "axis": [0, 1]},
            {"type": "visibility", "name": "Look", "base": [0, 0], "states": [{"name": "Lamp", "members": list(inner.values())}, {"name": "Plain", "members": [inner["lwpolyline"]]}]},
        ],
        "actions": [{"type": "stretch", "param": "Length", "frame": [90, -5, 110, 45], "members": [inner["lwpolyline"]]}, {"type": "flip", "param": "Side", "base": [50, 0]}]})
    page.wait_for_timeout(400)
    return view, next(e["handle"] for e in api.entities("insert"))


def _values(api, h):
    return {p["name"]: p["value"] for p in _command(api, "dynblock.props", handle=h)["result"]["properties"]}


def test_a_dynamic_block_is_stretched_flipped_and_switched_by_its_grips_and_in_the_properties(page, api):
    view, h = _desk(page, api)
    page.mouse.click(*view.screen(60, 0))
    section = page.locator('[data-panel=properties] [data-kind=dynamic]')
    section.wait_for(state="visible", timeout=6000)
    page.mouse.click(*view.screen(100, 0))
    page.mouse.move(*view.screen(138, 5))
    page.wait_for_timeout(300)
    page.mouse.click(*view.screen(138, 5))
    until(lambda: _values(api, h)["Length"] == 140, 6, what="the dragged length")
    page.wait_for_timeout(400)
    page.mouse.click(*view.screen(140, 0))
    page.mouse.move(*view.screen(120, 5))
    page.keyboard.type("90")
    page.keyboard.press("Enter")
    until(lambda: _values(api, h)["Length"] == 90, 6, what="the typed length")
    page.wait_for_timeout(400)
    page.mouse.click(*view.screen(50, 40))
    until(lambda: _values(api, h)["Side"] == 1, 6, what="the other side")
    page.wait_for_timeout(400)
    x, y = view.screen(0, 0)
    page.mouse.click(x + 18, y)
    page.locator(".cv-canvas-menu [role=menuitem]", has_text="Plain").click()
    until(lambda: _values(api, h)["Look"] == "Plain", 6, what="the plain look")
    page.wait_for_timeout(400)
    box = section.locator("input[type=number]")
    box.fill("120")
    page.keyboard.press("Tab")
    until(lambda: _values(api, h)["Length"] == 120, 6, what="the length from the panel")
    box.fill("125")
    page.keyboard.press("Tab")
    page.wait_for_function("() => document.querySelector('[data-kind=dynamic] input[type=number]').value === '120'", timeout=5000)


def test_a_length_typed_while_pointing_and_a_width_and_height_with_tab_draw_what_was_typed(page, api):
    new_drawing(page, api)
    type_in(page, "OSMODE", "0")
    view = zoom_to(page, api, 0, 0, 338)
    focus_canvas(page, view)
    page.keyboard.type("L")
    page.keyboard.press("Enter")
    page.wait_for_timeout(200)
    page.mouse.click(*view.screen(-100, 50))
    page.mouse.move(*view.screen(-20, 50))
    page.wait_for_timeout(150)
    page.keyboard.type("60")
    page.keyboard.press("Enter")
    until(lambda: len(api.entities("line")) == 1, 8, what="the line")
    [(a, b)] = lines(api)
    assert abs(b[0] - a[0] - 60) < 1e-6 and abs(b[1] - a[1]) < 1e-6
    page.keyboard.press("Escape")
    idle(api)
    for corner, toward, want in (((0, 0), (90, 40), (40, 25)), ((-20, -20), (-90, -60), (-40, -25))):
        before = len(api.entities("lwpolyline"))
        page.keyboard.type("REC")
        page.keyboard.press("Enter")
        page.wait_for_timeout(200)
        page.mouse.click(*view.screen(*corner))
        page.mouse.move(*view.screen(*toward))
        page.wait_for_timeout(150)
        page.keyboard.type("40")
        page.keyboard.press("Tab")
        page.keyboard.type("25")
        page.keyboard.press("Enter")
        until(lambda: len(api.entities("lwpolyline")) == before + 1, 8, what="the rectangle")
        pts = [v["p"] for v in api.entities("lwpolyline")[-1]["vertices"]]
        far = max(pts, key=lambda q: abs(q[0] - pts[0][0]) + abs(q[1] - pts[0][1]))
        assert abs(far[0] - pts[0][0] - want[0]) < 1e-6 and abs(far[1] - pts[0][1] - want[1]) < 1e-6
