import os

from helpers import until
from test_part_panels import OPEN, REVEAL, box, run


def look(page, name):
    where = os.environ.get("A10_LOOK")
    if where:
        page.screenshot(path="%s/%s.png" % (where, name))


def drilled(api, doc):
    box(api, doc, 120, 80, 12)
    face = {"feature": api.get("/api/docs/%s/part" % doc)["features"][-1]["id"], "role": "cap:end"}
    run(api, doc, "partsketch", face=face, name="Pocket")
    run(api, doc, "rectang", p1=[30, 20], p2=[90, 60])
    run(api, doc, "partsketchdone")


def test_a_new_cut_points_into_the_part_and_its_form_shows_the_direction_it_took(page, api):
    doc = page.evaluate(OPEN, "part")
    drilled(api, doc)
    page.evaluate(REVEAL, "features")
    page.locator('[data-panel="features"] .pt-name', has_text="Pocket").wait_for(timeout=10000)
    page.evaluate("() => { window.formcadShell.commands.get('pt-extrude-cut').run(); }")
    form = page.locator(".pp.is-open")
    form.wait_for(timeout=10000)
    until(lambda: form.locator(".pp-row", has_text="Reverse direction").locator("input").first.is_checked(), 15, what="the direction")
    look(page, "cut")
    form.locator(".pp-ok").click()
    until(lambda: len(api.get("/api/docs/%s/part" % doc)["features"]) == 4, 15, what="the cut")
    last = api.get("/api/docs/%s/part" % doc)["features"][-1]
    assert last["type"] == "extrude_cut" and last["state"]["status"] == "ok" and last["params"]["flip"] is True


def test_a_material_is_found_by_its_number_and_one_button_makes_the_finished_sheet(page, api):
    doc = page.evaluate(OPEN, "part")
    drilled(api, doc)
    run(api, doc, "featcut", sketch="Pocket", depth1=5)
    page.evaluate("() => { window.formcadShell.commands.get('pt-materials').run(); }")
    find = page.locator(".mt-find")
    find.wait_for(timeout=10000)
    look(page, "materials")
    find.fill("3.2315")
    assert page.locator(".mt-list .mt-row").count() == 1
    page.locator(".mt-list .mt-row").click()
    page.locator("button", has_text="Assign to Body").click()
    until(lambda: api.get("/api/docs/%s/bodies" % doc)["bodies"][0]["material"] == "Aluminium 6082", 10, what="the material")
    page.keyboard.press("Escape")
    page.evaluate(REVEAL, "features")
    page.locator('[data-panel="features"] [aria-label="Make Drawing"]').click()
    until(lambda: api.get("/api/docs/%s" % doc)["space"] == "layout:Part drawing", 20, what="the sheet")
    page.wait_for_function("() => window.formcadShell.docStore.current().space === 'layout:Part drawing'")
    page.wait_for_timeout(1200)
    look(page, "sheet")
    assert len(api.get("/api/docs/%s/drawviews" % doc)["views"]) == 4
    run(api, doc, "undo")
    assert api.get("/api/docs/%s/drawviews" % doc)["views"] == []
