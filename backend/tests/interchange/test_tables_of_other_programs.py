import ezdxf
import pytest

from tests.interchange.common import ok

WIDTHS, HEIGHTS = (40, 25, 25), (9, 8, 8)
ROWS = (("Room schedule", "", ""), ("Name", "Area", "Floor"), ("Kitchen", "12.5", "Tile"))


def table_file(path, kind=1):
    """A drawing with one ACAD_TABLE at 100, 200 and its picture in the block *T1, written tag by tag."""
    made = ezdxf.new("R2010")
    block = made.blocks.new("*T1")
    block.add_line((0, 0), (90, 0))
    block.add_line((0, 0), (0, -25))
    for r, row in enumerate(ROWS):
        for c, text in enumerate(row):
            if text:
                block.add_mtext(text, dxfattribs={"insert": (sum(WIDTHS[:c]) + 1, -sum(HEIGHTS[:r]) - 1), "char_height": 3.5 if r == 0 else 2.5, "attachment_point": 5})
    tags = [(0, "ACAD_TABLE"), (5, "FF1"), (330, made.modelspace().layout_key), (100, "AcDbEntity"), (8, "0"), (100, "AcDbBlockReference"), (2, "*T1"),
            (10, 100.0), (20, 200.0), (30, 0.0), (100, "AcDbTable"), (280, 0), (342, 0), (343, block.block_record_handle), (11, 1.0), (21, 0.0), (31, 0.0),
            (90, 22), (91, len(HEIGHTS)), (92, len(WIDTHS)), (93, 0), (94, 0), (95, 0), (96, 0)]
    tags += [(141, h) for h in HEIGHTS] + [(142, w) for w in WIDTHS]
    for r, row in enumerate(ROWS):
        for c, text in enumerate(row):
            tags += [(171, kind), (172, 0), (173, 0), (174, 0), (175, 3 if r == c == 0 else 1), (176, 1), (91, 0), (178, 0), (145, 0.0), (92, 0),
                     (301, "CELL_VALUE"), (93, 6), (90, 4), (94, 0), (300, ""), (302, text), (304, "ACVALUE_END")]
    made.saveas(path)
    whole = path.read_text(encoding="utf-8")
    at = whole.index("  2\nENTITIES\n") + len("  2\nENTITIES\n")
    path.write_text(whole[:at] + "".join("%3d\n%s\n" % t for t in tags) + whole[at:], encoding="utf-8")


def texts(doc) -> list:
    (table,) = [e for e in doc.entities() if e["kind"] == "table"]
    assert table["position"][:2] == [100.0, 200.0] and table["col_widths"] == list(WIDTHS) and table["row_heights"] == list(HEIGHTS)
    assert table["cells"][0][0]["span"] == [1, 3]
    return [[c["text"] for c in row] for row in table["cells"]]


@pytest.mark.parametrize("ending", ["dxf", "dwg"])
def test_a_table_of_another_program_keeps_its_cells_through_open_save_and_reopen(docs, tmp_path, ending):
    table_file(tmp_path / "schedule.dxf")
    doc = docs.open(tmp_path / "schedule.dxf")
    assert texts(doc) == [list(r) for r in ROWS]
    ok(doc, "saveas", path=str(tmp_path / ("again." + ending)))
    assert texts(docs.open(tmp_path / ("again." + ending))) == [list(r) for r in ROWS]


def test_a_table_with_cells_formcad_does_not_read_shows_its_picture(docs, tmp_path):
    table_file(tmp_path / "blocks.dxf", kind=2)
    (shown,) = [e for e in docs.open(tmp_path / "blocks.dxf").entities("insert")]
    assert shown["block"] == "*T1" and shown["position"][:2] == [100.0, 200.0]
