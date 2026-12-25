import math

import ezdxf
import pytest
from ezdxf.enums import TextEntityAlignment

from tests.interchange.common import ok
from tests.interchange.test_foreign_objects import reread, save, seen_by_others

VERSIONS = ["R2018", "dxf"]


@pytest.fixture()
def rich(tmp_path):
    """What other programs put into everyday drawings and FormCAD has no field of its own for."""
    d = ezdxf.new("R2018", setup=True)
    m = d.modelspace()
    m.add_mtext("MASK", {"char_height": 2, "insert": (0, 0), "width": 20, "line_spacing_factor": 1.4}).set_bg_color((10, 20, 30), scale=1.3)
    m.add_mtext_static_columns(["ONE", "TWO"], width=20, gutter_width=3, height=30, dxfattribs={"char_height": 2, "insert": (0, 60)})
    ring = m.add_circle((100, 0), 5)
    h = m.add_hatch(dxfattribs={"true_color": 0x112233})
    h.set_pattern_fill("ANSI31", scale=2)
    h.associate(h.paths.add_polyline_path([(105, 0, 1), (95, 0, 1)], is_closed=True), [ring])
    h.dxf.associative = 1
    m.add_open_spline([(0, 200), (10, 210), (20, 190), (30, 210), (40, 200), (50, 205)], degree=5)
    dim = m.add_linear_dim(base=(0, -80), p1=(0, -100), p2=(33, -95), override={"dimblk": ezdxf.ARROWS.oblique, "dimtxt": 3.5})
    dim.render()
    dim.dimension.dxf.oblique_angle = 60
    m.add_arc_dim_3p(base=(360, -80), center=(360, -100), p1=(370, -100), p2=(360, -90)).render()
    text = m.add_mtext("LEAD", {"char_height": 2, "insert": (21, -140)})
    lead = m.add_leader([(0, -150), (10, -140), (20, -140)])
    lead.dxf.annotation_type, lead.dxf.annotation_handle = 0, text.dxf.handle
    b = d.blocks.new("DET")
    b.add_circle((0, 0), 5)
    b.block.dxf.description, b.units = "a detail", 4
    b.add_attdef("NO", (1, 1), "x", height=1)
    m.add_blockref("DET", (80, -255)).add_attrib("NO", "7", (81, -254), {"height": 1}).set_xdata("ACAD", [(1000, "tag")])
    m.add_wipeout([(100, -300), (120, -300), (110, -280)], dxfattribs={}).dxf.layer = "MASKS"
    m.add_text("BACK", height=3, dxfattribs={"insert": (90, -180), "text_generation_flag": 2})
    m.add_text("FIT", height=3).set_placement((0, -180), (20, -180), align=TextEntityAlignment.FIT)
    m.add_polyline2d([(30, -200), (40, -190), (50, -200)], dxfattribs={"default_start_width": 1, "default_end_width": 2})
    pic = m.add_image(d.add_image_def("pic.png", size_in_pixel=(640, 480)), (0, -300), (64, 48))
    pic.dxf.brightness, pic.dxf.contrast, pic.dxf.fade = 70, 30, 20
    m.add_line((0, 300), (9, 300)).set_xdata("ACAD", [(1000, "note")])
    d.saveas(tmp_path / "rich.dxf")
    return tmp_path / "rich.dxf"


def check(path):
    d = seen_by_others(path)
    m = d.modelspace()
    one = lambda q: m.query(q).first
    mask, cols, note = m.query("MTEXT")
    assert mask.dxf.bg_fill == 1 and mask.dxf.bg_fill_true_color == ezdxf.colors.rgb2int((10, 20, 30))
    assert (mask.dxf.box_fill_scale, mask.dxf.line_spacing_factor) == pytest.approx((1.3, 1.4))
    assert cols.text == "ONE\\NTWO" and (cols.columns.count, cols.columns.width, cols.columns.gutter_width) == (2, 20, 3)
    h = one("HATCH")
    assert h.dxf.true_color == 0x112233 and h.dxf.associative == 1
    assert h.paths[0].source_boundary_objects == [one("CIRCLE").dxf.handle] and h.dxf.handle in one("CIRCLE").get_reactors()
    s = one("SPLINE")
    assert s.dxf.degree == 5 and len(s.knots) == 12 and tuple(s.control_points[2]) == (20, 190, 0)
    dim = one("DIMENSION")
    assert dim.dxf.oblique_angle == pytest.approx(60)
    style = dim.override()
    assert (style.get("dimblk"), style.get("dimtxt")) == ("OBLIQUE", 3.5)
    arc = one("ARC_DIMENSION")
    assert [tuple(p)[:2] for p in (arc.dxf.defpoint2, arc.dxf.defpoint3, arc.dxf.defpoint4)] == [(370, -100), (360, -90), (360, -100)]
    assert (one("LEADER").dxf.annotation_type, one("LEADER").dxf.annotation_handle) == (0, note.dxf.handle)
    det = d.blocks.get("DET")
    assert det.block.dxf.description == "a detail" and det.units == 4
    assert one("INSERT").attribs[0].get_xdata("ACAD")[0].value == "tag" and one("WIPEOUT").dxf.layer == "MASKS"
    pl = one("POLYLINE")
    assert [(v.dxf.start_width, v.dxf.end_width) for v in pl.vertices] == [(1, 2)] * 3
    assert (one("IMAGE").dxf.brightness, one("IMAGE").dxf.contrast, one("IMAGE").dxf.fade) == (70, 30, 20)
    assert one("LINE").get_xdata("ACAD")[0].value == "note"
    return sorted(s.dxf.name for s in d.styles), sorted(e.dxftype() for e in m)


@pytest.mark.parametrize("version", VERSIONS)
def test_the_small_print_of_other_programs_is_still_there_after_two_saves(docs, tmp_path, rich, version):
    path = save(docs.open(rich), tmp_path, version)
    first = check(path)
    doc = reread(docs, path)
    (arc,) = [e for e in doc.entities("dimension") if e["dim_type"] == "arc"]
    assert arc["p15"][:2] == [360, -100]
    text = next(e for e in doc.entities("mtext") if "TWO" in e["contents"])
    assert (text["width"], text["columns"]["type"], text["columns"]["count"], text["columns"]["gutter"]) == (20, "static", 2, 3)
    doc.post("/save", {})
    assert check(path) == first


def test_the_columns_of_a_text_in_an_older_file_are_all_read(docs, tmp_path):
    d = ezdxf.new("R2010")
    d.modelspace().add_mtext_static_columns(["ONE", "TWO", "THREE"], width=20, gutter_width=3, height=30, dxfattribs={"char_height": 2, "insert": (0, 60)})
    d.saveas(tmp_path / "old.dxf")
    text = docs.open(tmp_path / "old.dxf").only("mtext")
    assert text["contents"] == "ONE\\NTWO\\NTHREE" and text["columns"]["count"] == 3 and text["width"] == 20


def test_an_object_that_a_dwg_cannot_take_is_named_and_the_drawing_stays_unsaved(docs, tmp_path):
    d = ezdxf.new("R2018")
    d.modelspace().add_circle((0, 0), 1)
    d.saveas(tmp_path / "base.dxf")
    text = (tmp_path / "base.dxf").read_text()
    odd = "  0\nXX_THING\n  5\nABC\n330\n17\n100\nAcDbEntity\n  8\n0\n100\nAcDbXxThing\n 90\n     1\n"
    at = text.index("  0\nENDSEC", text.index("ENTITIES"))
    (tmp_path / "odd.dxf").write_text(text[:at] + odd + text[at:])
    doc = docs.open(tmp_path / "odd.dxf")
    out = doc.post("/interchange/saveas", {"path": str(tmp_path / "odd.dwg"), "version": "R2018"})
    assert out["notes"]["dropped"] == {"XX_THING": 1} and out["dirty"] and "XX THING (1)" in out["notes"]["warnings"][0]
    assert not doc.post("/interchange/saveas", {"path": str(tmp_path / "odd2.dxf"), "version": ""})["dirty"]


def test_the_groups_of_an_imported_file_come_along(docs, tmp_path):
    d = ezdxf.new("R2018")
    m = d.modelspace()
    d.groups.new("PAIR", "two rings").set_data([m.add_circle((0, 0), 1), m.add_circle((5, 0), 2)])
    d.saveas(tmp_path / "part.dxf")
    doc = docs()
    for _ in range(2):
        ok(doc, "import", path=str(tmp_path / "part.dxf"))
    path = save(doc, tmp_path, "dxf")
    got = {name: sorted(e.dxf.radius for e in g) for name, g in ezdxf.readfile(path).groups}
    assert got == {"PAIR": [1, 2], "*A1": [1, 2]}
    assert math.isclose(sum(e["radius"] for e in doc.entities("circle")), 6)
