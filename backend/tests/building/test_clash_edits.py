import pytest

from tests.building.ifc_files import guid, write

pytestmark = pytest.mark.bim


def test_an_edit_saved_or_not_is_in_the_next_check(docs, tmp_path):
    doc = docs()
    rows = [{"cls": "IfcWall", "name": "Wall", "at": (0, 0, 0), "size": (10000, 200, 3000)}] + [{"cls": "IfcBeam", "name": "B%d" % i, "at": (i * 2000 + 500, 100, 2000), "size": (200, 2000, 300)} for i in range(3)]
    model = doc.post("/bim/models", {"path": str(write(tmp_path / "all.ifc", rows))})["result"]["model"]["id"]
    clashes = lambda: sorted(c["b_name"] if c["a_name"] == "Wall" else c["a_name"] for c in doc.post("/bim/clash", {"a": model, "topics": False})["result"]["clashes"])
    assert clashes() == ["B0", "B1", "B2"]
    doc.post("/bim/models/%s/edit" % model, {"op": "delete", "guids": [guid("B1")]})
    assert clashes() == ["B0", "B2"]
    doc.post("/bim/models/%s/edit" % model, {"op": "delete", "guids": [guid("B2")]})
    doc.post("/bim/models/%s/save" % model, {"path": str(tmp_path / "less.ifc")})
    assert clashes() == ["B0"]
    doc.post("/bim/models/%s/edit" % model, {"op": "attr", "guid": guid("B0"), "name": "Name", "value": "Lintel"})
    assert clashes() == ["Lintel"]
