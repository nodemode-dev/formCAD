import xml.etree.ElementTree as ET
import zipfile

import pytest

from tests.building.ifc_files import guid, write

pytestmark = pytest.mark.bim


def parts(path):
    with zipfile.ZipFile(path) as z:
        return {n: z.read(n) for n in z.namelist()}


@pytest.mark.parametrize("version", ["2.1", "3.0"])
def test_clashes_go_out_as_bcf_and_come_back_with_their_views(docs, bim, tmp_path, version):
    doc = docs()
    far = (400000000, 200000000, 50000)
    a = write(tmp_path / "walls.ifc", [{"cls": "IfcWall", "name": "Wall", "at": (0, 0, 0), "size": (10000, 200, 3000)}], origin=far)
    b = write(tmp_path / "beams.ifc", [{"cls": "IfcBeam", "name": "Beam", "at": (1000, 100, 2000), "size": (200, 2000, 300)}], origin=far, unit="m")
    one, two = (doc.post("/bim/models", {"path": str(p)})["result"]["model"]["id"] for p in (a, b))
    assert doc.post("/bim/clash", {"a": one, "b": two})["result"]["topics"] == 1
    files = [tmp_path / "one.bcf", tmp_path / "two.bcf"]
    for f in files:
        doc.post("/bim/bcf/save", {"path": str(f), "version": version})
    first, second = parts(files[0]), parts(files[1])
    view = next(n for n in first if n.endswith(".bcfv"))
    assert ET.fromstring(first[view]).get("Guid") == ET.fromstring(second[view]).get("Guid")
    eye = [float(e.text) for e in ET.fromstring(first[view]).find(".//CameraViewPoint")]
    look = [float(e.text) for e in ET.fromstring(first[view]).find(".//CameraDirection")]
    middle = [400001.1, 200000.15, 52.15]
    far_ = sum((m - e) * d for m, e, d in zip(middle, eye, look))
    assert far_ > 1.0 and [e + d * far_ for e, d in zip(eye, look)] == pytest.approx(middle, abs=1e-3)
    assert b"walls.ifc" in first[view.split("/")[0] + "/markup.bcf"] and b"beams.ifc" in first[view.split("/")[0] + "/markup.bcf"]
    told = bim.call("bcf_read", {"path": str(files[0])})
    assert told["version"].startswith(version) and len(told["topics"]) == 1
    assert told["topics"][0]["title"] == "Clash: Wall Wall with Beam Beam" and set(told["topics"][0]["viewpoints"][0]["selection"]) == {guid("Wall"), guid("Beam")}
    colours = {c.get("IfcGuid"): host.get("Color") for host in ET.fromstring(first[view]).iter("Color") for c in host.iter("Component")}
    assert len(set(colours.values())) == 2 and set(colours) == {guid("Wall"), guid("Beam")}
    other = docs()
    other.post("/bim/models", {"path": str(a)})
    other.post("/bim/bcf/open", {"path": str(files[0])})
    back = other.get("/bim")["bcf"]["topics"][0]
    assert set(back["viewpoints"][0]["selection"]) == {guid("Wall"), guid("Beam")}
    origin = other.get("/bim")["origin"]
    assert [p + o for p, o in zip(back["viewpoints"][0]["camera"]["position"], origin)] == pytest.approx([e * 1000 for e in eye], abs=0.01)


def test_an_answered_bcf_joins_the_project_and_leaves_its_own_topics(docs, tmp_path):
    doc, other = docs(), docs()
    topics = lambda d: {t["title"]: t for t in d.get("/bim")["bcf"]["topics"]}
    camera = {"position": [0, 0, 1000], "direction": [1, 0, 0], "up": [0, 0, 1], "fov": 60}
    sent = doc.post("/bim/bcf/topics", {"title": "Move duct", "camera": camera, "comment": "Please move"})["result"]["guid"]
    quiet = doc.post("/bim/bcf/topics", {"title": "Same", "camera": camera})["result"]["guid"]
    path, answer = tmp_path / "out.bcf", tmp_path / "answer.bcf"
    doc.post("/bim/bcf/save", {"path": str(path)})
    doc.post("/bim/bcf/topics", {"title": "Only here", "camera": camera})
    doc.patch("/bim/bcf/topics/%s" % sent, {"comment": "Any news?"})
    first = other.post("/bim/bcf/open", {"path": str(path)})["result"]
    assert (first["added"], first["updated"], first["kept"]) == (2, 0, 0)
    other.patch("/bim/bcf/topics/%s" % sent, {"status": "Resolved", "comment": "Moved 200 mm"})
    other.post("/bim/bcf/save", {"path": str(answer)})
    got = doc.post("/bim/bcf/open", {"path": str(answer)})["result"]
    assert (got["topics"], got["added"], got["updated"], got["kept"]) == (3, 0, 1, 1)
    now = topics(doc)
    assert set(now) == {"Move duct", "Same", "Only here"} and now["Same"]["guid"] == quiet
    assert now["Move duct"]["status"] == "Resolved"
    assert sorted(c["text"] for c in now["Move duct"]["comments"]) == ["Any news?", "Moved 200 mm", "Please move"]
    assert len(now["Move duct"]["viewpoints"]) == 1
