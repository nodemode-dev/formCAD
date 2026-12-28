import json
import math

import pytest

from app.site import align, plansheets, store, tin

M = 1000.0


@pytest.fixture
def site(doc):
    def do(op, **values):
        return doc.post("/site/do/" + op, values)["result"]

    do.doc = doc
    return do


def plane(site, half=200 * M, step=20 * M, slope=0.05):
    n = int(2 * half / step) + 1
    at = [-half + i * step for i in range(n)]
    return site.doc.post("/site/surfaces", {"points": [[x, y, slope * x] for x in at for y in at], "name": "Ground"})["result"]["id"]


def test_contours_through_survey_points_have_no_lines_without_length(site, tmp_path):
    plane(site)
    path = tmp_path / "contours.geojson"
    site("map_export", path=str(path), what=["contours"])
    lines = [f["geometry"]["coordinates"] for f in json.loads(path.read_text())["features"]]
    long = [sum(math.dist(a[:2], b[:2]) for a, b in zip(c, c[1:])) for c in lines]
    assert len(lines) in (20, 21) and min(long) == pytest.approx(400, abs=0.1)


def test_a_straight_grade_has_no_curve_and_no_k(site, tmp_path):
    a = align.norm({"name": "Straight", "corners": [{"x": 0, "y": 0}, {"x": 200 * M, "y": 0}], "profile": [[0, 0], [100 * M, 2 * M, 40 * M], [200 * M, 4 * M]]})
    assert [c["k_m"] for c in align.curves(a)] == [None]
    b = {**a, "profile": [[0, 0], [100 * M, 2 * M, 40 * M], [200 * M, 2 * M]]}
    assert align.curves(b)[0]["k_m"] == pytest.approx(20)
    rows = lambda al: plansheets.table({"alignments": {"AL1": al}}, {"table": "profile", "of": "AL1"})["rows"]
    assert rows(a)[1][3:] == ["", ""] and rows(b)[1][3:] == ["40.0", "20.0"]
    plane(site)
    road = site("alignment_save", name="Straight", corners=[{"x": 0, "y": 0}, {"x": 180 * M, "y": 0}], profile=[[0, 0], [90 * M, 2 * M, 40 * M], [180 * M, 4 * M]])["id"]
    site("sheets_along", alignment=road)
    r = site.doc.post("/sheets/publish", {"format": "dxf", "path": str(tmp_path / "out")})
    text = "".join(open(f, encoding="utf-8", errors="replace").read() for f in r["files"])
    assert "K=" not in text and "PVI" not in text


@pytest.mark.parametrize("length, every, at_least", [(100, 20, 0.45), (200, 20, 0.45)])
def test_cross_sections_are_drawn_as_large_as_the_sheet_allows(site, length, every, at_least):
    plane(site)
    road = site("alignment_save", name="Road", corners=[{"x": -100 * M, "y": 0}, {"x": (length - 100) * M, "y": 0}], profile=[[0, 0], [length * M, 0]])["id"]
    c = site("corridor_make", alignment=road, template="country")["id"]
    old = site("sheets_across", corridor=c, every=every * M, scale=200)
    new = site("sheets_across", corridor=c, every=every * M)
    assert len(new["sheets"]) == len(old["sheets"]) and new["scale"] <= (200 if length == 200 else 150)
    v = [x for x in site.doc.get("/sheets")["views"] if x["type"] == "sitesections"][0]
    from app.building import sheets as SH

    _, _, (x0, y0, x1, y1) = SH.sheet_area(SH._paper("A1"))
    n = len(v["stations"])
    used = v["columns"] * v["cell"][0] * math.ceil(n / v["columns"]) * v["cell"][1] / new["scale"] ** 2
    assert at_least < used / ((x1 - x0) * (y1 - y0)) <= 1


def test_land_xml_with_parcels_points_and_manholes_on_a_grid_comes_back(site, engine, tmp_path):
    site("geo", crs="2278", origin=[3_120_000, 13_840_000, 0])
    site("parcel_add", name="Lot", outline=[[0, 0], [40 * M, 0], [40 * M, 30 * M], [0, 30 * M]])
    site.doc.post("/site/points", {"points": [[5 * M, 5 * M, 2 * M], [9 * M, 5 * M, 3 * M]]})
    for x in (10, 30, 50):
        site.doc.post("/site/structures", {"at": [x * M, 10 * M], "rim": 5 * M, "invert": 3 * M})
    path = tmp_path / "all.xml"
    site.doc.post("/site/landxml/export", {"path": str(path)})
    other = engine.new_doc(template="bim")
    other.post("/site/landxml/import", {"path": str(path)})
    s = other.get("/site")
    assert [len(s["structures"]), s["point_count"], len(s["parcels"])] == [3, 2, 1]
    assert s["parcels"][0]["area_m2"] == pytest.approx(1200, abs=0.05)
