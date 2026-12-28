import math

import pytest

FT = 0.3048
USFT = 1200 / 3937
UNITS = {"meter": ('<Metric linearUnit="meter" areaUnit="squareMeter" volumeUnit="cubicMeter" diameterUnit="millimeter"/>', 1.0, 0.001),
         "foot": ('<Imperial linearUnit="foot" areaUnit="squareFoot" volumeUnit="cubicYard" diameterUnit="inch"/>', FT, 0.0254),
         "USSurveyFoot": ('<Imperial linearUnit="USSurveyFoot" areaUnit="squareFoot" volumeUnit="cubicYard" diameterUnit="foot"/>', USFT, USFT)}


def land_xml(unit, count, pipes, east=0.0, north=0.0, points=False):
    head, m, d = UNITS[unit]
    out = ['<?xml version="1.0"?><LandXML xmlns="http://www.landxml.org/schema/LandXML-1.2" version="1.2" date="2026-12-26" time="10:00:00"><Units>%s</Units>' % head]
    if points:
        out.append('<CgPoints><CgPoint name="1">%.4f %.4f 100.0</CgPoint></CgPoints>' % (north, east))
    out.append('<PipeNetworks><PipeNetwork name="Storm" pipeNetType="storm"><Structs>')
    for i in range(count):
        out.append('<Struct name="S%d" desc="MH %d" elevRim="%.4f" elevSump="%.4f"><Center>%.4f %.4f</Center><CircStruct diameter="%.5f"/></Struct>' % (i, i, 20 / m, (17 - i * 0.1) / m, north + 5 * i / m, east + 40 * i / m, 1.2 / d))
    out.append("</Structs><Pipes>")
    for i in range(count - 1 if pipes else 0):
        out.append('<Pipe name="P%d" refStart="S%d" refEnd="S%d"><CircPipe diameter="%.5f"/></Pipe>' % (i, i, i + 1, 0.45 / d))
    return "".join(out) + "</Pipes></PipeNetwork></PipeNetworks></LandXML>"


PLACES = [(0.0, 0.0), (500000.0, 4500000.0), (3120000.0, 13840000.0), (-737000.0, -1118000.0)]


def check(doc, path, unit, count, pipes, east, north, points=False):
    path.write_text(land_xml(unit, count, pipes, east, north, points), encoding="utf-8")
    doc.post("/site/landxml/import", {"path": str(path)})
    s = doc.get("/site")
    assert len(s["structures"]) == count and len(s["pipes"]) == (count - 1 if pipes else 0)
    first, last = s["structures"][0], s["structures"][-1]
    assert math.dist(first["at"], last["at"]) == pytest.approx(math.hypot(40, 5) * 1000 * (count - 1), abs=2)
    assert first["rim"] == pytest.approx(20000, abs=1) and first["diameter"] == pytest.approx(1200, abs=1)
    o = (s["geo"].get("origin") or [0, 0])[:2] if s.get("geo") else [0, 0]
    assert [first["at"][k] / 1000 / UNITS[unit][1] + o[k] for k in (0, 1)] == pytest.approx([east, north], abs=0.01)
    assert max(abs(v) for v in first["at"]) < 1e6
    return s


CASES = [(u, n, p, *PLACES[(i + j) % 4]) for i, u in enumerate(UNITS) for j, (n, p) in enumerate([(1, False), (2, True), (2, False), (3, True), (10, True), (10, False), (2, True), (3, False)])]


@pytest.mark.parametrize("unit, count, pipes, east, north", CASES)
def test_manholes_come_in_from_any_place_on_the_map(engine, tmp_path, unit, count, pipes, east, north):
    check(engine.new_doc(template="bim"), tmp_path / "net.xml", unit, count, pipes, east, north)


@pytest.mark.parametrize("unit", list(UNITS))
def test_survey_points_beside_manholes_do_not_stop_the_file(engine, tmp_path, unit):
    s = check(engine.new_doc(template="bim"), tmp_path / "net.xml", unit, 4, True, 500000.0, 4500000.0, points=True)
    assert s["point_count"] == 1 and s["points"][0]["x"] == pytest.approx(s["structures"][0]["at"][0], abs=1)


def test_a_network_in_map_coordinates_goes_out_and_comes_back(engine, tmp_path):
    doc = engine.new_doc(template="bim")
    s = check(doc, tmp_path / "net.xml", "USSurveyFoot", 5, True, 3120000.0, 13840000.0)
    out = tmp_path / "out.xml"
    doc.post("/site/landxml/export", {"path": str(out)})
    other = engine.new_doc(template="bim")
    other.post("/site/landxml/import", {"path": str(out)})
    t = other.get("/site")
    assert len(t["structures"]) == 5 and len(t["pipes"]) == 4
    for a, b in zip(s["structures"], t["structures"]):
        shift = [(s["geo"]["origin"][k] - t["geo"]["origin"][k]) * USFT * 1000 for k in (0, 1)]
        assert [a["at"][k] + shift[k] for k in (0, 1)] == pytest.approx(b["at"], abs=1) and a["rim"] == pytest.approx(b["rim"], abs=1)
