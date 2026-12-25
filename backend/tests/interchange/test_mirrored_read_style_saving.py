import ezdxf
import pytest

from app.interchange import dwg, dxf_read, dxf_write

LOOK = {"description": "Outer wall", "flags": 1 | 2 | 16 | 64 | 512, "fill_color": 4, "start_angle": 60.0, "end_angle": 110.0}
ELEMENTS = [(3.0, 1, "BYLAYER"), (0.5, 3, "BYLAYER"), (-1.0, 5, "BYLAYER")]


def look(doc):
    st = doc.mline_styles.get("WALL")
    return {k: st.dxf.get(k) for k in LOOK}, [(el.offset, el.color, el.linetype.upper()) for el in st.elements.elements]


@pytest.mark.parametrize("listed", [True, False])
@pytest.mark.parametrize("way", ["dxf", "dwg"])
def test_the_style_of_a_multiline_is_saved_whole(tmp_path, way, listed):
    doc = ezdxf.new("R2018")
    doc.mleader_styles.new("NOTE").dxf.dogleg_length = 7.5
    st = doc.mline_styles.new("WALL")
    st.update_dxf_attribs(LOOK)
    for offset, color, linetype in ELEMENTS:
        st.elements.append(offset, color=color, linetype=linetype)
    doc.modelspace().add_mline([(0, 0), (10, 0), (10, 8)], dxfattribs={"style_name": "WALL"})
    doc.saveas(tmp_path / "in.dxf")
    d, _ = dxf_read.read_file(str(tmp_path / "in.dxf"))
    if not listed:
        d.tables["mlinestyles"].drop("WALL")
    out = tmp_path / "out.dxf"
    assert not dxf_write.write_file(d, str(out), "R2018").dropped
    if way == "dwg":
        dwg.dxf_to_dwg(str(out), str(tmp_path / "out.dwg"), "R2018")
        out = dwg.dwg_to_dxf(str(tmp_path / "out.dwg"))[0]
    back = ezdxf.readfile(out)
    got, elements = look(back)
    assert got.pop("description") == LOOK["description"]
    assert got == pytest.approx({k: v for k, v in LOOK.items() if k != "description"})
    assert elements == ELEMENTS
    assert not back.audit().errors
    assert [m.dxf.style_name for m in back.query("MLINE")] == ["WALL"]
    assert back.mleader_styles.get("NOTE").dxf.dogleg_length == pytest.approx(7.5)
