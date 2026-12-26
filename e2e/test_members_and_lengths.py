import pytest

from helpers import until
from test_plan_drawing import Plan, plan  # noqa: F401

FOOT, INCH = 304.8, 25.4


@pytest.fixture()
def steel(plan, page):  # noqa: F811
    page.locator(".bim-tab[data-area=steel]").click()
    page.wait_for_timeout(300)
    return plan


def columns(p, places, **more):
    made = p.api.post(p.url("/building/elements/batch"), {"elements": [{"kind": "column", "storey": "L0", "at": at, "profile": "HEB240", "height": 3000, **more} for at in places]})["result"]
    until(lambda: p.page.evaluate("(g) => !!window.formcadP16.layer.pickOf(g)", made[-1]), 10, what="the columns in the view")
    p.page.evaluate("() => window.formcadP16.vp.fitLayers()")
    p.page.wait_for_timeout(500)
    p.page.mouse.move(576, 640)
    p.page.mouse.wheel(0, 300)
    p.page.wait_for_timeout(500)
    return made


def beam_tool(p):
    p.page.get_by_role("button", name="Beam", exact=True).filter(visible=True).first.click()
    p.page.wait_for_timeout(300)


def beams(p):
    rows = {e["id"]: e for e in p.rows("beam")}
    return [(q["a"], q["b"]) for q in p.plan()["picks"] if q["id"] in rows]


@pytest.mark.parametrize("z, off", ((3000, 0), (0, 0), (3000, 90), (1500, 0)), ids=("heads", "feet", "flange tips", "half way up"))
def test_a_beam_clicked_from_column_to_column_runs_from_axis_to_axis(steel, z, off):
    columns(steel, [[0, 0], [5000, 0]])
    beam_tool(steel)
    steel.click(off, -off, z)
    steel.click(5000 + off, -off, z)
    until(lambda: steel.rows("beam"), 8, what="the beam")
    assert beams(steel) == [([0, 0], [5000, 0])]


def test_turned_columns_and_a_secondary_beam_meet_on_the_axes(steel):
    columns(steel, [[0, 0], [6000, 0], [6000, 5000], [0, 5000]], rotation=30)
    beam_tool(steel)
    for a, b in (((0, 0), (6000, 0)), ((0, 5000), (6000, 5000))):
        steel.click(*a, 3000)
        steel.click(*b, 3000)
        until(lambda: len(steel.rows("beam")) == (1 if a[1] == 0 else 2), 8, what="a main beam")  # noqa: B023
        steel.settled()
        steel.page.wait_for_timeout(300)
    steel.click(2900, 0, 3000)
    steel.click(2950, 5000, 3000)
    until(lambda: len(steel.rows("beam")) == 3, 8, what="the beam between")
    a, b = beams(steel)[2]
    assert a[1] == pytest.approx(0, abs=0.01) and b[1] == pytest.approx(5000, abs=0.01) and abs(a[0] - 2900) < 160 and b[0] == pytest.approx(a[0], abs=0.01)


def test_a_beam_on_the_upper_storey_goes_there(steel):
    steel.api.post(steel.url("/building/storeys"), {"name": "Level 1", "height": 3000})
    upper = steel.api.get(steel.url("/building"))["storeys"][-1]["id"]
    columns(steel, [[0, 0], [5000, 0]])
    columns(steel, [[0, 0], [5000, 0]], storey=upper)
    beam_tool(steel)
    steel.click(0, 0, 6000)
    steel.click(5000, 0, 6000)
    until(lambda: steel.rows("beam"), 8, what="the beam")
    assert steel.rows("beam")[0]["storey"] == upper


@pytest.mark.parametrize("units", (4, 1), ids=("millimetres", "inches"))
def test_feet_and_inches_are_read_when_a_wall_is_drawn_and_a_distance_typed(plan, page, units):  # noqa: F811
    plan.api.post(plan.url("/command"), {"command": "setvar", "args": {"inputs": ["INSUNITS", str(units)]}})
    assert plan.api.snapshot(plan.doc)["header"]["INSUNITS"] == units
    plan.tool("wall")
    plan.tap(0, 0)
    for text, way in (("20'6\"", (5000, 0)), ("10' 3 1/2\"", (6248.4, 4000)), ("2.5 m", (3000, 3136.9)), ("1200", (3748.4, 1000))):
        plan.to(*way)
        page.keyboard.type(text)
        page.keyboard.press("Enter")
        page.wait_for_timeout(80)
    want = [20 * FOOT + 6 * INCH, 10 * FOOT + 3.5 * INCH, 2500, 1200]
    until(lambda: len(plan.rows("wall")) == 4, 8, what="four walls")
    assert [w["length_m"] * 1000 for w in plan.rows("wall")] == pytest.approx(want, abs=1)
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    assert "nknown command" not in page.locator("body").inner_text()


def test_feet_and_inches_are_read_in_the_plan_the_tool_strip_and_the_panel(plan, page):  # noqa: F811
    south = plan.walls()[0]
    middle = plan.batch([{"kind": "wall", "storey": "L0", "start": [4000, 0], "end": [4000, 6000], "thickness": 100}])[0]
    plan.pick(middle)
    x, y = page.wait_for_function("() => { const s = window.formcadP16.bimStage.plan.spots.find((x) => Math.round(x.value) === 3800); return s && [s.rect[0] + s.rect[2] / 2, s.rect[1] + s.rect[3] / 2]; }", timeout=8000).json_value()
    r = page.locator(".bim-plan-host").bounding_box()
    page.mouse.click(r["x"] + x, r["y"] + y)
    page.locator(".bim-plan-ask input").fill("10' 6\"")
    page.keyboard.press("Enter")
    until(lambda: plan.item(middle)["a"][0] == pytest.approx(200 + 10 * FOOT + 6 * INCH, abs=0.01), 8, what="the typed distance")
    plan.shown()
    plan.tool("door")
    width = page.locator(".bim-opts label", has_text="Width").locator("input").filter(visible=True)
    width.fill("3'")
    width.press("Enter")
    assert width.input_value() == "914.4"
    plan.tap(1500, 0)
    until(lambda: plan.rows("door"), 8, what="the door")
    door = plan.item(plan.rows("door")[0]["id"])
    assert door["width"] == pytest.approx(914.4) and door["host"] == south


def test_column_and_beam_draw_the_profile_the_panel_shows_before_anything_is_chosen(steel, page):
    shown = page.locator('.cv-group[data-panel="bimsteel"] .cv-field', has_text="Profile").locator("select")
    until(lambda: shown.count() and shown.first.input_value(), 8, what="the profile in the panel")
    name = shown.first.input_value()
    for tool, spots in (("Column", ((0, 0),)), ("Beam", ((-2000, -1500), (2000, -1500)))):
        page.get_by_role("button", name=tool, exact=True).filter(visible=True).first.click()
        page.wait_for_timeout(300)
        for x, y in spots:
            steel.click(x, y)
        until(lambda: steel.rows(tool.lower()), 8, what="the %s" % tool)  # noqa: B023
        steel.settled()
    assert name == "HEA200"
    members = [steel.api.post(steel.url("/bim/models/B/props"), {"ids": [steel.rows(k)[0]["id"]]})["elements"][0]["qtos"]["FormCAD_Volume"]["Volume_m3"] for k in ("column", "beam")]
    area = 2 * 200 * 10 + (190 - 2 * 10) * 6.5
    a, b = beams(steel)[0]
    assert members == pytest.approx([area * 3000 / 1e9, area * abs(b[0] - a[0]) / 1e9], rel=0.02)
    listed = steel.api.get(steel.url("/building/steel/lists"))["members"]
    assert [(r["profile"], r["grade"]) for r in listed] == [("HEA200", "S355")] * len(listed) and len(listed) == 2
