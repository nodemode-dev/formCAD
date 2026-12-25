import pytest

from helpers import new_drawing, path_dialog, until


@pytest.fixture()
def with_box(page, api):
    doc = new_drawing(page, api)
    made = api.post("/api/docs/%s/command" % doc, {"command": "box", "args": {"corner": [0, 0, 0], "size": [40, 30, 20]}})
    if made.get("error"):
        pytest.skip(made["error"])
    page.locator(".cv-tab.is-dirty").wait_for(timeout=5000)
    return doc


def _save_as(page, path) -> None:
    page.keyboard.press("Control+Shift+s")
    dialog = path_dialog(page)
    dialog.get_by_label("File path").fill(str(path))
    dialog.get_by_role("button", name="Save", exact=True).click()


def _question(page):
    dialog = page.locator(".cv-dialog", has=page.locator(".cv-dialog-title", has_text="Objects Left Out"))
    dialog.wait_for(state="visible", timeout=15000)
    return dialog


def test_saving_solids_to_dwg_asks_first_and_the_answer_decides_whether_closing_warns(page, api, with_box, tmp_path):
    dwg = tmp_path / "part.dwg"
    _save_as(page, dwg)
    dialog = _question(page)
    assert "Solids and surfaces: 1" in dialog.inner_text() and not dwg.exists()
    assert dialog.locator(".cv-dialog-foot button").all_inner_texts() == ["Save as .fcad", "Save anyway", "Cancel"]
    before = dialog.bounding_box()
    page.wait_for_timeout(300)
    assert dialog.bounding_box() == before
    dialog.get_by_role("button", name="Cancel").click()
    dialog.wait_for(state="hidden")
    assert not dwg.exists() and api.docs()[0]["dirty"]

    api.post("/api/docs/%s/interchange/saveas" % with_box, {"path": str(dwg)})
    assert api.docs()[0]["dirty"]
    page.wait_for_function("() => window.formcadShell.docStore.docs[0].path.endsWith('part.dwg')", timeout=5000)
    page.locator(".cv-tab .cv-tab-close").first.click()
    unsaved = path_dialog(page)
    assert unsaved.locator(".cv-dialog-title").inner_text() == "Unsaved Changes"
    unsaved.get_by_role("button", name="Cancel").click()
    unsaved.wait_for(state="hidden")

    page.keyboard.press("Control+s")
    _question(page).get_by_role("button", name="Save anyway").click()
    until(lambda: not api.docs()[0]["dirty"], 15, what="saved after agreeing")
    page.keyboard.press("Control+s")
    page.wait_for_timeout(1500)
    assert page.locator(".cv-scrim:not([hidden])").count() == 0
    page.locator(".cv-tab .cv-tab-close").first.click()
    until(lambda: api.docs() == [], 5, what="closed without a prompt")
    assert page.errors == []


def test_save_as_fcad_from_the_question_keeps_the_solid(page, api, with_box, tmp_path):
    _save_as(page, tmp_path / "part.dwg")
    _question(page).get_by_role("button", name="Save as .fcad").click()
    dialog = path_dialog(page)
    assert dialog.get_by_label("File path").input_value() == str(tmp_path / "part.fcad")
    dialog.get_by_role("button", name="Save", exact=True).click()
    until(lambda: (tmp_path / "part.fcad").is_file() and not api.docs()[0]["dirty"], 10, what="saved .fcad")
    assert not (tmp_path / "part.dwg").exists() and len(api.entities("solidbody")) == 1
