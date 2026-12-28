import math

import ezdxf
import pytest

from app.interchange import dxf_read, dxf_table
from app.interchange.errors import Report
from tests.interchange.common import metric, ok


def schedule(docs, **how):
    d = metric(docs())
    h = ok(d, "table", columns=3, rows=2, point=[100, 200], cells={"A1": "Doors", "A2": "No.", "B2": "Width", "A3": "D1", "B3": "900", "C4": "two\\Plines"}, **how)["handle"]
    return d, h


def own(d, h):
    return next(e for e in d.entities() if e["handle"] == h)


@pytest.mark.parametrize("version", ["R2007", "R2018"])
def test_a_table_is_saved_as_a_table_with_its_picture(docs, tmp_path, version):
    d, h = schedule(docs)
    path = tmp_path / "t.dxf"
    ok(d, "saveas", path=str(path), version=version)
    doc = ezdxf.readfile(path)
    assert not doc.audit().errors
    (t,) = doc.modelspace().query("ACAD_TABLE")
    assert tuple(t.dxf.insert) == (100, 200, 0) and int(t.dxf.handle, 16) == h
    read = dxf_table.table(t, doc.blocks.get(t.get_block_name()))
    was = own(d, h)
    assert read.col_widths == was["col_widths"] and read.row_heights == was["row_heights"]
    assert [[c["text"] for c in row] for row in read.cells] == [["Doors", "", ""], ["No.", "Width", ""], ["D1", "900", ""], ["", "", "two\nlines"]]
    assert read.cells[0][0]["span"] == [1, 3]
    style = next(o for o in doc.objects if o.dxftype() == "TABLESTYLE")
    assert t.xtags.get_subclass("AcDbTable").get_first_value(342) == style.dxf.handle
    drawn = list(t.__virtual_entities__())
    lines = [e for e in drawn if e.dxftype() == "LINE"]
    wide, high = sum(was["col_widths"]), sum(was["row_heights"])
    xs = [p.x for e in lines for p in (e.dxf.start, e.dxf.end)]
    ys = [p.y for e in lines for p in (e.dxf.start, e.dxf.end)]
    assert (min(xs), max(xs), min(ys), max(ys)) == pytest.approx((100, 100 + wide, 200 - high, 200))
    assert sum(e.dxf.start.distance(e.dxf.end) for e in lines) == pytest.approx(5 * wide + 2 * high + 2 * (high - was["row_heights"][0]))
    title = next(e for e in drawn if e.dxftype() == "MTEXT" and e.text == "Doors")
    assert tuple(title.dxf.insert)[:2] == pytest.approx((100 + wide / 2, 200 - was["row_heights"][0] / 2)) and title.dxf.attachment_point == 5
    (tmp_path / "copy.dxf").write_bytes(path.read_bytes())
    assert own(docs.open(tmp_path / "copy.dxf"), h) == was


def test_a_table_that_another_program_moved_or_changed_is_read_as_it_is_now(docs, tmp_path):
    d, h = schedule(docs)
    path = tmp_path / "t.dxf"
    ok(d, "saveas", path=str(path))
    text = path.read_text(encoding="utf-8")
    path = tmp_path / "changed.dxf"
    path.write_text(text.replace("\n900\n", "\n1000\n"), encoding="utf-8")
    assert own(docs.open(path), h)["cells"][2][1]["text"] == "1000"
    at = text.index("AcDbBlockReference", text.index("\nACAD_TABLE\n", text.index("ENTITIES")))
    path = tmp_path / "moved.dxf"
    path.write_text(text[:at] + text[at:].replace(" 10\n100.0\n", " 10\n150.0\n", 1), encoding="utf-8")
    moved = own(docs.open(path), h)
    assert moved["position"][:2] == [150, 200] and moved["cells"] == own(d, h)["cells"]


@pytest.mark.parametrize("version", ["R2000", "R2004"])
def test_a_file_too_old_for_tables_shows_the_picture_and_gives_the_table_back(docs, tmp_path, version):
    d, h = schedule(docs)
    path = tmp_path / "t.dxf"
    ok(d, "saveas", path=str(path), version=version)
    doc = ezdxf.readfile(path)
    (ref,) = [e for e in doc.modelspace().query("INSERT")]
    assert tuple(ref.dxf.insert)[:2] == (100, 200)
    assert {e.text for e in doc.blocks.get(ref.dxf.name).query("MTEXT")} >= {"Doors", "D1", "900"}
    (tmp_path / "copy.dxf").write_bytes(path.read_bytes())
    assert own(docs.open(tmp_path / "copy.dxf"), h) == own(d, h)


def test_the_oldest_files_hold_a_table_as_lines_and_texts(docs, tmp_path):
    d, h = schedule(docs)
    path = tmp_path / "t.dxf"
    ok(d, "saveas", path=str(path), version="R12")
    doc = ezdxf.readfile(path)
    assert {e.dxf.text for e in doc.modelspace().query("TEXT")} >= {"Doors", "D1", "900", "two", "lines"}
    assert len(doc.modelspace().query("LINE")) == 9


def test_two_tables_beside_a_table_kept_as_a_picture_are_all_saved(docs, tmp_path):
    from tests.interchange.test_tables_of_other_programs import table_file

    table_file(tmp_path / "in.dxf", kind=2)
    d = docs.open(tmp_path / "in.dxf")
    for x in (0, 300):
        ok(d, "table", columns=2, rows=1, point=[x, 0])
    ok(d, "saveas", path=str(tmp_path / "out.dxf"))
    back, _ = dxf_read.read_file(str(tmp_path / "out.dxf"), report=Report())
    assert sorted(e.kind for e in back.ents.values() if e.owner == "model") == ["insert", "table", "table"]


def test_a_turned_table_keeps_its_angle(docs, tmp_path):
    d, h = schedule(docs)
    ok(d, "rotate", handles=[h], base=[100, 200], angle=30)
    path = tmp_path / "t.dxf"
    ok(d, "saveas", path=str(path))
    (t,) = ezdxf.readfile(path).modelspace().query("ACAD_TABLE")
    way = t.xtags.get_subclass("AcDbTable").get_first_value(11)
    assert math.degrees(math.atan2(way[1], way[0])) == pytest.approx(30)
    (tmp_path / "copy.dxf").write_bytes(path.read_bytes())
    assert own(docs.open(tmp_path / "copy.dxf"), h) == own(d, h)


def test_a_drawing_of_another_program_takes_a_table(docs, tmp_path):
    ezdxf.new("R2010").saveas(tmp_path / "bare.dxf")
    bare = docs.open(tmp_path / "bare.dxf")
    assert ok(bare, "table", columns=2, rows=1, point=[0, 0])["style"] == "Standard"


def test_the_table_styles_of_a_file_are_read(docs, tmp_path):
    d, h = schedule(docs)
    path = tmp_path / "t.dxf"
    ok(d, "saveas", path=str(path))
    doc = ezdxf.readfile(path)
    del doc.rootdict["FORMCAD_DATA"]
    style = next(o for o in doc.objects if o.dxftype() == "TABLESTYLE")
    tags = style.xtags.get_subclass("AcDbTableStyle")
    tags[next(i for i, t in enumerate(tags) if t.code == 140)] = ezdxf.lldxf.types.dxftag(140, 4.0)
    doc.saveas(tmp_path / "other.dxf")
    back, _ = dxf_read.read_file(str(tmp_path / "other.dxf"), report=Report())
    (rec,) = back.tables["tablestyles"].values()
    kinds = {c["name"]: c for c in rec["cell_styles"]}
    assert kinds["Data"]["text_height"] == 4.0 and kinds["Title"]["text_height"] == pytest.approx(0.252) and kinds["Title"]["alignment"] == 5
    assert kinds["Data"]["borders"]["left"]["visible"] is True and rec["title_row"] is True
