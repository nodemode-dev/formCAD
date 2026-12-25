from xml.etree import ElementTree

import pytest

FT = 0.3048
SURVEY_FT = 1200.0 / 3937.0


def points_file(path, east=0.0, north=0.0):
    rows = ["P,N,E,Z,CODE"]
    n = 1
    for i in range(6):
        for j in range(5):
            x, y = i * 20.0, j * 20.0
            rows.append("%d,%.3f,%.3f,%.3f,GS" % (n, north + y, east + x, 100.0 + 0.1 * x))
            n += 1
    path.write_text("\n".join(rows), encoding="utf-8")
    return path


def test_each_trade_opens_in_its_own_area_and_keeps_it_in_the_file(engine, tmp_path):
    for template, area in (("review", "review"), ("takeoff", "takeoff"), ("civil", "site"), ("steel", "steel"), ("bim", "model")):
        doc = engine.new_doc(template=template)
        assert doc.summary["kind"] == "bim" and not doc.summary["dirty"]
        assert doc.get("/bim")["area"] == area
        path = tmp_path / (template + ".fcad")
        doc.post("/save", {"path": str(path)})
        doc.post("/close", {"force": True})
        assert engine.open_doc(path).get("/bim")["area"] == area


def test_steel_starts_with_a_grid_two_levels_and_steel_sections_to_draw_with(engine):
    doc = engine.new_doc(template="steel")
    b = doc.get("/building")
    assert [(g["name"], g["axis"], g["offset"]) for g in b["grids"]] == [("1", "x", 0), ("2", "x", 6000), ("3", "x", 12000), ("4", "x", 18000), ("A", "y", 0), ("B", "y", 6000), ("C", "y", 12000)]
    assert [(s["elevation"], s["height"]) for s in b["storeys"]] == [(0, 4000), (4000, 4000)]
    kinds = {t["kind"]: t["id"] for t in b["types"]}
    made = doc.post("/building/elements", {"kind": "column", "at": [6000, 6000], "storey": "L0", "type": kinds["column"]})["result"]
    assert made["profile"]["name"] == "HEB200" and (made["profile"]["w"], made["profile"]["d"]) == (200, 200)
    assert b["elements"] == []


@pytest.mark.parametrize("unit, k", [("Metres", 1.0), ("Feet", FT), ("Survey", SURVEY_FT)])
def test_a_survey_file_gives_the_ground_its_true_size_in_every_unit(engine, tmp_path, unit, k):
    doc = engine.new_doc(template="civil")
    doc.command("surveyfile", path=str(points_file(tmp_path / "ground.csv")), unit=unit)
    assert not doc.error()
    s = doc.last["result"]["surface"]
    assert s["points"] == 30
    assert [z / 1000.0 for z in s["z"]] == pytest.approx([100.0 * k, 110.0 * k], abs=0.001)
    out = tmp_path / "ground.xml"
    doc.post("/site/landxml/export", {"path": str(out)})
    root = ElementTree.parse(out).getroot()
    said = next(p.get("linearUnit") for p in root.iter() if p.get("linearUnit"))
    assert said == {"Metres": "meter", "Feet": "foot", "Survey": "USSurveyFoot"}[unit]
    pts = [[float(v) for v in p.text.split()] for p in root.iter() if p.tag.endswith("}P")]
    assert len(pts) == 30 and [max(c) - min(c) for c in zip(*pts)] == pytest.approx([80.0, 100.0, 10.0], abs=0.001)
    doc.post("/undo")
    assert not doc.get("/site")["surfaces"]


def test_a_feet_survey_on_state_plane_numbers_comes_back_in_feet_and_a_second_file_lands_beside_it(engine, tmp_path):
    doc = engine.new_doc(template="civil")
    doc.command("surveyfile", path=str(points_file(tmp_path / "a.csv", east=2_000_000.0, north=700_000.0)), unit="Survey")
    assert not doc.error(), doc.error()
    doc.command("surveyfile", path=str(points_file(tmp_path / "b.csv", east=2_000_100.0, north=700_000.0)), unit="Survey")
    assert not doc.error(), doc.error()
    out = tmp_path / "ground.xml"
    doc.post("/site/landxml/export", {"path": str(out)})
    root = ElementTree.parse(out).getroot()
    ns = {"l": root.tag.split("}")[0].strip("{")}
    assert root.find(".//l:Imperial", ns).get("linearUnit") == "USSurveyFoot"
    pts = [[float(v) for v in p.text.split()] for p in root.findall(".//l:Pnts/l:P", ns)]
    assert min(p[0] for p in pts) == pytest.approx(700_000.0, abs=0.01) and max(p[0] for p in pts) == pytest.approx(700_080.0, abs=0.01)
    assert min(p[1] for p in pts) == pytest.approx(2_000_000.0, abs=0.01) and max(p[1] for p in pts) == pytest.approx(2_000_200.0, abs=0.01)
    assert min(p[2] for p in pts) == pytest.approx(100.0, abs=0.001) and max(p[2] for p in pts) == pytest.approx(110.0, abs=0.001)


def test_a_survey_file_is_refused_in_a_drawing_and_with_an_unknown_unit(engine, tmp_path):
    path = str(points_file(tmp_path / "ground.csv"))
    plain = engine.new_doc()
    plain.command("surveyfile", path=path)
    assert "civil site" in plain.error()
    civil = engine.new_doc(template="civil")
    civil.command("surveyfile", path=path, unit="yards")
    assert "metres, feet or survey" in civil.error()
    civil.command("surveyfile", path=str(tmp_path / "none.csv"))
    assert "no file" in civil.error()
