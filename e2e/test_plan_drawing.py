import pytest

from helpers import until
from test_building_edit import House

BOX = [[0, 0], [9000, 0], [9000, 6000], [0, 6000]]


class Plan(House):
    def at(self, x, y):
        return self.page.evaluate("""([x, y]) => { const p = window.formcadP16.bimStage.plan, o = window.formcadP16.bim.sum?.origin ?? [0, 0, 0], s = p.screenOf([x - o[0], y - o[1], 0]), r = document.querySelector('.bim-plan-host').getBoundingClientRect(); return [s.x + r.left, s.y + r.top]; }""", [x, y])

    def to(self, x, y):
        self.page.mouse.move(*self.at(x, y), steps=3)
        self.page.wait_for_timeout(70)

    def tap(self, x, y):
        self.to(x, y)
        self.page.mouse.click(*self.at(x, y))
        self.page.wait_for_timeout(60)

    def pull(self, a, b):
        self.to(*a)
        self.page.mouse.down()
        self.page.mouse.move(*self.at(*b), steps=6)
        self.page.mouse.up()

    def shown(self):
        until(lambda: self.page.evaluate("() => window.formcadP16.bimStage.plan.data?.rev") == self.api.get(self.url("/building"))["rev"], 10, what="the plan to show the last change")

    def plan(self):
        return self.api.get(self.url("/building/plan?storey=L0"))

    def item(self, ident):
        return next(p for p in self.plan()["picks"] if p["id"] == ident)

    def batch(self, rows):
        made = self.api.post(self.url("/building/elements/batch"), {"elements": rows})["result"]
        self.shown()
        self.page.evaluate("() => window.formcadP16.bimStage.plan.fit()")
        self.page.wait_for_timeout(120)
        return made

    def walls(self):
        return self.batch([{"kind": "wall", "storey": "L0", "start": a, "end": b, "thickness": 300} for a, b in zip(BOX, BOX[1:] + BOX[:1])])


@pytest.fixture()
def plan(page, api):
    doc = api.post("/api/docs", {"template": "bim", "name": "Plan"})["id"]
    page.wait_for_selector(".bim-plan:not(.is-off)", timeout=20000)
    page.wait_for_function("() => !!window.formcadP16?.bimStage?.layer && !!window.formcadP16.bimStage.plan.data", timeout=20000)
    page.wait_for_timeout(300)
    return Plan(page, api, doc)


def test_rooms_doors_and_windows_are_drawn_in_the_plan_beside_the_3d_view(plan, page):
    plan.tool("wallbox")
    plan.tap(0, 0)
    plan.tap(9000, 6000)
    until(lambda: len(plan.rows("wall")) == 4 and plan.rows("space"), 8, what="four walls and a room")
    assert plan.rows("space")[0]["area_m2"] == pytest.approx(8.6 * 5.6, abs=1e-3)
    plan.shown()
    plan.tool("wall")
    plan.tap(4000, 100)
    plan.to(4000, 3000)
    page.keyboard.type("5800")
    page.keyboard.press("Enter")
    until(lambda: len(plan.rows("wall")) == 5, 8, what="the wall between")
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    plan.shown()
    plan.tool("door")
    page.keyboard.press("Space")
    plan.tap(2000, 400)
    until(lambda: plan.rows("door"), 8, what="the door")
    plan.shown()
    door = plan.item(plan.rows("door")[0]["id"])
    assert door["swing"] == "right" and (door["a"][0] + door["b"][0]) / 2 == pytest.approx(2000, abs=40)
    plan.tool("window")
    plan.tap(6500, 0)
    until(lambda: plan.rows("window"), 8, what="the window")
    page.keyboard.press("Escape")
    box = page.evaluate("() => { const a = document.querySelector('.bim-plan').getBoundingClientRect(), b = document.querySelector('.cv-view3d').getBoundingClientRect(); return [a.right, b.left, b.width]; }")
    assert abs(box[0] - box[1]) < 2 and box[2] > 250


def test_a_wall_and_a_door_are_dragged_and_a_length_beside_them_is_typed(plan, page):
    south, east, north, west = plan.walls()
    middle, door = plan.batch([{"kind": "wall", "storey": "L0", "start": [4000, 0], "end": [4000, 6000], "thickness": 100}, {"kind": "door", "storey": "L0", "near": [2000, 0]}])
    plan.pull((4000, 4500), (5000, 4600))
    until(lambda: abs(plan.item(middle)["a"][0] - 5000) < 60, 8, what="the wall to move")
    assert plan.item(middle)["a"][0] == plan.item(middle)["b"][0]
    plan.shown()
    spot = lambda what, value: page.wait_for_function("([v]) => { const p = window.formcadP16.bimStage.plan; const s = p.spots.find((x) => Math.round(x.value) === v); return s && [s.rect[0] + s.rect[2] / 2, s.rect[1] + s.rect[3] / 2]; }", arg=[value], timeout=8000).json_value()  # noqa: E731
    left = round(plan.item(middle)["a"][0] - 50 - 150)
    x, y = spot("clear", left)
    r = page.locator(".bim-plan-host").bounding_box()
    page.mouse.click(r["x"] + x, r["y"] + y)
    page.locator(".bim-plan-ask input").fill("3000")
    page.keyboard.press("Enter")
    until(lambda: plan.item(middle)["a"][0] == pytest.approx(3200), 8, what="the typed length")
    page.keyboard.press("Control+z")
    until(lambda: plan.item(middle)["a"][0] == pytest.approx(left + 200), 8, what="undo")
    plan.shown()
    plan.pull((2000, 0), (3000, 100))
    until(lambda: plan.item(door)["a"][0] > 2300, 8, what="the door to slide")
    plan.shown()
    before = (plan.item(door).get("swing"), plan.item(door).get("side"))
    page.keyboard.press("Space")
    until(lambda: (plan.item(door).get("swing"), plan.item(door).get("side")) != before, 8, what="the flipped door")


def test_a_dimension_is_drawn_locked_and_holds_the_other_wall(plan, page):
    south, east, north, west = plan.walls()
    one, two = plan.batch([{"kind": "wall", "storey": "L0", "start": [x, 0], "end": [x, 6000], "thickness": 100} for x in (4000, 5600)])
    plan.tool("plandim")
    plan.tap(4050, 2000)
    plan.tap(5550, 2500)
    plan.tap(4800, 3300)
    until(lambda: plan.plan()["dims"], 8, what="the dimension")
    assert [round(p["value"]) for p in plan.plan()["dims"][0]["parts"]] == [1500]
    page.keyboard.press("Escape")
    plan.shown()
    p = plan.plan()["dims"][0]["parts"][0]["p"]
    plan.tap(*p)
    page.locator(".bim-plan-ask button", has_text="Lock").click()
    until(lambda: plan.plan()["dims"][0]["locked"], 8, what="the lock")
    plan.shown()
    plan.pull((4000, 5000), (3500, 5000))
    until(lambda: plan.item(one)["a"][0] < 3700, 8, what="the first wall")
    assert plan.item(two)["a"][0] - plan.item(one)["a"][0] == pytest.approx(1600)


def test_a_click_on_the_face_of_a_wall_in_3d_puts_the_door_into_that_wall(plan, page):
    south, east, north, west = plan.walls()
    page.locator(".bim-look[data-look=model]").click()
    plan.settled()
    page.wait_for_timeout(500)
    seen = page.evaluate("""([ids]) => { const p = window.formcadP16, o = p.bim.sum?.origin ?? [0, 0, 0]; for (const [id, x, y] of ids) { const s = p.layer.screenOf([x - o[0], y - o[1], 2400 - o[2]]); if (p.layer.pickAt(s.x, s.y)?.guid === id) return [id, x, y]; } return null; }""", [[[south, 4500, -150], [east, 9150, 3000], [north, 4500, 6150], [west, -150, 3000]]])
    ident, x, y = seen
    plan.tool("door")
    plan.click(x, y, 2400)
    until(lambda: plan.rows("door"), 8, what="the door")
    door = plan.rows("door")[0]
    assert door["host"] == ident
    got = plan.item(door["id"])
    assert (got["a"][0] + got["b"][0]) / 2 == pytest.approx(min(max(x, 0), 9000), abs=60) and (got["a"][1] + got["b"][1]) / 2 == pytest.approx(min(max(y, 0), 6000), abs=60)


def test_a_typed_move_goes_square_to_a_joined_wall_and_along_the_axis_for_a_free_column(plan, page):
    south, east, *_ = plan.walls()
    column = plan.batch([{"kind": "column", "storey": "L0", "at": [3000, 3000]}])[0]
    for ident, start, aim, axis, was in ((east, (5000, 2000), (6000, 2200), 0, 9000), (column, (3000, 3000), (3200, 4000), 1, 3000)):
        plan.settled()
        plan.pick(ident)
        plan.tool("move")
        page.wait_for_timeout(250)
        plan.tap(*start)
        plan.to(*aim)
        page.keyboard.type("1000")
        page.keyboard.press("Enter")
        place = lambda: plan.item(ident).get("a") or plan.item(ident)["at"]  # noqa: B023, E731
        until(lambda: place()[axis] == pytest.approx(was + 1000, abs=0.01), 8, what="exactly one metre")  # noqa: B023
        assert plan.item(ident).get("at", [0, 0])[0] in (0, pytest.approx(3000))
        page.keyboard.press("Escape")
        plan.shown()


def test_a_steel_member_drawn_from_the_bar_has_the_profile_that_was_chosen(plan, page):
    page.locator(".bim-tab[data-area=steel]").click()
    page.get_by_role("button", name="Beam", exact=True).filter(visible=True).first.click()
    size = page.locator(".bim-opts input[list=bim-profiles]")
    size.wait_for(state="visible", timeout=8000)
    page.wait_for_function("() => document.querySelectorAll('#bim-profiles option').length > 50", timeout=8000)
    size.fill("ipe 200")
    size.press("Enter")
    plan.click(0, 0)
    plan.click(5000, 0)
    until(lambda: plan.rows("beam"), 8, what="the beam")
    ident = plan.rows("beam")[0]["id"]
    got = plan.api.post(plan.url("/bim/models/B/props"), {"ids": [ident]})["elements"][0]
    a, b = (plan.item(ident)[k] for k in "ab")
    length = ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5
    flanges_and_web = 2 * 100 * 8.5 + (200 - 2 * 8.5) * 5.6
    assert got["qtos"]["FormCAD_Volume"]["Volume_m3"] == pytest.approx(flanges_and_web * length / 1e9, rel=0.02)


def test_a_sheet_page_does_not_stay_over_the_next_drawing(plan, page, api):
    for area, page_of in (("review", ".bim-page"), ("sheets", ".bim-sheet"), ("takeoff", ".bim-page")):
        page.locator(".bim-tab[data-area=%s]" % area).click()
        page.locator(page_of).first.wait_for(state="visible", timeout=6000)
        other = api.post("/api/docs", {"name": "Next"})["id"]
        until(lambda: api.active() == other and not page.locator(".cv-stage.is-bim").count(), 10, what="the next drawing")
        for cover in (".bim-page", ".bim-sheet", ".bim-plan", ".bim-root"):
            assert not page.locator(cover).first.is_visible(), (area, cover)
        page.locator(".cv-tab", has_text="Plan").first.click()
        page.locator(".cv-stage.is-bim").wait_for(timeout=10000)


def test_two_fingers_zoom_the_plan_and_one_moves_it(plan, page):
    plan.walls()
    cdp = page.context.new_cdp_session(page)
    send = lambda kind, *pts: cdp.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": [{"x": x, "y": y, "id": i} for i, (x, y) in enumerate(pts)]})  # noqa: E731
    x, y = plan.at(4500, 3000)
    before = plan.at(9000, 3000)[0] - plan.at(0, 3000)[0]
    send("touchStart", (x - 40, y))
    send("touchStart", (x - 40, y), (x + 40, y))
    for d in (50, 60, 70, 80):
        send("touchMove", (x - d, y), (x + d, y))
    send("touchEnd")
    page.wait_for_timeout(100)
    assert plan.at(9000, 3000)[0] - plan.at(0, 3000)[0] == pytest.approx(before * 160 / 80, rel=0.3)
    was = plan.at(4500, 3000)
    send("touchStart", (x, y))
    for d in (20, 40, 60):
        send("touchMove", (x + d, y))
    send("touchEnd")
    page.wait_for_timeout(100)
    now = plan.at(4500, 3000)
    assert 25 < now[0] - was[0] < 70 and abs(now[1] - was[1]) < 2
