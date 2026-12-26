from test_part_panels import OPEN, REVEAL, box


def test_the_panel_says_what_is_proven_of_a_post_and_warns_of_a_rapid_into_metal(page, api):
    doc = page.evaluate(OPEN, "part")
    box(api, doc, 60, 50, 20)
    base = "/api/docs/%s/cam" % doc
    setup = api.post(base + "/setups", {"machine": "mill3", "wcs": {"origin_on": "custom", "origin": [0, 0, 0], "slot": 1}, "stock": {"kind": "from_model"}, "safe": {"clearance": 15, "retract": 5, "feed": 2}})["id"]
    api.post(base + "/tools", {"tool": {"kind": "flat", "diameter": 6, "number": 1}})
    api.post(base + "/ops", {"type": "pocket", "label": "Deep pocket", "setup": setup, "tool": 1, "params": {"stepdown": 5}, "feeds": {"rpm": 10000, "vf_cut": 800, "vf_plunge": 200, "vf_ramp": 400},
                             "heights": {"bottom": 5, "top": 12}, "geometry": {"kind": "rect", "min": [20, 15], "max": [40, 35]}})
    page.evaluate(REVEAL, "cam")
    panel = page.locator('[data-panel="cam"]')
    page.wait_for_function("() => window.formcadP12.cam.setups.length === 1 && window.formcadP12.cam.posts.length > 10")
    note = panel.locator(".cm-postnote")
    assert "Not yet run on a machine" in note.inner_text()
    panel.locator("select", has=page.locator("option", has_text="Fanuc-style lathe")).select_option("fanuc_lathe")
    assert "bar was turned" in note.inner_text()
    panel.locator("select", has=page.locator("option", has_text="Fanuc-style lathe")).select_option("fanuc")
    panel.locator("button", has_text="Preview code").click()
    told = panel.locator(".cm-postwarn", has_text="in rapid into material that still stands")
    told.wait_for(timeout=20000)
    assert told.evaluate("(e) => e.scrollWidth <= e.clientWidth + 1 && getComputedStyle(e).whiteSpace !== 'nowrap'")
    assert "G43 H1" in panel.locator(".cm-pre").inner_text()
