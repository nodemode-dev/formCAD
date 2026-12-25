import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.bim
BACKEND = Path(__file__).resolve().parents[2]


def house(doc):
    walls = [doc.post("/building/elements", {"kind": "wall", "storey": "L0", "start": a, "end": b, "thickness": 200, "height": 3000})["result"]["id"] for a, b in (([0, 0], [6000, 0]), ([6000, 0], [6000, 4000]), ([6000, 4000], [0, 4000]), ([0, 4000], [0, 0]))]
    doc.post("/building/elements", {"kind": "window", "host": walls[0], "at": 3000})
    doc.post("/building/spaces", {"storey": "L0"})
    return walls


def ids(doc, path):
    """GlobalId by tag and class of everything rooted that is not a relation, read from the text of the file."""
    import re

    doc.post("/building/export", {"path": str(path)})
    text = path.read_text(encoding="utf-8")
    found = re.findall(r"=\s*(IFC(?!REL|PROPERTYSET|ELEMENTQUANTITY)[A-Z0-9]+)\('([0-3][0-9A-Za-z_$]{21})'", text)
    assert len(found) > 8
    return sorted(found)


def test_every_ifc_id_is_the_same_after_closing_saving_as_and_reopening(doc, engine, tmp_path):
    walls = house(doc)
    first = ids(doc, tmp_path / "a.ifc")
    path, copy = tmp_path / "house.fcad", tmp_path / "copy.fcad"
    doc.post("/save", {"path": str(path)})
    doc.post("/save", {"path": str(copy)})
    doc.post("/close", {"force": True})
    again, other = engine.open_doc(path), engine.open_doc(copy)
    assert again.id != doc.id
    assert ids(again, tmp_path / "b.ifc") == first == ids(other, tmp_path / "c.ifc")
    again.post("/building/move", {"elements": [walls[1]], "dx": 500, "dy": 0})
    assert ids(again, tmp_path / "d.ifc") == first
    again.undo()
    assert ids(again, tmp_path / "e.ifc") == first
    again.post("/building/move", {"elements": [walls[1]], "dx": 0, "dy": 9000, "copy": True})
    more = ids(again, tmp_path / "f.ifc")
    assert set(first) < set(more) and len({g for _, g in more}) == len(more)


def test_a_file_without_an_id_gets_the_same_one_in_every_engine_and_is_not_marked_changed(doc, engine, tmp_path):
    from app.building import identity
    from app.doc.service import service

    house(doc)
    d = service.get(doc.id).drawing
    d.header["BUILDING"].pop("uid")
    path = tmp_path / "old.fcad"
    doc.post("/save", {"path": str(path)})
    code = "import sys; from app.doc.service import service; from app.building import identity; print(identity.of(service.open(sys.argv[1]).drawing))"
    env = {**os.environ, "FORMCAD_DATA_DIR": str(tmp_path / "data")}
    there = subprocess.run([sys.executable, "-c", code, str(path)], cwd=BACKEND, env=env, capture_output=True, text=True, check=True).stdout.split()[-1]
    again = engine.open_doc(path)
    drawing = service.get(again.id).drawing
    assert identity.of(drawing) == there and "uid" not in drawing.header["BUILDING"]
    before = ids(again, tmp_path / "a.ifc")
    assert not next(x for x in engine.docs() if x["id"] == again.id)["dirty"]
    again.patch("/building/storeys/L0", {"name": "Ground"})
    assert drawing.header["BUILDING"]["uid"] == there
    assert ids(again, tmp_path / "b.ifc") == before


def test_two_new_projects_are_two_buildings(engine, tmp_path):
    one, two = engine.new_doc(), engine.new_doc()
    house(one), house(two)
    assert not set(ids(one, tmp_path / "a.ifc")) & set(ids(two, tmp_path / "b.ifc"))
    json.dumps(one.get("/building"))


def test_a_copy_leaves_the_id_of_an_imported_element_to_the_first(doc):
    from app.building import identity
    from app.building import model as M
    from app.doc.service import service

    guid = "2O2Fr$t4X7Zf8NOew3FNr2"
    wall = doc.post("/building/elements", {"kind": "wall", "storey": "L0", "start": [0, 0], "end": [6000, 0], "psets": {"Identity": {"IfcGlobalId": guid}}})["result"]["id"]
    doc.post("/building/move", {"elements": [wall], "dx": 0, "dy": 9000, "copy": True})
    doc.post("/building/walls/%s/split" % wall, {"at": [3000, 0]})
    h = M.header(service.get(doc.id).drawing)
    assert len(h["elements"]) == 3 and identity.own(h) == {wall: guid}


def test_an_element_brings_its_id_from_a_foreign_file_and_a_worker_that_does_not_know_that_still_writes_lasting_ids(doc, tmp_path):
    from app.building import export, identity
    from app.building import model as M
    from app.doc.service import service

    guid = "2O2Fr$t4X7Zf8NOew3FNr2"
    walls = house(doc)
    doc.post("/building/elements/%s/pset" % walls[0], {"pset": "Identity", "values": {"IfcGlobalId": guid}})
    assert ("IFCWALL", guid) in ids(doc, tmp_path / "a.ifc")
    d = service.get(doc.id).drawing
    sent = export.payload(M.header(d), "x.ifc", key=identity.of(d))
    assert sent["project"]["key"] == d.header["BUILDING"]["uid"] and [e["id"] for e in sent["elements"] if e.get("guid")] == [walls[0]]


def test_a_site_without_a_building_keeps_its_ids_too(doc, engine, tmp_path):
    import re

    pts = [[x * 1000.0, y * 1000.0, x * 10.0] for x in range(5) for y in range(5)]
    doc.post("/site/surfaces", {"points": pts, "name": "Ground"})
    path = tmp_path / "site.fcad"

    def read(it, name):
        it.post("/site/ifc", {"path": str(tmp_path / name)})
        return sorted(re.findall(r"=IFC(?!REL|PROP)[A-Z0-9]+\('([0-3][0-9A-Za-z_$]{21})'", (tmp_path / name).read_text(encoding="utf-8")))

    first = read(doc, "a.ifc")
    doc.post("/save", {"path": str(path)})
    assert len(first) >= 3 and read(engine.open_doc(path), "b.ifc") == first


def test_pipes_and_ducts_without_a_building_keep_their_ids_too(doc, engine, tmp_path):
    import re

    system = doc.post("/systems/systems", {"name": "Air", "type": "supply"})["result"]["id"]
    doc.post("/systems/runs", {"kind": "duct", "system": system, "path": [[0, 0, 2500], [6000, 0, 2500]], "d": 400})
    path = tmp_path / "air.fcad"

    def read(it, name):
        it.post("/systems/ifc", {"path": str(tmp_path / name)})
        return sorted(re.findall(r"=IFC(?!REL|PROP)[A-Z0-9]+\('([0-3][0-9A-Za-z_$]{21})'", (tmp_path / name).read_text(encoding="utf-8")))

    first = read(doc, "a.ifc")
    doc.post("/save", {"path": str(path)})
    assert len(first) >= 4 and read(engine.open_doc(path), "b.ifc") == first
