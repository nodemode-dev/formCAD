import pytest
from helpers import until
from test_direct_tools import BOX, click, enter, move, part, ready, solids, tool, volume_is  # noqa: F401


def test_typed_sizes_in_inches_are_right_and_what_cannot_be_read_is_refused(page, api, part):  # noqa: F811
    for text in ("100 x abc", "4 x 3in"):
        tool(page, "rect")
        click(page, 5, 5, 20)
        move(page, 20, 15, 20)
        enter(page, text)
        page.locator(".cv-toast", has_text=text).wait_for(timeout=5000)
        assert api.get("/api/docs/%s/direct" % part)["drawings"] == []
        assert page.evaluate("() => window.formcadDirect.tools.current") == "rect"
        page.keyboard.press("Escape")
        page.keyboard.press("Escape")
    tool(page, "rect")
    click(page, 5, 5, 20)
    move(page, 20, 15, 20)
    enter(page, '1in x 1/2"')
    page.wait_for_function("() => window.formcadDirect.tools.current === 'push'")
    enter(page, "4in 3in")
    page.locator(".cv-toast", has_text="4in 3in").wait_for(timeout=5000)
    volume_is(api, part, BOX)
    enter(page, "1-1/4in")
    volume_is(api, part, BOX + 25.4 * 12.7 * 31.75)


def test_a_rectangle_over_the_rim_of_a_hollow_box_is_pulled_into_a_lid(page, api, part):  # noqa: F811
    top = next(f["pid"] for b in api.get("/api/docs/%s/solids" % part)["bodies"] for f in api.get("/api/docs/%s/direct/topology/%d" % (part, b["handle"]))["faces"] if f["normal"] and f["normal"][2] > 0.99)
    body = api.get("/api/docs/%s/solids" % part)["bodies"][0]["handle"]
    ring = [[3, 3, 20], [37, 3, 20], [37, 27, 20], [3, 27, 20]]
    api.post("/api/docs/%s/command" % part, {"command": "facedraw", "args": {"body": body, "face": top, "shapes": [{"type": "poly", "points": ring}], "pull": -17}})
    tray = BOX - 34 * 24 * 17
    volume_is(api, part, tray)
    page.evaluate("async () => { await window.formcadShell.docStore.refresh(); await window.formcadView3d.refresh(); }")
    page.wait_for_timeout(500)
    tool(page, "rect")
    click(page, 0, 0, 20)
    click(page, 40, 30, 20)
    page.wait_for_function("() => window.formcadDirect.tools.current === 'push'")
    enter(page, "2")
    volume_is(api, part, tray + 40 * 30 * 2)
    assert sorted(s["volume"] for s in solids(api, part)) == [pytest.approx(40 * 30 * 2), pytest.approx(tray)]


def test_a_rectangle_over_a_whole_face_says_why_nothing_was_made(page, api, part):  # noqa: F811
    tool(page, "rect")
    click(page, 0, 0, 20)
    click(page, 40, 30, 20)
    page.locator(".cv-toast", has_text="no new area").wait_for(timeout=10000)
    assert len(api.get("/api/docs/%s/part" % part)["features"]) == 2


def test_a_command_typed_while_the_sketch_opens_lands_in_the_sketch(page, api):
    page.evaluate("async () => { await window.formcadShell.docStore.create('part'); }")
    doc = api.active()
    page.route("**/part/sketch*", lambda r: (page.wait_for_timeout(900), r.continue_()))
    page.evaluate("() => { window.formcadShell.commands.run('pt-sketch'); }")
    page.locator(".pt-planes [role=menuitem]", has_text="Top plane").click()
    box = page.locator(".cv-cmd-input")
    for text in ("RECTANG", "0,0", "30,20"):
        box.fill(text)
        box.press("Enter")
    page.locator(".pt-sketchbar.is-on").wait_for(timeout=15000)
    until(lambda: len(api.entities("lwpolyline")) == 1, 10, what="the rectangle")
    assert api.get("/api/docs/%s" % doc)["space"].startswith("sketch:")
    drawn = api.get("/api/docs/%s/direct" % doc)["drawings"]
    assert [r["area"] for r in drawn[0]["regions"]] == [pytest.approx(600)], "the rectangle belongs to the sketch"
    assert page.locator(".cv-toast", has_text="finish it first").count() == 0
