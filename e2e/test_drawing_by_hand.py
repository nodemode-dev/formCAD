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
