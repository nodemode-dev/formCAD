import math

import pytest
from conftest import open_app
from helpers import until
from test_direct_modelling import SCREEN

WORLD = "(p) => { const c = window.formcadCanvas, r = document.querySelector('.cv-canvas-host').getBoundingClientRect(); const s = c.screenFromWorld(p[0], p[1]); return [s[0] + r.left, s[1] + r.top]; }"


class Hand:
    def __init__(self, page):
        self.page = page
        self.cdp = page.context.new_cdp_session(page)
        self.at = {}

    def send(self, kind):
        self.cdp.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": [{"x": x, "y": y, "id": i} for i, (x, y) in sorted(self.at.items())]})

    def down(self, x, y, finger=0):
        self.at[finger] = (x, y)
        self.send("touchStart")

    def move(self, *to, steps=8):
        start = dict(self.at)
        for k in range(1, steps + 1):
            for i, (x, y) in enumerate(to):
                sx, sy = start[i]
                self.at[i] = (sx + (x - sx) * k / steps, sy + (y - sy) * k / steps)
            self.send("touchMove")
            self.page.wait_for_timeout(16)

    def up(self):
        self.at = {}
        self.send("touchEnd")

    def tap(self, x, y):
        self.down(x, y)
        self.page.wait_for_timeout(30)
        self.up()
        self.page.wait_for_timeout(60)

    def drag(self, a, b):
        self.down(*a)
        self.page.wait_for_timeout(60)
        self.move(b)
        self.page.wait_for_timeout(60)
        self.up()

    def fingers(self, a, b, to_a, to_b):
        self.down(*a)
        self.down(*b, finger=1)
        self.page.wait_for_timeout(30)
        self.move(to_a, to_b)
        self.up()


def device(browser, api, width, height):
    api.close_all()
    ctx = browser.new_context(viewport={"width": width, "height": height}, has_touch=True, is_mobile=True, device_scale_factor=2)
    ctx.add_init_script("window.__FORMCAD_WINDOW_KEY = %r; window.__FORMCAD_TOKEN = %r;" % (api.window, api.token))
    pg = ctx.new_page()
    pg.errors = open_app(pg)
    pg.hand = Hand(pg)
    return ctx, pg


@pytest.fixture(scope="module")
def handset(browser, api):
    ctx, pg = device(browser, api, 412, 915)
    yield pg
    ctx.close()
    api.close_all()


@pytest.fixture()
def phone(handset, api):
    yield handset
    assert not handset.errors, handset.errors
    assert not handset.failed, handset.failed
    handset.evaluate("async () => { const v = window.formcadShell.view3d(); if (v.on) await v.leave(); }")


def drawing(page, api):
    made = page.evaluate("async () => { const d = await window.formcadShell.docStore.create(); return d ? d.id : document.querySelector('#toast-root').innerText; }")
    until(lambda: made == api.active(), what="the new drawing %s in front" % made)
    page.wait_for_timeout(700)
    page.evaluate("() => window.formcadCanvas.setView(0, 0, 100)")
    page.wait_for_timeout(100)
    return made


def view(page):
    return page.evaluate("() => ({ ...window.formcadCanvas.view })")


def solid(page, api):
    doc = page.evaluate("async () => { const d = await window.formcadShell.docStore.create('part'); await window.formcadShell.view3d().with3d(() => {}); return d.id; }")
    until(lambda: doc == api.active(), what="the new part in front")
    handle = api.post("/api/docs/%s/command" % doc, {"command": "box", "args": {"corner": [0, 0, 0], "size": [40, 30, 20]}})["result"]["handle"]
    page.wait_for_function("() => window.formcadView3d.vp.bodyViews.size === 1")
    page.evaluate("() => window.formcadView3d.vp.zoomExtents(false)")
    page.wait_for_timeout(200)
    return doc, handle


def volume(api, doc, handle):
    return api.get("/api/docs/%s/solids/%d/massprops" % (doc, handle))["volume"]


def test_a_phone_gets_the_whole_width_for_drawing_and_buttons_a_finger_can_hit(phone, api):
    drawing(phone, api)
    size = phone.evaluate("() => { const r = document.querySelector('.cv-canvas-host').getBoundingClientRect(); return [r.width, r.height, document.documentElement.scrollWidth]; }")
    assert size[0] == 412 and size[1] > 450 and size[2] == 412
    boxes = phone.evaluate("() => [...document.querySelectorAll('.tc-btn')].map((b) => { const r = b.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; })")
    assert len(boxes) == 8
    assert all(w >= 44 and h >= 44 and x >= 0 and x + w <= 412.5 and y + h <= 915 for x, y, w, h in boxes)
    phone.locator('[data-tc="panels"]').tap()
    phone.wait_for_timeout(300)
    dock = phone.locator(".cv-dock").bounding_box()
    assert dock["width"] == pytest.approx(412, abs=1) and dock["y"] + dock["height"] <= boxes[0][1] + 1
    assert phone.locator(".cv-dock").is_visible()
    phone.locator('[data-tc="panels"]').tap()
    phone.wait_for_timeout(300)
    assert not phone.locator(".cv-dock").is_visible()


def test_a_line_is_aimed_above_the_finger_and_ends_with_done(phone, api):
    drawing(phone, api)
    phone.locator(".cv-ts-tool:visible", has_text="Line").first.tap()
    until(lambda: api.state()["active"], what="the line command")
    phone.wait_for_timeout(200)
    a, b = phone.evaluate(WORLD, [-10, 10]), phone.evaluate(WORLD, [10, -20])
    phone.hand.tap(*a)
    until(lambda: api.state().get("base"), what="the first point")
    phone.hand.drag((b[0] - 60, b[1] + 80), (b[0], b[1] + 52))
    phone.wait_for_timeout(200)
    phone.locator('[data-tc="done"]').tap()
    until(lambda: not api.state()["active"], what="the end of the command")
    [line] = api.entities("line")
    assert line["start"][:2] == pytest.approx([-10, 10], abs=0.3)
    assert line["end"][:2] == pytest.approx([10, -20], abs=0.3)
    x, y = phone.evaluate(WORLD, [40, 40])
    x, y = 200, 400
    phone.hand.down(x, y)
    phone.hand.down(x + 60, y, finger=1)
    phone.wait_for_timeout(40)
    phone.hand.up()
    until(lambda: not api.entities("line"), what="undo with two fingers")


def test_one_finger_moves_the_sheet_and_two_fingers_zoom_where_they_are(phone, api):
    drawing(phone, api)
    before = view(phone)
    phone.hand.drag((120, 400), (220, 460))
    after = view(phone)
    assert after["cx"] - before["cx"] == pytest.approx(-100 / before["scale"], rel=0.02)
    assert after["cy"] - before["cy"] == pytest.approx(60 / before["scale"], rel=0.02)
    phone.evaluate("() => window.formcadCanvas.setView(0, 0, 100)")
    r = phone.evaluate("() => { const r = document.querySelector('.cv-canvas-host').getBoundingClientRect(); return [r.left, r.top]; }")
    under = phone.evaluate("(p) => window.formcadCanvas.worldFromScreen(p[0], p[1])", [200 - r[0], 400 - r[1]])
    phone.hand.fingers((170, 400), (230, 400), (110, 400), (290, 400))
    zoomed = view(phone)
    assert 100 / zoomed["height"] > 1.9
    still = phone.evaluate("(p) => window.formcadCanvas.worldFromScreen(p[0], p[1])", [200 - r[0], 400 - r[1]])
    assert still == pytest.approx(under, abs=1.0)
    assert api.entities() == []


def test_a_finger_near_a_line_takes_it_and_its_grip_can_be_dragged(phone, api):
    doc = drawing(phone, api)
    api.post("/api/docs/%s/command" % doc, {"command": "line", "args": {"points": [[-10, 0], [10, 0]]}})
    phone.wait_for_function("() => window.formcadCanvas.stats().items === 1")
    x, y = phone.evaluate(WORLD, [4, 0])
    phone.hand.tap(x, y + 11)
    until(lambda: len(api.get("/api/docs/%s/selection" % doc)["handles"]) == 1, what="the picked line")
    phone.wait_for_timeout(200)
    gx, gy = phone.evaluate(WORLD, [10, 0])
    tx, ty = phone.evaluate(WORLD, [15, 12])
    phone.hand.drag((gx + 9, gy + 9), (tx, ty))
    until(lambda: api.entities("line")[0]["end"][1] > 5, what="the moved end")
    [line] = api.entities("line")
    assert line["start"][:2] == pytest.approx([-10, 0])
    assert line["end"][:2] == pytest.approx([15, 12], abs=0.5)


def test_a_solid_is_turned_zoomed_and_its_face_is_picked_by_touch(phone, api):
    solid(phone, api)
    cam = "() => { const c = window.formcadView3d.vp.getCamera(); return [...c.position, ...c.target, c.height]; }"
    box = phone.locator(".v3-canvas").bounding_box()
    cx, cy = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    before = phone.evaluate(cam)
    phone.hand.drag((60, cy + 180), (160, cy + 180))
    turned = phone.evaluate(cam)
    a = math.atan2(before[1] - before[4], before[0] - before[3])
    b = math.atan2(turned[1] - turned[4], turned[0] - turned[3])
    assert abs(b - a) == pytest.approx(100 * 0.0075, abs=0.03)
    assert turned[2] == pytest.approx(before[2], abs=1e-6) and turned[6] == pytest.approx(before[6])
    phone.evaluate("() => window.formcadView3d.vp.zoomExtents(false)")
    ref = phone.evaluate(cam)[6]
    phone.hand.fingers((cx - 40, cy), (cx + 40, cy), (cx - 80, cy), (cx + 80, cy))
    assert ref / phone.evaluate(cam)[6] == pytest.approx(1.8, abs=0.25)
    phone.evaluate("() => window.formcadView3d.vp.zoomExtents(false)")
    phone.evaluate("() => { const vp = window.formcadView3d.vp; vp.rig.lookFrom([1, -1.4, 0.9], false); vp.zoomExtents(false); }")
    phone.hand.tap(*phone.evaluate(SCREEN, [20, 15, 20]))
    phone.wait_for_function("() => window.formcadView3d.vp.sel.faces.length === 1")
    x, y = phone.evaluate(SCREEN, [40, 0, 10])
    phone.hand.tap(x, y + 10)
    phone.wait_for_function("() => window.formcadView3d.vp.sel.edges.length === 1", timeout=5000)


def test_a_face_is_pulled_with_a_finger_and_with_a_typed_distance(phone, api):
    doc, handle = solid(phone, api)
    phone.evaluate("() => window.formcadShell.commands.run('dx-push')")
    phone.wait_for_function("() => window.formcadDirect.tools.current === 'push'")
    phone.wait_for_timeout(400)
    phone.hand.drag(phone.evaluate(SCREEN, [20, 15, 20]), phone.evaluate(SCREEN, [20, 15, 30]))
    until(lambda: volume(api, doc, handle) > 40 * 30 * 20 * 1.2, what="the pulled face")
    high = volume(api, doc, handle) / 1200
    assert high == pytest.approx(30, abs=2)
    phone.wait_for_timeout(500)
    phone.hand.tap(*phone.evaluate(SCREEN, [20, 15, high]))
    phone.locator(".dx-strip.is-on .dx-input").tap()
    phone.locator(".dx-strip.is-on .dx-input").fill("7.5")
    phone.locator('[data-tc="done"]').tap()
    until(lambda: volume(api, doc, handle) == pytest.approx(1200 * (high + 7.5), rel=1e-6), what="the typed distance")
    phone.wait_for_function("() => !window.formcadDirect.tools.busy")


def test_a_rectangle_becomes_a_solid_with_the_finger_alone(phone, api):
    made = phone.evaluate("async () => (await window.formcadShell.docStore.create('part')).id")
    phone.wait_for_function("(id) => window.formcadShell.docStore.activeId === id && window.formcadShell.view3d().on", arg=made)
    phone.evaluate("() => window.formcadShell.commands.run('dx-rect')")
    phone.wait_for_function("() => window.formcadDirect.tools.current === 'rect'")
    phone.wait_for_timeout(800)
    phone.evaluate("() => { const vp = window.formcadView3d.vp; vp.rig.lookFrom([1, -1.4, 0.9], false); vp.zoomExtents(false); }")
    phone.hand.drag(phone.evaluate(SCREEN, [-40, -30, 0]), phone.evaluate(SCREEN, [40, 30, 0]))
    phone.wait_for_function("() => window.formcadDirect.tools.current === 'push' && window.formcadDirect.store.state.drawings.length === 1")
    phone.wait_for_timeout(300)
    phone.hand.drag(phone.evaluate(SCREEN, [0, 0, 0]), phone.evaluate(SCREEN, [0, 0, 25]))
    doc = api.active()
    [body] = until(lambda: api.get("/api/docs/%s/solids" % doc)["bodies"], 15, what="the solid")
    assert volume(api, doc, body["handle"]) == pytest.approx(80 * 60 * 25, rel=0.15)


def test_a_tablet_keeps_its_panels_and_gets_the_touch_bar(browser, api):
    ctx, page = device(browser, api, 900, 1200)
    try:
        drawing(page, api)
        assert page.evaluate("() => document.documentElement.classList.contains('cv-form-tablet')")
        assert page.locator(".cv-dock").is_visible() and page.locator(".tc-bar").is_visible() and page.locator(".cv-status").is_visible()
        assert page.locator(".tc-bar").bounding_box()["y"] >= page.locator(".cv-status").bounding_box()["y"] + 20
        width = "() => document.querySelector('.cv-canvas-host').getBoundingClientRect().width"
        before = page.evaluate(width)
        page.locator('[data-tc="panels"]').tap()
        page.wait_for_function("(w) => document.querySelector('.cv-canvas-host').getBoundingClientRect().width > w + 200", arg=before)
        page.locator('[data-tc="panels"]').tap()
        page.wait_for_function("(w) => document.querySelector('.cv-canvas-host').getBoundingClientRect().width === w", arg=before)
        assert not page.errors
    finally:
        ctx.close()
        api.close_all()


def test_a_wide_window_with_a_mouse_looks_as_before(page):
    assert not page.locator(".tc-bar").is_visible()
    assert page.evaluate("() => !document.documentElement.matches('.cv-form-tablet, .cv-form-phone')")
