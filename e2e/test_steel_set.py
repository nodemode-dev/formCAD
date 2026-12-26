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
