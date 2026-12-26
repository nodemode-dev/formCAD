"""The systems of the services file come back with their members, and the COBie workbook names everything by the ids of the IFC files."""
import re
import zipfile
from xml.etree import ElementTree

import pytest

from tests.building.test_ifc_complete import FOREIGN, house

pytestmark = pytest.mark.bim


def found(path) -> dict:
    return {g: k for k, g in re.findall(r"=(IFC[A-Z0-9]+)\('([0-3][0-9A-Za-z_$]{21})'", path.read_text())}


def sheets(path) -> dict:
    """The cells of every sheet, read from the XML of the workbook."""
    tag = lambda n: n.tag.rsplit("}", 1)[-1]
    with zipfile.ZipFile(path) as z:
        tree = lambda n: ElementTree.fromstring(z.read(n))
        words = ["".join(t.text or "" for t in si.iter() if tag(t) == "t") for si in tree("xl/sharedStrings.xml")] if "xl/sharedStrings.xml" in z.namelist() else []
        names = [n.get("name") for n in tree("xl/workbook.xml").iter() if tag(n) == "sheet"]
        out = {}
        for i, name in enumerate(names):
            rows = []
            for r in (n for n in tree("xl/worksheets/sheet%d.xml" % (i + 1)).iter() if tag(n) == "row"):
                row = {}
                for c in r:
                    got = "".join(t.text or "" for t in c.iter() if tag(t) in ("v", "t"))
                    row[re.match("[A-Z]+", c.get("r")).group()] = words[int(got)] if c.get("t") == "s" else got
                rows.append(row)
            out[name] = [{rows[0][k]: v for k, v in r.items()} for r in rows[1:]]
    return out


def test_cobie_rows_and_ifc_files_share_their_ids(docs, bim, tmp_path):
    doc = docs()
    ids = house(doc)
    doc.post("/building/elements/%s/pset" % ids["w1"], {"pset": "Identity", "values": {"IfcGlobalId": FOREIGN}})
    room = next(e["id"] for e in doc.get("/building")["elements"] if e["kind"] == "space")
    doc.post("/building/zones", {"name": "Fire A", "kind": "fire", "spaces": [room]})
    system = doc.post("/systems/systems", {"name": "Supply", "type": "supply"})["result"]["id"]
    doc.post("/systems/runs", {"kind": "duct", "system": system, "path": [[0, 0, 2500], [6000, 0, 2500]], "d": 400})
    doc.post("/systems/equipment", {"kind": "fan", "system": system, "at": [1000, 1000, 2500], "size": [500, 500, 500]})
    doc.post("/building/export", {"path": str(tmp_path / "house.ifc")})
    doc.post("/systems/ifc", {"path": str(tmp_path / "air.ifc")})
    doc.post("/building/cobie", {"path": str(tmp_path / "house.xlsx")})
    known = {**found(tmp_path / "house.ifc"), **found(tmp_path / "air.ifc")}
    book = sheets(tmp_path / "house.xlsx")
    checked = 0
    for name in ("Floor", "Space", "Zone", "Component", "System"):
        for r in book[name]:
            assert known.get(r["ExtIdentifier"]) == r["ExtObject"].upper(), (name, r)
            checked += 1
    assert checked >= 1 + 2 + 1 + 15 + 1 and FOREIGN in {r["ExtIdentifier"] for r in book["Component"]}


def test_the_systems_of_a_services_file_come_back(docs, bim, tmp_path):
    from app.bim import carry

    doc = docs()
    for name, kind in (("Supply", "supply"), ("Return", "return")):
        s = doc.post("/systems/systems", {"name": name, "type": kind})["result"]["id"]
        doc.post("/systems/runs", {"kind": "duct", "system": s, "path": [[0, 0, 2500], [6000, 0, 2500]], "d": 400})
    path = tmp_path / "air.ifc"
    doc.post("/systems/ifc", {"path": str(path)})
    got = carry.ties(path.read_text())
    assert sorted(got["systems"].values()) == [["Return"], ["Supply"]]
