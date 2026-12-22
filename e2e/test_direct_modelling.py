import pytest
from helpers import until

NAMED = """
async () => {
  const spec = await import('/src/ui/menu-spec.ts');
  const sets = await import('/src/ui/tool-sets.ts');
  const { commands } = await import('/src/ui/commands.ts');
  const named = [...spec.ENGINE_COMMANDS.values()].map((c) => c.name);
  const shown = new Set(spec.buildMenus(() => 0).flatMap((m) => sets.idsOf(typeof m.items === 'function' ? m.items() : m.items)));
  for (const groups of Object.values(sets.TOOL_SETS)) for (const g of groups) g.first.forEach((id) => shown.add(id));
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


def test_a_rectangle_drawn_and_pulled_with_the_mouse_is_a_solid_of_that_size(page, api):
    page.evaluate("async () => { const m = await import('/src/ui/doc-store.ts'); await m.docStore.create('part'); }")
    page.evaluate("async () => { const m = await import('/src/view3d/mount.ts'); await m.view3d().with3d(() => {}); }")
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
