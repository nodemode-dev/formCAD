import pytest

from helpers import until


@pytest.fixture()
def house(page, api):
    doc = api.post("/api/docs", {"template": "bim", "name": "House"})["id"]
    page.wait_for_selector(".bim-tool[data-tool=wall]", timeout=20000)
    page.wait_for_function("() => !!window.formcadP16?.bimStage?.layer && !!window.formcadP16.bim.building", timeout=20000)
    page.wait_for_timeout(700)
    return House(page, api, doc)


class House:
    def __init__(self, page, api, doc):
        self.page, self.api, self.doc = page, api, doc

    def url(self, tail):
        return "/api/docs/%s%s" % (self.doc, tail)

    def rows(self, kind):
        return [e for e in self.api.get(self.url("/building"))["elements"] if e["kind"] == kind]

    def tool(self, name):
        b = self.page.locator(".bim-tool[data-tool=%s]" % name)
        if b.is_visible():
            b.click()
            return
        self.page.locator(".bim-modelbar [data-a=all]").click()
        self.page.locator(".bim-all").get_by_role("menuitem", name=b.text_content(), exact=True).first.click()

    def spot(self, x, y, z=0.0):
        s = self.page.evaluate("""([x, y, z]) => { const p = window.formcadP16, o = p.bim.sum?.origin ?? [0, 0, 0], s = p.layer.screenOf([x - o[0], y - o[1], z - o[2]]), r = p.vp.canvas.getBoundingClientRect(); return [s.x + r.left, s.y + r.top]; }""", [x, y, z])
        return s

    def click(self, x, y, z=0.0):
        px, py = self.spot(x, y, z)
        self.page.mouse.move(px - 6, py - 4)
        self.page.mouse.move(px, py)
        self.page.wait_for_timeout(90)
        self.page.mouse.click(px, py)

    def aim(self, x, y):
        self.page.mouse.move(*self.spot(x, y))
        self.page.wait_for_timeout(60)

    def pick(self, ident):
        self.page.evaluate("(g) => { const p = window.formcadP16; p.bim.setPick(p.layer.pickOf(g)); }", ident)

    def settled(self, rev=None):
        until(lambda: self.page.evaluate("() => window.formcadP16.bim.sum?.rev") == self.api.get(self.url("/building"))["rev"], 10, what="the view to show the last change")

    def panel(self, name):
        self.page.evaluate("(n) => document.dispatchEvent(new CustomEvent('formcad:ui', { detail: { action: 'panel:reveal:' + n } }))", name)

    def button(self, panel, text):
        self.panel(panel)
        b = self.page.locator(".cv-group[data-panel=%s] button" % panel, has_text=text).filter(visible=True).first
        b.scroll_into_view_if_needed()
        b.click()


def test_a_house_is_drawn_and_changed_with_mouse_and_keyboard(house, page):
    house.tool("wall")
    house.click(-3000, -2000)
    for to, length in (((2000, -2000), "6000"), ((3000, 1500), "4000"), ((-2000, 2000), "6000")):
        house.aim(*to)
        page.keyboard.type(length)
        page.keyboard.press("Enter")
    page.keyboard.press("Tab")
    until(lambda: len(house.rows("wall")) == 4, 8, what="four walls")
    assert [w["length_m"] for w in house.rows("wall")] == [6.0, 4.0, 6.0, 4.0]
    page.keyboard.press("Escape")
    house.settled()

    house.tool("wallfloor")
    house.click(0, 0)
    until(lambda: house.rows("slab"), 8, what="the floor")
    slab = house.rows("slab")[0]
    assert slab["ties"]["tied"] == 4 and slab["ties"]["side"] == "outer"
    house.tool("wallfloor")
    house.settled()

    x0 = house.api.get(house.url("/building/walls/%s/profile" % house.rows("wall")[0]["id"]))
    assert x0["length"] == pytest.approx(6000)
    east = house.rows("wall")[1]["id"]
    house.pick(east)
    house.button("bimpick", "Move")
    house.click(0, 0)
    house.aim(2000, 0)
    page.keyboard.type("1000")
    page.keyboard.press("Enter")
    until(lambda: house.rows("wall")[0]["length_m"] == 7.0, 8, what="the longer wall")
    volume = lambda: house.api.post(house.url("/bim/models/B/props"), {"ids": [slab["id"]]})["elements"][0]["qtos"]["FormCAD_Volume"]["Volume_m3"]  # noqa: E731
    assert volume() == pytest.approx(7.2 * 4.2 * 0.2, abs=1e-3)
    page.keyboard.press("Escape")
    page.keyboard.press("Control+z")
    until(lambda: house.rows("wall")[0]["length_m"] == 6.0, 8, what="undo in one step")
    assert volume() == pytest.approx(6.2 * 4.2 * 0.2, abs=1e-3)


def test_the_panel_splits_turns_and_lengthens_walls_and_lets_a_floor_go(house, page):
    corners = [[-3000, -2000], [3000, -2000], [3000, 2000], [-3000, 2000]]
    made = house.api.post(house.url("/building/elements/batch"), {"elements": [{"kind": "wall", "storey": "L0", "start": a, "end": b, "thickness": 200, "height": 3000} for a, b in zip(corners, corners[1:] + corners[:1])]})["result"]
    until(lambda: page.evaluate("(g) => !!window.formcadP16.layer.pickOf(g)", made[0]), 10, what="the walls in the view")
    house.pick(made[0])
    house.button("bimpick", "From all walls")
    until(lambda: house.rows("slab"), 8, what="the floor")
    house.settled()
    until(lambda: page.evaluate("(g) => { const p = window.formcadP16; return p.bim.pick.guid === g && p.bim.pick.id === p.layer.pickOf(g).id; }", made[0]), 8, what="the same wall picked after its number changed")
    house.panel("bimpick")
    field = page.locator(".cv-group[data-panel=bimpick] .cv-field", has_text="Length (mm)").locator("input")
    until(lambda: field.input_value() == "6000", 5, what="the length of the wall")
    field.fill("8000")
    field.press("Enter")
    until(lambda: house.rows("wall")[2]["length_m"] == 8.0, 8, what="the wall across to follow")
    house.settled()
    house.button("bimpick", "Split")
    house.click(0, -2000)
    until(lambda: len(house.rows("wall")) == 5, 8, what="two walls from one")
    page.keyboard.press("Escape")
    house.settled()
    slab = house.rows("slab")[0]["id"]
    until(lambda: page.evaluate("(g) => !!window.formcadP16.layer.pickOf(g)", slab), 8, what="the floor in the view")
    house.pick(slab)
    until(lambda: page.locator(".cv-group[data-panel=bimpick]", has_text="5 of 5 edges follow walls.").count() == 1, 5, what="the ties in the panel")
    house.button("bimpick", "Let go of the walls")
    until(lambda: "ties" not in house.rows("slab")[0], 8, what="the floor on its own")


def test_a_storey_gets_another_height_in_the_panel(house, page):
    house.api.post(house.url("/building/elements"), {"kind": "wall", "storey": "L0", "start": [0, 0], "end": [5000, 0], "thickness": 200})
    house.settled()
    house.button("bimbuild", "Storeys and grids")
    field = page.locator(".cv-group[data-panel=bimbuild] .cv-field", has_text="Walls, columns, stairs and roofs go along")
    field.scroll_into_view_if_needed()
    height = field.locator("xpath=preceding-sibling::*[contains(@class,'cv-field')][2]").locator("input")
    height.fill("3600")
    height.press("Enter")
    page.locator(".cv-group[data-panel=bimbuild] button.is-primary", has_text="Change").click()
    wall = house.rows("wall")[0]["id"]
    until(lambda: house.api.post(house.url("/bim/models/B/props"), {"ids": [wall]})["elements"][0]["qtos"]["FormCAD_Volume"]["Volume_m3"] == pytest.approx(3.6), 8, what="the higher wall")


def test_a_steep_stair_is_named_in_its_panel_and_in_the_check(house, page):
    steep = house.api.post(house.url("/building/elements"), {"kind": "stair", "storey": "L0", "start": [0, 0], "direction": 0, "risers": 13})
    assert "230.8 mm" in steep["notes"][0]
    ident = steep["result"]["id"]
    until(lambda: page.evaluate("(g) => !!window.formcadP16.layer.pickOf(g)", ident), 8, what="the stair in the view")
    house.pick(ident)
    house.panel("bimpick")
    warn = page.locator(".cv-group[data-panel=bimpick] .bim-note.is-bad", has_text="The risers are 230.8 mm, more than 190 mm.")
    warn.wait_for(timeout=6000)
    page.evaluate("() => window.formcadP16.bim.setPick(null)")
    house.button("bimbuild", "Storeys and grids")
    house.button("bimbuild", "Check")
    row = page.locator(".cv-group[data-panel=bimbuild] .bim-row", has_text="230.8 mm")
    row.wait_for(timeout=6000)
    row.click()
    assert page.evaluate("() => window.formcadP16.bim.pick.guid") == ident
