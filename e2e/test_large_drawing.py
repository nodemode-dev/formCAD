"""A drawing that travels to the window as numbers behaves like any other: it is seen, picked, changed and undone."""

from helpers import focus_canvas, idle, until, zoom_to

COLUMNS, ROWS = 60, 40


def _dxf() -> str:
    out = ["0", "SECTION", "2", "ENTITIES"]
    for i in range(COLUMNS * ROWS):
        x, y = (i % COLUMNS) * 10, (i // COLUMNS) * 10
        out += ["0", "LINE", "8", "Grid", "62", "1", "10", str(x), "20", str(y), "11", str(x + 8), "21", str(y)]
    out += ["0", "CIRCLE", "8", "Grid", "62", "3", "10", "305", "20", "205", "40", "3"]
    return "\n".join(out + ["0", "ENDSEC", "0", "EOF"]) + "\n"


def test_a_scene_of_numbers_is_drawn_picked_erased_and_brought_back(page, api, tmp_path):
    path = tmp_path / "grid.dxf"
    path.write_text(_dxf(), encoding="ascii")
    kinds = []
    page.on("response", lambda r: kinds.append(r.headers.get("content-type")) if "/display" in r.url else None)
    api.post("/api/interchange/open", {"path": str(path)})
    until(lambda: page.evaluate("() => window.formcadCanvas.stats().items") == COLUMNS * ROWS + 1, 20, what="the whole scene")
    assert kinds[0] == "application/x-formcad-scene"
    view = zoom_to(page, api, 304, 205, 40)
    pick = page.evaluate("([x, y]) => { const c = window.formcadCanvas; const [a, b] = c.screenFromWorld(x, y); const h = c.pickAt(a, b)[0]; const i = c.item(h.handle); return { h: h.handle, kind: i.kind, layer: i.layer, geom: i.geom }; }", [304, 200])
    assert pick["geom"] == {"type": "line", "p1": [300, 200], "p2": [308, 200]} and pick["layer"] == "Grid"
    focus_canvas(page, view)
    page.mouse.click(*view.screen(304, 200))
    until(lambda: api.get("/api/docs/%s/selection" % api.active())["handles"] == [pick["h"]], what="the picked line")
    page.keyboard.press("Delete")
    idle(api)
    gone = "(h) => window.formcadCanvas.item(h) === undefined"
    page.wait_for_function(gone, arg=pick["h"], timeout=8000)
    assert page.evaluate("() => window.formcadCanvas.stats().items") == COLUMNS * ROWS
    page.keyboard.press("Control+z")
    page.wait_for_function("(h) => window.formcadCanvas.item(h) !== undefined", arg=pick["h"], timeout=8000)
    assert page.evaluate("(h) => window.formcadCanvas.item(h).geom", pick["h"]) == pick["geom"]
