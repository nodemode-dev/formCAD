import csv

import pytest

M = 1000.0


@pytest.fixture
def site(doc):
    def do(op, **values):
        return doc.post("/site/do/" + op, values)["result"]

    do.doc = doc
    half = 400 * M
    doc.post("/site/surfaces", {"points": [[-half, -half, 0], [half, -half, 0], [half, half, 0], [-half, half, 0], [0, 0, 0]], "name": "Ground"})
    do.road = do("alignment_save", name="Main", corners=[{"x": 0, "y": 0}, {"x": 200 * M, "y": 0}], profile=[[0, 5 * M], [200 * M, 5 * M]])["id"]
    return do


def widths(site, corridor, station):
    d = site("section", id=corridor, station=station)["section"]["design"]
    return max(p[0] for p in d) / M, min(p[0] for p in d) / M


def test_every_template_makes_a_road_of_its_own_width(site):
    for t in site("road_templates")["templates"]:
        r = site("corridor_make", alignment=site.road, template=t["id"], crossfall=2.5)
        assert r["misses"] == 0 and r["volumes"]["cut_m3"] == 0 and r["volumes"]["fill_m3"] > 200 * 5 * 3, t["name"]
        flat = sum(c.get("width", 0) for c in t["assembly"]["right"]) / M
        assert max(abs(v) for v in widths(site, r["id"], 0)) > flat + 10


def test_a_road_changes_its_template_at_a_station_and_keeps_its_volume(site):
    mine = site("road_template_save", name="Causeway", assembly={"both": [{"type": "lane", "width": 4000, "slope": 0}, {"type": "daylight", "cut": 2, "fill": 2}]})
    wide = site("road_template_save", name="Wide causeway", assembly={"both": [{"type": "median", "width": 1000}, {"type": "lane", "width": 5000, "slope": 0}, {"type": "daylight", "cut": 2, "fill": 2}]})
    r = site("corridor_make", alignment=site.road, regions=[{"from": 0, "to": 120 * M, "template": mine["id"]}, {"from": 120 * M, "to": 200 * M, "template": wide["id"]}])
    by_hand = (8 * 5 + 2 * 25) * 120 + (12 * 5 + 2 * 25) * 80
    assert r["volumes"]["fill_m3"] == pytest.approx(by_hand, rel=2e-3)
    site("road_template_remove", id=mine["id"])
    assert widths(site, r["id"], 60 * M)[0] == pytest.approx(14, abs=0.01)


def test_the_volumes_by_station_add_up_to_the_volume_of_the_road(site, tmp_path):
    r = site("corridor_make", alignment=site.road, template="street", step=20 * M)
    path = tmp_path / "volumes.csv"
    site("table_export", table="earthwork", of=r["id"], path=str(path))
    rows = list(csv.reader(path.open(encoding="utf-8-sig")))
    assert len(rows) >= 12
    assert rows[0][4] == "Fill m³" and float(rows[-1][4]) == pytest.approx(r["volumes"]["fill_m3"], abs=0.1)
    assert [float(x[4]) for x in rows[1:]] == sorted(float(x[4]) for x in rows[1:])


def test_a_template_of_the_program_is_not_overwritten(site):
    with pytest.raises(AssertionError, match="comes with the program"):
        site("road_template_save", id="street", name="x", assembly={"both": [{"type": "lane", "width": 3000}]})
