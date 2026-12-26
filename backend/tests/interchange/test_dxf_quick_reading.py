import io
import math

import ezdxf
import pytest

from app.interchange import dxf_read, dxfquick
from app.interchange.errors import Report

VERSIONS = ("R12", "R2000", "R2004", "R2007", "R2010", "R2013", "R2018")


def drawing(version):
    doc = ezdxf.new(version, setup=True)
    m, new = doc.modelspace(), version != "R12"
    doc.layers.add("Walls", color=3)
    doc.layers.add("Ö 1", color=5)
    b = doc.blocks.new("B", base_point=(1, 2))
    b.add_circle((0, 0), 2)
    b.add_line((-2, 0), (2, 0), {"color": 0})
    b.add_attdef("TAG", (0, 1), "x", height=1)
    p = doc.blocks.new("PLAIN")
    p.add_lwpolyline([(0, 0), (4, 0), (4, 3)]) if new else p.add_polyline2d([(0, 0), (4, 0), (4, 3)])
    looks = [{}, {"layer": "Walls", "color": 1}, {"layer": "Ö 1", "linetype": "DASHED"}, {"color": 0, "linetype": "BYBLOCK"}, {"thickness": 2.5}]
    if new:
        looks += [{"lineweight": 35, "ltscale": 0.5}, {"invisible": 1}]
    if version >= "R2004" and new:
        looks += [{"true_color": 0x123456, "transparency": 0x02000080}, {"transparency": 0x01000000}]
    for i, look in enumerate(looks):
        m.add_line((i, 0.1, 3), (i + 0.123456789, 7), look)
        m.add_circle((i, 1), 0.5 + i, look)
        m.add_arc((i, 2), 1, 350, 20 + i, dxfattribs=look)
        m.add_point((i, 3, 1), look)
        m.add_text("a%dé" % i, height=0.3, rotation=10 * i, dxfattribs={**look, "width": 0.8, "oblique": 5}).set_placement((i, 4))
        m.add_text("caret^ I %%c", height=1).set_placement((i, 5), align=ezdxf.enums.TextEntityAlignment.MIDDLE_CENTER)
        m.add_blockref("PLAIN", (i, 6), {**{k: v for k, v in look.items() if k != "thickness"}, "xscale": 2, "yscale": -1, "rotation": 30})
        m.add_polyline2d([(i, 0), (i + 1, 0), (i + 1, 1)], close=i % 2 == 0, format="xyb", dxfattribs=look) if not new else m.add_lwpolyline([(i, 0, 0, 0, 0.5), (i + 1, 0, 0.1, 0.2, 0), (i + 1, 1)], close=i % 2 == 0, dxfattribs=look)
    m.add_blockref("PLAIN", (0, 0), {"row_count": 2, "column_count": 3, "row_spacing": 5, "column_spacing": 6})
    m.add_blockref("B", (50, 50)).add_auto_attribs({"TAG": "door"})
    m.add_polyline3d([(0, 0, 0), (1, 1, 1), (2, 0, 5)])
    m.add_polyline2d([(0, 0), (9, 0), (9, 9)], dxfattribs={"elevation": (0, 0, 4), "default_start_width": 1.0, "default_end_width": 2.0})
    m.add_circle((3, 4), 2, {"extrusion": (0, 0, -1)})
    m.add_circle((3, 4), 2, {"extrusion": (1, 0, 1)})
    m.add_solid([(0, 0), (1, 0), (0, 1), (1, 1)])
    doc.appids.add("OTHER")
    m.add_line((0, 0), (9, 9)).set_xdata("OTHER", [(1000, "note"), (1002, "{"), (1040, 2.5), (1070, 7), (1071, -9), (1010, (1.0, 2.0, 3.5)), (1002, "}")])
    doc.layout("Layout1").add_line((1, 1), (2, 2)) if new else None
    if new:
        m.add_mtext("two\\Plines \\fArial;x", {"insert": (1, 1), "char_height": 2, "width": 30, "rotation": 15, "attachment_point": 5})
        m.add_ellipse((0, 0), (5, 1), 0.4)
        m.add_linear_dim((0, 9), (0, 0), (7, 0), dimstyle="EZDXF").render()
        for k in range(4):
            h = m.add_hatch(color=k + 1)
            if k == 1:
                h.set_pattern_fill("ANSI31", scale=2, angle=20)
            if k == 2:
                h.set_pattern_fill("AR-CONC", scale=0.1)
            h.paths.add_polyline_path([(k, 0), (k + 5, 0, 0.3), (k + 5, 5)], is_closed=True)
            e = h.paths.add_edge_path()
            e.add_line((k, 0), (k + 2, 0))
            e.add_arc((k + 1, 0), 1, 0, 180, ccw=k % 2 == 0)
        with doc.groups.new("G").edit_data() as g:
            g.extend(list(m.query("LINE"))[:3])
        m.set_redraw_order([(m[0].dxf.handle, "FFFF"), (m[4].dxf.handle, "FFFE")])
    return doc


def both(path, monkeypatch):
    seen = {}
    split = dxfquick.split

    def watched(text, common):
        found = split(text, common)
        seen["taken"] = found.count if found else 0
        return found

    monkeypatch.setattr(dxfquick, "split", watched)
    out = []
    for quick in (True, False):
        monkeypatch.setattr(dxf_read, "QUICK", quick)
        report = Report()
        d, _ = dxf_read.read_file(str(path), report=report)
        out.append(({"spaces": d.spaces, "ents": {h: e.to_dict() for h, e in d.ents.items()}, "tables": {k: t.to_list() for k, t in d.tables.items()}, "foreign": d.foreign, "header": d.header, "next": d.next_handle}, report.to_dict()))
    return out[0], out[1], seen["taken"]


@pytest.mark.parametrize("version", VERSIONS)
def test_plain_objects_come_out_as_the_full_reader_gives_them(version, tmp_path, monkeypatch):
    path = tmp_path / "a.dxf"
    drawing(version).saveas(path)
    quick, full, taken = both(path, monkeypatch)
    assert taken > (40 if version == "R12" else 60)
    assert quick[0]["spaces"] == full[0]["spaces"]
    for h, e in full[0]["ents"].items():
        assert quick[0]["ents"][h] == e
    assert quick == full


def test_a_file_without_handles_keeps_its_objects_and_their_order(tmp_path, monkeypatch):
    rows = ["0", "SECTION", "2", "HEADER", "9", "$ACADVER", "1", "AC1009", "0", "ENDSEC", "0", "SECTION", "2", "ENTITIES"]
    for i in range(30):
        rows += ["0", "LINE", "8", "CUT", "10", str(i), "20", "0", "11", str(i), "21", "5"]
        rows += ["0", "POLYLINE", "8", "CUT", "66", "1", "70", "1"]
        for x, y in ((i, 0), (i + 1, 0), (i + 1, 1)):
            rows += ["0", "VERTEX", "8", "CUT", "10", str(x), "20", str(y)]
        rows += ["0", "SEQEND", "0", "SOLID", "8", "CUT", "10", str(i), "20", "0", "11", "1", "21", "0", "12", "0", "22", "1", "13", "0", "23", "1"]
    path = tmp_path / "cut.dxf"
    path.write_text("\r\n".join(rows + ["0", "ENDSEC", "0", "EOF", ""]), newline="")
    quick, full, taken = both(path, monkeypatch)
    assert taken == 60
    bare = [[{k: v for k, v in got[0]["ents"][h].items() if k != "handle"} for h in got[0]["spaces"]["model"]] for got in (quick, full)]
    assert bare[0] == bare[1] and len(bare[0]) == 90
    assert [e["kind"] for e in bare[0][:3]] == ["line", "lwpolyline", "solid"]


@pytest.mark.parametrize("size", ("inf", "1e400", "nan", "1e200"))
def test_one_size_that_is_no_number_does_not_spoil_the_drawing(size, tmp_path):
    doc = ezdxf.new("R2010")
    doc.modelspace().add_line((0, 0), (30, 40))
    doc.modelspace().add_circle((5, 5), 77.25)
    s = io.StringIO()
    doc.write(s)
    path = tmp_path / "bad.dxf"
    path.write_text(s.getvalue().replace("77.25", size))
    report = Report()
    d, _ = dxf_read.read_file(str(path), report=report)
    assert [e.kind for e in d.ents.values()] == ["line"]
    assert math.dist(*[e.start if k == 0 else e.end for e in d.ents.values() for k in (0, 1)]) == pytest.approx(50)
    assert report.dropped == {"circle": 1}
    assert any("1 circle" in w for w in report.warnings)
