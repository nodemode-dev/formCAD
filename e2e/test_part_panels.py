from helpers import until

REVEAL = "(id) => document.dispatchEvent(new CustomEvent('formcad:ui', { detail: { action: 'panel:reveal:' + id } }))"
OPEN = "async (kind) => { await window.formcadShell.docStore.create(kind); return window.formcadShell.docStore.activeId; }"
SWITCH = "async (id) => { window.formcadShell.docStore.switchTo(id); }"
STOCK = "() => { const s = window.formcadP12.sim; return !!(s.shown && s.ready); }"


def run(api, doc, command, **args):
    out = api.post("/api/docs/%s/command" % doc, {"command": command, "args": args})
    assert not out.get("error"), out
    return out.get("result")


def box(api, doc, x, y, z):
    run(api, doc, "partsketch", plane="XY", name="Base")
    run(api, doc, "rectang", p1=[0, 0], p2=[x, y])
    run(api, doc, "partsketchdone")
    run(api, doc, "featextrude", sketch="Base", depth1=z)


def test_the_reference_plane_command_opens_its_form_the_button_makes_a_plane_and_a_sketch_can_be_started_on_it(page, api):
    doc = page.evaluate(OPEN, "part")
    box(api, doc, 60, 40, 20)
    page.evaluate("() => { window.formcadShell.commands.get('pt-plane').run(); }")
    form = page.locator('[data-panel="refgeo"] .rg-new')
    form.locator("input").fill("25")
    form.locator(".rg-add").click()
    row = page.locator('[data-panel="refgeo"] .rg-row', has_text="Plane1")
    row.wait_for(timeout=10000)
    assert api.get("/api/docs/%s/refgeo" % doc)["items"][0]["geometry"]["origin"] == [0, 0, 25]
    page.evaluate("() => { window.formcadShell.commands.get('pt-sketch').run(); }")
    page.locator(".pt-planes button", has_text="Plane1").click()
    until(lambda: api.get("/api/docs/%s" % doc)["space"].startswith("sketch:"), 10, what="the sketch")
    last = api.get("/api/docs/%s/part" % doc)["features"][-1]
    assert last["state"]["status"] == "ok" and last["refs"]["plane"]["name"] == "Plane1"
    page.locator(".pt-sk-done").click()
    until(lambda: api.get("/api/docs/%s" % doc)["space"] == "model", 10, what="the model")


def test_a_drawing_that_holds_a_part_lists_its_features(page, api):
    doc = page.evaluate(OPEN, "")
    box(api, doc, 60, 40, 20)
    page.evaluate(REVEAL, "features")
    page.locator('[data-panel="features"] .pt-name', has_text="Extruded boss1").wait_for(timeout=10000)
    assert not page.locator('[data-panel="features"] .pt-empty').is_visible()


def test_the_simulated_stock_stays_with_the_document_it_was_cut_in(page, api):
    doc = page.evaluate(OPEN, "part")
    page.evaluate("async () => { await window.formcadShell.view3d().with3d(() => {}); }")
    box(api, doc, 60, 50, 20)
    base = "/api/docs/%s/cam" % doc
    setup = api.post(base + "/setups", {"machine": "mill3", "wcs": {"origin_on": "custom", "origin": [0, 0, 0], "slot": 1}, "stock": {"kind": "from_model"}, "safe": {"clearance": 15, "retract": 5, "feed": 2}})["id"]
    api.post(base + "/tools", {"tool": {"kind": "flat", "diameter": 6, "number": 1, "stickout": 8, "flute_length": 8, "holder": {"profile": [[20, 0], [20, 40]]}}})
    api.post(base + "/ops", {"type": "pocket", "label": "Deep pocket", "setup": setup, "tool": 1, "params": {"stepdown": 5}, "feeds": {"rpm": 10000, "vf_cut": 800, "vf_plunge": 200, "vf_ramp": 400},
                            "heights": {"bottom": 5, "top": 20}, "geometry": {"kind": "rect", "min": [20, 15], "max": [40, 35]}})
    page.evaluate(REVEAL, "camsim")
    panel = page.locator('[data-panel="camsim"]')
    page.wait_for_function("() => window.formcadP12.cam.setups.length === 1")
    panel.locator("button", has_text="Run simulation").click()
    page.wait_for_function(STOCK, timeout=30000)
    first = panel.locator(".cm-list .u8-row-name").filter(has_text="Holder hits stock").first
    assert "Deep pocket · move " in first.inner_text() and "undefined" not in first.inner_text()
    other = page.evaluate(OPEN, "part")
    assert other != doc
    page.wait_for_function("() => { const s = window.formcadP12.sim; return !s.shown && !s.ready; }")
    assert panel.locator(".cm-list .u8-row-name").count() == 0
    page.evaluate(SWITCH, doc)
    page.wait_for_function(STOCK)
    assert "Deep pocket" in panel.locator(".cm-list").inner_text()
