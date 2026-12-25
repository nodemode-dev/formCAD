import math
import struct
from types import SimpleNamespace

import ezdxf
import numpy as np
import pytest
from ezdxf.math import Vec3
from scipy.spatial import cKDTree

from app.display import flatten
from app.display.resolve import Context
from app.display.shapes import build
from app.doc import blockdefs, blockxf
from app.doc import entities as E
from app.doc.model import Drawing
from app.interchange import dwgdoc, dwgpre13, dwgread, dxf_write
from app.interchange.dwgcodec import writer
from app.text.model import affine

YEARS = (2000, 2004, 2007, 2010, 2013, 2018)
DOWN = (0.0, 0.0, -1.0)
SCALES = [(-1, 1, 1), (1, -1, 1), (-1, -1, 1), (-2, 2, 2), (1, 1, -1), (-1, 1, -1), (-1.5, -1.5, -1.5), (1, -3, 1), (2, 2, 2), (1, 1, 1)]
PLACES = [((-1, 1), 0.0), ((1, -1), 0.0), ((-1, 1), 0.7), ((2.5, -2.5), 2.4), ((-1, -1), 0.3), ((-3, 3), -1.9)]
UNEVEN = [((-2, 1), 0.4), ((1, -3), 0.0)]


def matrix(pos, scale, rot, base=(0.0, 0.0)):
    c, s = math.cos(rot), math.sin(rot)
    return (np.array([[1, 0, pos[0]], [0, 1, pos[1]], [0, 0, 1.0]]) @ np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.0]])
            @ np.diag([scale[0], scale[1], 1.0]) @ np.array([[1, 0, -base[0]], [0, 1, -base[1]], [0, 0, 1.0]]))


def through(m, pts):
    p = np.asarray(pts, float).reshape(-1, 2)
    return (m @ np.c_[p, np.ones(len(p))].T).T[:, :2]


def six(m):
    return affine(m[0, 0], m[1, 0], m[0, 1], m[1, 1], m[0, 2], m[1, 2])


def points_of(g):
    t = g["type"]
    if t == "line":
        return [g["p1"], [(g["p1"][i] + g["p2"][i]) / 2 for i in (0, 1)], g["p2"]]
    if t == "circle":
        return flatten.arc_pts(*g["c"], g["r"], 0.0, math.tau, 360)
    if t == "arc":
        return flatten.arc_pts(*g["c"], g["r"], g["a0"], flatten.ccw(g["a0"], g["a1"]), 360)
    if t == "ellipse":
        return flatten.ellipse_pts(g["c"], g["major"], g["ratio"], g["a0"], g["a1"], 360)
    if t == "poly":
        pts = flatten.poly_pts(g["verts"], g["closed"])
        return pts + pts[:1] if g["closed"] else pts
    if t == "spline":
        return g["ctrl"]
    if t == "text":
        return g["box"]
    return [g["p"]]


def flat_parts(g):
    return [q for p in g["parts"] for q in flat_parts(p)] if g["type"] == "compound" else [g]


def far(a, b):
    """The largest distance from a point of one set to the nearest point of the other."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    return max(cKDTree(b).query(a)[0].max(), cKDTree(a).query(b)[0].max())


def dense(path):
    return np.vstack([np.linspace(a, b, 40) for a, b in zip(path, path[1:])]) if len(path) > 1 else np.asarray(path, float)


def apart(a, b):
    """The largest distance between two paths, each given by its points."""
    return max(cKDTree(dense(b)).query(np.asarray(a, float))[0].max(), cKDTree(dense(a)).query(np.asarray(b, float))[0].max())


def shown(d, e):
    ctx = Context(SimpleNamespace(drawing=d))
    return build(e, ctx)


def drawn(d, e):
    g, prims, _grips, box = shown(d, e)
    pr = [p.get("rings") or [p["pts"]] for p in prims]
    return [points_of(p) for p in flat_parts(g)], [np.reshape(r, (-1, 2)) for rings in pr for r in rings], box


def objects():
    v = lambda x, y, b=0.0: {"p": [x, y], "bulge": b, "sw": 0.0, "ew": 0.0}
    return [
        E.Line(start=[0, 0, 0], end=[7, 1, 0]), E.Circle(center=[3, 4, 0], radius=1.5), E.Arc(center=[6, 5, 0], radius=2, start_angle=0.2, end_angle=1.9),
        E.Ellipse(center=[2, 8, 0], major=[3, 1, 0], ratio=0.4, start_param=0.3, end_param=2.2),
        E.LwPolyline(vertices=[v(0, 0, 0.5), v(4, 0, -0.3), v(4, 3), v(1, 5)], closed=True),
        E.Solid(corners=[[0, 0, 0], [2, 0, 0], [0, 1, 0], [3, 2, 0]]), E.Polyline3d(points=[[0, 0, 0], [1, 5, 0], [4, 4, 0]]),
        E.Hatch(pattern="ANSI32", loops=[{"vertices": [v(10, 0, 0.3), v(30, 0), v(30, 20), v(10, 15)], "outer": True}], pattern_angle=0.2),
        E.Hatch(pattern="SOLID", solid=True, loops=[{"vertices": [v(10, 0, 0.3), v(12, 0), v(12, 3)], "outer": True}]),
        E.Spline(degree=3, control_points=[[0, 0, 0], [1, 2, 0], [3, 2, 0], [4, 0, 0]], knots=[0, 0, 0, 0, 1, 1, 1, 1]),
    ]


def texts():
    out = []
    for rot in (0.0, 0.5, math.pi / 2, 2.8):
        for ha, va in ((0, 0), (1, 0), (2, 0), (4, 0), (0, 2), (0, 3), (1, 3), (2, 2)):
            at = [5.0, 6.0, 0.0]
            out.append(E.Text(position=list(at), align_point=list(at) if ha or va else None, text="HILL", height=2.0, rotation=rot, halign=ha, valign=va))
        for att in range(1, 10):
            out.append(E.MText(position=[5.0, 6.0, 0.0], contents="HILL", height=2.0, rotation=rot, attachment=att))
    return out


def in_block(objs, name="PART", base=(0.0, 0.0), d=None):
    d = d or Drawing()
    d.define_block(name, [base[0], base[1], 0.0])
    for o in objs:
        d.add_entity(o, "block:" + name)
    return d


def put(d, block, pos, scale, rot, space="model", **kw):
    return d.ents[d.add_entity(E.Insert(block=block, position=[*pos, 0.0], scale=[*scale, 1.0], rotation=rot, **kw), space)]


def mirrored_dxf():
    doc = ezdxf.new("R2018")
    a = {"extrusion": DOWN}
    b = doc.blocks.new("B")
    b.add_circle((3, 1, 2), 1, dxfattribs=a)
    b.add_attdef("T", (1, 1, 2), height=0.5, dxfattribs=a)
    m = doc.modelspace()
    m.add_line((1, 2, 3), (4, 5, 6), dxfattribs={**a, "thickness": 2})
    m.add_point((1, 2, 3), dxfattribs=a)
    m.add_circle((1, 2, 3), 4, dxfattribs={**a, "thickness": 2})
    m.add_arc((1, 2, -3), 4, 10, 100, dxfattribs=a)
    m.add_ellipse((1, 2, 3), (4, 1, 0), 0.5, 0.2, 2, dxfattribs=a)
    m.add_text("t", dxfattribs={**a, "insert": (1, 2, 3), "rotation": 30, "halign": 2, "valign": 1, "align_point": (5, 6, 3), "height": 2, "text_generation_flag": 2})
    m.add_mtext("m", dxfattribs={**a, "insert": (1, 2, 3), "text_direction": (-0.6, 0.8, 0), "char_height": 2})
    for add in (m.add_solid, m.add_trace):
        add([(0, 0, 3), (1, 0, 3), (0, 1, 3), (1, 1, 3)], dxfattribs=a)
    m.add_lwpolyline([(0, 0, 0, 0, 0.5), (3, 0, 0.1, 0.2, -0.3), (3, 3, 0, 0, 0)], dxfattribs={**a, "elevation": 3}, close=True)
    m.add_polyline2d([(0, 0, 0, 0, 0.5), (3, 0, 0, 0, 0)], format="xyseb", dxfattribs={**a, "elevation": (0, 0, 3)})
    h = m.add_hatch(dxfattribs={**a, "elevation": (0, 0, 3)})
    h.paths.add_polyline_path([(0, 0, 0.2), (3, 0, 0), (3, 3, 0)])
    m.new_entity("TOLERANCE", {**a, "insert": (1, 2, 3), "content": "x", "x_axis_vector": (-1, 0, 0), "dimstyle": "Standard"})
    m.add_mline([(0, 0, 1), (3, 0, 1), (3, 3, 1)], dxfattribs=a)
    m.add_linear_dim((0, 3), (0, 0), (4, 0), dxfattribs=a).render()
    for i, s in enumerate(SCALES):
        x = {**a, "xscale": s[0], "yscale": s[1], "zscale": s[2], "rotation": 30}
        if i % 3 == 0:
            x.update(row_count=2, column_count=3, row_spacing=-5, column_spacing=-7)
        ref = m.add_blockref("B", (1, 2, 3), dxfattribs=x)
        ref.add_attrib("T", "v", (3, 4, 5), dxfattribs={**a, "rotation": -40, "halign": 1, "align_point": (6, 7, 5), "height": 0.5})
    return doc


CHECKED = ("extrusion", "start", "end", "location", "center", "radius", "start_angle", "end_angle", "major_axis", "ratio", "start_param", "end_param",
           "insert", "align_point", "rotation", "halign", "valign", "height", "text_generation_flag", "text_direction", "vtx0", "vtx1", "vtx2", "vtx3",
           "elevation", "thickness", "x_axis_vector", "xscale", "yscale", "zscale", "row_count", "column_count", "row_spacing", "column_spacing",
           "defpoint", "defpoint2", "defpoint3")


def raw_values(e):
    out = [e.dxftype()]
    for k in CHECKED:
        if e.dxf.is_supported(k) and not (e.dxftype() == "MTEXT" and k == "rotation"):
            v = e.dxf.get_default(k)
            out.append((k, tuple(round(c, 9) for c in Vec3(v)) if isinstance(v, (tuple, Vec3)) else round(v, 9) if isinstance(v, float) else v))
    if e.dxftype() == "LWPOLYLINE":
        out.append([tuple(map(float, p)) for p in e.get_points()])
    if e.dxftype() == "INSERT":
        out.append([raw_values(a) for a in e.attribs])
    return out


@pytest.mark.parametrize("year", YEARS)
def test_a_dwg_file_gives_back_the_direction_height_scales_and_attribute_places_of_mirrored_objects(tmp_path, year):
    doc = mirrored_dxf()
    writer.write_dwg(doc, str(tmp_path / "m.dwg"), year)
    info = dwgread.read(str(tmp_path / "m.dwg"))
    assert info["unreadable"] == 0
    back, _stats = dwgdoc.build(info)
    for want, got in ((doc.modelspace(), back.modelspace()), (doc.blocks.get("B"), back.blocks.get("B"))):
        assert [raw_values(e) for e in got] == [raw_values(e) for e in want]


def test_text_of_a_release_11_dwg_keeps_its_direction_and_its_vertical_alignment():
    r = object.__new__(dwgpre13.Reader)
    body = struct.pack("<3d", 4.0, 5.0, 2.5) + struct.pack("<h", 2) + b"AB" + struct.pack("<B2d3dB", 1, 7.0, 8.0, 0.0, 0.0, -1.0, 2)
    head = struct.pack("<hH", 0, 32 | 64 | 128 | 256)
    size = 4 + len(head) + len(body) + 2
    r.d = struct.pack("<BBH", 7, 0, size) + head + body + b"\0\0"
    r.lv, r.codepage = 11, "cp1252"
    e = r.entity(0, size)
    assert (e["text"], e["halign"], e["align"], e["extrusion"], e["valign"]) == ("AB", 1, (7.0, 8.0), DOWN, 2)


@pytest.mark.parametrize("scale, rot", PLACES + UNEVEN)
def test_a_mirrored_block_is_drawn_where_the_matrix_puts_it(scale, rot):
    for one in objects() + texts()[:12]:
        d = in_block([one], base=(1.0, 2.0))
        parts, prims, _box = drawn(d, one)
        m = matrix((40, -7), scale, rot, (1.0, 2.0))
        got, got_prims, box = drawn(d, put(d, "PART", (40, -7), scale, rot))
        assert len(got) == len(parts) and len(got_prims) == len(prims)
        for a, b in zip(parts, got):
            assert apart(through(m, a), b) < 0.03, one.kind
        for a, b in zip(prims, got_prims):
            assert np.allclose(through(m, a), b, atol=1e-4), one.kind
        want = np.vstack([through(m, p) for p in parts])
        assert box[0] <= want[:, 0].min() + 1e-3 and box[3] >= want[:, 1].max() - 1e-3


def test_the_direction_of_text_and_the_centre_of_an_ellipse_follow_the_mirror():
    d = in_block([E.Text(position=[1, 1, 0], text="A", rotation=0.5), E.Ellipse(center=[2, 8, 0], major=[3, 1, 0], ratio=0.4, start_param=0.3, end_param=2.2)])
    text, ell = flat_parts(shown(d, put(d, "PART", (0, 0), (-1, 1), 0.0))[0])
    assert math.isclose(math.cos(text["rot"] - (math.pi - 0.5)), 1.0)
    assert ell["type"] == "ellipse" and np.allclose(ell["c"], (-2, 8)) and np.allclose(ell["major"], (-3, 1))


def test_nested_mirrored_and_arrayed_blocks_are_drawn_where_the_matrices_put_them():
    d = in_block([E.Arc(center=[6, 5, 0], radius=2, start_angle=0.2, end_angle=1.9)])
    d.define_block("OUTER", [3.0, 0.0, 0.0])
    grid = {"rows": 2, "cols": 3, "row_spacing": 9.0, "col_spacing": -11.0}
    put(d, "PART", (10, 4), (-1, 1), 0.6, "block:OUTER", array=grid)
    ref = put(d, "OUTER", (-5, 20), (2, -2), -0.4)
    got, _prims, _box = drawn(d, ref)
    arc = flatten.arc_pts(6, 5, 2, 0.2, 1.7, 360)
    want = []
    for r in range(2):
        for c in range(3):
            step = matrix((10, 4), (1, 1), 0.6) @ matrix((c * -11.0, r * 9.0), (-1, 1), 0.0)
            want.append(through(matrix((-5, 20), (2, -2), -0.4, (3.0, 0.0)) @ step, arc))
    assert len(got) == 6
    for w in want:
        assert min(far(w, g) for g in got) < 1e-6
    once = [x for x in blockdefs.expand_insert(d, ref)]
    twice = [points_of(p) for x in once for p in flat_parts(shown(d, x)[0])]
    for w in want:
        assert min(far(w, g) for g in twice) < 1e-6


@pytest.mark.parametrize("scale, rot", UNEVEN)
def test_a_turned_block_inside_a_stretched_mirrored_block_keeps_its_place_when_exploded(scale, rot):
    for inner in ((1, 1), (-1, 2)):
        d = in_block([E.Line(start=[1, 2, 0], end=[7, 3, 0])])
        d.define_block("OUTER", [0, 0, 0])
        put(d, "PART", (10, 4), inner, math.pi / 2, "block:OUTER", array={"rows": 2, "cols": 2, "row_spacing": 5.0, "col_spacing": 6.0})
        ref = put(d, "OUTER", (3, 3), scale, rot)
        before, _p, _b = drawn(d, ref)
        after, _p, _b = drawn(d, blockdefs.expand_insert(d, ref)[0])
        assert np.allclose(before, after)


@pytest.mark.parametrize("scale, rot", PLACES)
def test_exploding_a_mirrored_block_leaves_every_object_in_its_place(scale, rot):
    for one in objects():
        d = in_block([one])
        ref = put(d, "PART", (40, -7), scale, rot)
        got, prims, _box = drawn(d, ref)
        (part,) = blockdefs.expand_insert(d, ref)
        new, new_prims, _box = drawn(d, part)
        assert max(far(a, b) for a, b in zip(got, new)) < 0.03, one.kind
        if one.kind == "hatch" and not one.solid:
            assert len(prims) == len(new_prims)
            assert far(np.vstack(prims), np.vstack(new_prims)) < 1e-3


@pytest.mark.parametrize("scale, rot", PLACES + UNEVEN)
def test_text_of_an_exploded_mirrored_block_covers_its_place_and_can_be_read(scale, rot):
    for one in texts():
        d = in_block([one])
        ref = put(d, "PART", (40, -7), scale, rot)
        (before,), _p, _b = drawn(d, ref)
        (part,) = blockdefs.expand_insert(d, ref)
        g = shown(d, part)[0]
        if scale in ((-2, 1), (1, -3)) and (one.kind == "mtext" or one.rotation not in (0.0, math.pi / 2)):
            continue
        slack = 0.35 * part.height
        assert far(before, g["box"]) < slack, (one, part)
        assert scale == (-1, -1) or one.rotation == 2.8 or math.cos(part.rotation) > -1e-6


def test_editing_a_mirrored_block_in_place_and_closing_it_changes_nothing():
    for scale, rot in PLACES:
        m = matrix((40, -7), scale, rot, (1.0, 2.0))
        fwd, inv = six(m), six(np.linalg.inv(m))
        inner = E.Insert(block="X", position=[1, 2, 0], scale=[2, -3, 1], rotation=0.4, array={"rows": 2, "cols": 2, "row_spacing": 5.0, "col_spacing": 6.0})
        for one in objects() + texts() + [inner, E.AttDef(position=[1, 2, 0], tag="T", rotation=0.3, height=2.0)]:
            back = blockxf.clone_through(blockxf.clone_through(one, fwd), inv)
            d = in_block([])
            d.define_block("X", [0, 0, 0])
            d.add_entity(E.Line(start=[1, 2, 0], end=[7, 3, 0]), "block:X")
            a, pa, _b = drawn(d, one)
            b, pb, _b = drawn(d, back)
            assert max(far(x, y) for x, y in zip(a, b)) < 1e-6, one
            assert len(pa) == len(pb)
            for k in ("halign", "valign", "attachment", "pattern_lines"):
                assert getattr(back, k, None) == getattr(one, k, None)


def test_the_attribute_of_a_block_inside_a_mirrored_block_is_mirrored_with_it():
    d = in_block([E.AttDef(position=[2, 1, 0], tag="NO", default="7", height=1.0)])
    d.define_block("OUTER", [0, 0, 0])
    att = [{"tag": "NO", "value": "HILL"}]
    inner = put(d, "PART", (10, 0), (1, 1), 0.0, "block:OUTER", attributes=att)
    (own,), prims, _b = drawn(d, inner)
    (got,), got_prims, _b = drawn(d, put(d, "OUTER", (0, 0), (-1, 1), 0.0))
    m = matrix((0, 0), (-1, 1), 0.0)
    assert np.allclose(through(m, own), got)
    assert all(np.allclose(through(m, a), b, atol=1e-5) for a, b in zip(prims, got_prims))


@pytest.mark.parametrize("scale, rot", PLACES)
def test_the_attribute_of_a_mirrored_block_is_written_where_formcad_shows_it(scale, rot):
    d = in_block([E.AttDef(position=[2, 1, 0], tag="NO", height=1.0)])
    ref = put(d, "PART", (10, 0), scale, rot, attributes=[{"tag": "NO", "value": "HILL"}], normal=[0.0, 0.0, -1.0])
    ((text,), _prims, _box) = drawn(d, ref)
    doc, _w = dxf_write.build(d, "R2018")
    (att,) = doc.modelspace().query("INSERT").first.attribs
    along = np.subtract(text[1], text[0])
    assert att.dxf.get("extrusion", Vec3(0, 0, 1)) == Vec3(0, 0, 1)
    at = att.dxf.align_point if att.dxf.halign else att.dxf.insert
    assert np.hypot(*np.subtract((at.x, at.y), text[1 if att.dxf.halign == 2 else 0])) < 0.5 * att.dxf.height
    assert math.isclose(math.cos(math.radians(att.dxf.rotation) - math.atan2(along[1], along[0])), 1.0, abs_tol=1e-9)


def sampled(e):
    t = e.dxftype()
    if t == "LINE":
        return [e.dxf.start, e.dxf.end]
    if t == "LWPOLYLINE":
        return [p for s in e.virtual_entities() for p in (sampled(s))]
    if t == "HATCH":
        return [e.ocs().to_wcs(Vec3(v[0], v[1], 0)) for v in e.paths[0].vertices]
    if t == "SOLID":
        return list(e.wcs_vertices())
    if t == "CIRCLE":
        return list(e.vertices([i for i in range(360)]))
    if t == "ARC":
        return list(e.flattening(1e-4))
    if t == "ELLIPSE":
        return list(e.flattening(1e-4))
    raise AssertionError(t)


@pytest.mark.parametrize("version", ["R2000", "R2018"])
@pytest.mark.parametrize("normal", [[0.0, 0.0, 1.0], [0.0, 0.0, -1.0]])
def test_other_programs_see_a_written_block_reference_where_formcad_shows_it(tmp_path, version, normal):
    objs = [x for x in objects() if x.kind in ("line", "circle", "arc", "ellipse", "lwpolyline")]
    d = in_block(objs, base=(1.0, 2.0))
    for o in objs:
        o.normal = list(normal)
    grid = {"rows": 2, "cols": 2, "row_spacing": 9.0, "col_spacing": -11.0}
    for i, (scale, rot) in enumerate(PLACES + UNEVEN):
        put(d, "PART", (40 * i, -7), scale, rot, normal=list(normal), array=dict(grid) if i % 2 else {})
    dxf_write.write_file(d, str(tmp_path / "o.dxf"), version)
    direct = ezdxf.readfile(tmp_path / "o.dxf")
    writer.write_dwg(direct, str(tmp_path / "o.dwg"), 2018)
    from_dwg, _stats = dwgdoc.build(dwgread.read(str(tmp_path / "o.dwg")))
    ours = [e for e in d.ents.values() if e.kind == "insert"]
    for doc in (direct, from_dwg):
        refs = list(doc.modelspace().query("INSERT"))
        assert len(refs) == len(ours)
        for e, ref in zip(ours, refs):
            theirs = [p for one in (ref.multi_insert() if ref.mcount > 1 else [ref]) for v in one.virtual_entities() for p in sampled(v)]
            here = [p for g in drawn(d, e)[0] for p in g]
            ends = np.array([[p[0], p[1]] for p in theirs])
            assert np.allclose([ends.min(0), ends.max(0)], [np.min(here, 0), np.max(here, 0)], atol=0.03)
            lines = np.vstack([dense(g) for g in drawn(d, e)[0]])
            assert cKDTree(lines).query(ends)[0].max() < 0.06


def test_an_object_of_an_older_drawing_with_a_downward_normal_is_written_where_formcad_shows_it():
    d = Drawing()
    objs = objects()
    objs[0].thickness = 3.0
    for o in objs:
        o.normal = [0.0, 0.0, -1.0]
        d.add_entity(o)
    side = E.Circle(center=[1, 2, 0], radius=1.0, normal=[0.0, 1.0, 0.0])
    d.add_entity(side)
    doc, _w = dxf_write.build(d, "R2018")
    made = list(doc.modelspace())
    assert made[-1].dxf.extrusion == Vec3(0, 1, 0)
    assert all(Vec3(e.dxf.get("extrusion", (0, 0, 1))) == Vec3(0, 0, 1) for e in made[:-1] if e.dxf.is_supported("extrusion"))
    assert made[0].dxf.thickness == -3.0
    for o, e in zip(objs, made):
        if e.dxftype() in ("ARC", "ELLIPSE", "CIRCLE", "LINE"):
            assert far([[p[0], p[1]] for p in sampled(e)], drawn(d, o)[0][0]) < 0.1 or o.kind == "line"
