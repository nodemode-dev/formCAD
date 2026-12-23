from concurrent.futures import ThreadPoolExecutor


def shown(doc, sheet: str) -> bytes:
    """The sheet as the interface gets it: asked again as long as the engine says that it is still drawing."""
    for _ in range(200):
        r = doc.engine.raw("GET", doc.url("/sheets/sheets/%s/preview.svg?progress=1" % sheet))
        if r.status_code != 202:
            assert r.status_code == 200, r.text
            return r.content
        said = r.json()
        assert 1 <= said["working"] <= said["of"]
    raise AssertionError("The sheet was never ready.")


def test_a_sheet_shows_the_building_as_it_is_now_also_when_asked_twice_and_edited_meanwhile(doc):
    wall = doc.post("/building/elements", {"kind": "wall", "storey": "L0", "start": [0, 0], "end": [9000, 0], "height": 3000})["result"]["id"]
    doc.post("/sheets/auto", {})
    south = next(v["id"] for v in doc.get("/sheets")["views"] if v["type"] == "elevation" and v["side"] == "south")
    sheet = next(s["id"] for s in doc.get("/sheets")["sheets"] if any(p["view"] == south for p in s["views"]))
    low = shown(doc, sheet)
    with ThreadPoolExecutor(3) as pool:
        doc.patch("/building/elements/%s" % wall, {"height": 4000})
        asked = [pool.submit(shown, doc, sheet) for _ in range(2)]
        doc.patch("/building/elements/%s" % wall, {"height": 5000})
        for a in asked:
            a.result()
    high = shown(doc, sheet)
    assert high != low
    doc.undo(2)
    assert shown(doc, sheet) == low
