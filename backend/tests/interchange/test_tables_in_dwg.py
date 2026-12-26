"""A table of another program is still a table in the DWG file that FormCAD writes, with its cells, sizes and hidden rows."""

import pytest

from app.interchange import dwg, dwgdoc, dwgread, files
from tests.interchange.test_tables_of_other_programs import HEIGHTS, ROWS, WIDTHS, table_file


def words(cell):
    return cell["text"] if "text" in cell else cell["value"]["text"]


@pytest.mark.parametrize("version", ["R2000", "R2004", "R2007"])
@pytest.mark.parametrize("hidden", [0, 1, 2, 3])
def test_a_table_is_a_table_in_the_file_after_two_saves(tmp_path, version, hidden):
    source, path = tmp_path / "t.dxf", str(tmp_path / "t.dwg")
    table_file(source)
    text = source.read_text(encoding="utf-8")
    flags = "".join(row for bit, row in ((1, "280\n1\n"), (2, "281\n1\n")) if hidden & bit)
    at = " 93\n%d\n 94\n0\n 95\n0\n 96\n0\n"
    assert at % 0 in text
    source.write_text(text.replace(at % 0, at % hidden + flags, 1), encoding="utf-8")
    notes = dwg.dxf_to_dwg(str(source), path, version)
    assert len(notes) == 1, notes
    for _ in range(2):
        (rec,) = [r for r in dwgread.read(path)["records"].values() if r["_name"] == "ACAD_TABLE"]
        assert not rec.get("_error") and rec["col_widths"] == list(WIDTHS) and rec["row_heights"] == list(HEIGHTS)
        assert [words(c) for c in rec["cells"]] == [t for row in ROWS for t in row]
        assert (rec.get("table_override_flags", 0) & 3, rec.get("title_suppressed", 0)) == (hidden, hidden & 1)
        d, _report, _kind = files.read_any(path)
        (table,) = d.entities("model")
        assert table.kind == "table" and table.position[:2] == [100.0, 200.0]
        dwgdoc.to_dxf(path, str(source))
        assert dwg.dxf_to_dwg(str(source), path, version) == notes
