import importlib.util
import math
import os
import re
from pathlib import Path

import pytest

from helpers import until

spec = importlib.util.spec_from_file_location("ifctext", Path(__file__).resolve().parents[1] / "backend" / "tests" / "support" / "ifctext.py")
ifctext = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ifctext)


def shown(page, name):
    if os.environ.get("FORMCAD_SHOTS"):
        page.screenshot(path=os.path.join(os.environ["FORMCAD_SHOTS"], name + ".png"))


def tower(path, turned):
    """Walls that are read at once and turned bodies that need the geometry kernel."""
    f = ifctext.Ifc()
    look = f.look(0.8, 0.4, 0.2)
    for i in range(24):
        f.wall("W%d" % i, [f.paint(f.push(f.rectangle(5000, 200, 2500), 3000), look)], f.at((0, 1500 * (i % 6), 3000 * (i // 6))))
    for i in range(turned):
        ring = f.add("IfcRevolvedAreaSolid", f.rectangle(100, 100, 300), f.axes((1000 * (i % 30), -2000 - 1000 * (i // 30), 0)), f.add("IfcAxis1Placement", f.point(0, 0, 0), f.way(0, 1, 0)), 2 * math.pi)
        f.element("IfcBuildingElementProxy", "ring %d" % i, [ring])
    return f.write(path)


def test_a_large_model_is_seen_at_once_and_its_reading_can_be_stopped_and_taken_up_again(page, api, tmp_path):
    if not api.get("/api/bim/worker")["available"]:
        pytest.skip("the bim worker is not installed")
    if api.get("/api/bim/worker").get("source") == "installed":
        pytest.skip("the installed worker reads a model in one go")
    doc = api.post("/api/docs", {"template": "bim", "name": "Tower"})["id"]
    base = "/api/docs/%s/bim/" % doc
    page.wait_for_selector(".bim-tab[data-area=coordinate]", timeout=15000)
    page.locator(".bim-tab[role=tab][data-area=coordinate]").click()
    made = api.post(base + "models", {"path": tower(tmp_path / "tower.ifc", 3000), "steps": True})["result"]
    assert made["reading"] == {"done": 24, "total": 3024}
    head = page.locator("[data-panel=bimmodels] > .cv-group-head")
    head.wait_for(state="visible", timeout=10000)
    if head.get_attribute("aria-expanded") != "true":
        head.click()
    row = page.locator("[data-panel=bimmodels] .bim-list > .bim-row").first
    state = lambda: [int(n) for n in re.findall(r"\d+", row.locator(".bim-meta").inner_text())] if " / " in row.locator(".bim-meta").inner_text() else None
    until(state, 20, what="how far the model is")
    stop = row.locator("[data-a=reading]")
    stop.click()
    until(lambda: stop.inner_text() == "Go on", 5, what="the offer to go on")
    page.wait_for_timeout(1500)
    held = state()
    assert held and 24 <= held[0] < held[1] == 3024
    shown(page, "large-held")
    page.wait_for_timeout(1500)
    assert state() == held, "nothing is read while it is stopped"
    stop.click()
    until(lambda: state() is None, 60, what="the whole model")
    assert not stop.is_visible()
    assert len(api.get(base + "models/%s/elements?steps=true" % made["model"]["id"])["elements"]) == 3024
    shown(page, "large-done")
