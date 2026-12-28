"""Masks behind texts, regions in MASSPROP, new viewports round long texts, and what older DXF files keep."""
import ezdxf
import pytest

from app.automation import ops


def test_a_mask_or_a_colour_lies_behind_a_multiline_text(engine, tmp_path):
    src = ezdxf.new("R2018")
    for y, more in ((0, {"bg_fill": 3, "box_fill_scale": 1.5}), (50, {"bg_fill": 1, "bg_fill_color": 1, "box_fill_scale": 2.0}), (100, {"bg_fill": 16}), (150, {})):
        src.modelspace().add_mtext("Hidden line", dxfattribs={"insert": (0, y), "char_height": 5, "width": 60, "attachment_point": 7, **more})
    src.saveas(tmp_path / "mask.dxf")
    d = engine.post("/api/docs/open", {"path": str(tmp_path / "mask.dxf")})
    doc = ops.document(d["id"])
    from app.display import shapes
    from app.display.resolve import Context
    from app.display.state import session_values

    made = [shapes.build(e, Context(doc, session_values()))[1] for e in sorted(doc.drawing.entities("model"), key=lambda e: e.position[1])]
    first = [p[0] for p in made]
    assert first[0]["t"] == "fill" and first[0]["mask"]
    assert first[1]["t"] == "fill" and list(first[1]["c"]) == [255, 0, 0]
    assert first[2]["t"] == "pl" and first[2]["closed"]
    assert not any(p.get("mask") or p.get("closed") for p in made[3])


def test_massprop_measures_a_region(doc):
    doc.type("RECTANG", "0,0", "40,30")
    doc.type("REGION", "ALL", "")
    r = doc.entities("region")[0]["handle"]
    got = doc.command("massprop", handle=r)["result"]
    assert got["area"] == pytest.approx(1200) and got["perimeter"] == pytest.approx(140) and got["centroid"] == pytest.approx([20, 15])


def test_a_new_viewport_shows_a_long_text_whole(doc):
    from app.doc import viewports

    doc.type("TEXT", "0,0", "10", "0", "W" * 60, "")
    view = viewports.model_view_for(ops.document(doc.id), 200, 150)
    e = doc.entities("text")[0]
    from app.display import shapes
    from app.display.resolve import Context
    from app.display.state import session_values

    d = ops.document(doc.id)
    wide = shapes.build(d.drawing.get(e["handle"]), Context(d, session_values()))[3]
    assert view[1] * 200 >= wide[2] - wide[0]


@pytest.mark.parametrize("what", ["block", "dimension"])
def test_a_new_viewport_shows_long_texts_in_blocks_and_dimensions_whole(doc, what):
    from app.display import shapes
    from app.display.resolve import Context
    from app.display.state import session_values
    from app.doc import viewports

    if what == "block":
        doc.type("TEXT", "0,0", "10", "0", "W" * 60, "")
        doc.type("-BLOCK", "Note", "0,0", "ALL", "")
        doc.type("-INSERT", "Note", "0,0", "1", "1", "0")
    else:
        doc.type("DIMLINEAR", "0,0", "10,0", "T", "W" * 60, "5,20")
    d = ops.document(doc.id)
    e = next(iter(d.drawing.entities("model")))
    assert e.kind == {"block": "insert"}.get(what, what)
    wide = shapes.build(e, Context(d, session_values()))[3]
    center, scale = viewports.model_view_for(d, 200, 150)
    assert scale * 200 >= wide[2] - wide[0] > 20 and center[0] == pytest.approx((wide[0] + wide[2]) / 2, abs=30)


@pytest.mark.parametrize("version", ["R2000", "R2018"])
def test_drawing_properties_and_text_columns_stay_in_a_dxf(engine, tmp_path, version):
    src = ezdxf.new("R2018")
    src.header.custom_vars.append("Client", "Miller & Son")
    from ezdxf.entities.mtext import ColumnType, MTextColumns

    m = src.modelspace().add_mtext("one\\Ntwo\\Nthree", dxfattribs={"insert": (0, 0), "char_height": 2.5, "width": 30})
    c = MTextColumns()
    c.column_type, c.count, c.width, c.gutter_width, c.defined_height = ColumnType.STATIC, 3, 30, 5, 40
    c.update_total_width()
    c.total_height = 40
    m.setup_columns(c)
    src.saveas(tmp_path / "in.dxf")
    d = engine.post("/api/docs/open", {"path": str(tmp_path / "in.dxf")})
    engine.post("/api/docs/%s/save" % d["id"], {"path": str(tmp_path / "out.dxf"), "version": version})
    out = ezdxf.readfile(tmp_path / "out.dxf")
    assert list(out.header.custom_vars) == [("Client", "Miller & Son")]
    texts = list(out.modelspace().query("MTEXT"))
    assert texts and texts[0].has_columns and texts[0].all_columns_plain_text().split() == ["one", "two", "three"]


@pytest.mark.parametrize("version", ["R2000", "R2010"])
def test_empty_columns_of_a_text_are_no_texts_of_their_own(engine, tmp_path, version):
    src = ezdxf.new(version)
    src.modelspace().add_mtext_dynamic_manual_height_columns("alpha beta " * 20, width=44, gutter_width=6, heights=[25, 20, 15, 12], dxfattribs={"insert": (7, 9), "char_height": 3})
    src.saveas(tmp_path / "0.dxf")
    for k in range(2):
        doc = engine.open_doc(tmp_path / ("%d.dxf" % k))
        assert doc.only("mtext")["columns"]["count"] == 4
        doc.type("LINE", "0,0", "9,%d" % k, "")
        doc.post("/save", {"path": str(tmp_path / ("%d.dxf" % (k + 1)))})


def test_a_true_colour_inside_a_text_is_read_as_other_programs_write_it():
    from types import SimpleNamespace

    from app.text import mtext

    for code, seen in (("255", (255, 0, 0)), ("16711680", (0, 0, 255)), ("1348010", (170, 145, 20))):
        st = SimpleNamespace(ckey=None)
        mtext._code("c", code, st)
        assert st.ckey == ("rgb", *seen)
