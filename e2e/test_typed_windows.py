import os
import time

from helpers import new_drawing, type_in, until

DCL = """panel : dialog { label = "Door size";
 : row {
 : boxed_column { label = "Leaf"; : edit_box { label = "&Width"; key = "wid"; edit_width = 8; value = "900"; }
  : popup_list { label = "Side"; key = "side"; list = "Inside\\nOutside"; } : toggle { label = "With frame"; key = "frame"; } }
 : boxed_radio_column { label = "Hand"; key = "hand"; : radio_button { label = "Left"; key = "left"; value = "1"; } : radio_button { label = "Right"; key = "right"; } } }
 : image { key = "pic"; width = 30; height = 4; }
 errtile; ok_cancel; }"""
LSP = """(defun c:doordlg (/ id w s h)
 (setq id (load_dialog "panel.dcl"))
 (new_dialog "panel" id)
 (start_image "pic") (fill_image 0 0 (dimx_tile "pic") (dimy_tile "pic") -15) (vector_image 5 5 150 50 1) (end_image)
 (action_tile "wid" "(set_tile \\"error\\" (if (< (atof $value) 600) \\"Too narrow\\" \\"\\"))")
 (action_tile "frame" "(mode_tile \\"side\\" (if (= $value \\"1\\") 1 0))")
 (action_tile "accept" "(setq w (atof (get_tile \\"wid\\")) h (get_tile \\"hand\\")) (done_dialog 1)")
 (if (= 1 (start_dialog)) (command "_.RECTANG" '(0 0) (list w (if (= h "right") 80 40))))
 (princ))"""


def _routine(page, api, data_dir):
    base = data_dir / "support"
    os.makedirs(base, exist_ok=True)
    (base / "panel.dcl").write_text(DCL)
    (base / "panel.lsp").write_text(LSP)
    new_drawing(page, api)
    type_in(page, '(load "panel")')


def test_typed_names_open_their_windows(page, api):
    new_drawing(page, api)
    type_in(page, "OP")
    page.locator(".cv-prefs-nav").first.wait_for(state="visible", timeout=5000)
    page.keyboard.press("Escape")
    page.locator(".cv-prefs-nav").first.wait_for(state="hidden", timeout=5000)
    type_in(page, "HELP LINE")
    until(lambda: any("LINE:" in x for x in api.state()["history"]), what="the help text")


def test_a_dialog_of_a_routine_works_in_the_window(page, api, data_dir):
    _routine(page, api, data_dir)
    type_in(page, "DOORDLG")
    box = page.locator(".rd-scrim .cv-dialog")
    box.wait_for(state="visible", timeout=5000)
    width = box.get_by_label("Width")
    assert width.input_value() == "900"
    width.fill("500")
    width.press("Tab")
    box.get_by_text("Too narrow").wait_for(timeout=5000)
    box.get_by_label("With frame").check()
    until(lambda: box.get_by_role("button", name="Side").is_disabled(), what="the list to be greyed")
    box.get_by_label("Right").check()
    width.fill("750")
    box.get_by_role("button", name="OK").click()
    box.wait_for(state="hidden", timeout=5000)
    until(lambda: not api.state()["active"], what="the routine to end")
    ents = [e for e in api.snapshot()["entities"] if e["kind"] == "lwpolyline"]
    pts = [v["p"] for v in ents[0]["vertices"]]
    assert max(p[0] for p in pts) == 750 and max(p[1] for p in pts) == 80
    type_in(page, "DOORDLG")
    box.wait_for(state="visible", timeout=5000)
    page.keyboard.press("Escape")
    box.wait_for(state="hidden", timeout=5000)
    until(lambda: not api.state()["active"], what="the routine to stop")
    time.sleep(0.1)
    assert len([e for e in api.snapshot()["entities"] if e["kind"] == "lwpolyline"]) == 1


def test_a_late_answer_does_not_take_back_what_was_typed_after_it(page, api, data_dir):
    _routine(page, api, data_dir)
    type_in(page, "DOORDLG")
    box = page.locator(".rd-scrim .cv-dialog")
    box.wait_for(state="visible", timeout=5000)
    page.evaluate("""() => { const real = window.fetch; window.fetch = async (u, o) => { const r = await real(u, o); if (o && o.method === 'POST') await new Promise((ok) => setTimeout(ok, 400)); return r; }; }""")
    width = box.get_by_label("Width")
    width.fill("500")
    box.get_by_label("With frame").check()
    width.fill("750")
    page.wait_for_timeout(1000)
    assert width.input_value() == "750"
    box.get_by_role("button", name="OK").click()
    box.wait_for(state="hidden", timeout=8000)
    until(lambda: not api.state()["active"], what="the routine to end")
    ents = [e for e in api.snapshot()["entities"] if e["kind"] == "lwpolyline"]
    assert max(v["p"][0] for v in ents[0]["vertices"]) == 750
