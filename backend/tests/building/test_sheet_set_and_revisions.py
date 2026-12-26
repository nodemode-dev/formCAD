"""The sheet set that is made by itself: scale, place, words, numbers without a line through them, and revisions."""
import math
import re

import ezdxf
import pypdfium2 as pdfium
import pytest

from app.building import drawings as D
from app.building import model as M
from app.building import sheets as SH
from app.building import sheetwork as W
from app.text import fonts


def house(doc, w=18000, d=10000, storeys=1):
    ids = []
    corners = [[0, 0], [w, 0], [w, d], [0, d]]
    walls = doc.post("/building/elements/batch", {"elements": [{"kind": "wall", "storey": "L0", "start": a, "end": b, "thickness": 300, "height": 3000} for a, b in zip(corners, corners[1:] + corners[:1])]})["result"]
    ids += walls
    for i in range(4):
        doc.post("/building/grids", {"axis": "x", "name": chr(65 + i), "offset": i * w / 3})
    for i in range(3):
        doc.post("/building/grids", {"axis": "y", "name": str(i + 1), "offset": i * d / 2})
    doc.post("/building/elements", {"kind": "door", "host": walls[0], "at": 5000, "width": 900, "height": 2100})
    return ids


def words(path) -> list:
    pdf = pdfium.PdfDocument(str(path))
    try:
        return [pdf[i].get_textpage().get_text_range() for i in range(len(pdf))]
    finally:
        pdf.close()


def crossed(prims, s) -> list:
    """Numbers and names that a thin line runs through, found by walking along each line."""
    out = []
    for t in (p for p in prims if p["k"] == "t" and p["L"] in ("A-DIMS", "A-AREA-IDEN")):
        a = math.radians(t.get("rot", 0.0))
        u, v = (math.cos(a), math.sin(a)), (-math.sin(a), math.cos(a))
        w, h = len(t["s"]) * 0.55 * t["h"] * s / 2, t["h"] * s
        lift = {"b": h / 2, "m": 0.0, "t": -h / 2}[t["al"][0]]
        c = (t["p"][0] + v[0] * lift, t["p"][1] + v[1] * lift)
        for p in prims:
            if p["k"] != "pl" or p["L"] not in ("A-DIMS", "A-GRID", "A-SECT-MARK"):
                continue
            for x, y in zip(p["pts"], p["pts"][1:]):
                n = max(2, int(math.dist(x, y) / (0.25 * s)))
                for i in range(n + 1):
                    q = (x[0] + (y[0] - x[0]) * i / n - c[0], x[1] + (y[1] - x[1]) * i / n - c[1])
                    if abs(q[0] * u[0] + q[1] * u[1]) < w and abs(q[0] * v[0] + q[1] * v[1]) < h * 0.45:
                        out.append((t["s"], p["L"]))
                        break
    return out


def test_the_set_fills_the_paper_and_no_number_has_a_line_through_it(doc):
    house(doc)
    doc.post("/building/elements", {"kind": "space", "storey": "L0", "outline": [[150, 150], [17850, 150], [17850, 9850], [150, 9850]], "height": 2800, "name": "Hall"})
    doc.post("/sheets/auto", {"paper": "A1"})
    got = doc.get("/sheets")
    views = {v["id"]: v for v in got["views"]}
    assert sorted(v["side"] for v in views.values() if v["type"] == "elevation") == ["east", "north", "south", "west"]
    assert sum(v["type"] == "section" for v in views.values()) == 2 and sum(v["type"] == "axon" for v in views.values()) == 1
    plan = next(v for v in views.values() if v["type"] == "plan")
    assert plan["scale"] == 50
    for s in got["sheets"]:
        page = doc.get("/sheets/sheets/%s/map" % s["id"])
        boxes = [v["rect"] for v in page["views"]]
        W_, H_ = page["paper"]
        for i, a in enumerate(boxes):
            assert a[0] >= 20 and a[1] >= 10 and a[2] <= W_ - 80 and a[3] <= H_ - 10
            for b in boxes[i + 1:]:
                assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]
    from app.doc.service import service

    d = service.get(doc.id).drawing
    h, S = M.header(d), SH.header(d)
    v = S["views"][plan["id"]]
    before = D.plan(h, v["storey"], 50, {"dims": True, "grids": True, "cut": 1200.0})
    assert crossed(before, 50.0)
    after = SH.view_prims(h, S, v)
    assert [p["s"] for p in after if p["k"] == "t" and p["L"] == "A-DIMS"].count("6000") == 3
    assert crossed(after, 50.0) == []


def test_numbers_of_narrow_dimensions_stand_above_each_other():
    prims = []
    for a, b in ((0, 150), (150, 300), (300, 450)):
        prims += D._dim([a, 0], [b, 0], [0, 1], 1000, 100)
    got = [p for p in W.clear_numbers(prims, 100.0) if p["k"] == "t"]
    spots = sorted((p["p"][0], round(p["p"][1])) for p in got)
    for (x0, y0), (x1, y1) in zip(spots, spots[1:]):
        assert abs(y1 - y0) >= 200


def test_a_big_building_gets_a_smaller_scale_and_a_long_schedule_goes_on(doc):
    walls = house(doc, 90000, 40000)
    doc.post("/building/elements/batch", {"elements": [{"kind": "window", "host": walls[0], "at": 600 + i * 560.0, "width": 200, "height": 300, "sill": 1000} for i in range(150)]})
    doc.post("/sheets/auto", {"paper": "A3"})
    got = doc.get("/sheets")
    assert next(v for v in got["views"] if v["type"] == "plan")["scale"] == 500
    parts = [v for v in got["views"] if v.get("schedule") == "window"]
    assert len(parts) > 1
    from app.doc.service import service

    d = service.get(doc.id).drawing
    h, S = M.header(d), SH.header(d)
    marks = [p["s"] for v in parts for p in SH.view_prims(h, S, S["views"][v["id"]]) if p["k"] == "t" and re.fullmatch(r"WN\d+", p["s"])]
    assert len(marks) == 150 and len(set(marks)) == 150


def test_a_view_without_room_is_refused_and_a_misspelt_word_too(doc):
    house(doc)
    s = doc.post("/sheets/sheets", {"name": "Small", "paper": "A3"})["result"]["id"]
    v = [doc.post("/sheets/views", {"type": "plan", "storey": "L0", "scale": 100})["result"]["id"] for _ in range(3)]
    doc.post("/sheets/sheets/%s/place" % s, {"view": v[0]})
    r = doc.engine.raw("POST", doc.url("/sheets/sheets/%s/place" % s), json={"view": v[1]})
    assert r.status_code == 400 and "no free place" in r.json()["detail"]
    r = doc.engine.raw("PATCH", doc.url("/sheets/sheets/%s" % s), json={"revison": {"text": "x"}})
    assert r.status_code == 400 and "revison" in r.json()["detail"]
    assert len(doc.get("/sheets")["sheets"][0]["views"]) == 1


def test_revisions_and_clouds_are_on_the_sheet_in_the_list_and_in_the_files(doc, tmp_path):
    house(doc)
    doc.post("/sheets/auto", {"paper": "A1"})
    sheets = doc.get("/sheets")["sheets"]
    first = sheets[0]
    doc.patch("/sheets/sheets/%s" % first["id"], {"revision": {"text": "Issued for tender", "date": "2027-01-10", "by": "JM"}, "every": True})
    box = [4000, -800, 7000, 1200]
    out = doc.post("/command", {"command": "bcloud", "args": {"sheet": first["number"], "view": first["views"][0]["view"], "box": box}})
    assert not out.get("error"), out
    doc.post("/command", {"command": "brevision", "args": {"sheet": first["number"], "text": "Door moved"}})
    now = doc.get("/sheets")["sheets"]
    assert [r["code"] for r in now[0]["revisions"]] == ["A", "B"] and [r["code"] for r in now[1]["revisions"]] == ["A"]
    page = doc.get("/sheets/sheets/%s/map" % first["id"])
    c = page["clouds"][0]
    assert c["rev"] == "A" and c["box"][2] - c["box"][0] == pytest.approx(3000 / 50) and c["box"][3] - c["box"][1] == pytest.approx(2000 / 50)

    path = tmp_path / "set.pdf"
    doc.post("/sheets/publish", {"format": "pdf", "path": str(path)})
    if any(fonts.registry.by_stem(n) for n in W.FACES):
        text = words(path)
        assert "Issued for tender" in text[0] and "Door moved" in text[0] and "18300" in text[0]
        assert "Door moved" not in text[1]
    (tmp_path / "dxf").mkdir()
    doc.post("/sheets/publish", {"format": "dxf", "path": str(tmp_path / "dxf"), "sheets": [first["id"]]})
    dxf = ezdxf.readfile(next((tmp_path / "dxf").glob("*.dxf")))
    space = next(x for x in dxf.layouts if x.name != "Model")
    ring = [e for e in space if e.dxf.layer == "A-ANNO-REVC" and e.dxftype() == "LWPOLYLINE" and any(p[4] for p in e)]
    assert len(ring) == 1 and ring[0].closed
    xs = [p[0] for p in ring[0]]
    assert max(xs) - min(xs) == pytest.approx(60, abs=1e-3)

    doc.undo(1)
    assert [r["code"] for r in doc.get("/sheets")["sheets"][0]["revisions"]] == ["A"]
    doc.post("/sheets/auto", {"paper": "A1", "replace": True})
    again = doc.get("/sheets")["sheets"][0]
    assert again["number"] == first["number"] and [r["text"] for r in again["revisions"]] == ["Issued for tender"]
    doc.patch("/sheets/sheets/%s" % again["id"], {"cloud": {"box": [100, 100, 160, 140]}})
    doc.patch("/sheets/sheets/%s" % again["id"], {"revision_remove": "A"})
    left = doc.get("/sheets")["sheets"][0]
    assert left["revisions"] == [] and left["clouds"] == []
