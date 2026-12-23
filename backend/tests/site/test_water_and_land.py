import csv
import math

import pytest

M = 1000.0


@pytest.fixture
def site(doc):
    def do(op, **values):
        return doc.post("/site/do/" + op, values)["result"]

    do.doc = doc
    return do


def test_runoff_by_curve_number_is_the_published_formula(site):
    for rain, number in ((100.0, 80.0), (60.0, 70.0), (10.0, 60.0)):
        lost = 25400.0 / number - 254.0
        expected = max(rain - 0.2 * lost, 0.0) ** 2 / (rain + 0.8 * lost) if rain > 0.2 * lost else 0.0
        assert site("storm_loss", depth_mm=rain, minutes=60, loss="cn", cn=number)["runoff_mm"] == pytest.approx(expected, abs=0.05)


def test_rainfall_is_read_from_the_table_and_between_its_lines(site):
    site("idf", table={"minutes": [5, 10, 20], "years": {"10": [160.0, 120.0, 80.0]}})
    assert site("intensity", years=10, minutes=10)["mm_h"] == pytest.approx(120.0, abs=0.001)
    between = math.exp((math.log(120.0) + math.log(80.0)) / 2.0)
    assert site("intensity", years=10, minutes=math.sqrt(200.0))["mm_h"] == pytest.approx(between, abs=0.01)


def test_a_pond_stores_what_comes_in_when_nothing_can_leave(site):
    r = site("pond", length_m=20, width_m=10, depth_m=2, side_slope=3, peak_l_s=200, tc_min=10, outlets=[{"type": "weir", "level_m": 1.99, "length_m": 1}])
    came = 0.5 * 0.2 * 20 * 60
    full = 2.0 / 6.0 * (20 * 10 + 4 * (26 * 16) + 32 * 22)
    assert r["inflow_m3"] == pytest.approx(came, abs=0.1) and r["full_m3"] == pytest.approx(full, rel=0.002)
    assert r["storage_m3"] == pytest.approx(came, rel=0.005) and r["peak_out_l_s"] == 0 and not r["overtops"]


def test_an_orifice_lets_out_what_its_formula_gives_at_the_deepest_water(site):
    r = site("pond", length_m=30, width_m=20, depth_m=2, side_slope=0, peak_l_s=300, tc_min=15, outlets=[{"type": "orifice", "level_m": 0, "diameter_mm": 300, "c": 0.6}])
    depth = r["depth_m"]
    out = 0.6 * math.pi * 0.15 ** 2 * math.sqrt(2 * 9.81 * (depth - 0.15)) * 1000
    assert depth > 0.3 and r["peak_out_l_s"] == pytest.approx(out, rel=0.02)
    assert r["storage_m3"] == pytest.approx(600.0 * depth, rel=0.005)


def test_a_storm_pipe_is_as_large_as_the_rational_flow_and_manning_ask_for(site):
    ids = [site.doc.post("/site/structures", {"at": [x * M, 0], "rim": z * M, "invert": (z - 2) * M})["result"]["id"] for x, z in ((0, 101.0), (100, 100.0))]
    site.doc.post("/site/pipes", {"from": ids[0], "to": ids[1], "diameter": 300})
    site.doc.post("/site/structures/%s/catchment" % ids[0], {"area_ha": 2.0, "c": 0.5})
    r = site.doc.post("/site/network/design", {"intensity": 50, "n": 0.013})["result"]
    flow = 0.5 * (50 / 1000 / 3600) * 20000
    row = (r.get("pipes") or r.get("rows"))[0]
    got = row.get("flow_l_s", row.get("q_l_s"))
    assert got == pytest.approx(flow * 1000, rel=0.01)
    d = row["diameter"] / 1000
    slope = row.get("slope_percent", 1.0) / 100

    def full(size):
        return math.pi * size ** 2 / 4 * (size / 4) ** (2 / 3) * math.sqrt(slope) / 0.013

    assert full(d) >= flow > full(d * 0.8)


def test_the_head_lost_in_a_water_main_is_the_hazen_williams_one(site):
    source = site("water_node", kind="reservoir", at=[0, 0], z=50 * M)["id"]
    end = site("water_node", kind="junction", at=[1000 * M, 0], z=0, demand_l_s=20)["id"]
    site("water_link", kind="pipe", **{"from": source, "to": end}, diameter=200, length_m=1000, rough=130)
    lost = 10.67 * 1000 * 0.020 ** 1.852 / (130 ** 1.852 * 0.2 ** 4.87)
    got = {n["id"]: n["pressure_m"] for n in site("water_solve")["nodes"]}
    assert got[end] == pytest.approx(50 - lost, abs=0.02)


def test_two_mains_side_by_side_share_the_flow_by_their_size(site):
    source = site("water_node", kind="reservoir", at=[0, 0], z=50 * M)["id"]
    end = site("water_node", kind="junction", at=[500 * M, 0], z=0, demand_l_s=30)["id"]
    links = [site("water_link", kind="pipe", **{"from": source, "to": end}, diameter=d, length_m=500, rough=120)["id"] for d in (200, 150)]
    flows = {l["id"]: abs(l["flow_l_s"]) for l in site("water_solve")["links"]}
    assert flows[links[0]] + flows[links[1]] == pytest.approx(30.0, abs=0.01)
    assert flows[links[0]] / flows[links[1]] == pytest.approx((200 / 150) ** (4.87 / 1.852), rel=0.001)


def test_a_parcel_has_its_area_and_its_table_the_bearings_of_its_sides(site, tmp_path):
    p = site("parcel_add", outline=[[0, 0], [30 * M, 0], [30 * M, 40 * M]], name="Corner")
    assert p["area_m2"] == pytest.approx(600.0, abs=0.01)
    path = tmp_path / "parcels.csv"
    site("table_export", path=str(path), table="parcels")
    text = path.read_text(encoding="utf-8-sig")
    head, row, total = csv.reader(text.splitlines())
    assert dict(zip(head, row))["Area m²"] == "600.00" and total[1:3] == ["1 lot", "600.00"]
    sides = {c["length_m"]: c["bearing"] for c in site("parcel_table")["parcels"][0]["courses"]}
    turn = math.degrees(math.atan2(30, 40))
    minutes = (turn % 1) * 60
    assert sides == {30.0: "N 90°00'00\" E", 40.0: "N 0°00'00\" E", 50.0: "S %d°%d'%02d\" W" % (turn, minutes, round((minutes % 1) * 60))}


@pytest.mark.parametrize("bearing", [0.0, 35.0])
def test_a_part_split_off_a_parcel_has_the_area_asked_for(site, bearing):
    p = site("parcel_add", outline=[[0, 0], [60 * M, 0], [50 * M, 40 * M], [0, 45 * M]])
    whole = 0.5 * abs(60 * 40 - 50 * 0 + 50 * 45 - 0 * 40)
    parts = site("parcel_split", id=p["id"], area_m2=700, bearing=bearing)["parcels"]
    areas = [q["area_m2"] for q in parts]
    assert len(areas) == 2 and sum(areas) == pytest.approx(whole, abs=0.05) and min(abs(a - 700.0) for a in areas) < 0.05


def test_survey_points_come_from_a_file_and_make_the_ground_they_describe(site, tmp_path):
    path = tmp_path / "points.csv"
    rows = [(100 + i, 5 * (i // 6) * 4, 5 * (i % 6) * 4) for i in range(36)]
    path.write_text("".join("%d,%.3f,%.3f,%.3f,GND\n" % (n, y, x, 30 + 0.03 * x + 0.01 * y) for n, y, x in rows), encoding="utf-8")
    r = site("survey_import", path=str(path), order="pnezd", surface=True)
    assert r["skipped"] in (0, []) and site.doc.get("/site")["point_count"] == 36
    ground = site.doc.get("/site")["surfaces"][0]["id"]
    pad = site.doc.post("/site/pads", {"type": "pad", "outline": [[20 * M, 20 * M], [80 * M, 20 * M], [80 * M, 80 * M], [20 * M, 80 * M]], "z": 20 * M, "surface": ground})["result"]["id"]
    assert site.doc.get("/site/pads/%s/volume" % pad)["cut_m3"] == pytest.approx(3600 * (30 + 0.03 * 50 + 0.01 * 50 - 20), rel=1e-4)


def test_a_point_goes_to_latitude_and_longitude_and_back(site):
    site("geo", crs={"method": "tm", "ellipsoid": "Airy 1830", "lat0": 49, "lon0": -2, "k0": 0.9996012717, "fe": 400000, "fn": -100000}, lat=52.0, lon=-1.0)
    there = site("geo_find", x=1234 * M, y=-567 * M)
    back = site("geo_find", lat=there["lat"], lon=there["lon"])
    assert (back["x"], back["y"]) == pytest.approx((1234 * M, -567 * M), abs=1.0)
    north = site("geo_find", x=0, y=1000 * M)["lat"] - site("geo_find", x=0, y=0)["lat"]
    assert north * 111.27 == pytest.approx(1.0, rel=0.003)
