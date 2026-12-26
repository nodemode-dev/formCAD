import pytest

from helpers import new_drawing, type_in, zoom_to


def _set(page, **values):
    for name, value in values.items():
        type_in(page, name, str(value))
    page.wait_for_timeout(200)


def _over(page):
    box = page.locator(".cv-canvas-scene").bounding_box()
    page.mouse.move(box["x"] + box["width"] * .7, box["y"] + box["height"] * .3, steps=4)
    page.wait_for_timeout(350)


def _off(page):
    box = page.locator(".cv-cmd-input").bounding_box()
    page.mouse.move(box["x"] + 20, box["y"] + 6, steps=4)
    page.wait_for_timeout(350)


def _draw(page, api, command, second, over):
    before = {e["handle"] for e in api.entities()}
    _off(page)
    type_in(page, command, "50,50")
    (_over if over else _off)(page)
    page.keyboard.type(second, delay=15)
    page.keyboard.press("Enter")
    page.wait_for_timeout(350)
    if command != "RECTANG":
        page.keyboard.press("Enter")
        page.wait_for_timeout(350)
    made = [e for e in api.entities() if e["handle"] not in before]
    assert len(made) == 1, made
    e = made[0]
    end = e["vertices"][2]["p"] if "vertices" in e and len(e["vertices"]) == 4 else e["end"]
    return tuple(round(c, 6) for c in end[:2])


POINT, SIZE = (160, 100), (210, 150)


def test_defaults_read_as_before(page, api):
    new_drawing(page, api)
    zoom_to(page, api, 120, 90, 260)
    assert _draw(page, api, "RECTANG", "160,100", over=True) == SIZE
    assert _draw(page, api, "RECTANG", "160,100", over=False) == POINT
    assert _draw(page, api, "LINE", "160,100", over=True) == POINT
    assert _draw(page, api, "LINE", "160,100", over=False) == POINT


@pytest.mark.parametrize("rect, rest", [(0, 0), (0, 1), (1, 1)])
def test_each_place_follows_its_own_choice_and_signs_win(page, api, rect, rest):
    new_drawing(page, api)
    zoom_to(page, api, 120, 90, 260)
    _set(page, TYPEDRECT=rect, TYPEDCOORDS=rest)
    try:
        asked = SIZE if rest else POINT
        assert _draw(page, api, "RECTANG", "160,100", over=True) == (SIZE if rect else POINT)
        assert _draw(page, api, "RECTANG", "160,100", over=False) == asked
        assert _draw(page, api, "LINE", "160,100", over=True) == asked
        assert _draw(page, api, "LINE", "160,100", over=False) == asked
        for over in (True, False):
            assert _draw(page, api, "RECTANG", "#160,100", over) == POINT
            assert _draw(page, api, "RECTANG", "@160,100", over) == SIZE
        doc = api.active()
        api.post("/api/docs/%s/input" % doc, {"text": "LINE"})
        api.post("/api/docs/%s/input" % doc, {"text": "50,50"})
        api.post("/api/docs/%s/input" % doc, {"text": "160,100"})
        api.post("/api/docs/%s/input" % doc, {"text": ""})
        assert tuple(api.entities()[-1]["end"][:2]) == POINT, "what does not come from the keyboard is always a point"
    finally:
        _set(page, TYPEDRECT=1, TYPEDCOORDS=0)


def test_both_choices_stand_in_the_settings_and_work_at_once(page, api):
    new_drawing(page, api)
    zoom_to(page, api, 120, 90, 260)
    page.keyboard.press("Control+,")
    dialog = page.locator(".cv-prefs-dlg")
    dialog.wait_for()
    group = dialog.locator(".cv-prefs-group", has_text="Typed coordinates such as 160,100")
    group.scroll_into_view_if_needed()
    page.wait_for_timeout(300)
    assert group.locator("figure .size").all_text_contents() == ["110 x 50", "160 x 100"]
    picks = group.locator("select")
    assert [picks.nth(i).input_value() for i in range(2)] == ["1", "0"]
    picks.nth(1).select_option("1")
    page.wait_for_timeout(400)
    page.keyboard.press("Escape")
    dialog.wait_for(state="hidden")
    try:
        assert _draw(page, api, "RECTANG", "160,100", over=False) == SIZE
    finally:
        _set(page, TYPEDCOORDS=0)
