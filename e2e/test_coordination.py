import importlib.util
import os
from pathlib import Path

import pytest

from helpers import until

spec = importlib.util.spec_from_file_location("ifc_files", Path(__file__).resolve().parents[1] / "backend" / "tests" / "building" / "ifc_files.py")
ifc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ifc)

FLOORS = (("Ground", 0), ("First", 3000))
WALL = {"cls": "IfcWall", "name": "Wall", "at": (0, 0, 0), "size": (10000, 200, 3000)}
PIPES = [{"cls": "IfcPipeSegment", "name": "Pipe %d" % i, "at": (1000 + 2500 * i, 1200, 500 + 200 * i), "size": (110, 110, 1500), "round": True} for i in range(3)]
BEAM = {"cls": "IfcBeam", "name": "Beam", "at": (4000, 100, 2000), "size": (200, 3000, 300)}
SLAB = {"cls": "IfcSlab", "name": "Slab", "at": (0, 0, 800), "size": (10000, 4000, 250)}


def shown(page, name):
    if os.environ.get("FORMCAD_SHOTS"):
        page.screenshot(path=os.path.join(os.environ["FORMCAD_SHOTS"], name + ".png"))


def part(page, title):
    return page.locator("[data-panel=bimcoord] .u8-sec").filter(has=page.locator(".u8-sec-title", has_text=title)).first


@pytest.fixture()
def project(page, api, tmp_path):
    if not api.get("/api/bim/worker")["available"]:
        pytest.skip("the bim worker is not installed")
    page.evaluate("""() => localStorage.setItem('formCAD.p14b.folds', JSON.stringify({'Clash check': true, 'Clash sets': true, 'Compare versions': true, 'Model checks': false, 'Linked files': false, 'BCF topics': true}))""")
    page.reload()
    page.wait_for_selector(".cv-app")
    old = ifc.write(tmp_path / "building.ifc", [WALL, SLAB, BEAM], storeys=FLOORS)
    pipes = ifc.write(tmp_path / "pipes.ifc", PIPES, unit="m")
    doc = api.post("/api/docs", {"template": "bim", "name": "Together"})["id"]
    base = "/api/docs/%s/bim/" % doc
    ids = [api.post(base + "models", {"path": str(p)})["result"]["model"]["id"] for p in (old, pipes)]
    page.wait_for_selector(".bim-tab[data-area=coordinate]", timeout=15000)
    page.locator(".bim-tab[role=tab][data-area=coordinate]").click()
    head = page.locator("[data-panel=bimcoord] > .cv-group-head")
    head.wait_for(state="visible", timeout=10000)
    if head.get_attribute("aria-expanded") != "true":
        head.click()
    head.scroll_into_view_if_needed()
    return base, ids, tmp_path


def test_clashes_are_found_shown_and_kept_as_a_set(page, api, project):
    base, (one, two), folder = project
    clash = part(page, "Clash check")
    field = lambda name: clash.locator(".cv-field").filter(has_text=name).locator("select, input").first
    field("Model A").select_option(one)
    field("Model B").select_option(two)
    until(lambda: "IfcSlab" in field("Only these in A").inner_html(), 15, what="the categories of the model")
    clash.get_by_role("button", name="Run clash check").click()
    until(lambda: clash.locator(".bim-clashes .bim-row").count() == 3, 20, what="three pipes through the slab")
    row = clash.locator(".bim-clashes .bim-row").first
    assert "Slab Slab" in row.inner_text() and any("Overlap %d mm" % d in row.inner_text() for d in (109, 110))
    row.click()
    until(lambda: "2 picked" in page.locator(".bim-stat").inner_text(), 8, what="both elements picked")
    page.wait_for_timeout(700)
    shown(page, "clash")
    sets = part(page, "Clash sets")
    sets.locator(".cv-field").filter(has_text="Group by").locator("select").select_option("storey")
    sets.get_by_role("button", name="Save as a clash set").click()
    until(lambda: api.get(base + "clash/sets")["sets"], 8, what="the set")
    sets.get_by_role("button", name="Run this set").click()
    until(lambda: sets.locator(".bim-clashes .bim-row:not(.coord-head)").count() == 3, 20, what="the clashes of the set")
    assert sets.locator(".coord-head").first.inner_text().split() == ["Ground", "3"]
    sets.locator(".bim-clashes .bim-row:not(.coord-head) select").first.select_option("Approved")
    sid = api.get(base + "clash/sets")["sets"][0]["id"]
    until(lambda: sum(i["status"] == "Approved" for i in api.get(base + "clash/sets/%s/items" % sid)["items"]) == 1, 8, what="the approved clash")
    shown(page, "set")


def test_a_newer_file_is_compared_in_words(page, api, project):
    base, (one, _two), folder = project
    new = ifc.write(folder / "newer.ifc", [WALL, {**SLAB, "size": (10000, 4000, 300)}, {**BEAM, "at": (4500, 100, 2000)}, {**BEAM, "name": "Added", "at": (8000, 100, 2000)}], storeys=FLOORS)
    api.post(base + "compare", {"model": one, "path": str(new)})
    rows = part(page, "Compare versions").locator(".bim-clashes .bim-row")
    until(lambda: rows.count() == 3, 15, what="the changed elements")
    text = " ".join(rows.all_inner_texts())
    assert "moved 500 mm (+500 in x)" in text and "size 10000 x 4000 x 300 mm, was 10000 x 4000 x 250 mm" in text and "Added" in text
    rows.filter(has_text="moved 500 mm").click()
    until(lambda: "IfcBeam" in page.locator(".bim-stat").inner_text(), 8, what="the moved beam picked")
    rows.first.scroll_into_view_if_needed()
    page.wait_for_timeout(600)
    shown(page, "compare")
