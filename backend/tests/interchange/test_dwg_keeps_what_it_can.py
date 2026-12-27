"""What a DWG file has no field for travels beside it, and what it cannot hold is named."""

import ezdxf
import pytest

from app.doc import entities as E
from app.doc import tables as T
from app.doc.model import Drawing
from app.interchange import dwg, dwgread, files

FIT = [[0.0, 0.0, 0.0], [10.0, 20.0, 0.0], [30.0, 5.0, 0.0], [45.0, 12.5, 0.0]]


def spline():
    return E.Spline(degree=3, knots=[0, 0, 0, 0, 0.5, 1, 1, 1, 1], control_points=[[0, 0, 0], [5, 12, 0], [14, 26, 0], [35, -4, 0], [45, 12.5, 0]], fit_points=[list(p) for p in FIT],
                    start_tangent=[0.0, 1.0, 0.0], fit_tolerance=0.25)


@pytest.mark.parametrize("version", ["R2000", "R2004", "R2007", "R2010", "R2013", "R2018"])
def test_a_spline_keeps_its_fit_points_until_another_program_changes_it(tmp_path, version):
    path = str(tmp_path / "s.dwg")
    d = Drawing(True)
    d.add_entity(spline())
    for _ in range(2):
        files.write_any(d, path, version)
        (rec,) = [r for r in dwgread.read(path)["records"].values() if r["_name"] == "SPLINE"]
        assert len(rec["ctrl_points"]) == 5 and len(rec["knots"]) == 9
        d, _report, _kind = files.read_any(path)
        (s,) = d.entities("model")
        assert s.fit_points == FIT and s.start_tangent == [0.0, 1.0, 0.0] and s.end_tangent is None and s.fit_tolerance == 0.25
        assert not s.xdata


def test_fit_points_of_a_moved_spline_are_not_believed(tmp_path):
    path = str(tmp_path / "s.dwg")
    d = Drawing(True)
    d.add_entity(spline())
    files.write_any(d, path, "R2018")
    info = dwgread.read(path)
    from app.interchange import dwgdoc

    for h, r in info["records"].items():
        if r["_name"] == "SPLINE":
            info["objects"][h].fields["control"] = [(x + 100, y, z) for x, y, z in r["ctrl_points"]]
    doc, _stats = dwgdoc.build(info)
    (s,) = doc.modelspace().query("SPLINE")
    assert not len(s.fit_points) and s.control_points[0][0] == 100


@pytest.mark.parametrize("version", ["R2000", "R2018"])
def test_extended_data_keeps_letters_of_every_script(tmp_path, version):
    doc = ezdxf.new("R2000" if version == "R2000" else "R2018")
    doc.appids.add("ANOTHER")
    doc.modelspace().add_line((0, 0), (5, 5)).set_xdata("ANOTHER", [(1000, "Кухня 図 1"), (1070, 7), (1040, 2.5)])
    mid, out = tmp_path / "mid.dxf", tmp_path / "x.dwg"
    doc.saveas(mid)
    dwg.dxf_to_dwg(str(mid), str(out), version)
    d, _report, _kind = files.read_any(str(out))
    (line,) = d.entities("model")
    assert line.xdata["ANOTHER"] == [[1000, "Кухня 図 1"], [1070, 7], [1040, 2.5]]


@pytest.mark.parametrize("name", ["a.dwg", "a.dxf"])
def test_colours_and_transparency_that_an_old_version_cannot_hold_are_named(tmp_path, name):
    d = Drawing(True)
    d.table_set("layers", {**T.new_layer("Glass"), "color": "#123456"})
    d.add_entity(E.Line(start=[0, 0, 0], end=[1, 1, 0], color="#FF8000", transparency=50))
    d.add_entity(E.Line(start=[0, 0, 0], end=[1, 2, 0], color=3))
    old, new = (files.write_any(d, str(tmp_path / name), v) for v in ("R2000", "R2018"))
    assert old.converted == {"true colour to the nearest of 255 colours": 2, "transparent object or layer to a solid one": 1}
    assert not new.converted and not old.dropped
