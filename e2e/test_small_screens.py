import json

import pytest
from conftest import open_app
from helpers import until
from review_set import write_set
from test_nothing_cut import CUT

BOX = """
(s) => { const e = [...document.querySelectorAll(s)].find((x) => { const r = x.getBoundingClientRect(); return r.width && r.height && getComputedStyle(x).visibility !== 'hidden'; });
  if (!e) return null; const r = e.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }
"""
HIT = "(s) => { const r = document.querySelector(s).getBoundingClientRect(), e = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); return !!e?.closest(s); }"
LINES = "(s) => { const e = document.querySelector(s), c = getComputedStyle(e); return Math.round((e.clientHeight - parseFloat(c.paddingTop) - parseFloat(c.paddingBottom)) / (parseFloat(c.lineHeight) || parseFloat(c.fontSize) * 1.35)); }"
SHEET = "() => { const r = document.querySelector('.rvw-view .bim-page-frame').getBoundingClientRect(), v = document.querySelector('.rvw-view').getBoundingClientRect(); return [r.width, r.height, v.width, v.height]; }"


@pytest.fixture(params=[(844, 390), (390, 844), (768, 1024), (1024, 768)], ids=lambda s: "%dx%d" % s)
def screen(browser, api, request):
    api.close_all()
    width, height = request.param
    context = browser.new_context(viewport={"width": width, "height": height}, has_touch=True, is_mobile=True, device_scale_factor=1)
    context.add_init_script("window.__FORMCAD_WINDOW_KEY = %s;" % json.dumps(api.window))
    page = context.new_page()
    errors = open_app(page)
    page.size = (width, height)
    yield page
    context.close()
    api.close_all()
    assert not errors, errors
    assert not page.failed, page.failed


def project(page, api, name):
    doc = api.post("/api/docs", {"template": "bim", "name": name})["id"]
    page.wait_for_function("(id) => window.formcadP16?.bim.docId === id && window.formcadP16.bim.loaded", arg=doc, timeout=20000)
    page.wait_for_timeout(500)
    return doc


def area(page, name):
    page.locator(".bim-tab[role=tab][data-area=%s]" % name).evaluate("(b) => b.click()")


def test_the_way_home_other_documents_and_every_step_fit_the_screen(screen, api, tmp_path):
    page, (width, height) = screen, screen.size
    first = page.evaluate("async () => (await window.formcadShell.docStore.create()).id")
    page.evaluate("async () => { await window.formcadShell.docStore.create('part'); await window.formcadShell.view3d().with3d(() => {}); }")
    page.wait_for_timeout(600)

    page.locator(".cv-tab").first.tap()
    until(lambda: page.evaluate("() => window.formcadShell.docStore.activeId") == first, what="the first document by its tab")
    home = page.evaluate(BOX, ".cv-brand")
    assert home and home[2] >= 36 and home[3] >= 32
    page.locator(".cv-brand").tap()
    page.wait_for_function("() => document.querySelector('.cv-home').getBoundingClientRect().width > 0 && getComputedStyle(document.querySelector('.cv-home')).visibility !== 'hidden'")
    page.locator(".cv-tab").nth(1).tap()
    page.wait_for_function("() => window.formcadView3d.on")
    menu = page.evaluate(BOX, ".cv-menubar")
    tabs = page.evaluate(BOX, ".cv-doc-tabs")
    assert menu[1] >= tabs[1] + tabs[3] or tabs[1] >= menu[1] + menu[3] or menu[0] >= tabs[0] + tabs[2] - 1

    page.evaluate("() => window.formcadShell.commands.run('dx-push')")
    page.wait_for_selector(".dx-strip.is-on")
    strip = page.evaluate(BOX, ".dx-strip.is-on")
    stage = page.evaluate(BOX, ".cv-stage")
    assert strip[3] <= stage[3] * 0.45 and strip[0] >= 0 and strip[0] + strip[2] <= stage[0] + stage[2]
    assert page.evaluate(LINES, ".dx-strip.is-on .dx-hint") <= 3
    assert page.evaluate(BOX, ".dx-bar")[3] >= 44 and page.evaluate(BOX, ".dx-bar")[2] >= 44

    project(page, api, "House")
    area(page, "model")
    page.wait_for_selector(".bim-start:not(.is-off)")
    assert page.evaluate(LINES, ".bim-start") <= 3
    wall = page.locator(".bim-modelbar .bim-tool[data-tool=wall]")
    if not wall.is_visible():
        every = page.locator(".bim-modelbar [data-a=all]")
        if not every.is_visible():
            page.locator(".bim-modelbar .row-more").tap()
            every = page.locator(".row-more-panel:visible [data-a=all]")
        every.tap()
        wall = page.locator(".bim-all").get_by_role("menuitem", name="Wall", exact=True)
    wall.tap()
    page.wait_for_function("() => document.querySelector('.bim-tool[data-tool=wall]').classList.contains('is-on')")
    assert page.evaluate(LINES, ".bim-start") <= 3

    assert page.evaluate(CUT, ".bim-modelbar, .bim-head, .bim-plan-bar") == []

    area(page, "site")
    page.wait_for_timeout(500)
    skip = page.locator(".tr-first-skip")
    if skip.is_visible():
        skip.scroll_into_view_if_needed()
        assert page.evaluate(HIT, ".tr-first-skip")


def test_a_drawing_under_review_gets_the_screen(screen, api, tmp_path):
    page, (width, height) = screen, screen.size
    doc = project(page, api, "Review")
    api.post("/api/docs/%s/review/sets" % doc, {"path": str(write_set(tmp_path / "set.pdf", 6, 12))})
    area(page, "review")
    page.wait_for_function("() => document.querySelector('.rvw-view .bim-page-frame')?.getBoundingClientRect().width > 20", timeout=15000)
    page.wait_for_timeout(500)
    wide, high, room, tall = page.evaluate(SHEET)
    assert wide >= room * 0.85 or high >= tall * 0.85
    assert page.evaluate(CUT, ".rvw-bar, .bim-head") == []
    phone = min(width, height) < 480
    if phone:
        assert room == width and wide * high >= 0.12 * width * height
    page.locator(".rvw-bar [aria-label='Thumbnails, bookmarks and search']").tap()
    if phone:
        page.wait_for_selector(".rvw-thumb")
        assert page.evaluate(SHEET)[2] == width
        page.locator(".rvw-thumb").nth(1).tap()
        page.wait_for_function("() => document.querySelector('.rvw-go').value === 'A-102' && document.querySelector('.rvw-side').classList.contains('is-gone')")
