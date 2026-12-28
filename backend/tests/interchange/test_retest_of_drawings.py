import math
import time

import ezdxf
import pytest
from ezdxf.math import OCS, Vec3

from app.interchange import dxf_read, dxf_write
from app.interchange.errors import Report
from tests.interchange.common import metric, ok


def read(path):
    report = Report()
    return dxf_read.read_file(str(path), report=report)[0], report


@pytest.mark.parametrize("ending", ["dxf", "dwg"])
def test_an_attribute_keeps_a_text_style_of_its_own(docs, tmp_path, ending):
    doc = ezdxf.new("R2018")
    doc.styles.add("Plain", font="arial.ttf")
    doc.styles.add("Fancy", font="times.ttf")
    b = doc.blocks.new("DOOR")
    b.add_attdef("NO", (1, 1), "x", height=2, dxfattribs={"style": "Plain"})
    b.add_attdef("KIND", (1, 4), "y", height=2, dxfattribs={"style": "Plain"})
    ref = doc.modelspace().add_blockref("DOOR", (10, 10), {"rotation": 30})
    ref.add_auto_attribs({"NO": "7", "KIND": "oak"})
    ref.attribs[0].dxf.style = "Fancy"
    doc.saveas(tmp_path / "a.dxf")
    d = docs.open(tmp_path / "a.dxf")
    for name in ("b", "c"):
        ok(d, "saveas", path=str(tmp_path / (name + "." + ending)))
        d = docs.open(tmp_path / (name + "." + ending))
    ok(d, "saveas", path=str(tmp_path / "last.dxf"))
    (out,) = ezdxf.readfile(tmp_path / "last.dxf").modelspace().query("INSERT")
    assert [(a.dxf.tag, a.dxf.text, a.dxf.style) for a in out.attribs] == [("NO", "7", "Fancy"), ("KIND", "oak", "Plain")]
    assert all(Vec3(a.dxf.insert).isclose(b.dxf.insert, abs_tol=1e-6) for a, b in zip(ref.attribs, out.attribs))


@pytest.mark.parametrize("normal", [(0, -1, 0), (1, 1, 1), (0.2, 0.5, -0.8)])
def test_tilted_blocks_with_attributes_or_in_rows_stand_and_move_right(tmp_path, normal):
    doc = ezdxf.new("R2018")
    m, a = doc.modelspace(), {"extrusion": normal}
    b = doc.blocks.new("B")
    b.add_line((0, 0), (5, 0))
    b.add_attdef("NO", (1, 1), "x", height=1)
    ref = m.add_blockref("B", (4, 5, 6), {**a, "rotation": 20})
    ref.add_attrib("NO", "12", (7, 8, 6), {**a, "height": 1, "rotation": 20})
    m.add_blockref("B", (1, 2, 3), {**a, "row_count": 2, "column_count": 3, "row_spacing": 7, "column_spacing": 9})
    doc.saveas(tmp_path / "a.dxf")
    d, report = read(tmp_path / "a.dxf")
    one, rows = [e for e in d.ents.values() if e.owner == "model"]
    ocs = OCS(normal)
    assert Vec3(one.position).isclose(ocs.to_wcs(Vec3(4, 5, 6))) and Vec3(rows.position).isclose(ocs.to_wcs(Vec3(1, 2, 3)))
    assert one.attributes[0]["value"] == "12" and any("2 objects in a tilted plane (2 insert)" in n for n in report.notes)
    way = ocs.to_wcs(Vec3(9, 0))
    assert abs(rows.array["col_spacing"]) == pytest.approx(math.hypot(way.x, way.y))
    for e in (one, rows):
        e.move_by([10.0, 0.0, 0.0])
    dxf_write.write_file(d, str(tmp_path / "b.dxf"), "", Report())
    x, y = ezdxf.readfile(tmp_path / "b.dxf").modelspace()
    for got, src in ((x, (4, 5, 6)), (x.attribs[0], (7, 8, 6)), (y, (1, 2, 3))):
        assert ocs.to_wcs(got.dxf.insert).isclose(ocs.to_wcs(Vec3(src)) + Vec3(10, 0, 0), abs_tol=1e-6)
    assert x.dxf.rotation == pytest.approx(20) and (y.dxf.row_count, y.dxf.column_count, y.dxf.row_spacing, y.dxf.column_spacing) == (2, 3, 7, 9)


@pytest.mark.parametrize("ending", ["dxf", "dwg"])
def test_a_field_is_written_as_what_it_says_and_stays_a_field(docs, tmp_path, ending):
    d = metric(docs())
    ok(d, "text", text="Date %{date}", point=[0, 0], height=5)
    ok(d, "mtext", text="Units %{var:insunits}\\Pend", point=[0, 50], width=90)
    path = tmp_path / ("a." + ending)
    ok(d, "saveas", path=str(path))
    (tmp_path / ("copy." + ending)).write_bytes(path.read_bytes())
    back = docs.open(tmp_path / ("copy." + ending))
    assert back.only("text")["text"] == "Date %{date}" and back.only("mtext")["contents"] == "Units %{var:insunits}\\Pend"
    assert "field" not in back.only("text")["extra"]
    if ending == "dxf":
        doc = ezdxf.readfile(path)
        (t,), (p,) = doc.modelspace().query("TEXT"), doc.modelspace().query("MTEXT")
        assert t.dxf.text == "Date " + time.strftime("%Y-%m-%d") and p.text == "Units 4\\Pend"
        t.dxf.text = "Date none"
        doc.saveas(tmp_path / "other.dxf")
        assert docs.open(tmp_path / "other.dxf").only("text")["text"] == "Date none"


def test_a_field_in_a_block_that_differs_between_sheets_keeps_its_code(tmp_path, monkeypatch):
    from app.doc import fields
    from app.doc import tables as T
    from app.doc.entities import Insert, Text
    from app.doc.model import Drawing
    from app.sheetset import fields as sheets

    monkeypatch.setattr(fields, "value", lambda _doc, name, arg: sheets.SPACE.get() if arg == "layout" else "fixed")
    d = Drawing(True)
    names = ["Ground", "First"]
    d.tables["layouts"].load_list([])
    for i, n in enumerate(names):
        d.tables["layouts"].put(T.new_layout(n, i + 1, True))
        d.spaces["layout:" + n] = []
    d.tables["blocks"].put({"name": "TITLE", "base": [0.0, 0.0, 0.0], "description": "", "explodable": True, "insunits": 0, "annotative": False, "anonymous": False, "xref": None})
    d.spaces["block:TITLE"] = []
    d.add_entity(Text(text="%{sheet:layout}", height=3.0), "block:TITLE")
    d.add_entity(Text(text="%{title}", height=3.0), "block:TITLE")
    for n in names:
        d.add_entity(Insert(block="TITLE"), "layout:" + n)
    d.add_entity(Text(text="%{sheet:layout}", height=3.0), "layout:First")
    report = Report()
    dxf_write.write_file(d, str(tmp_path / "a.dxf"), "", report)
    doc = ezdxf.readfile(tmp_path / "a.dxf")
    assert [t.dxf.text for t in doc.blocks.get("TITLE")] == ["%{sheet:layout}", "fixed"]
    assert [t.dxf.text for t in doc.layout("First").query("TEXT")] == ["layout:First"]
    assert any("TITLE" in n for n in report.notes)


def test_the_looks_of_dynamic_blocks_are_asked_for_and_a_fault_there_costs_no_drawing(tmp_path, monkeypatch):
    import sys
    from types import SimpleNamespace

    ezdxf.new().saveas(tmp_path / "a.dxf")
    seen = []
    monkeypatch.setitem(sys.modules, "app.interchange.dynread", SimpleNamespace(attach=lambda doc, d: seen.append(d)))
    monkeypatch.setattr("app.interchange.dynread", sys.modules["app.interchange.dynread"], raising=False)
    d, _r = read(tmp_path / "a.dxf")
    assert seen == [d]
    monkeypatch.setattr(sys.modules["app.interchange.dynread"], "attach", lambda doc, d: 1 / 0)
    assert any("dynamic blocks" in w for w in read(tmp_path / "a.dxf")[1].warnings)


def test_two_different_arrows_of_a_dimension_style_are_switched_on(tmp_path):
    doc = ezdxf.new("R2018", setup=True)
    for name, switch in (("TWO", 1), ("ONE", 0)):
        st = doc.dimstyles.new(name)
        st.set_arrows(blk="OBLIQUE", blk1="DOT", blk2="OPEN30")
        st.dxf.dimsah = switch
    doc.saveas(tmp_path / "a.dxf")
    d, _r = read(tmp_path / "a.dxf")
    two, one = (d.tables["dimstyles"].get(n)["vars"] for n in ("TWO", "ONE"))
    assert (two["DIMBLK1"].strip("_").upper(), two["DIMBLK2"].strip("_").upper()) == ("DOT", "OPEN30")
    assert not one.get("DIMBLK1") and not one.get("DIMBLK2") and one["DIMBLK"].strip("_").upper() == "OBLIQUE"
    dxf_write.write_file(d, str(tmp_path / "b.dxf"), "", Report())
    back = ezdxf.readfile(tmp_path / "b.dxf")
    assert back.dimstyles.get("TWO").dxf.dimsah == 1 and not back.dimstyles.get("ONE").dxf.get("dimsah", 0)
