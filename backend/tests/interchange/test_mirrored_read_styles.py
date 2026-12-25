import math

import ezdxf
import pytest
from ezdxf.math import Vec3

from app.doc.kinds import mline
from app.interchange import dxf_read


def read(doc, tmp_path):
    path = tmp_path / "in.dxf"
    doc.saveas(path)
    d, report = dxf_read.read_file(str(path))
    return d, report, [d.ents[h] for h in d.spaces["model"]]


@pytest.mark.parametrize("direction", [(0, 0, 1), (0, 0, -1)])
@pytest.mark.parametrize("justification", [0, 1, 2])
def test_a_multiline_of_another_program_is_drawn_with_its_own_style(tmp_path, direction, justification):
    doc = ezdxf.new("R2018")
    st = doc.mline_styles.new("WALL")
    st.elements.append(3.0, color=1), st.elements.append(0.5, color=3), st.elements.append(-1.0, color=5)
    src = doc.modelspace().add_mline([(0, 0), (10, 0), (10, 8)], dxfattribs={"style_name": "WALL", "extrusion": direction})
    src.dxf.justification = justification
    src.update_geometry()
    want = {(round((v.location + v.miter_direction * p[0]).x, 6) + 0.0, round((v.location + v.miter_direction * p[0]).y, 6) + 0.0) for v in src.vertices for p in v.line_params}
    d, report, (e,) = read(doc, tmp_path)
    got = {(round(p[0], 6) + 0.0, round(p[1], 6) + 0.0) for k in range(3) for p in (mline.element_point(e, k, i) for i in range(3))}
    assert len(want) == 9 and got == want
    assert [el["color"] for el in d.tables["mlinestyles"].get("WALL")["elements"]] == [1, 3, 5]
    assert not report.warnings


def test_caps_joints_and_fill_of_a_multiline_style_are_read(tmp_path):
    doc = ezdxf.new("R2018")
    st = doc.mline_styles.new("CAPS")
    st.update_dxf_attribs({"description": "Outer wall", "flags": 1 | 2 | 16 | 1024, "fill_color": 4, "start_angle": 60.0})
    st.elements.append(1.0), st.elements.append(-1.0)
    d, _, _ = read(doc, tmp_path)
    rec = d.tables["mlinestyles"].get("CAPS")
    assert rec["start_cap"] == {"line": True, "outer_arc": False, "inner_arcs": False, "angle": 60.0}
    assert rec["end_cap"] == {"line": False, "outer_arc": True, "inner_arcs": False, "angle": 90.0}
    assert (rec["joints"], rec["fill"], rec["description"]) == (True, 4, "Outer wall")


def test_the_slanted_cap_of_a_mirrored_multiline_is_the_mirror_image(tmp_path):
    ends = []
    for side in (1, -1):
        doc = ezdxf.new("R2018")
        st = doc.mline_styles.new("CAPS")
        st.update_dxf_attribs({"flags": 16, "start_angle": 60.0})
        st.elements.append(1.0), st.elements.append(-1.0)
        doc.modelspace().add_mline([(0, 0), (side * 10, 0)], dxfattribs={"style_name": "CAPS", "extrusion": (0, 0, side)})
        _, _, (e,) = read(doc, tmp_path)
        ends.append([mline.element_point(e, k, 0) for k in range(2)])
    front, back = ends
    assert abs(front[0][0] - front[1][0]) > 1
    assert sorted([-x, y] for x, y in back) == [pytest.approx(p) for p in sorted(front)]


def test_a_multileader_style_of_another_program_is_read(tmp_path):
    doc = ezdxf.new("R2018")
    st = doc.mleader_styles.duplicate_entry("Standard", "NOTES")
    st.dxf.arrow_head_size, st.dxf.char_height, st.dxf.landing_gap_size, st.dxf.dogleg_length = 7.0, 6.0, 1.5, 9.0
    d, _, _ = read(doc, tmp_path)
    rec = d.tables["mleaderstyles"].get("NOTES")
    assert (rec["arrow_size"], rec["text_height"], rec["landing_gap"], rec["dogleg"]) == (7.0, 6.0, 1.5, 9.0)


def test_a_pdf_sheet_whose_file_is_missing_is_kept_at_a_placeholder_size(tmp_path):
    doc = ezdxf.new("R2018")
    sheet = doc.add_underlay_def(filename="plans/missing.pdf", fmt="pdf", name="1")
    doc.modelspace().add_underlay(sheet, insert=(10, 5, 0), scale=(2, 2, 2), rotation=30)
    _, report, (e,) = read(doc, tmp_path)
    way = Vec3.from_angle(math.radians(30))
    want = [Vec3(10, 5), Vec3(10, 5) + way * 17, Vec3(10, 5) + way.orthogonal() * 22]
    assert e.kind == "underlay" and e.path == "plans/missing.pdf"
    assert all(Vec3(a).isclose(b, abs_tol=1e-6) for a, b in zip(e.corners, want))
    assert not report.dropped
    assert any("missing.pdf" in w and "not found" in w and "placeholder" in w for w in report.warnings)
