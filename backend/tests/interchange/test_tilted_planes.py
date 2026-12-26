import math

import ezdxf
import pytest
from ezdxf.math import OCS, Vec3

from app.interchange import dxf_read, dxf_write
from app.interchange.errors import Report

PLANES = [(1, 0, 0), (0, -1, 0), (1, 1, 1), (0.3, -0.2, -0.9)]


def tilted_file(path, normal):
    doc = ezdxf.new("R2010")
    m, a = doc.modelspace(), {"extrusion": normal}
    doc.blocks.new("B").add_line((0, 0), (5, 0))
    m.add_circle((10, 20, 5), 3, a)
    m.add_arc((10, 20, 5), 3, 300, 80, dxfattribs=a)
    m.add_lwpolyline([(0, 0, 0, 0, 0.5), (10, 0), (10, 10)], close=True, dxfattribs={**a, "elevation": 4})
    m.add_lwpolyline([(0, 0), (10, 0), (10, 10)], dxfattribs={**a, "elevation": 4})
    m.add_text("T", dxfattribs={**a, "insert": (1, 2, 3), "rotation": 20})
    m.add_blockref("B", (1, 2, 3), {**a, "xscale": 2, "rotation": 30})
    m.add_solid([(0, 0, 1), (1, 0, 1), (0, 1, 1), (1, 1, 1)], a)
    m.add_ellipse((1, 2, 3), OCS(normal).to_wcs((4, 1, 0)), 0.5, dxfattribs=a)
    h = m.add_hatch(dxfattribs={**a, "elevation": (0, 0, 2)})
    h.paths.add_polyline_path([(0, 0), (5, 0, 0.4), (5, 5)])
    doc.saveas(path)
    return doc


def read(path):
    report = Report()
    d, _ = dxf_read.read_file(str(path), report=report)
    return [e for e in d.ents.values() if e.owner == "model"], d, report


def sampled(e):
    from app.doc import curvepath, nurbs

    return [Vec3(p) for p in nurbs.sample(curvepath.spline_curve(e), 16)]


@pytest.mark.parametrize("normal", PLANES)
def test_tilted_objects_stand_where_they_are_in_the_world(tmp_path, normal):
    src = tilted_file(tmp_path / "a.dxf", normal)
    (circle, arc, bent, straight, text, ref, solid, ellipse, hatch), _d, report = read(tmp_path / "a.dxf")
    ocs, n = OCS(normal), Vec3(normal).normalize()
    centre = ocs.to_wcs(Vec3(10, 20, 5))
    for e in (circle, arc):
        for p in sampled(e):
            assert p.distance(centre) == pytest.approx(3) and abs((p - centre).dot(n)) < 1e-9
    a = src.modelspace()[1]
    assert Vec3(arc.control_points[0]).isclose(a.start_point) and Vec3(arc.control_points[-1]).isclose(a.end_point)
    pts = sampled(bent)
    assert all(abs(p.dot(n) - 4) < 1e-9 for p in pts)
    want = list(ezdxf.path.make_path(src.modelspace()[2]).flattening(0.001))
    dense = [a.lerp(b, k / 40) for a, b in zip(want, want[1:]) for k in range(41)]
    assert max(min(p.distance(q) for q in dense) for p in pts) < 0.3 and sum(p.distance(q) for p, q in zip(pts, pts[1:])) == pytest.approx(sum(p.distance(q) for p, q in zip(want, want[1:])), rel=2e-2)
    assert [Vec3(p) for p in straight.points] == [ocs.to_wcs(Vec3(*p, 4)) for p in ((0, 0), (10, 0), (10, 10))]
    assert Vec3(text.position).isclose(ocs.to_wcs(Vec3(1, 2, 3))) and Vec3(ref.position).isclose(ocs.to_wcs(Vec3(1, 2, 3)))
    way = ocs.to_wcs(Vec3.from_deg_angle(20))
    if math.hypot(way.x, way.y) > 1e-6:
        assert Vec3.from_angle(text.rotation).isclose(Vec3(way.x, way.y).normalize())
    assert Vec3(solid.corners[1]).isclose(ocs.to_wcs(Vec3(1, 0, 1)))
    src_ellipse = src.modelspace()[7]
    params = [math.radians(k * 45) for k in range(8)]
    ends = list(src_ellipse.vertices(params))
    assert all(min(p.distance(q) for q in sampled(ellipse)) < 0.05 for p in ends)
    corner = ocs.to_wcs(Vec3(5, 0, 2))
    found = [p for loop in getattr(hatch, "loops", []) for p in (v["p"] for v in loop["vertices"])] or hatch.points
    assert min(math.dist(p[:2], (corner.x, corner.y)) for p in found) < 1e-9
    assert any("9 objects in a tilted plane" in n for n in report.notes)


@pytest.mark.parametrize("normal", PLANES)
def test_tilted_objects_go_back_into_their_plane(tmp_path, normal):
    src = tilted_file(tmp_path / "a.dxf", normal)
    ents, d, _r = read(tmp_path / "a.dxf")
    dxf_write.write_file(d, str(tmp_path / "b.dxf"), "", Report())
    for a, b in zip(src.modelspace(), ezdxf.readfile(tmp_path / "b.dxf").modelspace(), strict=True):
        assert a.dxftype() == b.dxftype() and Vec3(a.dxf.extrusion).normalize().isclose(Vec3(b.dxf.extrusion).normalize())
        for name in ("center", "insert", "radius", "rotation", "start_angle", "end_angle", "elevation", "xscale", "ratio"):
            if a.dxf.hasattr(name):
                x, y = a.dxf.get(name), b.dxf.get(name)
                assert Vec3(x).isclose(y) if hasattr(x, "x") else x == pytest.approx(y)
        if a.dxftype() == "LWPOLYLINE":
            assert [tuple(p) for p in a.get_points()] == [tuple(p) for p in b.get_points()]
    for e in ents:
        e.move_by([10.0, -5.0, 0.0])
    dxf_write.write_file(d, str(tmp_path / "c.dxf"), "", Report())
    ocs, moved = OCS(normal), ezdxf.readfile(tmp_path / "c.dxf").modelspace()
    assert moved[0].dxftype() == "CIRCLE" and ocs.to_wcs(moved[0].dxf.center).isclose(ocs.to_wcs(Vec3(10, 20, 5)) + Vec3(10, -5))
    assert moved[4].dxftype() == "TEXT" and ocs.to_wcs(moved[4].dxf.insert).isclose(ocs.to_wcs(Vec3(1, 2, 3)) + Vec3(10, -5))
    again, _d, _r = read(tmp_path / "c.dxf")
    assert all(Vec3(p).isclose(q) for p, q in zip(again[0].control_points, ents[0].control_points))


def test_a_tilted_circle_that_was_scaled_is_saved_as_it_looks_now(docs, tmp_path):
    from tests.interchange.common import ok

    tilted_file(tmp_path / "a.dxf", (1, 1, 1))
    d = docs.open(tmp_path / "a.dxf")
    h = d.entities("spline")[0]["handle"]
    ok(d, "scale", handles=[h], base=[0, 0], factor=2)
    ok(d, "saveas", path=str(tmp_path / "b.dxf"))
    doc = ezdxf.readfile(tmp_path / "b.dxf")
    e = doc.entitydb.get("%X" % h)
    assert e.dxftype() == "SPLINE" and "tilted" not in str(e.xdata)
    xs = [p.x for p in e.flattening(0.01)]
    c = OCS((1, 1, 1)).to_wcs(Vec3(10, 20, 5)).x
    assert (max(xs) + min(xs)) / 2 == pytest.approx(2 * c, abs=0.05) and max(xs) - min(xs) == pytest.approx(2 * 2 * 3 * math.sqrt(2 / 3), abs=0.05)


def test_a_plane_that_is_level_but_for_a_rounding_error_changes_no_circle(tmp_path):
    doc = ezdxf.new("R2010")
    doc.modelspace().add_circle((1e5, 2e5), 3, {"extrusion": (1e-7, 0, 1)})
    doc.saveas(tmp_path / "a.dxf")
    (e,), _d, report = read(tmp_path / "a.dxf")
    assert e.kind == "circle" and e.radius == 3 and e.center == pytest.approx([1e5, 2e5, 0], abs=0.05)
    assert not any("tilted" in n for n in report.notes)
