import pytest

from helpers import until
from test_building_edit import house  # noqa: F401
from test_plan_drawing import plan  # noqa: F401


def walls(house):
    ring = [[-6000, -4000], [6000, -4000], [6000, 4000], [-6000, 4000]]
    made = house.api.post(house.url("/building/elements/batch"), {"elements": [{"kind": "wall", "start": a, "end": b, "thickness": 200, "height": 3000} for a, b in zip(ring, ring[1:] + ring[:1])]})["result"]
    house.settled()
    return made


def field(page, label):
    return page.locator(".cv-group[data-panel=bimplanning]").get_by_label(label, exact=True)


def choose(page, label, option):
    field(page, label).click()
    page.locator(".cv-dd-pop:not([hidden]) [role=option]", has_text=option).first.click()


def test_a_separator_a_ramp_and_a_room_type_are_made_with_the_mouse(house, page):  # noqa: F811
    walls(house)
    house.tool("separator")
    house.click(0, -4000)
    house.click(0, 4000)
    until(lambda: len(house.rows("separator")) == 1, 8, what="the separator")
    page.keyboard.press("Escape")
    house.settled()
    house.tool("room")
    house.click(-3000, 0)
    until(lambda: len(house.rows("space")) == 1, 8, what="a room")
    page.keyboard.press("Escape")
    house.settled()
    room = house.rows("space")[0]
    assert room["area_m2"] == pytest.approx(5.9 * 7.8, abs=0.1)
    house.panel("bimplanning")
    field(page, "Name").fill("Office")
    house.button("bimplanning", "Add room type")
    until(lambda: house.api.get(house.url("/building"))["room_types"], 8, what="the room type")
    page.wait_for_function("() => window.formcadP16.bim.building.room_types.length === 1")
    choose(page, "Rooms", "All without a type")
    house.button("bimplanning", "Give to rooms")
    until(lambda: len(house.rows("slab")) == len(house.rows("ceiling")) == 1, 8, what="its floor and ceiling")
    house.settled()
    house.tool("ramp")
    house.click(-6000, -7000)
    house.click(0, -7000)
    until(lambda: len(house.rows("ramp")) == 1, 8, what="the ramp")


def test_phases_and_worksets_are_set_in_the_panel(house, page):  # noqa: F811
    one, *_ = walls(house)
    house.panel("bimplanning")
    field(page, "New phase").fill("Later")
    house.button("bimplanning", "Add phase")
    until(lambda: len(house.api.get(house.url("/building/phases"))["list"]) == 3, 8, what="the phase")
    page.wait_for_function("() => window.formcadP16.bim.building.phases.list.length === 3")
    house.pick(one)
    choose(page, "Picked elements are demolished in", "Later")
    house.button("bimplanning", "Set for picked")
    until(lambda: any(e.get("demolished") == "P3" for e in house.rows("wall")), 8, what="the wall to be taken down later")
    choose(page, "Work in the phase", "Later")
    choose(page, "Show", "The finished state")
    house.settled()
    until(lambda: page.evaluate("(g) => !window.formcadP16.layer.pickOf(g)", one), 8, what="the wall to leave the view")
    field(page, "New workset").fill("Core")
    house.button("bimplanning", "Add workset")
    until(lambda: len(house.api.get(house.url("/building/worksets"))["list"]) == 2, 8, what="the workset")


def test_a_view_of_a_sheet_takes_its_own_phase(house, page):  # noqa: F811
    walls(house)
    house.api.post(house.url("/building/phases"), {"name": "Later"})
    page.wait_for_function("() => window.formcadP16.bim.building.phases.list.length === 3")
    page.locator(".bim-tab[data-area=sheets]").click()
    house.panel("bimsheets")
    panel = page.locator(".cv-group[data-panel=bimsheets]")
    panel.get_by_text("Views", exact=True).first.click()
    panel.get_by_label("Phase", exact=True).click()
    page.locator(".cv-dd-pop:not([hidden]) [role=option]", has_text="Later").first.click()
    panel.locator("button", has_text="Add view to this sheet").click()

    def kept():
        views = house.api.get(house.url("/sheets"))["views"]
        return [v.get("phase") for v in (views.values() if isinstance(views, dict) else views)]

    until(lambda: kept() == ["P3"], 10, what="a view of the later phase")


def test_walls_around_inside_a_room_make_a_core_in_the_plan(plan):  # noqa: F811
    plan.tool("wallbox")
    plan.tap(0, 0)
    plan.tap(9000, 7000)
    until(lambda: len(plan.rows("space")) == 1, 8, what="the room")
    plan.shown()
    [hall] = plan.rows("space")
    plan.tap(3000, 2500)
    plan.tap(6000, 4500)
    until(lambda: len(plan.rows("wall")) == 8 and len(plan.rows("space")) == 2, 8, what="the core with its room")
    kept = {r["id"]: r["area_m2"] for r in plan.rows("space")}
    assert kept[hall["id"]] == pytest.approx(hall["area_m2"] - 6.0, abs=0.3)
