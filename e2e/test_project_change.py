"""A project that takes long to open does not stand under the picture of the one before it."""
import threading

from helpers import until

PARTS = "() => window.formcadP16.layer.parts.size"
INK = """() => { const c = document.querySelector('.bim-plan canvas'), g = c.getContext('2d'); let n = 0;
for (const [i, v] of g.getImageData(0, 0, c.width, c.height).data.entries()) if (i % 4 === 3 && v) n++; return n; }"""


def test_the_view_and_the_plan_are_empty_until_the_next_project_is_read(page, api):
    first = api.post("/api/docs", {"template": "bim", "name": "First"})["id"]
    page.wait_for_function("() => !!window.formcadP16?.bimStage?.layer && !!window.formcadP16.bim.building", timeout=20000)
    corners = [[-4000, -2500], [4000, -2500], [4000, 2500], [-4000, 2500]]
    api.post("/api/docs/%s/building/elements/batch" % first, {"elements": [{"kind": "wall", "storey": "L0", "start": a, "end": b, "thickness": 200, "height": 3000} for a, b in zip(corners, corners[1:] + corners[:1])]})
    until(lambda: page.evaluate(PARTS), 10, what="the walls in the view")
    until(lambda: page.evaluate(INK), 10, what="the walls in the plan")
    held, go = [], threading.Event()
    page.route("**/api/docs/*/building", lambda route: route.continue_() if first in route.request.url or go.is_set() else held.append(route))
    api.post("/api/docs", {"template": "bim", "name": "Second"})
    until(lambda: page.evaluate("() => 1") and held, 10, what="the second project being read")
    until(lambda: page.evaluate(PARTS) == 0, 3, what="an empty view")
    until(lambda: page.evaluate(INK) == 0, 3, what="an empty plan")
    go.set()
    for route in held:
        route.continue_()
    page.wait_for_function("() => !!window.formcadP16.bim.building", timeout=10000)


def test_a_part_shows_its_body_again_when_a_building_was_looked_at(page, api):
    solid = "() => document.querySelector('.cv-stage').classList.contains('is-3d')"
    api.post("/api/docs", {"template": "part", "name": "Clamp"})
    page.wait_for_function(solid, timeout=20000)
    api.post("/api/docs", {"name": "Sheet"})
    page.wait_for_function("() => !document.querySelector('.cv-stage').classList.contains('is-3d')", timeout=10000)
    api.post("/api/docs", {"template": "bim", "name": "Barn"})
    page.wait_for_function("() => !!window.formcadP16?.bimStage?.isOpen() && document.querySelector('.cv-stage').classList.contains('is-3d')", timeout=20000)
    page.locator(".cv-tab", has_text="Clamp").click()
    page.wait_for_function("() => !window.formcadP16.bimStage.isOpen()", timeout=10000)
    page.wait_for_timeout(500)
    assert page.evaluate(solid)
