import math

import pytest

from app.site import align

M = 1000.0
HEAD = '<?xml version="1.0"?><LandXML xmlns="http://www.landxml.org/schema/LandXML-1.2" version="1.2"><Units><Metric linearUnit="meter"/></Units>'


def test_land_xml_brought_in_as_survey_points_names_the_road_it_leaves_out(engine, tmp_path):
    path = tmp_path / "survey.xml"
    path.write_text(HEAD + '<CgPoints><CgPoint name="1">10 20 5</CgPoint></CgPoints><Alignments><Alignment name="Bent" length="1" staStart="0"><CoordGeom><Curve rot="cw" radius="10"><Start>0 0</Start><End>0 100</End></Curve></CoordGeom></Alignment></Alignments></LandXML>', encoding="utf-8")
    doc = engine.new_doc(template="bim")
    r = doc.post("/site/do/survey_import", {"path": str(path)})["result"]
    assert r["made"] == 1 and [x["name"] for x in r["left_out"]] == ["Bent"] and "does not reach" in r["left_out"][0]["why"]


def test_a_road_of_many_elements_and_profile_points_keeps_them_all(engine, tmp_path):
    n = 1200
    at = [(10.0 * i, 3.0 * math.sin(i / 7.0)) for i in range(n + 1)]
    lines = "".join("<Line><Start>%.6f %.6f</Start><End>%.6f %.6f</End></Line>" % (a[1], a[0], b[1], b[0]) for a, b in zip(at, at[1:]))
    run = sum(math.dist(a, b) for a, b in zip(at, at[1:]))
    pvi = "".join("<PVI>%.6f %.6f</PVI>" % (run * i / n, 5 + math.sin(i / 50.0)) for i in range(n + 1))
    path = tmp_path / "long.xml"
    path.write_text(HEAD + '<Alignments><Alignment name="Long" length="1" staStart="0"><CoordGeom>%s</CoordGeom><Profile><ProfAlign name="p">%s</ProfAlign></Profile></Alignment></Alignments></LandXML>' % (lines, pvi), encoding="utf-8")
    doc = engine.new_doc(template="bim")
    assert doc.post("/site/landxml/import", {"path": str(path)})["result"]["left_out"] == []
    a = doc.get("/site")["alignments"][0]
    assert sum(e["type"] == "line" for e in a["elements"]) == n and len(a["profile"]) == n + 1
    end = doc.get("/site/alignments/" + a["id"], step=10000)["axis"][-1]
    assert (end[1] / M, end[2] / M) == pytest.approx(at[-1], abs=0.005)
    assert (a["stations"][-1] - a["stations"][0]) / M == pytest.approx(run, abs=0.01)


def test_a_road_with_too_many_parts_says_so():
    with pytest.raises(align.SiteError, match="at most 20,000 elements; this one has 20,001"):
        align.norm({"elements": [{"type": "line", "length": 1000.0}] * 20001})
    with pytest.raises(align.SiteError, match="at most 20,000 points"):
        align.norm({"elements": [{"type": "line", "length": 1000.0}], "profile": [[i, 0] for i in range(20001)]})
