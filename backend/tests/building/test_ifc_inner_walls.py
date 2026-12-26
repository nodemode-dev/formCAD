"""Every drawn wall starts as an external one. What lies inside the building goes out as internal, with its doors and its rooms."""
import pytest

from tests.building.test_ifc_complete import BOX, add, read

pytestmark = pytest.mark.bim


def drawn(doc, close=True) -> dict:
    ids = {}
    for i, (a, b) in enumerate(list(zip(BOX, BOX[1:] + BOX[:1]))[: 4 if close else 3]):
        ids["w%d" % i] = add(doc, kind="wall", start=a, end=b, thickness=300, height=3000, name="Wall %d" % i, external=True)
    ids["inner"] = add(doc, kind="wall", start=[5000, 0], end=[5000, 8000], thickness=100, height=3000, name="Inner", external=True)
    ids["short"] = add(doc, kind="wall", start=[5000, 4000], end=[9000, 4000], thickness=100, height=3000, name="Short", external=True)
    add(doc, kind="door", host=ids["w0"], at=2000, width=1000, height=2100, name="Front door")
    add(doc, kind="door", host=ids["inner"], at=2000, width=900, height=2100, name="Inner door")
    ids["garden"] = add(doc, kind="wall", start=[20000, 0], end=[24000, 0], thickness=200, height=1800, name="Garden", external=True)
    return ids


def marks(got: dict) -> dict:
    return {n: next(v["IsExternal"] for k, v in e["sets"].items() if k.endswith("Common")) for n, e in got["elements"].items() if e["class"] in ("IfcWall", "IfcDoor")}


@pytest.mark.parametrize("schema", ["IFC2X3", "IFC4"])
def test_walls_and_doors_inside_a_closed_building_go_out_as_internal(docs, bim, tmp_path, schema):
    doc = docs()
    drawn(doc)
    doc.post("/building/spaces", {"storey": "L0"})
    path = tmp_path / "house.ifc"
    out = doc.post("/building/export", {"path": str(path), "schema_name": schema})
    got = read(bim, path)
    assert marks(got) == {**{"Wall %d" % i: True for i in range(4)}, "Garden": True, "Front door": True, "Inner": False, "Short": False, "Inner door": False}
    how = {(b["element"], b["how"][1]) for b in got["bounds"] if b["class"] != "IfcVirtualElement"}
    assert ("Inner", "INTERNAL") in how and ("Inner door", "INTERNAL") in how and ("Wall 1", "EXTERNAL") in how and ("Front door", "EXTERNAL") in how
    assert not {("Inner", "EXTERNAL"), ("Short", "EXTERNAL"), ("Inner door", "EXTERNAL")} & how
    assert out["notes"] == ["2 walls lie inside the building but are marked external. The file calls them internal: Inner, Short."]
    names = {e["id"]: e["name"] for e in doc.get("/building")["elements"]}
    assert sorted(names[i] for i in doc.post("/building/find", {"text": "internal walls"})["ids"]) == ["Inner", "Short"]


def test_the_mark_counts_while_the_outline_is_open_and_where_the_type_is_made_for_outside(docs, bim, tmp_path):
    doc = docs()
    drawn(doc, close=False)
    path = tmp_path / "open.ifc"
    assert len(doc.post("/building/export", {"path": str(path)})["notes"]) == 1
    assert [n for n, outer in marks(read(bim, path)).items() if not outer] == ["Short"], "only the right half is closed"
    doc = docs()
    ids = drawn(doc)
    kind = doc.post("/building/types", {"kind": "wall", "name": "Court wall", "external": True, "layers": [{"material": "Brick", "thickness": 100, "function": "structure"}]})["result"]["id"]
    doc.post("/building/types/assign", {"elements": [ids["inner"]], "type": kind})
    doc.post("/building/export", {"path": str(path)})
    got = marks(read(bim, path))
    assert got["Inner"] is True and got["Short"] is False
