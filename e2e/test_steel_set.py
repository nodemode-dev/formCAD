"""The whole drawing set, its letters and an NC1 file, from the Steel and rebar panel."""
import os

from helpers import until

PANEL = '[data-panel="bimsteel"]'


def press(page, name):
    page.locator(PANEL).get_by_role("button", name=name, exact=True).locator("visible=true").first.click()


def shot(page, name):
    if os.environ.get("FORMCAD_SHOTS"):
        page.screenshot(path=os.path.join(os.environ["FORMCAD_SHOTS"], name + ".png"))


def test_the_set_is_made_issued_and_a_change_is_seen(page, api):
    doc = api.post("/api/docs", {"template": "bim", "name": "Hall"})["id"]
    base = "/api/docs/%s/building" % doc
    page.wait_for_function("() => !!window.formcadP16?.bimStage?.layer && !!window.formcadP16.bim.building", timeout=20000)
    for x in (0, 6000):
        api.post(base + "/elements", {"kind": "column", "at": [x, 0], "height": 4000, "profile": "HEB200", "rotation": 90})
    api.post(base + "/elements", {"kind": "beam", "start": [0, 0], "end": [6000, 0], "z": 4000, "profile": "IPE300"})
    api.post(base + "/steel/autopilot", {"rules": {}})
    page.evaluate("() => window.formcadP16.bimStage.setArea('steel')")
    page.locator(PANEL + " .bim-tab", has_text="Members").click()
    find = page.locator(PANEL + " .cv-field:visible", has=page.locator("span", has_text="Find a size")).locator("input")
    find.fill("w12x2")
    names = page.locator(PANEL + " .cv-field:visible", has=page.locator("span", has_text="Profile")).locator("select").first.locator("option").evaluate_all("(o) => o.map((x) => x.value)")
    assert names and names[0].startswith("W12X2") and all("W12X2" in n for n in names)
    page.locator(PANEL + " .bim-tab", has_text="Shop and site").click()
    press(page, "Make the drawing set")
    rows = page.locator(PANEL + " .bim-table:visible tbody tr")
    until(lambda: rows.count() >= 4, what="the sheets of the set")
    assert "S-001" in rows.first.inner_text() and "Not issued" in rows.first.inner_text()
    press(page, "Issue the changed sheets")
    until(lambda: "As issued" in rows.first.inner_text(), what="the first letter")
    shot(page, "set-issued")
    beam = next(e for e in api.get(base)["elements"] if e["kind"] == "beam")
    api.call("PATCH", base + "/elements/" + beam["id"], {"profile": "IPE330"})
    until(lambda: "Changed" in rows.first.inner_text(), what="the change on the arrangement")
    press(page, "Issue the changed sheets")
    until(lambda: "B" in rows.first.locator("td").nth(2).inner_text(), what="letter B")
    shot(page, "set-again")
    joint = next(e for e in api.get(base)["elements"] if e.get("type") == "fin")
    api.call("PATCH", base + "/elements/" + joint["id"], {"bolts": {"rows": 2, "cols": 1, "d": 20, "pitch": 30, "gauge": 70, "grade": "8.8"}})
    until(lambda: "Changed" in page.locator(PANEL + " .bim-table:visible").first.inner_text(), what="the smaller plate on the drawings")
    press(page, "Issue the changed sheets")
    page.locator("body", has_text="Not issued: the check finds").wait_for(timeout=8000)
    shot(page, "set-stopped")
    assert "Changed" in page.locator(PANEL + " .bim-table:visible").first.inner_text()
    page.locator(PANEL).get_by_text("Issue and write although the check finds faults").locator("visible=true").first.click()
    press(page, "Issue the changed sheets")
    page.locator(PANEL, has_text="The check finds").wait_for(timeout=8000)
    until(lambda: "Changed" not in page.locator(PANEL + " .bim-table:visible").first.inner_text(), what="the letter although there is a fault")
    shot(page, "set-anyway")


def test_the_joints_that_are_left_out_stay_in_the_report(page, api):
    doc = api.post("/api/docs", {"template": "bim", "name": "Flat"})["id"]
    base = "/api/docs/%s/building" % doc
    page.wait_for_function("() => !!window.formcadP16?.bimStage?.layer && !!window.formcadP16.bim.building", timeout=20000)
    api.post(base + "/elements", {"kind": "beam", "start": [0, 0], "end": [9000, 0], "z": 4000, "profile": "IPE400"})
    api.post(base + "/elements", {"kind": "beam", "start": [2000, 0], "end": [6000, 1000], "z": 4000, "profile": "IPE300"})
    api.post(base + "/elements", {"kind": "beam", "start": [8000, 0], "end": [8000, 4000], "z": 4000, "profile": "IPE300"})
    page.evaluate("() => window.formcadP16.bimStage.setArea('steel')")
    page.locator(PANEL + " .bim-tab", has_text="Connections").click()
    press(page, "Connect every joint")
    note = page.locator(PANEL + " .xw-report", has_text="too flat for a plate")
    note.wait_for(timeout=15000)
    page.wait_for_timeout(2500)
    note.scroll_into_view_if_needed()
    shot(page, "left-out")
    assert "B1 B2" in note.inner_text() and "1 connections placed" in note.inner_text() and "is-bad" in note.get_attribute("class")


def test_a_mark_the_bars_and_the_profile_for_drawing_from_the_panel(page, api):
    doc = api.post("/api/docs", {"template": "bim", "name": "Detail"})["id"]
    base = "/api/docs/%s/building" % doc
    page.wait_for_function("() => !!window.formcadP16?.bimStage?.layer && !!window.formcadP16.bim.building", timeout=20000)
    api.post(base + "/elements", {"kind": "beam", "start": [0, 0], "end": [6000, 0], "z": 3000, "profile": "IPE300"})
    api.post(base + "/elements", {"kind": "beam", "start": [0, 3000], "end": [6000, 3000], "z": 3000, "profile": {"kind": "rect", "w": 300, "d": 500}, "material": "Concrete"})
    page.evaluate("() => window.formcadP16.bimStage.setArea('steel')")
    field = lambda label: page.locator(PANEL + " .cv-field:visible", has=page.locator("span", has_text=label)).locator("input, select").first
    page.locator(PANEL + " .bim-tab", has_text="Members").click()
    until(lambda: field("Section table").locator("option").count() > 10, what="section tables")
    field("Section table").select_option("HEB columns")
    field("Profile").select_option("HEB260")
    page.locator(PANEL, has_text="draw with HEB260, S355").wait_for(timeout=3000)
    page.locator(PANEL + " .bim-tab", has_text="Shop and site").click()
    page.evaluate("() => { const p = window.formcadP16; p.bim.setPick(p.layer.pickOf('B1')); }")
    field("Mark of the picked member").fill("GB-7")
    press(page, "Give this mark")
    until(lambda: api.get(base + "/steel/lists")["assemblies"][0]["mark"] == "GB-7", what="the typed mark")
    page.locator(PANEL + " .bim-tab", has_text="Bars").click()
    field("Host beam").fill("B2")
    field("number of bars at the bottom").fill("5")
    field("number of bars at the top").fill("3")
    press(page, "Place bars in the host")
    until(lambda: sum(r["number"] for r in api.get(base + "/steel/schedule")["rows"] if r["size"] != 8) == 8, what="five bars below and three above")
    shot(page, "bars-count")
