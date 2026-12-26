"""Marks a person types, the stock a person asks for, and members that come without a section name."""
import re
import zipfile

import pytest

from app.building import model as M
from app.building import nc1 as NC
from app.building import steel as S
from app.building import steelmarks as K
from tests.support.engine import Refused

STEEL = "/building/steel/"


def beam(doc, y, profile="IPE300", L=5000, **more):
    return doc.post("/building/elements", {"kind": "beam", "start": [0, y], "end": [L, y], "z": 3000, "profile": profile, **more})["result"]["id"]


def test_a_typed_mark_is_on_every_equal_member_in_the_lists_and_the_files(doc, tmp_path):
    a, b, c = beam(doc, 0), beam(doc, 1000), beam(doc, 2000, "IPE200")
    doc.post(STEEL + "marks", {})
    assert set(doc.post(STEEL + "marks", {"member": a, "mark": "GB-12"})["result"]["members"]) == {a, b}
    lists = doc.get(STEEL + "lists")
    assert {(g["mark"], g["count"]) for g in lists["assemblies"]} == {("GB-12", 2), ("B102", 1)}
    out = doc.post(STEEL + "nc1", {"folder": str(tmp_path / "nc")})["files"]
    text = next(open(p).read() for p in out if p.endswith("GB-12.nc1"))
    head = NC.parse(text)["header"]
    assert head["piece"] == "GB-12" and head["quantity"] == "2"
    for bad in ("GB-12", "a mark with spaces", a):
        with pytest.raises(Refused):
            doc.post(STEEL + "marks", {"member": c, "mark": bad})
    doc.post("/save", {"path": str(tmp_path / "a.fcad")})
    doc.post(STEEL + "marks", {"member": b, "mark": ""})
    assert "GB-12" not in {g["mark"] for g in doc.get(STEEL + "lists")["assemblies"]}


def test_a_name_given_when_the_beam_is_drawn_is_its_mark_and_a_second_use_is_refused_aloud(doc):
    beam(doc, 0, name="RAF-1")
    beam(doc, 1000, "IPE200", name="RAF-1")
    got = doc.get(STEEL + "marks")
    assert [a["mark"] for a in got["assemblies"]].count("RAF-1") == 1
    assert got["refused"][0]["mark"] == "RAF-1" and "another piece" in got["refused"][0]["why"]


def test_the_exported_cut_list_uses_the_stock_and_the_saw_that_were_typed(doc, tmp_path):
    for i in range(5):
        beam(doc, i * 1000, L=2900)
    doc.post(STEEL + "lists/export", {"path": str(tmp_path / "l.xlsx"), "stock": [6000], "saw": 10})
    with zipfile.ZipFile(tmp_path / "l.xlsx") as z:
        names = z.read("xl/workbook.xml").decode()
        at = [n.split('"')[1] for n in names.split("<sheet ")[1:] for n in [n.replace("name=", "", 1)]]
        page = z.read("xl/worksheets/sheet%d.xml" % (at.index("Cut list") + 1)).decode()
        strings = z.read("xl/sharedStrings.xml").decode() if "xl/sharedStrings.xml" in z.namelist() else ""
    assert "Saw cut 10 mm, stock 6000 mm" in page + strings
    numbers = [float(v) for v in re.findall(r"<v>([0-9.]+)</v>", page)]
    assert numbers.count(6000.0) == 3 and numbers.count(190.0) == 2


@pytest.mark.parametrize("name", ["HEB300", "UPN200", "SHS100X5", "CHS168.3X8", "L100X10", "W12X26"])
def test_a_member_of_another_program_without_a_name_gets_the_section_with_its_sizes(name):
    h = M.blank()
    p = {k: v for k, v in S.profile(name).items() if k != "name"}
    e = M.add(h, {"kind": "column", "at": [0, 0], "height": 3000, "profile": p})
    left: list = []
    files = NC.pieces(h, left=left)
    assert left == [] and NC.parse(files[0][1])["header"]["profile"] == name
    assert S.known_as({"kind": "i", "w": 123, "d": 456, "tw": 7, "tf": 8}) == ""
