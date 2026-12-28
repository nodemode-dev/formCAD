import re
import zipfile

import pypdf

from helpers import new_drawing, type_in, until


def _dialog(page, title):
    return page.locator(".cv-scrim:not([hidden]) .cv-dialog", has=page.locator(".cv-dialog-title", has_text=re.compile("^%s$" % re.escape(title))))


def _drawing(page, api, path):
    doc = new_drawing(page, api)
    api.post("/api/docs/%s/command" % doc, {"command": "line", "args": {"inputs": ["0,0", "300,200", ""]}})
    for name in ("Ground", "Upper"):
        api.post("/api/docs/%s/layouts" % doc, {"action": "new", "name": name})
    api.post("/api/docs/%s/save" % doc, {"path": str(path)})
    return doc


def _name_file(page, path, button):
    ask = _dialog(page, button)
    ask.get_by_label("File path").fill(str(path))
    ask.get_by_label("File path").press("Enter")


def test_the_plot_window_shows_the_sheet_large_and_follows_a_change(page, api, tmp_path):
    _drawing(page, api, tmp_path / "house.fcad")
    type_in(page, "PLOT")
    dialog = _dialog(page, "Plot")
    dialog.wait_for(state="visible")
    img = dialog.locator(".op-sketch-box img")
    until(lambda: img.get_attribute("src"), 15, what="the first picture of the sheet")
    before, box = img.get_attribute("src"), dialog.locator(".op-sketch-slot").bounding_box()
    assert box["width"] > 350 and box["height"] > 300
    dialog.get_by_text("Portrait", exact=True).click()
    until(lambda: img.get_attribute("src") != before, 15, what="the picture follows the orientation")
    assert dialog.locator(".op-sketch-slot").bounding_box() == box
    dialog.locator(".op-sketch-slot").click()
    big = _dialog(page, "Plot Preview")
    until(lambda: big.locator("img").get_attribute("src"), 15, what="the preview")
    frame = big.locator(".op-prev-frame").bounding_box()
    page.mouse.move(frame["x"] + frame["width"] / 2, frame["y"] + frame["height"] / 2)
    page.mouse.wheel(0, -900)
    until(lambda: big.locator("img").evaluate("i => i.naturalWidth > 3000 || i.naturalHeight > 3000"), 20, what="a finer picture for a close look")
    assert "scale(" in big.locator("img").get_attribute("style")
    big.get_by_role("button", name="Close", exact=True).last.click()
    dialog.wait_for(state="visible")
    assert page.errors == []


def test_a_ctb_file_is_saved_from_the_window_and_loaded_again(page, api, tmp_path):
    doc = _drawing(page, api, tmp_path / "house.fcad")
    type_in(page, "STYLESMANAGER")
    dialog = _dialog(page, "Plot Style Manager")
    dialog.wait_for(state="visible")
    until(lambda: dialog.locator(".op-row").count() > 100, 10, what="the styles")
    dialog.get_by_role("button", name="Save as File...", exact=True).click()
    path = tmp_path / "Office.ctb"
    _name_file(page, path, "Save Plot Style Table")
    until(path.exists, 10, what="the file")
    assert path.read_bytes().startswith(b"PIAFILEVERSION_2.0,CTBVER1")
    dialog.get_by_role("button", name="Load File...", exact=True).click()
    _name_file(page, path, "Load Plot Style Table")
    until(lambda: dialog.locator(".op-ps-pick select").input_value() == "Office.ctb", 10, what="the table is picked")
    assert any(t["name"] == "Office.ctb" and t["stored"] for t in api.get("/api/docs/%s/plot/styles" % doc)["tables"])
    assert page.errors == []


def test_sheets_are_put_in_order_and_published_and_the_drawing_is_packed(page, api, tmp_path):
    _drawing(page, api, tmp_path / "house.fcad")
    type_in(page, "PUBLISH")
    dialog = _dialog(page, "Batch Publish")
    dialog.wait_for(state="visible")
    rows = dialog.locator(".op-pub-drag .cv-list-name")
    names = rows.all_inner_texts()
    dialog.get_by_role("button", name="Move up: Upper").click()
    assert rows.all_inner_texts().index("Upper") == names.index("Upper") - 1
    dialog.get_by_text("One file for each sheet").click()
    dialog.get_by_role("button", name="Publish...", exact=True).click()
    _name_file(page, tmp_path / "Set.pdf", "Publish")
    until(lambda: (tmp_path / "Set-Upper.pdf").exists() and (tmp_path / "Set-Ground.pdf").exists(), 20, what="a file for each sheet")
    assert len(pypdf.PdfReader(tmp_path / "Set-Upper.pdf").pages) == 1
    until(lambda: not dialog.is_visible(), 10, what="the window closes")
    type_in(page, "ETRANSMIT")
    _name_file(page, tmp_path / "house.zip", "Package Drawing")
    until((tmp_path / "house.zip").exists, 10, what="the package")
    with zipfile.ZipFile(tmp_path / "house.zip") as z:
        assert "house.fcad" in z.namelist()
    assert re.search("Ground", page.locator(".cv-lt-tab", has_text="Ground").first.inner_text())
    assert page.errors == []
