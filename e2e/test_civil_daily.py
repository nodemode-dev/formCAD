import os
import shutil

import pytest

from helpers import choose, path_dialog, until

FT = 0.3048
SHOTS = os.environ.get("FORMCAD_SHOTS")


@pytest.fixture()
def civil(page, api):
    doc = api.post("/api/docs", {"template": "bim", "name": "Civil"})["id"]
    page.reload()
    page.wait_for_selector(".bim-tab[data-area=site]", timeout=60000)
    page.locator(".bim-tab[role=tab][data-area=site]").click()
    page.locator(".site-tabs").wait_for(state="visible", timeout=15000)
    return doc


def tab(page, name):
    page.locator(".site-tabs .bim-tab", has_text=name).click()


def opened(page, title):
    s = page.locator(".site-sec", has=page.locator("[role=button]", has_text=title)).first
    if "is-folded" in (s.get_attribute("class") or ""):
        s.locator("[role=button]").first.click()
    return s


def shot(page, name):
    if SHOTS:
        page.screenshot(path="%s/%s.png" % (SHOTS, name))


def test_a_survey_in_feet_is_imported_measured_and_read_by_a_click(page, api, civil, data_dir):
    path = data_dir / "survey_feet.csv"
    path.write_text("\n".join("%d,%d,%d,%.2f,GS" % (n, y, x, 100 + x * 0.05) for n, (x, y) in enumerate(((x, y) for x in range(0, 401, 100) for y in range(0, 401, 100)), 1)))
    s = opened(page, "Survey points")
    choose(page, s.get_by_role("button", name="Unit of the file"), "International feet")
    s.get_by_role("button", name="Import survey points...").click()
    d = path_dialog(page)
    d.get_by_label("File path").fill(str(path))
    d.get_by_role("button", name="Import").click()
    site = until(lambda: (lambda v: v if v["surfaces"] else None)(api.get("/api/docs/%s/site" % civil)), 20, what="the surface")
    assert abs(site["surfaces"][0]["z"][1] / 1000 - 120 * FT) < 0.001
    until(lambda: "International feet" in s.inner_text() and "Number, north, east" in s.inner_text(), what="the report")
    api.post("/api/docs/%s/site/surfaces" % civil, {"name": "Level", "points": [[x * 1000, y * 1000, 110 * FT * 1000] for x in (0, 400 * FT) for y in (0, 400 * FT)]})
    s = opened(page, "Volumes, slopes and spot levels")
    until(lambda: "Level" in s.get_by_role("button", name="Ground after").inner_text(), what="both surfaces to pick")
    s.get_by_role("button", name="Cut and fill between them").click()
    wedge = 0.5 * (200 * FT) * (10 * FT) * (400 * FT)
    until(lambda: "Cut {0:,.1f} m³ · Fill {0:,.1f} m³".format(wedge) in s.inner_text(), what="the volumes")
    s.get_by_role("button", name="Areas by slope and level").click()
    until(lambda: "Mean slope" in s.inner_text(), what="the areas")
    page.wait_for_timeout(600)
    s.get_by_role("button", name="Level at a place").click()
    page.mouse.click(576, 460)
    until(lambda: "m" in s.inner_text() and s.locator(".site-grid").first.locator("tbody tr").count() == 1, what="the level")
    shot(page, "ground")


def test_a_deed_is_typed_checked_and_written_out_again(page, api, civil):
    tab(page, "Land")
    s = opened(page, "Deeds: bearings and distances")
    s.get_by_role("textbox", name="Courses").fill("N 0 E 100.00\nN 90 E 50.00\ncurve right 50 78.54\nS 0 E 50.00\nS 90 W 100.00")
    s.get_by_role("button", name="Check the closure").click()
    until(lambda: "Misses by 0.0" in s.inner_text(), what="the closure")
    s.get_by_role("button", name="Make the parcel").click()
    lot = until(lambda: api.get("/api/docs/%s/site" % civil)["parcels"], 10, what="the parcel")[0]
    assert abs(lot["area_m2"] - (10000 - 2500 + 3.14159265 * 625)) < 0.05
    until(lambda: "Lot 1" in s.get_by_role("button", name="Parcel to describe").inner_text(), what="the parcel picked")
    s.get_by_role("button", name="Write the description").click()
    text = until(lambda: s.get_by_label("Description", exact=True).input_value(), what="the description")
    assert "along a curve to the right with a radius of 50.00 metres" in text and "to the point of beginning." in text
    shot(page, "deed")


def test_pipes_as_laid_are_checked_from_the_panel_without_changing_them(page, api, civil):
    call = lambda k, v: api.post("/api/docs/%s/site/%s" % (civil, k), v)["result"]
    a, b = (call("structures", {"at": [x * 1000, 0], "rim": z * 1000, "invert": (z - 2) * 1000, "name": n})["id"] for x, z, n in ((0, 101, "MH1"), (100, 100, "MH2")))
    call("pipes", {"from": a, "to": b, "diameter": 300, "invert_out": 99000, "invert_in": 98000})
    page.reload()
    page.wait_for_selector(".bim-tab[data-area=site]", timeout=60000)
    page.locator(".bim-tab[role=tab][data-area=site]").click()
    tab(page, "Water")
    s = opened(page, "Catchments, inlets and pipes")
    choose(page, s.get_by_role("button", name="Structure", exact=True), "MH1")
    s.get_by_label("Catchment (ha)").fill("0")
    s.get_by_label("Steady flow, such as sewage (l/s)").fill("48.35")
    s.get_by_role("button", name="Save for this structure").click()
    until(lambda: next(x for x in api.get("/api/docs/%s/site" % civil)["structures"] if x["id"] == a).get("catchment"), what="the flow saved")
    s.get_by_role("button", name="Check the pipes as laid").click()
    grid = s.locator(".site-grid").last
    until(lambda: grid.locator("tbody tr").count() == 1, what="the pipe")
    row = [i.input_value() for i in grid.locator("tbody input").all()]
    assert abs(float(row[1]) - 50) < 0.2 and row[2:5] == ["1", "99.00", "98.00"]
    assert api.get("/api/docs/%s/site" % civil)["pipes"][0]["diameter"] == 300
    grid.scroll_into_view_if_needed()
    shot(page, "pipes")


def test_a_point_cloud_that_is_not_on_this_computer_is_named_and_read_again(page, api, civil, data_dir):
    path = data_dir / "scan.xyz"
    path.write_text("\n".join("%d.5 %d.5 %.2f" % (x, y, 5 + x / 10) for x in range(40) for y in range(30)))
    cloud = api.post("/api/docs/%s/site/clouds" % civil, {"path": str(path)})["result"]
    shutil.rmtree(data_dir / "clouds" / "kept" / cloud["store"])
    page.reload()
    page.wait_for_selector(".bim-tab[data-area=site]", timeout=60000)
    page.locator(".bim-tab[role=tab][data-area=site]").click()
    panel = page.locator(".site-panel")
    until(lambda: "not on this computer: scan" in panel.inner_text(), what="the missing cloud")
    shot(page, "cloud")
    panel.get_by_role("button", name="Find the points...").click()
    until(lambda: not api.get("/api/docs/%s/site" % civil)["clouds"][0]["missing"], 20, what="the points")
    until(lambda: "not on this computer" not in panel.inner_text(), what="the note gone")
