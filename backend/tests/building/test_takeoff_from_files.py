import math

import pytest

from tests.support.engine import Refused

HEAD = "ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION((''),'2;1');\nFILE_NAME('a','',(''),(''),'','','');\nFILE_SCHEMA(('IFC4'));\nENDSEC;\nDATA;\n"


def ifc(path, area=12.0, units="#2=IFCSIUNIT(*,.LENGTHUNIT.,.MILLI.,.METRE.);\n#3=IFCSIUNIT(*,.AREAUNIT.,$,.SQUARE_METRE.);\n#4=IFCSIUNIT(*,.VOLUMEUNIT.,$,.CUBIC_METRE.);\n", length=4000.0):
    """Two walls of one type on one storey, a door without quantities, and an opening that is not to be counted."""
    path.write_text(HEAD + "#1=IFCUNITASSIGNMENT((#2,#3,#4));\n" + units + """#10=IFCBUILDING('b',$,'House',$,$,$,$,$,.ELEMENT.,$,$,$);
#11=IFCBUILDINGSTOREY('s',$,'Level 1; upper',$,$,$,$,$,.ELEMENT.,0.);
#12=IFCRELAGGREGATES('r0',$,$,$,#10,(#11));
#20=IFCWALL('w1',$,'Basic Wall:1',$,$,$,$,$,$);
#21=IFCWALL('w2',$,'Basic Wall:2',$,$,$,$,$,$);
#22=IFCDOOR('d1',$,'T\\X2\\00FC\\X0\\r:9',$,$,$,$,$,2100.,900.,$,$,$);
#23=IFCOPENINGELEMENT('o1',$,'Hole',$,$,$,$,$,$);
#24=IFCWALLTYPE('t1',$,'Brick 200',$,$,$,$,$,$,.STANDARD.);
#25=IFCRELDEFINESBYTYPE('r1',$,$,$,(#20,#21),#24);
#26=IFCRELCONTAINEDINSPATIALSTRUCTURE('r2',$,$,$,(#20,#21,#22),#11);
#30=IFCQUANTITYAREA('NetSideArea',$,$,%r,$);
#31=IFCQUANTITYLENGTH('Length',$,$,%r,$);
#32=IFCQUANTITYVOLUME('NetVolume',$,$,2.4,$);
#33=IFCQUANTITYAREA('GrossSideArea',$,$,99.,$);
#34=IFCELEMENTQUANTITY('q1',$,'Qto_WallBaseQuantities',$,$,(#30,#31,#32,#33));
#35=IFCRELDEFINESBYPROPERTIES('r3',$,$,$,(#20,#21),#34);
ENDSEC;
END-ISO-10303-21;
""" % (area, length), encoding="utf-8")
    return str(path)


def test_an_ifc_model_gives_its_quantities_without_the_bim_worker(engine, doc, tmp_path):
    path = ifc(tmp_path / "house.ifc")
    got = {g["name"]: g for g in engine.post("/api/review/takeoff/file", {"path": path})["groups"]}
    wall = got["Wall: Brick 200"]
    assert wall["values"] == {"m2": 24, "m": 8, "m3": 4.8, "each": 2} and wall["storey"] == "Level 1; upper" and wall["unit"] == "m2"
    assert got["Door: Tür"]["values"] == {"each": 1} and len(got) == 2
    doc.post("/review/takeoff/file", {"path": path, "keys": [wall["key"]]})
    row = doc.get("/review")["takeoff"]["items"][0]
    assert row["quantity"] == 24 and row["unseen"] and row["file"] == "house.ifc"
    doc.patch("/review/takeoff/items/%s" % row["id"], {"unit_cost": 50, "gives": "volume"})
    assert doc.get("/review")["takeoff"]["total"] == 4.8 * 50
    doc.patch("/review/takeoff/items/%s" % row["id"], {"gives": "area"})
    ifc(tmp_path / "house.ifc", area=15.0)
    again = doc.post("/review/takeoff/file/again", {"file": "house.ifc"})["result"]
    assert [(r["was"], r["now"]) for r in again["changed"]] == [(24, 30)] and again["fresh"] == ["Door: Tür"]
    assert doc.get("/review")["takeoff"]["total"] == 30 * 50


def test_an_ifc_model_in_feet_is_converted(engine, doc, tmp_path):
    foot = ("#2=IFCCONVERSIONBASEDUNIT(#5,.LENGTHUNIT.,'FOOT',#6);\n#5=IFCDIMENSIONALEXPONENTS(1,0,0,0,0,0,0);\n#6=IFCMEASUREWITHUNIT(IFCLENGTHMEASURE(0.3048),#7);\n#7=IFCSIUNIT(*,.LENGTHUNIT.,$,.METRE.);\n"
            "#3=IFCCONVERSIONBASEDUNIT(#5,.AREAUNIT.,'SQUARE FOOT',#8);\n#8=IFCMEASUREWITHUNIT(IFCAREAMEASURE(0.09290304),#9);\n#9=IFCSIUNIT(*,.AREAUNIT.,$,.SQUARE_METRE.);\n#4=IFCSIUNIT(*,.VOLUMEUNIT.,$,.CUBIC_METRE.);\n")
    got = engine.post("/api/review/takeoff/file", {"path": ifc(tmp_path / "feet.ifc", 100.0, foot, 10.0)})["groups"]
    wall = next(g for g in got if g["what"] == "Wall")
    assert wall["values"]["m2"] == pytest.approx(2 * 9.290304) and wall["values"]["m"] == pytest.approx(2 * 3.048)


@pytest.mark.parametrize("ext", ["dxf", "dwg"])
def test_a_drawing_gives_blocks_lengths_and_areas_by_layer(engine, doc, tmp_path, ext):
    src = engine.new_doc(template="drawing-mm-a3")
    src.type("-LAYER", "M", "PIPES", "")
    src.type("LINE", "0,0", "3000,4000", "")
    src.type("ARC", "C", "0,0", "1000,0", "0,1000")
    src.type("-LAYER", "M", "FLOOR", "")
    src.type("RECTANG", "0,0", "6000,5000")
    src.type("CIRCLE", "9000,9000", "100")
    src.type("-BLOCK", "Lamp", "9000,9000", "L", "")
    for x in (1000, 2000, 3000):
        src.type("-INSERT", "Lamp", "%d,500" % x, "1", "1", "0")
    path = tmp_path / ("plan." + ext)
    src.save(path)
    look = engine.post("/api/review/takeoff/file", {"path": str(path)})
    got = {g["name"]: g for g in look["groups"]}
    assert got["Lamp"]["values"]["each"] == 3
    assert got["PIPES, length"]["values"]["m"] == pytest.approx(5 + math.pi / 2, abs=1e-6)
    assert got["FLOOR, closed outlines"]["values"]["m2"] == pytest.approx(30, abs=1e-6)
    doc.post("/review/takeoff/file", {"path": str(path)})
    names = {r["name"]: r["quantity"] for r in doc.get("/review")["takeoff"]["items"]}
    assert names["Lamp"] == 3 and names["FLOOR, closed outlines"] == pytest.approx(30, abs=1e-6)
    with pytest.raises(Refused, match="No quantity comes from"):
        doc.post("/review/takeoff/file/again", {"file": "other.dxf"})


def test_two_files_of_one_name_are_kept_apart_and_the_building_leaves_them_alone(doc, tmp_path):
    for n, area in (("a", 10.0), ("b", 20.0)):
        (tmp_path / n).mkdir()
        doc.post("/review/takeoff/file", {"path": ifc(tmp_path / n / "house.ifc", area=area)})
    doc.post("/review/takeoff/model")
    got = {(r["file"], r["name"]): r["quantity"] for r in doc.get("/review")["takeoff"]["items"]}
    assert got["house.ifc", "Wall: Brick 200"] == 20 and got["house.ifc (2)", "Wall: Brick 200"] == 40


def test_an_agent_does_the_bid_with_one_command(engine, doc, tmp_path):
    path = ifc(tmp_path / "house.ifc")

    def job(what, **values):
        got = doc.command("takeoffjob", what=what, values=values)
        assert "result" in got, got.get("error")
        return got["result"]

    assert {g["what"] for g in job("file", path=path, look=True)["groups"]} == {"Wall", "Door"}
    ids = job("file", path=path)["items"]
    doc.patch("/review/takeoff/items", {"ids": ids, "values": {"unit_cost": 10, "trade": "Shell"}})
    assert job("bid")["direct"] == 24 * 10 + 1 * 10
    job("markups", lines=[{"id": "overhead", "percent": 0}, {"id": "profit", "percent": 20}, {"id": "tax", "percent": 0}])
    assert job("bid")["total"] == 300
    assert job("letter_write", path=str(tmp_path / "bid.docx"))["total"] == 300
    doc.undo()
    assert job("bid")["total"] == 250 * 1.1 * 1.08
    assert job("summary", by="trade")["groups"][0]["name"] == "Shell" and job("units", units="imperial")["units"] == "imperial"
    assert {r["name"] for r in job("compare")["rows"]} == {"Wall: Brick 200", "Door: T\u00fcr"}
    assert job("export", path=str(tmp_path / "all.pdf"))["pages"] == 1 and (tmp_path / "all.pdf").read_bytes()[:5] == b"%PDF-"
    assert "what is one of" in doc.command("takeoffjob", what="dance")["error"]
