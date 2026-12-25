"""A detailer's day in the Steel and rebar panel: members from the section tables, a connection changed, parts numbered, bars that follow the beam."""
import os

from helpers import new_drawing, pick_workspace, until

PANEL = '[data-panel="bimsteel"]'


def field(page, label):
    return page.locator(PANEL + " .cv-field:visible", has=page.locator("span", has_text=label)).locator("input, select").first


def press(page, name):
    page.locator(PANEL).get_by_role("button", name=name, exact=True).locator("visible=true").first.click()


def tab(page, name):
    page.locator(PANEL + " .bim-tab", has_text=name).click()


def shot(page, name):
    if os.environ.get("FORMCAD_SHOTS"):
        page.screenshot(path=os.path.join(os.environ["FORMCAD_SHOTS"], name + ".png"))


def test_members_a_connection_marks_and_bars_from_the_panel(page, api):
    doc = new_drawing(page, api)
    base = "/api/docs/%s/building" % doc
    pick_workspace(page, "BIM")
    page.locator(PANEL).wait_for(state="attached", timeout=10000)
    if not page.locator(PANEL + " .bim-tab").first.is_visible():
        page.locator(PANEL + " > .cv-group-head").click()
    elements = lambda: api.get(base)["elements"]
    tab(page, "Members")
    until(lambda: field(page, "Section table").locator("option").count() > 10, what="section tables")
    field(page, "Section table").select_option("UB beams (UK)")
    names = field(page, "Profile").locator("option").evaluate_all("(o) => o.map((x) => x.value)")
    assert names and all(n.startswith("UB") for n in names)
    field(page, "Section table").select_option("UC columns (UK)")
    field(page, "Profile").select_option("UC254X254X89")
    field(page, "Steel grade").select_option("S275")
    for at in ("0, 0", "6000, 0"):
        field(page, "At or start").fill(at)
        press(page, "Add member")
    until(lambda: len(elements()) == 2, what="two columns")
    field(page, "Section table").select_option("UB beams (UK)")
    field(page, "Profile").select_option("UB305X165X40")
    field(page, "Member").select_option("beam")
    field(page, "At or start").fill("0, 0")
    press(page, "Add member")
    until(lambda: len(elements()) == 3, what="a beam")
    beam = next(e for e in elements() if e["kind"] == "beam")
    assert (beam["profile"]["name"], beam["grade"]) == ("UB305X165X40", "S275")
    shot(page, "members")

    tab(page, "Connections")
    press(page, "Connect every joint")
    joints = until(lambda: [e for e in elements() if e["kind"] == "connection"], what="connections")
    fin = next(e for e in joints if e["type"] == "fin")
    page.evaluate("(id) => window.__formcadPick && window.__formcadPick(id)", fin["id"])
    shot(page, "joints")

    tab(page, "Shop and site")
    press(page, "Number the parts")
    marks = until(lambda: (lambda m: m if m["numbered"] else None)(api.get(base + "/steel/marks")), what="marks")
    assert sorted(g["count"] for g in marks["parts"] if g["what"] == "member") == [1, 2]
    press(page, "Cut list")
    page.locator(PANEL).get_by_text("UC254X254X89: 2 pieces from 1 bars").wait_for(timeout=5000)
    shot(page, "shop")

    made = api.post(base + "/elements", {"kind": "beam", "start": [0, 9000], "end": [5000, 9000], "z": 3000, "material": "Concrete", "profile": {"kind": "rect", "w": 300, "d": 500}})["result"]["id"]
    tab(page, "Bars")
    field(page, "Host beam").fill(made)
    press(page, "Place bars in the host")
    until(lambda: sum(e["kind"] == "rebar" for e in elements()) == 3, what="a cage")
    before = api.get(base + "/steel/schedule")["total_m"]
    api.call("PATCH", base + "/elements/" + made, {"end": [7000, 9000]})
    after = api.get(base + "/steel/schedule")
    assert after["stale"] == [] and after["cover"] == [] and after["total_m"] > before * 1.3
    press(page, "Fit bars to the concrete")
    page.locator(PANEL).get_by_text("Every set fits its concrete.").wait_for(timeout=5000)
    page.locator(PANEL).get_by_text("Total %g m" % after["total_m"]).wait_for(timeout=5000)
    shot(page, "bars")
