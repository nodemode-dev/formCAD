import csv
import math
import re
from xml.etree import ElementTree

import ezdxf
import pytest

from tests.support.engine import Refused

M = 1000.0
FT = 0.3048
USFT = 1200.0 / 3937.0
NS = "{http://www.landxml.org/schema/LandXML-1.2}"


@pytest.fixture
def site(doc):
    def do(op, **values):
        return doc.post("/site/do/" + op, values)["result"]

    do.doc = doc
    return do


def ground(site, level, half=100.0, step=25.0, name="Ground"):
    n = int(2 * half / step) + 1
    points = [[x * M, y * M, level(x, y) * M] for x in (i * step - half for i in range(n)) for y in (i * step - half for i in range(n))]
    return site.doc.post("/site/surfaces", {"points": points, "name": name})["result"]["id"]


def at(site, x, y, surface=""):
    return site("spots", points=[[x * M, y * M]], surface=surface)["spots"][0]


def survey_file(path, k=1.0, east=0.0, north=0.0, head=""):
    rows = ["%d,%.4f,%.4f,%.4f,GS" % (n, (north + y) / k, (east + x) / k, (50 + 0.1 * x) / k) for n, (x, y) in enumerate(((0, 0), (40, 0), (40, 90), (0, 90), (20, 45)), 1)]
    path.write_text("\n".join(([head] if head else []) + rows))
    return str(path)


@pytest.mark.parametrize("unit, metre", [("", 1.0), ("ft", FT), ("us-ft", USFT)])
def test_survey_points_in_feet_or_metres_land_at_their_true_size(site, tmp_path, unit, metre):
    r = site("survey_import", path=survey_file(tmp_path / "p.csv", metre), unit=unit, surface=True)
    assert r["order"] == "pnezd" and r["unit_m"] == pytest.approx(metre, rel=1e-12)
    size = site("surface_report")
    assert size["plan_area_m2"] == pytest.approx(40 * 90, abs=0.05)
    assert at(site, 30, 10)["z"] / M == pytest.approx(53.0, abs=0.001)


def test_a_survey_on_a_state_grid_in_us_feet_goes_back_out_with_the_same_numbers(site, tmp_path):
    east, north = 6_561_700.0 * USFT, 1_640_420.0 * USFT
    r = site("survey_import", path=survey_file(tmp_path / "p.csv", USFT, east, north), unit="us-ft", surface=True)
    assert r["geo"]["crs"]["unit"] == pytest.approx(USFT)
    assert site("surface_report")["plan_area_m2"] == pytest.approx(3600, abs=0.05)
    site("table_export", table="points", path=str(tmp_path / "out.csv"))
    rows = list(csv.reader((tmp_path / "out.csv").open(encoding="utf-8-sig")))
    assert rows[0][1:4] == ["East ft", "North ft", "Level ft"]
    assert [float(v) for v in rows[2][1:4]] == pytest.approx([6_561_700 + 40 / USFT, 1_640_420, 54 / USFT], abs=0.002)
    site.doc.post("/site/landxml/export", {"path": str(tmp_path / "out.xml")})
    root = ElementTree.parse(tmp_path / "out.xml").getroot()
    assert root.find(NS + "Units")[0].get("linearUnit") == "USSurveyFoot"
    n, e, z = (float(v) for v in root.find(".//%sCgPoint" % NS).text.split())
    assert (n, e, z) == pytest.approx((1_640_420, 6_561_700, 50 / USFT), abs=0.002)


@pytest.mark.parametrize("code, metre", [(21, USFT), (2, FT), (6, 1.0)])
def test_a_drawing_of_level_lines_alone_makes_a_surface_in_its_own_unit(site, tmp_path, code, metre):
    d = ezdxf.new()
    d.header["$INSUNITS"] = code
    for i in range(5):
        d.modelspace().add_lwpolyline([(i * 10 / metre, 0), (i * 10 / metre, 30 / metre), (i * 10 / metre, 60 / metre)], dxfattribs={"elevation": (20 + i) / metre})
    d.saveas(tmp_path / "c.dxf")
    site("survey_import", path=str(tmp_path / "c.dxf"), surface=True)
    r = site("surface_report")
    assert (r["plan_area_m2"], r["mean_m"], r["mean_slope_percent"]) == pytest.approx((40 * 60, 22, 10), abs=0.02)


@pytest.mark.parametrize("head, turned", [("", True), ("Point,Northing,Easting,Elev,Code", True), ("Point,Easting,Northing,Elev,Code", False), ("Pt,X,Y,Z,D", False)])
def test_every_way_to_read_a_point_file_agrees_on_which_column_is_north(site, tmp_path, head, turned):
    path = survey_file(tmp_path / "p.csv", head=head)
    site.doc.command("bsurface", path=path)
    by_command = at(site, 30, 10) if turned else at(site, 10, 30)
    site("survey_import", path=path, surface=True)
    by_import = at(site, 30, 10) if turned else at(site, 10, 30)
    assert by_command["z"] == by_import["z"] == pytest.approx(53.0 * M, abs=1.0)


def test_cut_and_fill_between_two_grounds_is_the_volume_of_the_wedges_between_them(site):
    old = ground(site, lambda x, y: 20 + 0.05 * x, name="Before")
    new = ground(site, lambda x, y: 20.0, step=40.0, name="After")
    r = site("surface_compare", base=old, top=new)
    wedge = 0.5 * 100 * 5 * 200
    assert (r["cut_m3"], r["fill_m3"], r["area_m2"]) == pytest.approx((wedge, wedge, 40000), abs=0.05)
    r = site("surface_compare", base=old, top=new, inside=[[0, 0], [60 * M, 0], [60 * M, 30 * M], [0, 30 * M]])
    assert (r["cut_m3"], r["fill_m3"]) == pytest.approx((0.5 * 60 * 3 * 30, 0), abs=0.02)


def test_the_volume_by_sections_is_the_volume_between_the_old_and_the_finished_ground(site):
    old = ground(site, lambda x, y: 0.02 * x + 0.03 * y, half=150)
    road = site("alignment_save", name="Road", corners=[{"x": -100 * M, "y": 0}, {"x": 100 * M, "y": 0}], profile=[[0, 1.5 * M], [200 * M, 0.5 * M]])["id"]
    by_sections = site("corridor_make", alignment=road, assembly={"lane": 3500, "lanes": 2, "shoulder": 1000, "side_slope": 2}, step=2000)["volumes"]
    new = site("corridor_finish", ids=[])["id"]
    by_ground = site("surface_compare", base=old, top=new)
    for k in ("cut_m3", "fill_m3"):
        assert by_ground[k] == pytest.approx(by_sections[k], rel=0.01, abs=2.0)


def test_areas_by_slope_and_level_and_the_grade_between_two_places(site):
    ground(site, lambda x, y: 10 + (0.10 * x if x > 0 else 0.0), name="Bent")
    r = site("surface_report", limits=[0, 5, 20])
    assert [s["area_m2"] for s in r["slopes"]] == pytest.approx([20000, 20000, 0], abs=0.1)
    assert r["slope_area_m2"] == pytest.approx(20000 + 20000 * math.hypot(1, 0.1), abs=0.1)
    assert sum(b["area_m2"] for b in r["levels"]) == pytest.approx(40000, abs=0.1) and r["mean_m"] == pytest.approx(12.5, abs=0.001)
    s = site("spots", points=[[10 * M, 0], [10 * M, 30 * M], [50 * M, 60 * M]])
    assert s["spots"][0]["slope_percent"] == pytest.approx(10, abs=0.01) and s["spots"][0]["falls_to"] == 270
    assert [(g["length_m"], g["rise_m"], g["grade_percent"]) for g in s["legs"]] == [(30.0, 0.0, 0.0), (50.0, 4.0, 8.0)]


def test_a_deed_typed_as_bearings_and_distances_makes_the_parcel_and_reads_back_the_same(site):
    deed = "N 0°00'00\" E 100.00\nN 90-00-00 E, 50.00\ncurve right 50 78.5398\nS 0 E 50\nS 90 W 100"
    made = site("parcel_courses", courses=deed, name="Lot A")
    true = 100 * 100 - (50 ** 2 - math.pi * 50 ** 2 / 4)
    assert made["parcel_area_m2"] == pytest.approx(true, abs=0.01) and made["misclosure"] < 0.001
    got = site("parcel_legal", id=made["id"])
    assert "Beginning at the point North 0.000, East 0.000;" in got["text"]
    assert "a radius of 50.00 metres, through a central angle of 90°00'00\", an arc distance of 78.54 metres" in got["text"]
    assert re.findall(r"thence ([NS] .*?), a distance of ([\d.]+)", got["text"]) == [("N 0°00'00\" E", "100.00"), ("N 90°00'00\" E", "50.00"), ("S 0°00'00\" E", "50.00"), ("S 90°00'00\" W", "100.00")]
    assert got["closure"]["area_m2"] == pytest.approx(true, abs=0.5)


def test_a_deed_that_misses_its_start_says_by_how_much(site):
    r = site("closure", courses="N 0 E 100\nN 90 E 100\nS 0 E 100.05\nN 90 W 100", unit="us-ft")
    assert (r["misclosure"], r["precision"], r["area"]) == pytest.approx((0.05, 8001, 10005), abs=0.01)
    with pytest.raises(Refused, match="do not close"):
        site("parcel_courses", courses="N 0 E 100\nN 90 E 100\nS 0 E 60")
    legs = [("2", "N 45°00'00\" E"), ("3", "S 45°00'00\" E"), ("4", "S 45-00-00 W"), ("1", "N 45 W")]
    assert site("traverse", legs=[{"to": n, "azimuth": b, "distance": 80} for n, b in legs])["misclosure_m"] == pytest.approx(0, abs=1e-9)


def test_the_profile_is_checked_against_the_distance_needed_to_stop(site):
    road = site("alignment_save", name="Road", corners=[{"x": 0, "y": 0}, {"x": 600 * M, "y": 0}], profile=[[0, 0], [200 * M, 8 * M, 100 * M], [400 * M, 0, 160 * M], [600 * M, 8 * M]])["id"]
    r = site.doc.post("/site/alignments/%s/check" % road, {"speed": 80})
    r = r.get("result", r)
    see = 0.278 * 80 * 2.5 + 0.039 * 80 ** 2 / 3.4
    assert r["stopping_sight_m"] == pytest.approx(see, abs=0.1) and r["min_k_crest"] == pytest.approx(see ** 2 / 658, abs=0.1)
    assert {(i["check"], i["station"]) for i in r["issues"]} == {("crest", 200 * M), ("sag", 400 * M)}


def test_pipes_as_laid_are_checked_for_depth_speed_and_backed_up_water(site):
    ids = [site.doc.post("/site/structures", {"at": [x * M, 0], "rim": z * M, "invert": (z - 2) * M})["result"]["id"] for x, z in ((0, 101.0), (100, 100.0))]
    site.doc.post("/site/pipes", {"from": ids[0], "to": ids[1], "diameter": 300, "invert_out": 99 * M, "invert_in": 98 * M})
    full = math.pi * 0.15 ** 2 * (0.3 / 4) ** (2 / 3) * math.sqrt(0.01) / 0.013
    site("catchment", structure=ids[0], area_ha=0, c=0, flow_l_s=full * 500)
    row = site("network_flow", tail_m=99.8)["pipes"][0]
    assert row["capacity_l_s"] == pytest.approx(full * 1000, abs=0.1)
    assert row["depth_percent"] == pytest.approx(50, abs=0.1) and row["flow_velocity_m_s"] == pytest.approx(row["velocity_m_s"], abs=0.01)
    assert row["hgl_down"] == 99.8 * M and row["hgl_up"] == pytest.approx((99.8 + 0.25 * 0.01 * 100) * M, abs=1)
    assert site.doc.get("/site")["pipes"][0]["diameter"] == 300


def test_station_equations_count_on_from_their_own_ahead_station(site, tmp_path):
    road = site("alignment_save", name="Road", corners=[{"x": 0, "y": 0}, {"x": 900 * M, "y": 0}], profile=[[0, 0], [100 * M, 1 * M], [500 * M, 2 * M], [900 * M, 0]])["id"]
    site.doc.post("/site/alignments/%s/equations" % road, {"equations": [{"back": 100 * M, "ahead": 200 * M}, {"back": 500 * M, "ahead": 1000 * M}]})
    rows = site("table", table="profile", of=road)["rows"]
    assert [r[0] for r in rows] == ["0+000.000", "0+200.000", "1+000.000", "1+400.000"]
    site.doc.post("/site/landxml/export", {"path": str(tmp_path / "r.xml")})
    got = [[float(e.get(k)) for k in ("staInternal", "staBack", "staAhead")] for e in ElementTree.parse(tmp_path / "r.xml").iter(NS + "StaEquation")]
    assert got == [[100, 100, 200], [500, 600, 1000]]


LAND = """<?xml version="1.0"?>
<LandXML xmlns="http://www.landxml.org/schema/LandXML-1.2" version="1.2" date="2026-01-01" time="00:00:00">
<Units><Imperial areaUnit="squareFoot" linearUnit="foot" volumeUnit="cubicYard" temperatureUnit="fahrenheit" pressureUnit="inHG" diameterUnit="inch"/></Units>
<Alignments><Alignment name="A" length="457.0796" staStart="0"><CoordGeom>
<Line><Start>0 0</Start><End>0 100</End></Line><Curve rot="ccw"><Start>0 100</Start><Center>100 100</Center><End>100 200</End></Curve><Line length="200"><Start>100 200</Start><End>300 200</End></Line></CoordGeom>
<Profile name="P"><ProfAlign name="D"><PVI>0 100</PVI><UnsymParaCurve lengthIn="80" lengthOut="40">200 110</UnsymParaCurve><PVI>400 90</PVI></ProfAlign></Profile></Alignment></Alignments>
<Surfaces><Surface name="EG"><Definition surfType="TIN"><Pnts><P id="1">0 0 10</P><P id="2">0 100 10</P><P id="3">100 100 10</P><P id="4">100 0 10</P><P id="5">500 500 10</P></Pnts>
<Faces><F>1 2 3 4</F><F i="1">2 5 3</F></Faces></Definition></Surface></Surfaces>
<PipeNetworks><PipeNetwork name="N" pipeNetType="storm"><Structs>
<Struct name="S1" elevRim="20" elevSump="10"><Center>0 0</Center><CircStruct diameter="48"/><Invert elev="12.5" flowDir="out" refPipe="P1"/></Struct>
<Struct name="S2" elevRim="20" elevSump="9"><Center>0 100</Center><CircStruct diameter="48"/><Invert elev="11.5" flowDir="in" refPipe="P1"/></Struct></Structs>
<Pipes><Pipe name="P1" refStart="S1" refEnd="S2"><CircPipe diameter="18"/></Pipe></Pipes></PipeNetwork></PipeNetworks></LandXML>"""


def test_a_land_xml_file_from_elsewhere_keeps_its_pipes_curves_and_hidden_faces(site, tmp_path):
    path = tmp_path / "in.xml"
    path.write_text(LAND)
    site.doc.post("/site/landxml/import", {"path": str(path)})
    s = site.doc.get("/site")
    pipe, well = s["pipes"][0], s["structures"][0]
    assert (pipe["diameter"], well["diameter"]) == pytest.approx((18 * 25.4, 48 * 25.4))
    assert (pipe["invert_out"], pipe["invert_in"]) == pytest.approx((12.5 * 304.8, 11.5 * 304.8))
    assert s["surfaces"][0]["triangles"] == 2 and site("surface_report")["plan_area_m2"] == pytest.approx(10000 * FT ** 2, abs=0.01)
    assert s["alignments"][0]["stations"][-1] / 304.8 == pytest.approx(300 + 50 * math.pi, abs=0.001)
    design = {round(r["sta"] / 304.8, 1): r["design"] / 304.8 for r in site.doc.get("/site/alignments/%s" % s["alignments"][0]["id"], step=6096)["profile"]}
    g1, g2 = 0.05, -0.10
    middle = 110 + (g2 - g1) * 80 * 40 / (2 * 120)
    near = min(design, key=lambda x: abs(x - 200))
    x = near - 200
    want = middle + ((g1 * 80 + g2 * 40) / 120) * x + (((g2 - g1) * 80 / (2 * 40 * 120)) if x > 0 else ((g2 - g1) * 40 / (2 * 80 * 120))) * x * x
    assert design[near] == pytest.approx(want, abs=0.003)


def test_a_land_xml_file_holds_what_its_schema_asks_for(site, docs, tmp_path):
    for i in (1, 2):
        ground(site, lambda x, y: i * 10.0 + 0.01 * x, name="Same name")
    first = site.doc.get("/site")["surfaces"][0]["id"]
    site.doc.post("/site/surfaces/%s/edit" % first, {"op": "boundary", "kind": "outer", "points": [[-50 * M, -50 * M], [50 * M, -50 * M], [50 * M, 50 * M], [-50 * M, 50 * M]]})
    site("alignment_save", name="Road", corners=[{"x": -80 * M, "y": 0}, {"x": 20 * M, "y": 0, "radius": 60 * M, "spiral": 20 * M}, {"x": 20 * M, "y": 90 * M}])
    a, b = (site.doc.post("/site/structures", {"at": [x * M, 0]})["result"]["id"] for x in (0, 50))
    pipe = site.doc.post("/site/pipes", {"from": a, "to": b, "diameter": 375, "invert_out": 8 * M, "invert_in": 7.7 * M})["result"]["id"]
    path = tmp_path / "out.xml"
    site.doc.post("/site/landxml/export", {"path": str(path)})
    root = ElementTree.parse(path).getroot()
    assert {"areaUnit", "linearUnit", "volumeUnit", "temperatureUnit", "pressureUnit"} <= set(root.find(NS + "Units")[0].keys())
    assert [len(list(s.iter(NS + "Boundary"))) for s in root.iter(NS + "Surface")] == [1, 0]
    assert all(e.get("edgeTrim") for e in root.iter(NS + "Boundary"))
    for tag, middle in (("Curve", "Center"), ("Spiral", "PI")):
        for e in root.iter(NS + tag):
            assert {c.tag for c in e} == {NS + "Start", NS + middle, NS + "End"}
    n, e = zip(*([float(v) for v in root.find(".//%sCurve/%s%s" % (NS, NS, t)).text.split()] for t in ("Start", "Center", "End")))
    assert [math.dist((n[1], e[1]), (n[i], e[i])) for i in (0, 2)] == pytest.approx([60, 60], abs=1e-4)
    assert {(i.get("refPipe"), i.get("flowDir"), float(i.get("elev"))) for i in root.iter(NS + "Invert")} == {(pipe, "out", 8.0), (pipe, "in", 7.7)}
    other = docs()
    other.post("/site/landxml/import", {"path": str(path)})
    back = other.get("/site")["pipes"][0]
    assert (back["diameter"], back["invert_out"], back["invert_in"]) == pytest.approx((375, 8 * M, 7.7 * M))


def test_the_heavier_contours_carry_their_level_where_they_run(site):
    ground(site, lambda x, y: 100 + 0.1 * x)
    origin = site.doc.get("/bim")["origin"] or [0, 0, 0]
    found = [(p["t"], (p["p"][0] + origin[0]) / M) for p in site.doc.get("/site/lines")["labels"] if p["c"] == "contour"]
    assert {t for t, _ in found} == {"95", "100", "105", "110"}
    assert all(x == pytest.approx((float(t) - 100) / 0.1, abs=0.01) for t, x in found)
