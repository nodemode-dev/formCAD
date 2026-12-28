"""The own building against an IDS file written by hand, through the route and the typed command."""
import pytest

from tests.building.test_ifc_complete import add, house

pytestmark = pytest.mark.bim
HEAD = '''<?xml version="1.0" encoding="UTF-8"?>
<ids xmlns="http://standards.buildingsmart.org/IDS" xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:schemaLocation="http://standards.buildingsmart.org/IDS http://standards.buildingsmart.org/IDS/1.0/ids.xsd">
<info><title>Handover</title></info><specifications>%s</specifications></ids>'''


def plain(tag, v):
    return "<%s><simpleValue>%s</simpleValue></%s>" % (tag, v, tag)


def spec(name, cls, need):
    return '<specification name="%s" ifcVersion="IFC4"><applicability minOccurs="1" maxOccurs="unbounded"><entity>%s</entity></applicability><requirements>%s</requirements></specification>' % (name, plain("name", cls), need)


def prop(pset, name, kind, value=""):
    return '<property dataType="%s">%s%s%s</property>' % (kind, plain("propertySet", pset), plain("baseName", name), plain("value", value) if value else "")


def test_quantities_classes_outside_doors_and_parts_meet_an_ids_file_and_what_fails_is_named(docs, bim, tmp_path):
    doc = docs()
    ids = house(doc)
    doc.patch("/building/elements/%s" % ids["w1"], {"classification": {"system": "Uniclass 2015", "code": "EF_25_10", "title": "Walls"}})
    path = tmp_path / "handover.ids"
    path.write_text(HEAD % "".join([
        spec("Volumes", "IFCWALL", prop("Qto_WallBaseQuantities", "NetVolume", "IFCVOLUMEMEASURE")),
        spec("Lengths", "IFCBEAM", prop("Qto_BeamBaseQuantities", "Length", "IFCLENGTHMEASURE")),
        spec("Outside", "IFCWINDOW", prop("Pset_WindowCommon", "IsExternal", "IFCBOOLEAN", "true")),
        spec("Panels", "IFCPLATE", '<partOf relation="IFCRELAGGREGATES"><entity>%s</entity></partOf>' % plain("name", "IFCCURTAINWALL")),
        spec("Classes", "IFCWALL", "<classification>%s%s</classification>" % (plain("value", "EF_25_10"), plain("system", "Uniclass 2015")))]))
    out = doc.post("/building/ids-check", {"ids_path": str(path)})
    S = {s["name"]: s for s in out["specifications"]}
    assert {n: (s["status"], s["applicable"]) for n, s in S.items()} == {"Volumes": (True, 5), "Lengths": (True, 1), "Outside": (True, 1), "Panels": (True, 8), "Classes": (False, 5)}
    assert sorted(r["element"] for q in S["Classes"]["requirements"] for r in q["failed"]) == sorted(ids[k] for k in ("w0", "w2", "w3", "inner"))
    said = " ".join(map(str, doc.run("bids", str(path))["output"]))
    assert "Classes: failed, 1 of 5 pass." in said and ids["w3"] in said
    assert "Give the path of an .ids file." in str(doc.run("bids", str(tmp_path / "none.ids")))


def test_the_parts_of_a_curtain_wall_do_not_clash_with_each_other(docs, bim):
    doc = docs()
    add(doc, kind="curtain", start=[0, 0], end=[6000, 2000], height=3000, rows=3, cols=4, mullion=60, name="Front")
    got = doc.post("/bim/clash", {"a": "B", "b": "B", "mode": "intersection", "tolerance": 2, "topics": False})
    assert got["result"]["clashes"] == [] if "result" in got else got["clashes"] == []


def test_outside_doors_and_windows_are_found_by_a_sentence(docs, bim):
    doc = docs()
    house(doc)
    names = {e["id"]: e["name"] for e in doc.get("/building")["elements"]}
    ask = lambda text: sorted(names[i] for i in doc.post("/building/find", {"text": text})["ids"])
    assert ask("external doors") == ["Front door"] and ask("internal doors") == ["Inner door"]
    assert ask("external windows") == ["Window"] and ask("external walls") == ["Wall 1", "Wall 2", "Wall 3"]
