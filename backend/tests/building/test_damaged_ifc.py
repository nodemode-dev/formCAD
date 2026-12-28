"""A damaged IFC file says so however it is opened, and its original outlives every save of an older worker."""
import pytest

from tests.building.test_ifc_opening import steps  # noqa: F401
from tests.support.engine import Refused
from tests.support.ifctext import Ifc


def wall_file(path):
    f = Ifc()
    wall = f.wall("W", [f.push(f.rectangle(5000, 200, 2500), 3000)])
    f.write(path)
    return wall


def test_a_damaged_file_opened_as_a_project_says_what_is_missing(engine, steps, tmp_path):  # noqa: F811
    path = tmp_path / "bad.ifc"
    wall_file(path)
    assert "notice" not in engine.post("/api/docs/open", {"path": str(path)})
    path.write_text(path.read_text().replace(".MILLI.", ".MILI.", 1))
    opened = engine.post("/api/docs/open", {"path": str(path)})
    assert "could not be read" in opened["notice"]
    assert "could not be read" in engine.get("/api/docs/%s/bim" % opened["id"])["models"][0]["damage"]


def test_a_unit_written_inside_its_record_outlives_a_save(docs, bim, tmp_path):
    path = tmp_path / "foot.ifc"
    wall = wall_file(path)
    unit = "IFCCONVERSIONBASEDUNIT(IFCDIMENSIONALEXPONENTS(1,0,0,0,0,0,0),.LENGTHUNIT.,'FOOT',IFCMEASUREWITHUNIT(IFCLENGTHMEASURE(0.3048),IFCSIUNIT(*,.LENGTHUNIT.,$,.METRE.)))"
    text = path.read_text()
    si = next(line for line in text.splitlines() if "IFCSIUNIT" in line and "LENGTHUNIT" in line)
    path.write_text(text.replace(si, "%s=%s;" % (si.split("=")[0], unit)))
    doc = docs()
    url = "/bim/models/%s" % doc.post("/bim/models", {"path": str(path)})["result"]["model"]["id"]
    for name, target in (("One", ""), ("Two", str(tmp_path / "copy.ifczip"))):
        doc.post(url + "/edit", {"op": "attr", "id": wall, "name": "Name", "value": name})
        doc.post(url + "/save", {"path": target})
        from app.bim import ifctext

        saved = ifctext.read(target or str(path)).decode()
        assert unit in saved and name in saved


def test_a_file_that_stops_before_its_end_says_so_and_is_not_written_over(docs, bim, tmp_path):
    path = tmp_path / "cut.ifc"
    wall = wall_file(path)
    path.write_text(path.read_text().split("ENDSEC;\nEND-ISO")[0])
    doc = docs()
    made = doc.post("/bim/models", {"path": str(path)})["result"]
    assert "stops before its end" in made["summary"]["damage"]
    url = "/bim/models/%s" % made["model"]["id"]
    doc.post(url + "/edit", {"op": "attr", "id": wall, "name": "Name", "value": "One"})
    with pytest.raises(Refused, match="under a new name"):
        doc.post(url + "/save", {})
    doc.post(url + "/save", {"path": str(tmp_path / "whole.ifc")})


def test_the_original_is_kept_through_every_save_of_an_older_worker(docs, bim, tmp_path, monkeypatch):
    from app.bim import opening

    monkeypatch.setattr(opening, "can_step", lambda: False)
    path = tmp_path / "old.ifc"
    wall = wall_file(path)
    before = path.read_bytes()
    doc = docs()
    url = "/bim/models/%s" % doc.post("/bim/models", {"path": str(path)})["result"]["model"]["id"]
    for name in ("One", "Two", "Three"):
        doc.post(url + "/edit", {"op": "attr", "id": wall, "name": "Name", "value": name})
        doc.post(url + "/save", {})
        assert (tmp_path / "old.ifc.bak").read_bytes() == before
    again = docs()
    url = "/bim/models/%s" % again.post("/bim/models", {"path": str(path)})["result"]["model"]["id"]
    again.post(url + "/edit", {"op": "attr", "id": wall, "name": "Name", "value": "Four"})
    again.post(url + "/save", {})
    assert (tmp_path / "old.ifc.bak").read_bytes() == before and (tmp_path / "old.ifc.2.bak").is_file()
    assert b"Four" in path.read_bytes() and b"Three" in (tmp_path / "old.ifc.2.bak").read_bytes()
