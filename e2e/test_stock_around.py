from test_part_panels import OPEN, REVEAL, box


def test_the_panel_names_the_stock_on_top_and_its_operation_takes_it_off(page, api):
    doc = page.evaluate(OPEN, "part")
    box(api, doc, 60, 50, 20)
    base = "/api/docs/%s/cam" % doc
    api.post(base + "/setups", {"machine": "mill3", "wcs": {"origin_on": "custom", "origin": [0, 0, 0], "slot": 1}, "stock": {"kind": "from_model", "offsets": {"zmax": 3, "xmax": 4}}})
    page.evaluate(REVEAL, "cam")
    panel = page.locator('[data-panel="cam"]')
    page.wait_for_function("() => window.formcadP12.cam.setups.length === 1")
    panel.locator('[role="button"][aria-expanded="false"]', has_text="Holes and pockets").click()
    panel.locator("button", has_text="Find holes and pockets").click()
    rows = panel.locator('[aria-label="Holes and pockets"] .u8-row')
    rows.first.wait_for(timeout=30000)
    said = rows.all_inner_texts()
    assert len(said) == 2 and "Stock on top, 3" in said[0] and "Stock outside the outline, width 4" in said[1], said
    assert "3 mm of stock lies on top of the part" in panel.inner_text()
    panel.locator("button", has_text="Add operations for them").click()
    page.wait_for_function("() => window.formcadP12.cam.ops.length === 1", timeout=30000)
    assert page.evaluate("() => window.formcadP12.cam.ops[0].type") == "face"
