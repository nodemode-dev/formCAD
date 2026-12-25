import pytest
from helpers import until

AT = """
(p) => {
  const vp = window.formcadView3d.vp, r = vp.canvas.getBoundingClientRect(), q = vp.project(p);
  return [q.x + r.left, q.y + r.top];
}
"""
GROUND = {"origin": [0, 0, 0], "normal": [0, 0, 1], "x": [1, 0, 0]}
BOX = 40 * 30 * 20


@pytest.fixture()
def part(page, api):
    page.set_default_timeout(60000)
    page.evaluate("async () => { await window.formcadShell.docStore.create('part'); }")
    page.evaluate("async () => { await window.formcadShell.view3d().with3d(() => {}); }")
    doc = api.active()
    ring = [[0, 0, 0], [40, 0, 0], [40, 30, 0], [0, 30, 0]]
    api.post("/api/docs/%s/command" % doc, {"command": "facedraw", "args": {"plane": GROUND, "shapes": [{"type": "poly", "points": ring}], "pull": 20}})
    page.wait_for_function("() => window.formcadView3d.vp.bodyViews.size === 1")
    page.evaluate("() => window.formcadView3d.vp.zoomExtents(false)")
    page.wait_for_timeout(300)
    return doc


def tool(page, name):
    page.locator('.dx-bar [data-cmd="dx-%s"]' % name).click()
    page.wait_for_function("(n) => window.formcadDirect.tools.current === n", arg=name)


def move(page, *p):
    page.mouse.move(*page.evaluate(AT, list(p)), steps=2)
    page.wait_for_timeout(100)


def click(page, *p):
    move(page, *p)
    page.mouse.down()
    page.mouse.up()


def enter(page, text):
    page.keyboard.type(text)
    page.keyboard.press("Enter")


def ready(page):
    page.wait_for_function("() => !window.formcadDirect.tools.busy")
    page.wait_for_timeout(200)


def solids(api, doc):
    return [api.get("/api/docs/%s/solids/%d/massprops" % (doc, b["handle"])) for b in api.get("/api/docs/%s/solids" % doc)["bodies"]]


def volume_is(api, doc, value):
    until(lambda: sum(s["volume"] for s in solids(api, doc)) == pytest.approx(value, rel=1e-9), 40, what="a volume of %g" % value)


def test_a_face_outline_is_offset_and_pulled_and_a_double_click_repeats_the_distance_with_one_undo_each(page, api, part):
    tool(page, "offset")
    click(page, 20, 15, 20)
    enter(page, "2.5mm")
    page.wait_for_function("() => window.formcadDirect.tools.current === 'push'")
    enter(page, "0.5cm")
    volume_is(api, part, BOX + 35 * 25 * 5)
    ready(page)
    move(page, 20, 0, 8)
    page.mouse.dblclick(*page.evaluate(AT, [20, 0, 8]))
    volume_is(api, part, BOX + 35 * 25 * 5 + 40 * 20 * 5)
    api.post("/api/docs/%s/undo" % part)
    volume_is(api, part, BOX + 35 * 25 * 5)
    api.post("/api/docs/%s/undo" % part)
    volume_is(api, part, BOX)
    assert len(api.get("/api/docs/%s/direct" % part)["drawings"]) == 1


def test_a_body_is_turned_by_a_typed_angle_and_copied_around_and_an_edge_gives_a_guide_beside_it(page, api, part):
    tool(page, "tape")
    click(page, 14, 0, 20)
    move(page, 14, 12, 20)
    enter(page, "8")
    [guide] = until(lambda: api.get("/api/docs/%s/direct" % part)["guides"], 40, what="the guide")
    ends = sorted([guide["from"], guide["to"]])
    assert ends[0] == pytest.approx([0, 8, 20], abs=1e-6) and ends[1] == pytest.approx([40, 8, 20], abs=1e-6)
    ready(page)
    tool(page, "rotate")
    page.keyboard.press("ArrowUp")
    click(page, 0, 0, 20)
    enter(page, "90")
    until(lambda: solids(api, part)[0]["centroid"] == pytest.approx([-15, 20, 10], abs=1e-6), 40, what="the turn")
    ready(page)
    page.locator('.dx-strip [data-chip="copy"]').click()
    page.keyboard.press("ArrowUp")
    click(page, 0, 0, 20)
    enter(page, "90")
    until(lambda: len(solids(api, part)) == 2, 40, what="the copy")
    ready(page)
    enter(page, "x3")
    until(lambda: len(solids(api, part)) == 4, 40, what="three copies")
    centres = sorted([round(v, 6) for v in s["centroid"][:2]] for s in solids(api, part))
    assert centres == [[-20, -15], [-15, 20], [15, -20], [20, 15]]
