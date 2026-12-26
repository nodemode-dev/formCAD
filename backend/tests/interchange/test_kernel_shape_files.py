import re

import pytest

from tests.interchange.common import metric, ok

pytestmark = pytest.mark.kernel


def registered(monkeypatch):
    from app.interchange import files, foreign
    from app.interchange.brep import shapefile

    if ".brep" not in foreign.READERS:
        monkeypatch.setitem(foreign.READERS, ".brep", shapefile.drawing)
        monkeypatch.setattr(files, "READ_EXT", files.READ_EXT + (".brep",))


def two_boxes(docs, tmp_path):
    from app.doc.service import service
    from app.solid import work

    src = metric(docs())
    ok(src, "box", corner=[0, 0, 0], size=[10, 20, 30])
    d = service.docs[src.id].drawing
    (e,) = [e for e in d.entities("model") if e.kind == "solidbody"]
    path = tmp_path / "shape.brep"
    work.kcall("shape_save", {"id": work.worker_id(d, e), "path": str(path)}, 60)
    return src, path


def test_a_shape_file_opens_as_a_solid_with_its_volume_and_place(docs, tmp_path, monkeypatch, kernel):
    registered(monkeypatch)
    _src, path = two_boxes(docs, tmp_path)
    doc = metric(docs())
    out = ok(doc, "import", path=str(path))
    (e,) = [e for e in doc.entities() if e["kind"] == "solidbody"]
    m = doc.get("/solids/%d/massprops" % e["handle"])
    assert e["name"] == "shape" and m["volume"] == pytest.approx(6000) and m["centroid"] == pytest.approx([5, 10, 15])
    assert any("no unit" in n for n in out["report"]["notes"])


def test_a_group_of_solids_in_a_shape_file_becomes_one_body_for_each(docs, tmp_path, monkeypatch, kernel):
    registered(monkeypatch)
    _src, path = two_boxes(docs, tmp_path)
    text = path.read_text()
    at, end = text.index("TShapes "), text.rindex("\n+1 0")
    count = int(text[at + 8:text.index("\n", at)])
    shapes = re.sub(r"^([+-]\d+ \d+ ?)+\*$|^((?:[+-]\d+ \d+ )+)", lambda m: re.sub(r"([+-])(\d+) (\d+)", lambda r: "%s%d %s" % (r.group(1), int(r.group(2)) + 1, r.group(3)), m.group(0)), text[text.index("\n", at):end], flags=re.M)
    group = text[:at] + "TShapes %d" % (count + 1) + shapes.rstrip("\n") + "\nCo\n\n1100000\n+2 0 +2 1 *\n" + "\n+1 0 \n"
    group = group.replace("Locations 0", "Locations 1\n1\n1 0 0 100\n0 1 0 0\n0 0 1 0", 1)
    path.write_text(group)
    doc = metric(docs())
    ok(doc, "import", path=str(path))
    got = [e for e in doc.entities() if e["kind"] == "solidbody"]
    places = [doc.get("/solids/%d/massprops" % e["handle"])["centroid"][0] for e in got]
    assert [e["name"] for e in got] == ["shape 1", "shape 2"] and places == pytest.approx([5, 105])


def test_a_body_is_saved_as_a_shape_file_that_the_kernel_reads_back(docs, tmp_path, kernel):
    from app.doc.service import service
    from app.interchange.brep import shapefile
    from app.interchange.errors import InterchangeError, Report
    from app.solid import work

    src, _path = two_boxes(docs, tmp_path)
    out = tmp_path / "out.brep"
    shapefile.write_file(service.docs[src.id].drawing, str(out), Report(), None, service.docs[src.id])
    got = work.kcall("shape_load", {"path": str(out)}, 60)
    assert work.kcall("mass_properties", {"id": got["id"]}, 60)["volume"] == pytest.approx(6000)
    ok(src, "sphere", center=[80, 0, 0], radius=5)
    with pytest.raises(InterchangeError, match="there are 2"):
        shapefile.write_file(service.docs[src.id].drawing, str(out), Report(), None, service.docs[src.id])


def test_a_damaged_shape_file_is_refused_in_plain_words(docs, tmp_path, monkeypatch, kernel):
    from tests.interchange.common import cmd

    registered(monkeypatch)
    _src, path = two_boxes(docs, tmp_path)
    path.write_text(path.read_text()[:900])
    out = cmd(metric(docs()), "import", path=str(path))
    assert "damaged" in out["error"]
