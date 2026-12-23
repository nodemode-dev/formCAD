import math
from xml.etree import ElementTree

import pytest

M = 1000.0


@pytest.fixture
def site(doc):
    def do(op, **values):
        return doc.post("/site/do/" + op, values)["result"]

    do.doc = doc
    return do


def plane(site, level, half=200.0, step=50.0, name="Ground"):
    n = int(2 * half / step) + 1
    points = [[x * M, y * M, level(x, y) * M] for x in (i * step - half for i in range(n)) for y in (i * step - half for i in range(n))]
    return site.doc.post("/site/surfaces", {"points": points, "name": name})["result"]["id"]


def road(site, corners, **more):
    return site("alignment_save", name="Road", corners=[{"x": x * M, "y": y * M, **({"radius": r[0] * M} if r else {})} for x, y, *r in corners], **more)["id"]


def seen(site, aid, **query):
    return site.doc.get("/site/alignments/%s" % aid, **query)


def test_contours_of_a_plane_stand_where_its_slope_puts_them(site):
    ground = plane(site, lambda x, y: 100.0 + 0.05 * x)
    levels = site.doc.get("/site/surfaces/%s/contours" % ground, interval=2000)["levels"]
    found = {round(row["z"] / M): {round(p[0] / M, 3) for line in row["segments"] for p in line} for row in levels}
    inner = {z: xs for z, xs in found.items() if 90 < z < 110}
    assert set(inner) == set(range(92, 110, 2))
    for z, xs in inner.items():
        assert list(xs) == pytest.approx([(z - 100) / 0.05], abs=0.002)


def test_a_level_pad_on_a_slope_cuts_as_much_as_it_fills(site):
    ground = plane(site, lambda x, y: 50.0 + 0.10 * x)
    pad = site.doc.post("/site/pads", {"type": "pad", "outline": [[-20 * M, -15 * M], [20 * M, -15 * M], [20 * M, 15 * M], [-20 * M, 15 * M]], "z": 50 * M, "surface": ground})["result"]
    v = site.doc.get("/site/pads/%s/volume" % pad["id"])
    wedge = 0.5 * 20.0 * (0.10 * 20.0) * 30.0
    assert v["cut_m3"] == pytest.approx(wedge, rel=0.005) and v["fill_m3"] == pytest.approx(wedge, rel=0.005)
    low = site.doc.post("/site/pads", {"type": "pad", "outline": [[-20 * M, -15 * M], [20 * M, -15 * M], [20 * M, 15 * M], [-20 * M, 15 * M]], "z": 47 * M, "surface": ground})["result"]
    site.doc.post("/site/pads/%s/balance" % low["id"], {})
    v = site.doc.get("/site/pads/%s/volume" % low["id"])
    assert v["level"] == pytest.approx(50 * M, abs=5.0) and v["cut_m3"] == pytest.approx(v["fill_m3"], abs=1.0)


@pytest.mark.parametrize("turn, radius", [(90.0, 100.0), (40.0, 250.0)])
def test_a_road_with_a_curve_is_two_tangents_and_an_arc_long(site, turn, radius):
    a = math.radians(turn)
    aid = road(site, [(0, 0), (300, 0, radius), (300 + 300 * math.cos(a), 300 * math.sin(a))])
    tangent = radius * math.tan(a / 2)
    lengths = [b - a for a, b in zip(seen(site, aid)["stations"], seen(site, aid)["stations"][1:])]
    assert [x / M for x in lengths] == pytest.approx([300 - tangent, radius * a, 300 - tangent], abs=0.002)


def test_a_sag_curve_lies_above_its_corner_by_a_length_over_eight_hundred(site):
    aid = road(site, [(0, 0), (400, 0)], profile=[[0, 110 * M], [200 * M, 104 * M, 120 * M], [400 * M, 112 * M]])
    design = {round(r["sta"] / M): r["design"] / M for r in seen(site, aid, step=10000)["profile"]}
    change = 4.0 - -3.0
    assert design[200] == pytest.approx(104 + change * 120 / 800, abs=0.001)
    assert design[140] == pytest.approx(110 - 0.03 * 140, abs=0.001) and design[260] == pytest.approx(104 + 0.04 * 60, abs=0.001)
    assert design[170] == pytest.approx(110 - 0.03 * 170 + change / 100 * 30 ** 2 / (2 * 120), abs=0.001)


def test_the_least_radius_at_a_design_speed_is_the_textbook_one(site):
    aid = road(site, [(0, 0), (500, 0, 200), (500, 500)])
    for speed, issues in ((80, 1), (60, 0)):
        r = site.doc.post("/site/alignments/%s/check" % aid, {"speed": speed, "e_max": 8, "friction": 0.15})
        r = r.get("result", r)
        assert r["min_radius_m"] == pytest.approx(speed ** 2 / (127.0 * (0.08 + 0.15)), rel=0.002)
        assert len([i for i in r["issues"] if i["check"] == "radius"]) == issues


def test_an_edge_of_a_curved_road_is_shorter_inside_and_longer_outside(site):
    aid = road(site, [(0, 0), (300, 0, 100), (300, 300)])
    axis = 200 + 100 * math.pi / 2 + 200
    ends = {}
    for side in (-5.0, 5.0):
        got = site.doc.post("/site/alignments/%s/offset" % aid, {"offset": side * M})["result"]
        ends[side] = got["end"]
    assert {round(e[0] / M, 2) for e in ends.values()} == {295.0, 305.0}
    assert all(e[1] / M == pytest.approx(300.0, abs=0.01) for e in ends.values())
    assert seen(site, aid)["stations"][-1] / M == pytest.approx(axis, abs=0.002)


def test_a_road_on_an_embankment_holds_its_cross_section_times_its_length(site):
    plane(site, lambda x, y: 0.0, half=250.0)
    aid = road(site, [(-100, 0), (100, 0)], profile=[[0, 2 * M], [200 * M, 2 * M]])
    made = site("corridor_make", alignment=aid, assembly={"lane": 3500, "lanes": 2, "crossfall": 0, "shoulder": 1000, "side_slope": 3}, step=5000)
    top, height, slope = 2 * 3.5 + 2 * 1.0, 2.0, 3.0
    assert made["volumes"]["fill_m3"] == pytest.approx((top * height + slope * height ** 2) * 200.0, rel=0.005)
    assert made["volumes"]["cut_m3"] == pytest.approx(0.0, abs=0.01)


def test_ground_and_road_come_back_from_land_xml(site, docs, tmp_path):
    plane(site, lambda x, y: 20.0 + 0.02 * x - 0.01 * y, half=100.0)
    road(site, [(-80, 0), (20, 0, 60), (20, 90)], profile=[[0, 21 * M], [100 * M, 22 * M, 40 * M], [170 * M, 21 * M]])
    path = tmp_path / "site.xml"
    site.doc.post("/site/landxml/export", {"path": str(path)})
    assert ElementTree.parse(path).getroot().tag.endswith("LandXML")
    other = docs()
    other.post("/site/landxml/import", {"path": str(path)})
    here, there = site.doc.get("/site"), other.get("/site")
    assert len(there["surfaces"]) == len(there["alignments"]) == 1
    assert there["alignments"][0]["stations"] == pytest.approx(here["alignments"][0]["stations"], abs=0.5)
    pad = {"type": "pad", "outline": [[-20 * M, -20 * M], [20 * M, -20 * M], [20 * M, 20 * M], [-20 * M, 20 * M]], "z": 25 * M}
    got = [d.get("/site/pads/%s/volume" % d.post("/site/pads", {**pad, "surface": d.get("/site")["surfaces"][0]["id"]})["result"]["id"])["fill_m3"] for d in (site.doc, other)]
    assert got == pytest.approx([40.0 * 40.0 * 5.0] * 2, rel=1e-4)


def test_water_gathers_in_a_hollow_and_its_volume_is_that_of_the_cone(site):
    deep, wide = 1.0, 40.0
    plane(site, lambda x, y: min(deep, deep * math.hypot(x, y) / wide) + 10.0, half=100.0, step=4.0)
    r = site.doc.post("/site/rain", {"cell": 1000, "pond": 10})["result"]
    assert r["pond_volume_m3"] == pytest.approx(math.pi * wide ** 2 * deep / 3.0, rel=0.05)
