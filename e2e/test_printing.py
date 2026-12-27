import pytest
from helpers import until

LOOK = """() => {
  const l = window.formcadPrint?.layer?.look;
  if (!l || !window.formcadPrint.layer.shown) return null;
  let area = [0, 0, 0, 0];
  const p = l.positions;
  for (let i = 0; i < l.kinds.length; i++) {
    const o = i * 9, a = [p[o+3]-p[o], p[o+4]-p[o+1], p[o+5]-p[o+2]], b = [p[o+6]-p[o], p[o+7]-p[o+1], p[o+8]-p[o+2]];
    area[l.kinds[i]] += Math.hypot(a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]) / 2;
  }
  return { area, items: l.report.items.length };
}"""
TEE = [(10, 0), (20, 0), (20, 20), (30, 20), (30, 25), (0, 25), (0, 20), (10, 20)]


def tee_stl(path):
    def quad(a, b, c, d):
        return [(a, b, c), (a, c, d)]

    def flat(x0, z0, x1, z1, y, up):
        q = [(x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1)]
        return quad(*(q if not up else q[::-1]))

    tris = []
    for y, up in ((0, False), (12, True)):
        tris += flat(10, 0, 20, 20, y, up) + flat(0, 20, 10, 25, y, up) + flat(20, 20, 30, 25, y, up) + flat(10, 20, 20, 25, y, up)
    rim = [(10, 0), (20, 0), (20, 20), (30, 20), (30, 25), (20, 25), (10, 25), (0, 25), (0, 20), (10, 20)]
    for (x0, z0), (x1, z1) in zip(rim, rim[1:] + rim[:1]):
        tris += quad((x0, 0, z0), (x0, 12, z0), (x1, 12, z1), (x1, 0, z1))
    rows = ["solid tee"]
    for t in tris:
        rows += ["facet normal 0 0 0", "outer loop"] + ["vertex %g %g %g" % p for p in t] + ["endloop", "endfacet"]
    path.write_text("\n".join(rows + ["endsolid tee"]))


def command(api, name, **args):
    out = api.post("/api/docs/%s/command" % api.active(), {"command": name, "args": args})
    assert not out.get("error"), out["error"]
    return out["result"]


def test_a_part_is_prepared_for_printing_with_one_button_and_undone(page, api, tmp_path):
    page.evaluate("async () => { await window.formcadShell.docStore.create('part'); }")
    page.evaluate("async () => { await window.formcadShell.view3d().with3d(() => {}); }")
    tee_stl(tmp_path / "tee.stl")
    command(api, "import", path=str(tmp_path / "tee.stl"), unit="mm")
    body = next(e["handle"] for e in api.entities("meshbody"))
    page.evaluate("() => window.formcadShell.commands.run('p12-print-panel')")
    panel = page.locator('[data-panel="additive"]')
    command(api, "printcheck")
    panel.get_by_role("checkbox", name="Show the print view").check()
    seen = until(lambda: page.evaluate(LOOK), 20, what="the print view")
    assert seen["area"][2] == pytest.approx(240, rel=1e-3)
    assert "needs support" in panel.locator(".pv-advice").inner_text()
    panel.get_by_role("button", name="Prepare the plate").click()
    seen = until(lambda: (lambda s: s if s and s["area"][2] == 0 else None)(page.evaluate(LOOK)), 20, what="the best position")
    assert seen["area"][1] >= 349
    panel.get_by_label("Copies").fill("3")
    panel.get_by_label("Copies").press("Enter")
    until(lambda: (page.evaluate(LOOK) or {}).get("items") == 3, 20, what="three copies")
    assert [i["body"] for i in api.get("/api/docs/%s/additive" % api.active())["plates"][0]["items"]] == [body] * 3
    command(api, "undo")
    until(lambda: (page.evaluate(LOOK) or {}).get("items") == 1, 20, what="one copy after undo")
    panel.get_by_role("checkbox", name="Show the print view").uncheck()
    until(lambda: page.evaluate(LOOK) is None, 5, what="the model again")


def test_a_screw_and_a_nut_are_made_from_the_panel(page, api):
    page.evaluate("async () => { await window.formcadShell.docStore.create('part'); }")
    page.evaluate("() => window.formcadShell.commands.run('p12-print-panel')")
    panel = page.locator('[data-panel="additive"]')
    panel.get_by_label("Size (M8, M10x1)").fill("M10")
    panel.get_by_role("button", name="Make it").click()
    made = until(lambda: (lambda e: e if len(e) == 2 else None)(api.entities("meshbody")), 20, what="screw and nut")
    assert sorted(e["name"] for e in made) == ["Nut M10", "Screw M10"]
    assert command(api, "printgap", body=made[0]["handle"], other=made[1]["handle"])["overlap_mm3"] == 0
