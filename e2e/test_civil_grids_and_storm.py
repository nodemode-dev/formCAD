import io
import math
import os

import pytest
from PIL import Image

from helpers import choose, path_dialog, until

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


def test_a_state_grid_is_found_by_words_and_a_deed_closes_while_it_is_typed(page, api, civil):
    tab(page, "Map")
    s = opened(page, "Place on the map")
    s.get_by_label("Search map grids").fill("texas south central 2278")
    until(lambda: "Texas South Central" in s.get_by_role("button", name="Map grid").inner_text(), what="the grid")
    s.get_by_label("or its latitude, longitude").fill("29.76, -95.37")
    page.wait_for_timeout(500)
    s.get_by_role("button", name="Set the place").click()
    geo = until(lambda: api.get("/api/docs/%s/site" % civil)["geo"] or None, what="the place")
    assert geo["crs"]["code"] == "EPSG:2278" and geo["notes"] == []
    assert [round(v, 5) for v in geo["lonlat"]] == [-95.37, 29.76]
    until(lambda: "29.76" in s.inner_text(), what="the place in the panel")
    shot(page, "grid")
    tab(page, "Land")
    s = opened(page, "Deeds: bearings and distances")
    s.locator("textarea").first.fill("N 0 E 100\nN 90 E 80\nS 0 E 100")
    until(lambda: "Misses by 80 m" in s.inner_text() and "Back to the start" in s.inner_text(), what="the open deed")
    s.locator("textarea").first.fill("N 0 E 100\nN 90 E 80\nS 0 E 100\nS 90 W 80")
    until(lambda: "It closes exactly." in s.inner_text() and "8,000 m²" in s.inner_text(), what="the closed deed")
    shot(page, "deed")


def test_a_named_cross_section_makes_a_road_with_volumes_by_station(page, api, civil, data_dir):
    api.post("/api/docs/%s/site/surfaces" % civil, {"name": "Ground", "points": [[x * 1000, y * 1000, 0] for x in (-100, 300) for y in (-200, 200)] + [[0, 0, 0]]})
    api.post("/api/docs/%s/site/do/alignment_save" % civil, {"name": "Main", "corners": [{"x": 0, "y": 0}, {"x": 200000, "y": 0}], "profile": [[0, 3000], [200000, 3000]]})
    tab(page, "Roads")
    s = opened(page, "Road along an alignment")
    until(lambda: "Main" in s.get_by_role("button", name="Alignment", exact=True).inner_text(), what="the alignment")
    choose(page, s.get_by_role("button", name="Cross section", exact=True), "Divided highway, two lanes each way")
    until(lambda: s.locator(".site-grid tbody tr").count() >= 6, what="the parts")
    s.get_by_role("button", name="Make road").click()
    c = until(lambda: api.get("/api/docs/%s/site" % civil)["corridors"] or None, 20, what="the road")[0]
    assert c["volumes"]["fill_m3"] > 200 * 3 * 24
    until(lambda: "0+000.000" in s.inner_text(), 20, what="the section of the new road in the window")
    s.get_by_role("button", name="Save the volumes by station...").click()
    d = path_dialog(page)
    d.get_by_label("File path").fill(str(data_dir / "volumes.csv"))
    d.get_by_role("button", name="Save").click()
    until(lambda: (data_dir / "volumes.csv").exists(), what="the table")
    last = (data_dir / "volumes.csv").read_text(encoding="utf-8-sig").splitlines()[-1].split(",")
    assert abs(float(last[4]) - c["volumes"]["fill_m3"]) < 0.2
    shot(page, "road")


def test_fire_flow_and_a_storm_are_read_in_the_window(page, api, civil):
    op = lambda call, **v: api.post("/api/docs/%s/site/do/%s" % (civil, call), v)["result"]
    a = op("water_node", kind="reservoir", at=[0, 0], z=0, head_m=60)["id"]
    b = op("water_node", kind="junction", at=[500000, 0], z=0, demand_l_s=0, name="Hydrant 1")["id"]
    op("water_link", kind="pipe", **{"from": a, "to": b}, diameter=200, length_m=500, rough=130)
    ids = [api.post("/api/docs/%s/site/structures" % civil, {"at": [i * 100000, 0], "rim": 10000, "invert": 8000 - i * 1000, "name": "MH%d" % i})["result"]["id"] for i in (0, 1)]
    api.post("/api/docs/%s/site/pipes" % civil, {"from": ids[0], "to": ids[1], "diameter": 450})
    op("catchment", structure=ids[0], area_ha=2, c=0.6, tc_min=10)
    tab(page, "Water")
    s = opened(page, "Fire flow")
    s.get_by_role("button", name="Work out the fire flow").click()
    by_hand = 1000 * (46 * 130 ** 1.852 * 0.2 ** 4.871 / (10.6744 * 500)) ** (1 / 1.852)
    until(lambda: "Every junction gives" in s.inner_text(), what="the fire flow")
    shown = float(s.locator(".site-grid input[data-k=q]").first.input_value())
    assert math.isclose(shown, by_hand, rel_tol=2e-3)
    shot(page, "fire")
    s = opened(page, "Storm through the pipes and ponds")
    s.get_by_role("button", name="Follow the storm").click()
    until(lambda: "MH1: peak" in s.inner_text(), what="the outfall")
    shot(page, "storm")


def test_the_station_table_follows_a_profile_changed_elsewhere_and_one_part_is_open(page, api, civil, data_dir):
    save = lambda **v: api.post("/api/docs/%s/site/do/alignment_save" % civil, v)["result"]
    road = save(name="Main", corners=[{"x": 0, "y": 0}, {"x": 100000, "y": 0}], profile=[[0, 3000], [100000, 3000]])["id"]
    tab(page, "Roads")
    s = opened(page, "Alignments")
    until(lambda: page.locator(".site-sec:not(.is-gone):not(.is-folded)").count() == 1, what="one open part")
    until(lambda: s.locator("select option", has_text="Main").count() == 1 or "New alignment" in s.inner_text(), what="the road to pick")
    choose(page, s.get_by_role("button", name="Alignment", exact=True), "%s Main" % road)
    last = s.locator(".bim-table tbody tr").last
    until(lambda: "3.000" in last.inner_text(), what="the first level")
    save(id=road, profile=[[0, 3000], [100000, 8000]])
    until(lambda: "8.000" in last.inner_text(), what="the new level")
    assert "100000, 8000" in s.locator("textarea").last.input_value()


@pytest.mark.parametrize("look", ["dark", "light"])
def test_survey_labels_stand_out_on_the_ground(page, api, civil, look):
    api.post("/api/docs/%s/site/surfaces" % civil, {"name": "Ground", "points": [[x * 1000, y * 1000, x * 40] for x in range(-40, 41, 20) for y in range(-40, 41, 20)]})
    api.post("/api/docs/%s/site/points" % civil, {"points": [[x * 1000, y * 1000, x * 40] for x in range(-30, 31, 20) for y in range(-30, 31, 20)]})
    if look == "light":
        page.locator("button[aria-label*='heme'], button[title*='heme'], button[aria-label*='ight'], button[title*='ight']").first.click()
    page.wait_for_timeout(800)
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Zoom to Fit").first.click()
    page.wait_for_timeout(1200)
    shot(page, "labels-" + look)
    ground = Image.open(io.BytesIO(page.screenshot())).convert("L").crop((420, 440, 760, 560))
    seen = ground.histogram()
    assert sum(seen[225:]) > 40 and sum(seen[:45]) > 40, "a light letter with a dark edge, or the other way round, on every ground"
