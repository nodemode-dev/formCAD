"""An edge or a face that is clicked while a feature form is open goes into the field that waits for it, and a second click takes it out."""
import os

from helpers import until
from test_direct_tools import AT, BOX, click, part, volume_is  # noqa: F401

FORM = ".pp.is-open"
ONE = (20, 0, 20)
TWO = (20, 30, 20)
TOP, FRONT = (20, 12, 20), (12, 0, 9)


def opened(page, cmd):
    page.evaluate("(c) => { window.formcadShell.commands.get(c).run(); }", cmd)
    page.locator(FORM).wait_for(timeout=8000)
    page.wait_for_timeout(200)


def chips(page, slot):
    return page.locator('%s [data-slot="%s"] .pp-chip' % (FORM, slot))


def holds(page, slot, n):
    until(lambda: chips(page, slot).count() == n, 8, what="%d in %s" % (n, slot))


def waits(page):
    return page.evaluate("() => [...document.querySelectorAll('.pp.is-open .pp-ref:not([hidden])')].filter((r) => r.querySelector('.pp-pick.is-on')).map((r) => r.dataset.slot)")


def lit(page, kind):
    return page.evaluate("(k) => window.formcadView3d.vp.sel[k].length", kind)


def picture(page, name):
    if os.environ.get("FORMCAD_SHOTS"):
        page.screenshot(path=os.path.join(os.environ["FORMCAD_SHOTS"], name + ".png"))


def closed(page):
    page.locator(FORM + " .pp-cancel").click()
    until(lambda: page.locator(FORM).count() == 0, 5, what="the closed form")


def test_edges_clicked_with_the_fillet_form_open_are_taken_shown_and_taken_out_again(page, api, part):
    level = page.evaluate("() => window.formcadView3d.vp.level")
    opened(page, "pt-fillet")
    assert waits(page) == ["edges", "faces"]
    click(page, *ONE)
    holds(page, "edges", 1)
    click(page, *ONE)
    holds(page, "edges", 0)
    assert lit(page, "edges") == 0
    click(page, *ONE)
    click(page, *TWO)
    holds(page, "edges", 2)
    page.wait_for_timeout(600)
    picture(page, "form-picks")
    page.locator(FORM + ' [data-slot="edges"] .pp-pick').click()
    page.keyboard.down("Shift")
    click(page, *TWO)
    page.keyboard.up("Shift")
    holds(page, "edges", 1)
    click(page, *TWO)
    holds(page, "edges", 2)
    chips(page, "edges").last.locator(".pp-chip-x").click()
    holds(page, "edges", 1)
    assert lit(page, "edges") == 1
    page.locator(FORM + " .pp-props input").first.fill("2")
    page.locator(FORM + " .pp-ok").click()
    volume_is(api, part, BOX - (4 - 3.141592653589793) * 40)
    until(lambda: page.evaluate("() => window.formcadView3d.vp.level") == level, 5, what="the pick filter as it was, once the answer is in the window")
    assert page.evaluate("() => window.formcadView3d.vp.onHit") is None


FORMS = [
    ("pt-chamfer", [(ONE, "edges", 1), (TOP, "faces", 1), (FRONT, "faces", 2)]),
    ("pt-shell", [(TOP, "faces", 1), (FRONT, "faces", 2), (TOP, "faces", 1)]),
    ("pt-draft", [(FRONT, "faces", 1)]),
    ("pt-thicken", [(TOP, "faces", 1)]),
    ("pt-delete-face", [(TOP, "faces", 1)]),
    ("pt-face-fillet", [(TOP, "first", 1), (FRONT, "second", 1), (TOP, "first", 0), (TOP, "first", 1)]),
    ("pt-full-round", [(TOP, "centre", 1), (FRONT, "sides", 1)]),
    ("pt-wrap", [(TOP, "face", 1), (FRONT, "face", 1), (FRONT, "face", 0)]),
    ("pt-thread", [(FRONT, "face", 1)]),
    ("sm-edge", [(ONE, "edges", 1), (TWO, "edges", 2)]),
    ("sm-miter", [(ONE, "edges", 1)]),
    ("sm-hem", [(ONE, "edges", 1)]),
    ("sm-jog", [(TOP, "face", 1)]),
    ("sm-sketched", [(TOP, "face", 1)]),
    ("sm-convert", [(TOP, "face", 1)]),
    ("pl-boss", [(TOP, "face", 1)]),
    ("pl-rib", [(TOP, "face", 1)]),
    ("pl-snap", [(TOP, "face", 1)]),
    ("pl-lip", [(TOP, "face", 1)]),
    ("pl-groove", [(TOP, "face", 1)]),
]


def test_every_form_that_takes_edges_or_faces_fills_the_field_that_waits(page, part):
    wrong = []
    for cmd, steps in FORMS:
        opened(page, cmd)
        for at, slot, n in steps:
            click(page, *at)
            try:
                holds(page, slot, n)
            except AssertionError as err:
                wrong.append((cmd, slot, n, str(err)[:80], waits(page)))
                break
        closed(page)
    assert wrong == []
    assert page.evaluate("() => window.formcadView3d.vp.onHit") is None


def test_a_face_picked_before_the_chamfer_form_opens_is_taken_and_the_button_sends_clicks_to_another_field(page, part):
    click(page, *TOP)
    page.wait_for_function("() => window.formcadView3d.vp.sel.faces.length === 1")
    opened(page, "pt-chamfer")
    holds(page, "faces", 1)
    page.locator(FORM + ' [data-slot="face"] .pp-pick').click()
    assert waits(page) == ["face"]
    click(page, *FRONT)
    holds(page, "face", 1)
    holds(page, "faces", 1)
    page.locator(FORM + ' [data-slot="face"] .pp-pick').click()
    assert waits(page) == ["edges", "faces"]
    page.evaluate("() => window.formcadView3d.vp.canvas.focus()")
    page.keyboard.press("Escape")
    assert lit(page, "faces") == 2


def test_an_opened_feature_gives_and_takes_edges_and_a_change_of_drawing_closes_the_form(page, api, part):
    opened(page, "pt-fillet")
    click(page, *ONE)
    holds(page, "edges", 1)
    page.locator(FORM + " .pp-props input").first.fill("2")
    page.locator(FORM + " .pp-ok").click()
    volume_is(api, part, BOX - (4 - 3.141592653589793) * 40)
    until(lambda: page.locator(FORM).count() == 0, 10, what="the closed form")
    page.evaluate("() => document.dispatchEvent(new CustomEvent('formcad:ui', { detail: { action: 'panel:reveal:features' } }))")
    page.locator('[data-panel="features"] .pt-name', has_text="Fillet1").dblclick()
    page.locator(FORM).wait_for(timeout=8000)
    holds(page, "edges", 1)
    page.wait_for_timeout(800)
    click(page, *TWO)
    holds(page, "edges", 2)
    page.locator(FORM + " .pp-ok").click()
    volume_is(api, part, BOX - 2 * (4 - 3.141592653589793) * 40)
    until(lambda: page.locator(FORM).count() == 0, 10, what="the closed form")
    opened(page, "pt-shell")
    page.evaluate("async () => { await window.formcadShell.docStore.create('part'); }")
    until(lambda: page.locator(FORM).count() == 0, 10, what="the form of the other drawing gone")


def test_a_field_that_appears_later_waits_from_then_on(page, part):
    opened(page, "pt-extrude")
    assert waits(page) == []
    row = page.locator(FORM + " .pp-props select").filter(has=page.locator('option[value="face"]')).first
    row.select_option("face")
    assert waits(page) == ["face1"]
    click(page, *TOP)
    holds(page, "face1", 1)
    row.select_option("blind")
    assert waits(page) == [] and page.evaluate("() => window.formcadView3d.vp.onHit") is None
