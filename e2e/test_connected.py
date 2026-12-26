from helpers import new_drawing, open_menu, path_dialog, type_in, until, zoom_to

BUILT = "() => [...document.querySelectorAll('.cv-dock-column > .cv-group')].filter((g) => g.querySelector('.cv-group-body').childElementCount).map((g) => g.dataset.panel)"
SEEN = "() => [...document.querySelectorAll('.cv-dock-column > .cv-group')].filter((g) => !g.classList.contains('is-away')).map((g) => g.dataset.panel)"
IDS = """<?xml version="1.0" encoding="UTF-8"?>
<ids xmlns="http://standards.buildingsmart.org/IDS" xmlns:xs="http://www.w3.org/2001/XMLSchema">
<info><title>Names</title></info><specifications><specification name="Walls are named North" ifcVersion="IFC4">
<applicability minOccurs="0" maxOccurs="unbounded"><entity><name><simpleValue>IFCWALL</simpleValue></name></entity></applicability>
<requirements><attribute cardinality="required"><name><simpleValue>Name</simpleValue></name><value><simpleValue>North</simpleValue></value></attribute></requirements>
</specification></specifications></ids>"""


def _project(page, api, template: str) -> str:
    doc = api.post("/api/docs", {"template": template, "name": "Job"})["id"]
    page.wait_for_function("(id) => window.formcadShell.docStore.activeId === id", arg=doc, timeout=8000)
    until(lambda: page.evaluate("() => document.querySelector('.cv-app').dataset.workspace") == "bim", 8, what="the building workspace")
    return doc


def _panel(page, name: str):
    return page.locator('.cv-group[data-panel="%s"]' % name)


def test_only_the_panels_on_screen_are_built_and_a_revealed_one_comes_whole(page, api):
    new_drawing(page, api)
    built, seen = page.evaluate(BUILT), page.evaluate(SEEN)
    assert set(seen) <= set(built) and len(built) < 12, built
    assert "sysvars" not in built
    page.evaluate("() => window.formcadShell.commands.run('panel-sysvars')")
    until(lambda: _panel(page, "sysvars").locator("input, button").count() > 2, 5, what="the panel of system variables")


def test_the_steel_profile_is_one_choice_beside_the_tool_and_in_the_panel(page, api):
    doc = _project(page, api, "steel")
    panel = _panel(page, "bimsteel")
    chosen = panel.locator(".cv-field:visible", has=page.locator("span", has_text="Profile")).locator("select").first
    until(lambda: chosen.locator("option").count() > 500, 10, what="the section table")
    panel.get_by_text("draw with HEA200").wait_for(timeout=4000)
    page.evaluate("() => window.formcadShell.commands.run('tr-column')")
    beside = page.locator(".bim-opts input[list=bim-profiles]")
    beside.wait_for(state="visible", timeout=5000)
    assert beside.input_value() == chosen.input_value() == "HEA200"
    chosen.select_option("HEB260")
    until(lambda: beside.input_value() == "HEB260", 4, what="the choice of the panel beside the tool")
    page.wait_for_timeout(800)
    beside.fill("IPE400")
    beside.press("Enter")
    until(lambda: chosen.input_value() == "IPE400", 4, what="the choice of the tool in the panel")
    panel.get_by_text("draw with IPE400").wait_for(timeout=3000)
    box = page.locator(".cv-stage").bounding_box()
    page.mouse.click(box["x"] + box["width"] * 0.45, box["y"] + box["height"] * 0.55)
    made = until(lambda: api.get("/api/docs/%s/building" % doc)["elements"], 8, what="the column")
    whole = api.snapshot(doc)["header"]["BUILDING"]["elements"][made[0]["id"]]
    assert whole["kind"] == "column" and whole["profile"]["name"] == "IPE400"


def test_the_pointer_is_shown_in_the_coordinate_system_in_use(page, api):
    new_drawing(page, api)
    view = zoom_to(page, api, 50, 50, 200)
    type_in(page, "UCS", "10,20", "10,60", "")
    until(lambda: not api.state()["ucs"]["world"], 5, what="the coordinate system")
    page.mouse.move(*view.screen(30, 60))
    page.wait_for_timeout(300)
    shown = page.locator(".cv-st-coord").inner_text().split()
    assert abs(float(shown[1]) - 40) < 1.2 and abs(float(shown[3]) + 20) < 1.2, shown


def test_a_mistyped_word_of_two_letters_starts_nothing(page, api):
    new_drawing(page, api)
    page.locator(".cv-cmd-input").fill("qz")
    page.locator(".cv-cmd-input").press("Enter")
    page.wait_for_timeout(500)
    state = api.state()
    assert not state["active"] and "nknown command" in " ".join(state["history"][-3:])


def test_the_price_list_opens_from_the_takeoff_tools_and_agents_can_be_held_to_reading(page, api):
    _project(page, api, "takeoff")
    page.locator(".tr-ts:not([hidden]) .cv-ts-tool", has_text="Price List").click()
    page.locator(".cv-dialog:visible").wait_for(timeout=6000)
    page.keyboard.press("Escape")
    page.evaluate("() => window.formcadShell.commands.run('prefs-agents')")
    assert page.locator(".cv-prefs-dlg option", has_text="Read only").count() == 1


def test_the_building_is_checked_against_an_ids_file_and_the_wall_that_fails_is_named(page, api, data_dir):
    doc = _project(page, api, "bim")
    wall = api.post("/api/docs/%s/building/elements" % doc, {"kind": "wall", "storey": "L0", "start": [0, 0], "end": [5000, 0]})["result"]["id"]
    asked = data_dir / "names.ids"
    asked.write_text(IDS, encoding="utf-8")
    page.evaluate("() => window.formcadShell.commands.run('dock-panel-bimdata', { show: true })")
    panel = _panel(page, "bimdata")
    panel.get_by_role("button", name="Check IDS...").click()
    dialog = path_dialog(page)
    dialog.locator("input[type=text]").fill(str(asked))
    dialog.locator("input[type=text]").press("Enter")
    panel.get_by_text("Elements that fail: %s" % wall).wait_for(timeout=60000)


def test_the_building_and_steel_commands_are_in_the_menus(page, api):
    _project(page, api, "steel")
    menu = open_menu(page, "Engineer")
    menu.get_by_role("menuitem", name="Building").hover()
    page.get_by_role("menuitem", name="Requests and Rounds").wait_for(timeout=4000)
    page.get_by_role("menuitem", name="Steel", exact=True).hover()
    page.get_by_role("menuitem", name="Steel Drawing Set").wait_for(timeout=4000)
    page.keyboard.press("Escape")
