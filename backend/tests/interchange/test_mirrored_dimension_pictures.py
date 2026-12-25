import ezdxf
import pytest

from app.interchange import dwg, dwgdoc

VERSIONS = ["R2000", "R2004", "R2007", "R2010", "R2013", "R2018"]


def pictures(folder, version, normal):
    """The lines of the dimension's picture in world coordinates: as another program shows them, and after our reader made a block reference."""
    src = ezdxf.new("R2018", setup=True)
    dim = src.modelspace().add_linear_dim(base=(0, 20), p1=(10, 0), p2=(40, 0))
    dim.render()
    dim.dimension.dxf.extrusion = normal
    src.saveas(folder / "dim.dxf")
    dwg.dxf_to_dwg(str(folder / "dim.dxf"), str(folder / "dim.dwg"), version)
    dwgdoc.to_dxf(str(folder / "dim.dwg"), str(folder / "back.dxf"))
    ref, = ezdxf.readfile(folder / "back.dxf").modelspace()
    drawn = [e for e in ref.virtual_entities() if e.dxftype() == "LINE"]
    return ref, sorted(tuple(sorted((round(p.x, 6), round(p.y, 6)) for p in (e.dxf.start, e.dxf.end))) for e in drawn)


@pytest.mark.parametrize("version", VERSIONS)
def test_the_picture_of_a_mirrored_dimension_stays_on_its_side(tmp_path, monkeypatch, version):
    def refuse(self, rec):
        raise ValueError("a dimension that cannot be rebuilt")

    monkeypatch.setattr(dwgdoc._Importer, "t_dimension", refuse)
    up, right = pictures(tmp_path, version, (0, 0, 1))
    down, left = pictures(tmp_path, version, (0, 0, -1))
    assert up.dxftype() == down.dxftype() == "INSERT"
    assert tuple(up.dxf.extrusion) == (0, 0, 1) and tuple(down.dxf.extrusion) == (0, 0, -1)
    assert right and min(x for row in right for x, _ in row) >= 9
    assert left == sorted(tuple(sorted((-x, y) for x, y in row)) for row in right)
