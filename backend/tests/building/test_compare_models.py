import pytest

from tests.building.ifc_files import guid, read, write

pytestmark = pytest.mark.bim
SCHEMAS = ("IFC2X3", "IFC4", "IFC4X3_ADD2")
FLOORS = (("Ground", 0), ("First", 3000))


def column(name, x=0, y=0, z=0, size=(300, 300, 3000), **more):
    return {"cls": "IfcColumn", "name": name, "at": (x, y, z), "size": size, **more}


ROW = [column("C%d" % i, i * 4000) for i in range(3)]


def compared(doc, tmp_path, old, new, **how):
    paths = [write(tmp_path / ("%s.ifc" % n), items, storeys=FLOORS, **{**how, **more}) for n, (items, more) in enumerate((old, new))]
    model = doc.post("/bim/models", {"path": str(paths[0])})["result"]["model"]["id"]
    count = doc.post("/bim/compare", {"model": model, "path": str(paths[1])})["result"]
    report = doc.get("/bim/compare")
    rows = {r["name"]: r for r in report["rows"]}
    assert {k: count[k] for k in ("added", "deleted", "changed")} == {k: sum(r["change"] == k for r in rows.values()) for k in ("added", "deleted", "changed")}
    return count, rows, report


@pytest.mark.parametrize("schema", SCHEMAS)
def test_one_added_column_changes_nothing_else(docs, tmp_path, schema):
    count, rows, _r = compared(docs(), tmp_path, (ROW, {}), (ROW + [column("New", 0, 5000)], {}), schema=schema)
    assert (count["added"], count["deleted"], count["changed"]) == (1, 0, 0)
    assert rows["New"]["guid"] == guid("New") and rows["New"]["class"] == "IfcColumn" and rows["New"]["storey"] == "Ground"


@pytest.mark.parametrize("reopened", [False, True])
def test_one_column_added_in_a_building_written_by_formcad(docs, tmp_path, reopened):
    source, target = docs(), docs()
    for x in (0, 4000, 8000):
        source.post("/building/elements", {"kind": "column", "at": [x, 0], "height": 3000})
    source.post("/building/export", {"path": str(tmp_path / "a.ifc")})
    if reopened:
        source.post("/save", {"path": str(tmp_path / "house.fcad")})
        source.post("/close", {"force": True})
        source = docs.open(tmp_path / "house.fcad")
    source.post("/building/elements", {"kind": "column", "at": [0, 5000], "height": 3000})
    source.post("/building/export", {"path": str(tmp_path / "b.ifc")})
    model = target.post("/bim/models", {"path": str(tmp_path / "a.ifc")})["result"]["model"]["id"]
    count = target.post("/bim/compare", {"model": model, "path": str(tmp_path / "b.ifc")})["result"]
    assert (count["added"], count["deleted"], count["changed"]) == (1, 0, 0)


def test_what_changed_is_told_in_words(docs, tmp_path):
    old = ROW + [column("Tall", 0, 9000), column("Fire", 4000, 9000, psets={"Pset_ColumnCommon": {"FireRating": "R60", "LoadBearing": True, "Slope": 1.5}}), column("Gone", 8000, 9000),
                 {"cls": "IfcWall", "name": "Turned", "at": (0, 20000, 0), "size": (4000, 200, 3000)}, column("Up", 0, 30000)]
    new = [column("C0", 500), column("C1", 4000, 0, 250), column("C2", 8000, guid="C2", tag="77"), column("Tall", 0, 9000, size=(300, 300, 3600)),
           column("Fire", 4000, 9000, psets={"Pset_ColumnCommon": {"FireRating": "R90", "LoadBearing": True, "Slope": 1.5, "Reference": "K1"}}),
           {"cls": "IfcWall", "name": "Turned", "at": (0, 20000, 0), "size": (4000, 200, 3000), "x": (0, 1, 0)}, column("Up", 0, 30000, storey="First")]
    count, rows, _r = compared(docs(), tmp_path, (old, {}), (new, {}))
    assert (count["added"], count["deleted"], count["changed"]) == (0, 1, 7)
    told = {n: (r["what"], r["text"]) for n, r in rows.items()}
    assert told["Gone"] == ([], "")
    assert told["C0"] == (["place"], "moved 500 mm (+500 in x)")
    assert told["C1"] == (["place"], "moved 250 mm up")
    assert told["C2"] == (["properties"], "tag is 77, was empty")
    assert told["Tall"] == (["geometry"], "size 3600 x 300 x 300 mm, was 3000 x 300 x 300 mm; volume 0.324 m3, was 0.270 m3")
    assert told["Fire"] == (["properties"], "Pset_ColumnCommon.FireRating is R90, was R60; Pset_ColumnCommon.Reference is new: K1")
    assert told["Turned"][0] == ["place"] and told["Turned"][1].startswith("turned 90 degrees in plan; moved ")
    assert told["Up"] == (["place"], "moved 3000 mm up; on First now, was on Ground")


def test_the_same_model_in_another_unit_and_schema_is_unchanged(docs, tmp_path):
    count, _rows, report = compared(docs(), tmp_path, (ROW, {"schema": "IFC2X3", "unit": "mm"}), (ROW, {"schema": "IFC4", "unit": "ft"}))
    assert (count["added"], count["deleted"], count["changed"]) == (0, 0, 0)
    assert report["same"] >= 3 and report["twins"] == 0


def test_elements_that_came_back_under_new_ids_are_matched_by_kind_place_and_shape(docs, tmp_path):
    new = [{**c, "guid": "new " + c["name"]} for c in ROW] + [column("Extra", 0, 5000)]
    new[1]["tag"] = "5"
    count, rows, report = compared(docs(), tmp_path, (ROW, {}), (new, {}))
    assert (count["added"], count["deleted"], count["changed"]) == (1, 0, 1) and report["twins"] == 3
    assert rows["C1"]["text"] == "tag is 5, was empty" and rows["Extra"]["change"] == "added"
    assert (rows["C1"]["old"], rows["C1"]["guid"]) == (guid("C1"), guid("new C1"))


@pytest.mark.parametrize("schema", SCHEMAS)
def test_a_model_is_edited_saved_in_its_schema_and_read_back_by_another_reader(docs, tmp_path, bim, schema):
    doc = docs()
    path, saved = write(tmp_path / "in.ifc", ROW, schema=schema, unit="m"), tmp_path / "out.ifc"
    before = read(bim, path)
    if before is None:
        pytest.skip("the worker is a finished program, so there is no second reader")
    model = doc.post("/bim/models", {"path": str(path)})["result"]["model"]["id"]
    edit = lambda **b: doc.post("/bim/models/%s/edit" % model, b)
    edit(op="attr", guid=guid("C0"), name="Name", value="Corner")
    edit(op="pset", guid=guid("C0"), pset="Pset_ColumnCommon", values={"FireRating": "R90"})
    edit(op="pset", guid=guid("C1"), pset="Office", values={"Checked": True, "Note": "by hand", "Load": 12.5})
    edit(op="delete", guids=[guid("C2")])
    edit(op="place", object="table", at=[2000, 2000], name="Desk")
    doc.post("/bim/models/%s/save" % model, {"path": str(saved)})
    got = read(bim, saved)
    assert before["schema"].startswith(schema[:6]) and got["schema"] == before["schema"]
    assert set(got["elements"]) == {"Corner", "C1", "Desk"}
    corner, second = got["elements"]["Corner"], got["elements"]["C1"]
    assert corner["guid"] == guid("C0") and corner["box"] == [[0, 0, 0], [300, 300, 3000]] and corner["psets"]["Pset_ColumnCommon"]["FireRating"] == "R90"
    assert {k: second["psets"]["Office"][k] for k in ("Checked", "Note", "Load")} == {"Checked": True, "Note": "by hand", "Load": 12.5}
    low, high = got["elements"]["Desk"]["box"]
    assert [(a + b) / 2 for a, b in zip(low, high)][:2] == pytest.approx([2000, 2000], abs=1) and 600 < high[2] < 900
    assert [f for f in got["faults"] if f not in before["faults"]] == []


@pytest.mark.parametrize("schema", SCHEMAS)
def test_a_linked_model_of_any_schema_becomes_editable(docs, tmp_path, bim, schema):
    if schema == "IFC2X3" and bim.status()["source"] == "installed" and bim.record()["release"].startswith("0.9.0"):
        pytest.skip("the published worker 0.9.0 cannot do this")
    doc = docs()
    items = [{"cls": "IfcWall", "name": "Wall", "at": (0, 0, 0), "size": (6000, 200, 2800)}, column("Post", 3000, 2000), {"cls": "IfcFooting", "name": "Pad", "at": (3000, 4000, -500), "size": (1000, 1000, 500)}]
    model = doc.post("/bim/models", {"path": str(write(tmp_path / "in.ifc", items, schema=schema, unit="m"))})["result"]["model"]["id"]
    doc.post("/bim/models/%s/to-building" % model)
    made = {e["name"]: e for e in doc.get("/building")["elements"]}
    assert {n: e["kind"] for n, e in made.items()} == {"Wall": "wall", "Post": "column", "Pad": "freeform"}
    row = doc.get("/building/schedules/wall")["rows"][0]["cells"]
    assert (row[2], row[3], row[4]) == (6.0, 200.0, 2800.0)
