import json
import math
from xml.etree import ElementTree

import pytest

from tests.support import geometry


@pytest.fixture
def site(doc):
    def do(op, **values):
        return doc.post("/site/do/" + op, values)["result"]

    do.doc = doc
    return do


def flat_ground(site, level, half=200e3):
    ring = [[-half, -half, level], [half, -half, level], [half, half, level], [-half, half, level], [0.0, 0.0, level]]
    return site.doc.post("/site/surfaces", {"points": ring, "name": "Ground"})["result"]["id"]


def test_a_looped_water_network_settles_at_the_published_pressures(site):
    levels = {1: 210, 2: 150, 3: 160, 4: 155, 5: 150, 6: 165, 7: 160}
    demand = {2: 100, 3: 100, 4: 120, 5: 270, 6: 330, 7: 200}
    ids = {}
    for i, z in levels.items():
        ids[i] = site("water_node", kind="reservoir" if i == 1 else "junction", at=[i * 1000.0, 0.0], z=z * 1000.0, demand_l_s=demand.get(i, 0) / 3.6)["id"]
    for a, b, inches in ((1, 2, 18), (2, 3, 10), (2, 4, 16), (4, 5, 4), (4, 6, 16), (6, 7, 10), (3, 5, 10), (7, 5, 1)):
        site("water_link", kind="pipe", **{"from": ids[a], "to": ids[b]}, diameter=inches * 25.4, length_m=1000, rough=130)
    got = {n["id"]: n["pressure_m"] for n in site("water_solve")["nodes"]}
    published = {2: 53.24, 3: 30.49, 4: 43.44, 5: 33.78, 6: 30.43, 7: 30.54}
    for i, p in published.items():
        assert got[ids[i]] == pytest.approx(p, abs=0.06)


def test_a_curb_inlet_catches_what_the_published_street_drainage_example_gives(site):
    r = site("inlet_try", flow_l_s=50.0, type="curb", place="grade", sx_percent=2, sl_percent=1, n=0.016, length_m=3.0)
    assert r["full_length_m"] == pytest.approx(23.9 * 0.3048, rel=0.01)
    assert r["caught_l_s"] == pytest.approx(1.08 * 28.317, rel=0.02)


def test_a_place_given_by_latitude_and_longitude_lands_on_the_published_grid_point_and_in_the_map_file(site, tmp_path):
    crs = {"method": "tm", "ellipsoid": "Airy 1830", "lat0": 49, "lon0": -2, "k0": 0.9996012717, "fe": 400000, "fn": -100000}
    g = site("geo", crs=crs, lat=50.5, lon=0.5)
    assert g["origin"][0] == pytest.approx(577274.99, abs=0.02) and g["origin"][1] == pytest.approx(69740.50, abs=0.02)
    site("parcel_add", outline=[[0, 0], [100e3, 0], [100e3, 50e3], [0, 50e3]])
    path = tmp_path / "land.geojson"
    site("map_export", path=str(path), what=["parcels"])
    ring = json.loads(path.read_text())["features"][0]["geometry"]["coordinates"][0]
    assert ring[0][:2] == pytest.approx([0.5, 50.5], abs=1e-7)
    metres = [((p[0] - 0.5) * 111320 * math.cos(math.radians(50.5)), (p[1] - 50.5) * 111250) for p in ring[:4]]
    assert geometry.area(metres) == pytest.approx(5000, rel=0.01)


def test_a_raised_yard_with_an_inside_corner_gets_side_slopes_that_do_not_overlap(site):
    flat_ground(site, 0.0)
    m, h, run = 1000.0, 4.0, 3.0
    corners = [(0, 0), (60, 0), (60, 25), (25, 25), (25, 60), (0, 60)]
    r = site.doc.post("/site/gradings", {"feature": [[x * m, y * m, h * m] for x, y in corners], "closed": True, "cut_slope": 2, "fill_slope": run})["result"]
    area, around = geometry.area(corners), geometry.path_length(corners, True)
    expected = area * h + around * run * h ** 2 / 2 + 4 * run ** 2 * h ** 3 / 3
    assert r["fill_m3"] == pytest.approx(expected, rel=0.002)
    assert r["cut_m3"] == 0


def test_a_side_road_drawn_a_little_short_joins_and_the_finished_ground_follows_the_road(site):
    flat_ground(site, 50e3)
    main = site("alignment_save", name="Main", corners=[{"x": -150e3, "y": 0}, {"x": 150e3, "y": 0}], profile=[[0, 51e3], [300e3, 52e3]])["id"]
    side = site("alignment_save", name="Side", corners=[{"x": 0, "y": 4e3}, {"x": 0, "y": 120e3}], profile=[[0, 51.5e3], [116e3, 51e3]])["id"]
    site("corridor_make", alignment=main, finish=True)
    ground = site("junction", main=main, side=side, radius=8000)["ground"]

    def off_design(aid):
        rows = site.doc.get("/site/alignments/%s" % aid, surface=ground, step=5000)["profile"]
        return [abs(r["ground"] - r["design"]) for r in rows[1:-1]]

    assert max(off_design(main)) < 1.0
    assert max(off_design(side)[6:]) < 1.0
    site("alignment_save", id=main, profile=[[0, 51.2e3], [300e3, 52.4e3]])
    assert max(off_design(main)) < 1.0
    names = [s["id"] for s in site.doc.get("/site")["surfaces"]]
    assert names.count(ground) == 1 and len(names) == 2


def test_making_the_building_set_again_leaves_the_road_sheets_and_sheets_made_by_hand(site):
    doc = site.doc
    ground = flat_ground(site, 0.0)
    road = site("alignment_save", name="Road", corners=[{"x": 0, "y": 0}, {"x": 90000, "y": 0}], profile=[[0, 0, 0], [90000, 500, 0]])["id"]
    site("sheets_along", alignment=road, surface=ground)
    doc.post("/building/elements", {"kind": "wall", "storey": "L0", "start": [0, 0], "end": [9000, 0], "height": 3000})
    doc.post("/sheets/auto", {})
    doc.post("/sheets/sheets", {"name": "By hand"})

    def names():
        return sorted(s["name"] for s in doc.get("/sheets")["sheets"])

    before = names()
    assert "By hand" in before and len(before) == 5
    doc.post("/sheets/auto", {"replace": True})
    after = doc.get("/sheets")
    assert names() == before and sum(v["type"].startswith("site") for v in after["views"]) == 2
    assert len({s["number"] for s in after["sheets"]}) == 5


def test_the_profile_the_sheets_and_the_land_xml_reach_the_end_of_a_road_made_longer_or_shorter(site, tmp_path):
    doc = site.doc
    flat_ground(site, 0.0)
    road = site("alignment_save", name="Road", corners=[{"x": 0, "y": 0}, {"x": 100e3, "y": 0}], profile=[[0, 1000], [40e3, 3000, 20e3], [100e3, 2000]])["id"]
    site("sheets_along", alignment=road)

    def ends():
        path = tmp_path / "road.xml"
        doc.post("/site/landxml/export", {"path": str(path)})
        tags = [(e.tag.split("}")[1], e) for e in ElementTree.parse(path).iter()]
        length = [float(e.get("length")) for t, e in tags if t == "Alignment"][0]
        levels = [[float(v) for v in e.text.split()] for t, e in tags if t in ("PVI", "ParaCurve")]
        views = [v["end"] / 1000.0 for v in doc.get("/sheets")["views"] if v["type"] in ("siteplan", "siteprofile")]
        return length, levels, views

    site("alignment_save", id=road, corners=[{"x": 0, "y": 0}, {"x": 150e3, "y": 0}])
    assert ends() == (150.0, [[0.0, 1.0], [40.0, 3.0], [150.0, 2.0]], [150.0, 150.0])
    site("alignment_save", id=road, corners=[{"x": 0, "y": 0}, {"x": 80e3, "y": 0}])
    length, levels, views = ends()
    assert length == levels[-1][0] == 80.0 and levels[1] == [40.0, 3.0] and views == [80.0, 80.0]


def test_a_land_xml_file_states_the_length_of_a_road_with_a_curve(site, tmp_path):
    r = 60.0
    site("alignment_save", name="Bend", corners=[{"x": 0, "y": 0}, {"x": 200e3, "y": 0, "radius": r * 1000}, {"x": 200e3, "y": 150e3}])
    path = tmp_path / "road.xml"
    site.doc.post("/site/landxml/export", {"path": str(path)})
    found = [e for e in ElementTree.parse(path).iter() if e.tag.endswith("}Alignment")]
    assert float(found[0].get("length")) == pytest.approx(200 + 150 - 2 * r + math.pi * r / 2, abs=0.001)


def test_a_closed_traverse_spreads_its_error_by_the_length_of_the_legs(site):
    legs = [("2", 0.0, 100.0), ("3", 90.0, 100.0), ("4", 180.0, 100.1), ("1", 270.0, 100.0)]
    r = site("traverse", start=[0, 0], azimuth="0", method="compass", legs=[{"to": n, "azimuth": str(a), "distance": d} for n, a, d in legs])
    assert r["misclosure_m"] == pytest.approx(0.1, abs=1e-9)
    assert r["precision"] == pytest.approx(4001, abs=0.5)
    north = {p["name"]: p["n"] for p in r["points"]}
    assert north["2"] == pytest.approx(100 + 0.1 * 100 / 400.1, abs=1e-6)
    assert north["4"] == pytest.approx(-0.1 + 0.1 * 300.1 / 400.1, abs=1e-6)


def test_dividing_a_parcel_keeps_every_square_metre_and_the_least_size(site):
    lot = site("parcel_add", outline=[[0, 0], [120e3, 0], [120e3, 30e3], [0, 40e3]])
    made = site("parcel_subdivide", id=lot["id"], area_m2=600, frontage_m=15, rest="last")["parcels"]
    assert len(made) >= 6
    assert sum(p["area_m2"] for p in made) == pytest.approx(120 * 35, abs=0.1)
    assert min(p["area_m2"] for p in made) >= 599.9 and min(p["frontage_m"] for p in made) >= 14.999
