"""A detailer's day in the Steel and rebar panel: members from the section tables, a connection changed, parts numbered, bars that follow the beam."""
import os

from helpers import until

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
    doc = api.post("/api/docs", {"template": "bim", "name": "Frame"})["id"]
    base = "/api/docs/%s/building" % doc
    page.wait_for_function("() => !!window.formcadP16?.bimStage?.layer && !!window.formcadP16.bim.building", timeout=20000)
    page.evaluate("() => window.formcadP16.bimStage.setArea('steel')")
    page.locator(PANEL + " .bim-tab").first.wait_for(state="visible", timeout=10000)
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
    row = api.get(base + "/steel/lists")["members"][0]
    assert (row["mark"], row["profile"], row["grade"], row["length_mm"]) == (beam["id"], "UB305X165X40", "S275", 6000)
    shot(page, "members")

    tab(page, "Connections")
    press(page, "Connect every joint")
    until(lambda: any(e["kind"] == "connection" for e in elements()), what="connections")
    held = lambda i: api.get(base + "/steel/connections/" + i)
    fin = next(e for e in elements() if e["kind"] == "connection" and held(e["id"])["type"] == "fin")
    pick = "(id) => { const p = window.formcadP16, x = p.layer.pickOf(id); if (x) p.bim.clicked(x, false); return p.bim.pick?.guid === id; }"
    until(lambda: page.evaluate(pick, fin["id"]), what="the connection in the view")
    until(lambda: field(page, "Bolt rows").input_value() == str(held(fin["id"])["set"]["bolts"]["rows"]) and field(page, "Bolt columns").input_value() == "1", what="the fields of the picked connection")
    field(page, "Bolt rows").fill("2")
    field(page, "Plate thickness").fill("12")
    press(page, "Change the picked connection")
    until(lambda: held(fin["id"])["set"]["bolts"]["rows"] == 2, what="the changed connection")
    assert held(fin["id"])["holes"] == {beam["id"]: 2} and held(fin["id"])["plates"][0]["size"].startswith("PL12")
    shot(page, "joints")

    given = held(fin["id"])["set"]
    for e in elements():
        if e["kind"] == "connection" and held(e["id"])["type"] == "fin":
            api.call("PATCH", base + "/elements/" + e["id"], {k: given[k] for k in ("bolts", "plate")})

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
