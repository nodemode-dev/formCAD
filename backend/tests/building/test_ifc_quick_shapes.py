"""Shapes that large models are full of come with the first step, without the geometry kernel."""
import math

import pytest

from tests.building.test_ifc_bodies import BLUE, drawn, window  # noqa: F401
from tests.support.ifctext import Ifc

pytestmark = pytest.mark.bim


def quick(bim, tmp_path, f) -> None:
    """The first step reads every body directly; what is for the kernel would wait for the second."""
    if "geometry_part" not in bim.probe()["methods"]:
        pytest.skip("this BIM worker reads a model in one go")
    model = bim.call("open", {"path": f.write(tmp_path / "q.ifc")})["model"]
    first = bim.call("geometry_part", {"model": model, "out": str(tmp_path / "q.npz")})
    bim.call("close", {"model": model})
    assert first["done"] == first["total"]


def bent(f, end=None):
    """1000 mm along x, a quarter turn of radius 100 upwards, and 500 mm up."""
    line = lambda *p: f.add("IfcPolyline", tuple(f.point(*c) for c in p))
    circle = f.add("IfcCircle", f.axes((1000, 0, 100), (0, -1, 0), (1, 0, 0)), 100.0)
    angle = lambda a: ("IFCPARAMETERVALUE(%r)" % a,)
    turn = f.add("IfcTrimmedCurve", circle, angle(1.5 * math.pi), angle(2 * math.pi), True, ".PARAMETER.")
    parts = tuple(f.add("IfcCompositeCurveSegment", ".CONTINUOUS.", True, c) for c in (line((0, 0, 0), (1000, 0, 0)), turn, line((1100, 0, 100), (1100, 0, 600))))
    return f.add("IfcSweptDiskSolid", f.add("IfcCompositeCurve", parts, False), 8.0, None, 0.0, end)


def test_bars_have_their_length_and_their_thickness(bim, tmp_path, drawn):  # noqa: F811
    f = Ifc()
    straight = f.element("IfcBuildingElementProxy", "straight", [f.add("IfcSweptDiskSolid", f.add("IfcPolyline", (f.point(0, 0, 0), f.point(0, 0, 2000))), 8.0, None, None, None)])
    turned = f.element("IfcBuildingElementProxy", "bent", [bent(f, 2.0 + math.pi / 2)])
    got = drawn(f)
    n = math.ceil(2 * math.pi / 0.25)
    disc = n / 2 * 64 * math.sin(2 * math.pi / n)
    assert got[straight][1] * 1e9 == pytest.approx(disc * 2000, rel=1e-6) and got[straight][4]
    assert got[straight][2][5] - got[straight][2][2] == pytest.approx(2000)
    assert got[turned][1] * 1e9 == pytest.approx(disc * (1500 + 50 * math.pi), rel=2e-3) and got[turned][4]
    assert got[turned][2] == pytest.approx([0, -8, -8, 1108, 8, 600], abs=0.3)
    quick(bim, tmp_path, f)


def test_a_part_of_a_path_is_not_taken_for_the_whole(bim, tmp_path):
    if "geometry_part" not in bim.probe()["methods"]:
        pytest.skip("this BIM worker reads a model in one go")
    f = Ifc()
    f.element("IfcBuildingElementProxy", "part", [bent(f, 1.0)])
    model = bim.call("open", {"path": f.write(tmp_path / "p.ifc")})["model"]
    assert bim.call("geometry_part", {"model": model, "out": str(tmp_path / "p.npz")})["done"] == 0
    bim.call("close", {"model": model})


def test_faces_with_hundreds_of_corners_and_a_hole_are_filled(bim, tmp_path, drawn):  # noqa: F811
    f = Ifc()
    n, m = 900, 500
    ring = lambda r, z, k: [f.point(r * math.cos(2 * math.pi * i / k), r * math.sin(2 * math.pi * i / k), z) for i in range(k)]
    low, high, inner, over = ring(1000, 0, n), ring(1000, 100, n), ring(400, 0, m), ring(400, 100, m)
    face = lambda *rings: f.add("IfcFace", tuple(f.add("IfcFaceBound" if i else "IfcFaceOuterBound", f.add("IfcPolyLoop", tuple(r)), True) for i, r in enumerate(rings)))
    faces = [face(low[::-1], inner), face(high, over[::-1])]
    faces += [face((low[i], low[(i + 1) % n], high[(i + 1) % n], high[i])) for i in range(n)]
    faces += [face((inner[(i + 1) % m], inner[i], over[i], over[(i + 1) % m])) for i in range(m)]
    disc = f.element("IfcBuildingElementProxy", "ring", [f.add("IfcFacetedBrep", f.add("IfcClosedShell", tuple(faces)))])
    got = drawn(f)[disc]
    area = n / 2 * math.sin(2 * math.pi / n) - m / 2 * 0.16 * math.sin(2 * math.pi / m)
    assert got[1] == pytest.approx(area * 0.1, rel=1e-6) and got[4]
    quick(bim, tmp_path, f)


def test_a_wall_given_as_a_skin_gets_its_window(bim, tmp_path, drawn):  # noqa: F811
    f = Ifc()
    here = f.at((500, 0, 0))
    spots = f.add("IfcCartesianPointList3D", tuple((float(x), float(y), float(z)) for z in (0, 3000) for x, y in ((0, -100), (5000, -100), (5000, 100), (0, 100))))
    faces = tuple(f.add("IfcIndexedPolygonalFace", tuple(i + 1 for i in r)) for r in ((3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)))
    wall = f.wall("skin", [f.add("IfcPolygonalFaceSet", spots, True, faces, None)], here)
    window(f, wall, here, 1000, 900)
    got = drawn(f)[wall]
    assert got[1] == pytest.approx((5 * 3 - 1.2 * 1.5) * 0.2, abs=1e-6) and got[4]
    quick(bim, tmp_path, f)


@pytest.mark.parametrize("schema", ["IFC2X3", "IFC4"])
def test_a_shape_in_the_main_context_and_a_colour_with_a_factor(bim, tmp_path, drawn, schema):  # noqa: F811
    f = Ifc(schema)
    f.body = f.context
    half = f.add("IfcSurfaceStyle", "s", ".BOTH.", (f.add("IfcSurfaceStyleRendering", f.add("IfcColourRgb", None, *BLUE), 0.0, "IFCNORMALISEDRATIOMEASURE(0.5)", None, None, None, None, None, ".NOTDEFINED."),))
    look = f.add("IfcPresentationStyleAssignment", (half,)) if schema == "IFC2X3" else half
    solid = f.paint(f.push(f.rectangle(1000, 200, 500), 1000), look)
    plain = f.wall("plain", [solid])
    plane = f.add("IfcPlane", f.axes((0, 0, 500), (0, 0, 1), (1, 0, 0)))
    cut = f.wall("cut", [f.add("IfcBooleanClippingResult", ".DIFFERENCE.", solid, f.add("IfcHalfSpaceSolid", plane, False))])
    got = drawn(f)
    assert got[plain][3] == pytest.approx([v / 2 for v in BLUE], abs=1e-5) == got[cut][3]
    assert got[cut][1] == pytest.approx(0.1, abs=1e-7)
    quick(bim, tmp_path, f)
