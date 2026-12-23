import pytest
from helpers import until

NAMED = """
() => {
  const { commands, buildMenus, ENGINE_COMMANDS, idsOf, TOOL_SETS } = window.formcadShell;
  const named = [...ENGINE_COMMANDS.values()].map((c) => c.name);
  const shown = new Set(buildMenus(() => 0).flatMap((m) => idsOf(typeof m.items === 'function' ? m.items() : m.items)));
  for (const groups of Object.values(TOOL_SETS)) for (const g of groups) g.first.forEach((id) => shown.add(id));
  return { named, dead: [...shown].filter((id) => !commands.get(id)) };
}
"""

SCREEN = """
(p) => {
  const vp = window.formcadView3d.vp, r = vp.canvas.getBoundingClientRect(), q = vp.project(p);
  return [q.x + r.left, q.y + r.top];
}
"""


def test_every_command_that_a_menu_or_toolbar_names_can_be_run(page, api):
    found = page.evaluate(NAMED)
    known = {word.lower() for c in api.get("/api/commands")["commands"] for word in [c["name"], *(c.get("aliases") or [])]}
    assert len(found["named"]) > 300
    assert sorted(set(found["named"]) - known) == []
    only_on_android = {"android-save-copy", "android-share"}
    assert set(found["dead"]) <= only_on_android


def test_a_body_dragged_with_the_gumball_is_moved_in_the_document_by_what_the_view_shows(page, api):
    page.evaluate("async () => { await window.formcadShell.docStore.create('part'); }")
    page.evaluate("async () => { await window.formcadShell.view3d().with3d(() => {}); }")
    doc = api.active()
    handle = api.post("/api/docs/%s/command" % doc, {"command": "box", "args": {"corner": [0, 0, 0], "size": [40, 30, 20]}})["result"]["handle"]
    page.wait_for_function("() => window.formcadView3d.vp.bodyViews.size === 1")
    page.evaluate("() => window.formcadView3d.vp.zoomExtents(false)")
    page.locator('.v3-bar [data-cmd="v3-level-body"]').click()
    page.mouse.click(*page.evaluate(SCREEN, [20, 15, 20]))
    page.locator(".u8-gb-on").click()
    page.wait_for_function("() => window.formcadU8.gumball.state?.on && window.formcadU8.gumball.state.origin")

    def centre():
        return api.get("/api/docs/%s/solids/%d/massprops" % (doc, handle))["centroid"]

    assert centre() == pytest.approx([20, 15, 10])
    x, y = page.evaluate(SCREEN, [20, 15, 10])
    ax, ay = page.evaluate(SCREEN, [21, 15, 10])
    size = ((ax - x) ** 2 + (ay - y) ** 2) ** 0.5
    ux, uy = (ax - x) / size, (ay - y) / size
    page.mouse.move(x + 70 * ux, y + 70 * uy)
    page.mouse.down()
    page.mouse.move(x + 100 * ux, y + 100 * uy, steps=4)
    page.mouse.move(x + 130 * ux, y + 130 * uy, steps=4)
    page.mouse.up()
    until(lambda: centre()[0] > 20.5, 10, what="the move in the document")
    assert centre()[1:] == pytest.approx([15, 10])
    page.wait_for_function("(x) => Math.abs(window.formcadU8.gumball.state?.origin?.[0] - x) < 1e-3", arg=centre()[0])
    moved = page.evaluate(SCREEN, centre())
    assert moved == pytest.approx([x + 60 * ux, y + 60 * uy], abs=12)


def test_a_rectangle_drawn_and_pulled_with_the_mouse_is_a_solid_of_that_size(page, api):
    page.evaluate("async () => { await window.formcadShell.docStore.create('part'); }")
    page.evaluate("async () => { await window.formcadShell.view3d().with3d(() => {}); }")
    page.locator('.dx-bar [data-cmd="dx-rect"]').click()

    def at(*p):
        page.mouse.move(*page.evaluate(SCREEN, list(p)), steps=3)

    at(0, 0, 0)
    page.mouse.click(*page.evaluate(SCREEN, [0, 0, 0]))
    at(30, 20, 0)
    page.keyboard.type("40x25")
    page.keyboard.press("Enter")
    page.wait_for_function("() => window.formcadDirect.tools.current === 'push' && window.formcadDirect.store.state.drawings.length === 1")
    at(20, 12, 0)
    page.mouse.down()
    at(20, 12, 10)
    page.keyboard.type("15")
    page.keyboard.press("Enter")
    page.mouse.up()
    doc = api.active()
    [body] = until(lambda: api.get("/api/docs/%s/solids" % doc)["bodies"], 10, what="the solid")
    props = api.get("/api/docs/%s/solids/%d/massprops" % (doc, body["handle"]))
    assert props["volume"] == pytest.approx(40 * 25 * 15, rel=1e-9)
