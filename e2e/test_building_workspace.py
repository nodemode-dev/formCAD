"""The building workspace as an experienced user finds it: a picked wall, one-click IFC, a long model, revisions on a sheet."""
import os

import pytest

from helpers import until
from test_building_edit import House

SHOTS = os.environ.get("FORMCAD_E2E_SHOTS")


@pytest.fixture()
def house(page, api):
    doc = api.post("/api/docs", {"template": "bim", "name": "House"})["id"]
    page.wait_for_selector(".bim-tool[data-tool=wall]", timeout=20000)
    page.wait_for_function("() => !!window.formcadP16?.bimStage?.layer && !!window.formcadP16.bim.building", timeout=20000)
    return House(page, api, doc)


def shot(page, name):
    if SHOTS:
        page.screenshot(path="%s/%s.png" % (SHOTS, name))


def walls(house):
    corners = [[-4000, -2500], [4000, -2500], [4000, 2500], [-4000, 2500]]
    made = house.api.post(house.url("/building/elements/batch"), {"elements": [{"kind": "wall", "storey": "L0", "start": a, "end": b, "thickness": 200, "height": 3000} for a, b in zip(corners, corners[1:] + corners[:1])]})["result"]
    house.api.post(house.url("/building/elements"), {"kind": "space", "storey": "L0", "outline": [[-3900, -2400], [3900, -2400], [3900, 2400], [-3900, 2400]], "height": 2800, "name": "Studio"})
    until(lambda: house.page.evaluate("(g) => !!window.formcadP16.layer.pickOf(g)", made[0]), 10, what="the walls in the view")
    house.settled()
    return made


def seen(page, loc):
    b = loc.bounding_box()
    return bool(b) and b["y"] >= 0 and b["y"] + b["height"] <= page.viewport_size["height"] - 20


def test_a_picked_wall_shows_type_size_room_and_quantities_without_scrolling(house, page):
    made = walls(house)
    panel = page.locator(".cv-group[data-panel=bimpick]")
    export = page.locator(".cv-group[data-panel=bimbuild] button", has_text="Export IFC...").filter(visible=True).first
    assert seen(page, export)
    house.pick(made[0])
    rows = {}

    def facts():
        rows.clear()
        rows.update(page.evaluate("() => Object.fromEntries([...document.querySelectorAll('.bim-card .u8-read:not(.is-gone)')].map((n) => [n.querySelector('span').textContent, n.querySelector('output').textContent]))"))
        return rows.get("Volume")

    until(facts, 8, what="the quantities of the wall")
    assert rows["Rooms"] == "Studio" and rows["Length"] == "8 m"
    assert float(rows["Area"].split()[0]) == pytest.approx(24.0, abs=0.7) and float(rows["Volume"].split()[0]) == pytest.approx(4.8, abs=0.15)
    height = panel.locator(".cv-field", has_text="Height (mm)").locator("input").first
    volume = panel.locator(".bim-card .u8-read", has_text="Volume")
    assert seen(page, height) and seen(page, volume)
    shot(page, "wall-dark")
    height.fill("3500")
    height.press("Enter")
    until(lambda: facts() and rows["Volume"].startswith("5."), 8, what="the volume of the higher wall")
    house.pick(made[1])
    until(lambda: panel.locator(".bim-note").first.inner_text().endswith(made[1]), 5, what="the other wall")
    assert seen(page, height)


def test_the_drawing_tab_shows_what_the_tool_needs(house, page):
    panel = page.locator(".cv-group[data-panel=bimbuild]")

    def names():
        return [x.strip() for x in panel.locator(".bim-toolopts .cv-field > span").filter(visible=True).all_inner_texts()]

    house.tool("wall")
    until(lambda: "Wall thickness (mm)" in names(), 4, what="the wall settings")
    assert "Roof slope (degrees)" not in names() and "Space name" not in names()
    house.tool("roof")
    until(lambda: "Roof slope (degrees)" in names(), 4, what="the roof settings")
    assert "Wall thickness (mm)" not in names()
    page.keyboard.press("Escape")


def test_a_long_model_tree_draws_only_what_is_seen(house, page):
    rows = [{"kind": "column", "storey": "L0", "at": [(i % 60) * 1000, (i // 60) * 1000], "height": 3000, "profile": {"kind": "rect", "w": 200, "d": 200}} for i in range(900)]
    last = house.api.post(house.url("/building/elements/batch"), {"elements": rows})["result"][-1]
    until(lambda: page.evaluate("(g) => !!window.formcadP16.layer.pickOf(g)", last), 25, what="the columns in the view")
    house.settled()
    house.panel("bimtree")
    tree = page.locator(".bim-tree")
    until(lambda: tree.evaluate("(n) => n.scrollHeight") > 900 * 22, 10, what="the whole list")
    assert tree.locator(".bim-node").count() < 60
    house.pick(last)
    until(lambda: tree.locator(".bim-node.is-on").count() == 1, 5, what="the picked row in the list")
    assert tree.evaluate("(n) => { const r = n.querySelector('.is-on').getBoundingClientRect(), b = n.getBoundingClientRect(); return r.top >= b.top && r.bottom <= b.bottom; }")
    tree.evaluate("(n) => { n.scrollTop = 0; }")
    tree.locator(".bim-node.is-group").nth(1).click()
    until(lambda: tree.locator(".bim-node:not(.is-group)").count() == 0, 5, what="the folded building")


def test_a_cloud_is_drawn_on_the_sheet_and_its_revision_stands_in_the_list(house, page):
    walls(house)
    house.api.post(house.url("/sheets/auto"), {})
    page.locator(".bim-tab[data-area=sheets]").click()
    until(lambda: page.evaluate("() => { const i = document.querySelector('.bim-sheet-img'); return !i.classList.contains('is-off') && i.naturalWidth > 0; }"), 25, what="the sheet")
    page.locator(".bim-desk-bar [data-t=cloud]").click()
    art = page.locator(".bim-desk-art").bounding_box()
    a, b = [(art["x"] + art["width"] * k, art["y"] + art["height"] * m) for k, m in ((0.2, 0.25), (0.3, 0.35))]
    page.mouse.click(*a)
    page.wait_for_timeout(120)
    page.mouse.move(*b)
    page.mouse.click(*b)
    first = lambda: house.api.get(house.url("/sheets"))["sheets"][0]  # noqa: E731
    until(lambda: first().get("clouds"), 8, what="the cloud")
    page.locator(".cv-group[data-panel=bimsheets] .bim-tab", has_text="Revisions").click()
    panel = page.locator(".cv-group[data-panel=bimsheets]")
    panel.locator(".cv-field", has_text="What changed").locator("input").fill("Window moved")
    panel.locator(".cv-field", has_text="Letter").locator("input").fill("A")
    panel.locator("button", has_text="Add to this sheet").click()
    until(lambda: first()["revisions"][0]["text"] == "Window moved", 8, what="the text of the revision")
    until(lambda: "Window moved" in panel.locator(".bim-revs").inner_text() and "1 cloud" in panel.locator(".bim-revs").inner_text(), 8, what="the list")
    page.keyboard.press("Escape")
    page.wait_for_timeout(1500 if SHOTS else 100)
    shot(page, "sheet-dark")
    if SHOTS:
        page.evaluate("() => { document.querySelector('.cv-app [title*=ight], .cv-app [aria-label*=ight]').click(); }")
        page.wait_for_timeout(400)
        shot(page, "sheet-light")


def test_one_click_and_a_name_export_the_building_as_ifc(house, page, data_dir):
    made = walls(house)
    page.locator(".cv-group[data-panel=bimbuild] button", has_text="Export IFC...").filter(visible=True).first.click()
    target = data_dir / "one-click.ifc"
    field = page.locator(".cv-dialog input[type=text]").filter(visible=True).last
    field.fill(str(target))
    field.press("Enter")
    until(lambda: target.is_file() and target.stat().st_size > 1000, 60, what="the IFC file")
    text = target.read_text(encoding="utf-8", errors="replace").upper()
    assert text.count("=IFCWALL(") + text.count("=IFCWALLSTANDARDCASE(") == len(made) and text.rstrip().endswith("END-ISO-10303-21;")
