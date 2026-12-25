import re

import ezdxf

from helpers import choose, until


def _sheet(path):
    doc = ezdxf.new("R2018")
    doc.header["$MEASUREMENT"] = 1
    doc.layers.add("VP").dxf.plot = 0
    doc.modelspace().add_lwpolyline([(0, 0), (4000, 0), (4000, 2500), (0, 2500)], close=True)
    doc.modelspace().add_circle((3500, 2000), 300)
    lay = doc.paperspace()
    doc.layouts.rename(lay.name, "Plan")
    for k, v in dict(paper_width=297, paper_height=420, paper_size="ISO_A3_(297.00_x_420.00_MM)", plot_paper_units=1, plot_rotation=1, plot_type=5, plot_layout_flags=688, left_margin=6, bottom_margin=20,
                     right_margin=6, top_margin=20, current_style_sheet="Office.ctb", plot_configuration_file="Office plotter.pc3").items():
        lay.dxf.set(k, v)
    for n, c, size, view, h, layer in ((1, (190, 142.5), (440, 310), (190, 142.5), 310, "0"), (2, (190, 160), (300, 200), (2000, 1250), 4000, "VP")):
        lay.new_entity("VIEWPORT", {"id": n, "status": n, "center": c, "width": size[0], "height": size[1], "view_center_point": view, "view_height": h, "layer": layer,
                                    **({"view_twist_angle": 20} if n == 2 else {})})
    lay.add_lwpolyline([(0, 0), (380, 0), (380, 285), (0, 285)], close=True)
    lay.add_text("PLAN", height=10).set_placement((20, 20))
    doc.saveas(path)


def test_the_page_setup_of_a_foreign_sheet_is_shown_and_kept(page, api, tmp_path):
    path = tmp_path / "plan.dxf"
    _sheet(path)
    doc = api.post("/api/docs/open", {"path": str(path)})["id"]
    page.locator('.cv-lt-tab[data-tab="Plan"]').click()
    until(lambda: api.get("/api/docs/%s/layouts" % doc)["tab"] == "layout:Plan", 10, what="the sheet is shown")
    page.locator('.cv-lt-tab[data-tab="Plan"]').click(button="right")
    page.locator('.lm-pop-menu [data-m="pagesetup"]').click()
    dialog = page.locator(".cv-dialog", has=page.locator(".cv-dialog-title", has_text="Page Setup Manager"))
    dialog.wait_for(state="visible")
    area, style, device = (dialog.locator("select[aria-label='%s']" % name) for name in ("Plot area", "Plot style table", "Printer/plotter"))
    until(lambda: style.input_value() == "Office.ctb", 10, what="the style table of the file")
    assert (area.input_value(), device.input_value()) == ("layout", "Office plotter.pc3")
    choose(page, dialog.get_by_role("button", name="Plot area", exact=True), "Window")
    for label, value in (("First corner X", "0"), ("First corner Y", "0"), ("Opposite corner X", "380"), ("Opposite corner Y", "285")):
        dialog.get_by_label(label, exact=True).fill(value)
        dialog.get_by_label(label, exact=True).press("Tab")
    setup = lambda: api.get("/api/docs/%s/layouts/Plan/pagesetup" % doc)
    until(lambda: setup()["plot_area"] == "window" and setup()["window"] == [0, 0, 380, 285], 10, what="the window is saved")
    got = setup()
    assert (got["style_table"], got["device"], got["width"], got["height"]) == ("Office.ctb", "Office plotter.pc3", 420, 297)
    dialog.get_by_role("button", name="Close", exact=True).last.click()
    assert re.search("Plan", page.locator(".cv-lt-tab.is-on").inner_text())
    assert page.errors == []
