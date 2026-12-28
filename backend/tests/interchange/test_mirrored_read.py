import math

import ezdxf
import pytest
from ezdxf import path as dxfpath
from ezdxf.math import OCS, Vec3

from app.dim.regen import make_context
from app.display import flatten, shapes
from app.doc.document import Document
from app.interchange import dxf_read, dxf_write

DOWN = {"extrusion": (0, 0, -1)}
CURVES = {"LINE", "CIRCLE", "ARC", "ELLIPSE", "LWPOLYLINE", "POLYLINE", "SPLINE"}


def new():
    doc = ezdxf.new("R2018", setup=False)
    doc.header["$MEASUREMENT"] = 1
    return doc


def read(doc, tmp_path, name="in.dxf"):
    path = tmp_path / name
    doc.saveas(path)
    return dxf_read.read_file(str(path))


def written(d, tmp_path, version="R2018", name="out.dxf"):
    path = tmp_path / name
    report = dxf_write.write_file(d, str(path), version)
    assert not report.dropped
    out = ezdxf.readfile(path)
    assert not out.audit().errors
    return out


def model(d):
    return [d.ents[h] for h in d.spaces["model"]]


def only(d):
    ents = model(d)
    assert len(ents) == 1
    return ents[0]


def of(e):
    """The world lines of a DXF entity as ezdxf finds them. Blocks go through the matrix of the reference: a block that is scaled
    unevenly after it was turned has no exact reference of its own."""
    kind = e.dxftype()
    if kind == "INSERT":
        lines = []
        for one in e.multi_insert() if e.mcount > 1 else [e]:
            m = one.matrix44()
            lines += [list(m.transform_vertices(ln)) for ln in source_lines(one.block())]
        return lines
    if kind in ("SOLID", "TRACE"):
        v = e.wcs_vertices()
        return [v + v[:1]]
    if kind == "HATCH":
        return [list(pa.flattening(1e-4)) for pa in dxfpath.from_hatch(e)]
    return [list(dxfpath.make_path(e).flattening(1e-4))] if kind in CURVES else []


def source_lines(ents):
    return [ln for e in ents for ln in of(e)]


def _geom(g):
    t = g["type"]
    if t == "compound":
        return [ln for p in g["parts"] for ln in _geom(p)]
    if t == "line":
        return [[g["p1"], g["p2"]]]
    if t in ("circle", "arc"):
        a0 = g.get("a0", 0.0)
        sweep = (flatten.ccw(a0, g["a1"]) or math.tau) if t == "arc" else math.tau
        return [[(g["c"][0] + g["r"] * math.cos(a0 + sweep * i / 120), g["c"][1] + g["r"] * math.sin(a0 + sweep * i / 120)) for i in range(121)]]
    if t == "ellipse":
        u, k = g["major"], g["ratio"]
        sweep = flatten.ccw(g["a0"], g["a1"]) or math.tau
        ts = [g["a0"] + sweep * i / 120 for i in range(121)]
        return [[(g["c"][0] + u[0] * math.cos(a) - u[1] * k * math.sin(a), g["c"][1] + u[1] * math.cos(a) + u[0] * k * math.sin(a)) for a in ts]]
    if t == "poly":
        pts = [tuple(p) for p in flatten.poly_pts(g["verts"], g["closed"])]
        return [pts + pts[:1] if g["closed"] else pts]
    if t == "spline":
        from ezdxf.math import BSpline

        bs = BSpline(g["ctrl"], order=g["degree"] + 1, knots=g["knots"], weights=g["weights"])
        return [[tuple(p)[:2] for p in bs.approximate(120)]]
    return []


def drawn_lines(d, ents=None):
    """What FormCAD puts on the screen."""
    ctx = make_context(Document(d, "test", "", "drawing", d.metric))
    return [ln for e in (model(d) if ents is None else ents) for ln in _geom(shapes.build(e, ctx)[0])]


def _off(p, lines):
    best = math.inf
    for ln in lines:
        for a, b in zip(ln, ln[1:]):
            dx, dy = b[0] - a[0], b[1] - a[1]
            q = dx * dx + dy * dy
            t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / q)) if q else 0.0
            best = min(best, math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy))
    return best


def same(got, want, tol=0.03):
    assert got and want
    for one, other in ((got, want), (want, got)):
        far = max(_off(p, other) for ln in one for p in ln[:: max(1, len(ln) // 25)] + ln[-1:])
        assert far < tol, "%.4f away" % far


def lwpoly(sp, **kw):
    return sp.add_lwpolyline([(10, 1, 0.2, 0.4, 0.6), (18, 1, 0.4, 0.4, 0), (18, 7, 0, 0, -0.3), (11, 9, 0, 0, 0)], format="xyseb", dxfattribs={**DOWN, "elevation": 3, "thickness": 2, **kw})


def edge_hatch(sp):
    h = sp.add_hatch(color=1, dxfattribs={**DOWN, "elevation": (0, 0, 2)})
    p = h.paths.add_edge_path()
    p.add_line((10, 0), (20, 0))
    p.add_arc((20, 5), 5, -90, 90, True)
    p.add_line((20, 10), (10, 10))
    p.add_arc((10, 5), 5, 270, 90, False)
    p = h.paths.add_edge_path(flags=16)
    p.add_ellipse((15, 5), (3, 1), 0.5, 0, 360, True)
    return h


def poly_hatch(sp):
    h = sp.add_hatch(color=1, dxfattribs=dict(DOWN))
    h.paths.add_polyline_path([(10, 0, 0.4), (20, 0, 0), (22, 9, -0.2), (12, 7, 0)], is_closed=True)
    return h


KINDS = {
    "line": lambda sp: sp.add_line((3, 1, 2), (9, 4, 5), dxfattribs={**DOWN, "thickness": 2}),
    "circle": lambda sp: sp.add_circle((12, 5, 3), 2.5, dxfattribs={**DOWN, "thickness": 2}),
    "arc": lambda sp: sp.add_arc((12, 5, 3), 4, 20, 110, dxfattribs=dict(DOWN)),
    "arc over zero": lambda sp: sp.add_arc((12, 5), 4, 300, 45, dxfattribs=dict(DOWN)),
    "tiny deviation": lambda sp: sp.add_arc((12, 5), 4, 300, 45, dxfattribs={"extrusion": (1e-17, 0, -1)}),
    "ellipse": lambda sp: sp.add_ellipse((12, 5, 1), (6, 2), 0.4, 0.3, 2.2, dxfattribs=dict(DOWN)),
    "full ellipse": lambda sp: sp.add_ellipse((12, 5), (6, 2), 0.4, dxfattribs=dict(DOWN)),
    "lwpolyline": lwpoly,
    "closed lwpolyline": lambda sp: lwpoly(sp, flags=1),
    "old polyline": lambda sp: sp.add_polyline2d([(10, 1, 0.5), (18, 1, 0), (18, 7, -0.3), (11, 9, 0)], format="xyb", dxfattribs={**DOWN, "elevation": (0, 0, 3)}),
    "3d polyline": lambda sp: sp.add_polyline3d([(1, 2, 3), (6, 2, 4), (6, 9, 5)], dxfattribs=dict(DOWN)),
    "spline": lambda sp: sp.add_open_spline([(1, 1), (4, 8), (9, -2), (14, 5)], dxfattribs=dict(DOWN)),
    "solid": lambda sp: sp.add_solid([(10, 0, 2), (20, 1, 2), (11, 8, 2), (17, 9, 2)], dxfattribs=dict(DOWN)),
    "trace": lambda sp: sp.add_trace([(10, 0), (20, 1), (11, 8), (17, 9)], dxfattribs=dict(DOWN)),
    "hatch of edges": edge_hatch,
    "hatch of a polyline": poly_hatch,
}


@pytest.mark.parametrize("name", KINDS)
def test_an_object_seen_from_behind_is_drawn_and_saved_where_an_independent_reader_finds_it(tmp_path, name):
    doc = new()
    KINDS[name](doc.modelspace())
    d, _ = read(doc, tmp_path)
    want = source_lines(doc.modelspace())
    assert only(d).normal == [0.0, 0.0, 1.0]
    same(drawn_lines(d), want)
    for version in ("R2000", "R2018"):
        same(source_lines(written(d, tmp_path, version).modelspace()), want)


def test_height_and_thickness_change_side_with_the_plane(tmp_path):
    doc = new()
    sp = doc.modelspace()
    KINDS["line"](sp), KINDS["circle"](sp), lwpoly(sp), edge_hatch(sp), KINDS["solid"](sp)
    d, _ = read(doc, tmp_path)
    line, circle, poly, hatch, solid = model(d)
    assert (line.start, line.end, line.thickness) == ([3, 1, 2], [9, 4, 5], -2)
    assert (circle.center, circle.thickness) == ([-12, 5, -3], -2)
    assert (poly.elevation, poly.thickness, hatch.elevation) == (-3, -2, -2)
    assert solid.corners[0] == [-10, 0, -2]
    assert [v["sw"] for v in poly.vertices] == [0.2, 0.4, 0, 0]


def test_a_point_and_a_ray_keep_their_world_place(tmp_path):
    doc = new()
    doc.modelspace().add_point((4, 5, 6), dxfattribs={**DOWN, "angle": 30, "thickness": 1})
    p = only(read(doc, tmp_path)[0])
    assert p.position == [4, 5, 6] and p.thickness == -1
    assert math.isclose(math.sin(2 * p.angle), -math.sin(math.radians(60)))


def leaf_block(doc):
    leaf = doc.blocks.new("LEAF", base_point=(1, 1))
    leaf.add_line((0, 0), (6, 1))
    leaf.add_arc((3, 2), 2, 10, 130)
    leaf.add_arc((8, 2), 1.5, 200, 20, dxfattribs=dict(DOWN))
    leaf.add_lwpolyline([(0, 0, 0.5), (3, 4, 0), (5, 1, 0)], format="xyb", close=True)
    return leaf


INSERTS = {
    "plain": {}, "turned": {"rotation": 33}, "scaled": {"xscale": 2, "yscale": 0.5, "rotation": 20}, "mirrored twice": {"xscale": -1, "rotation": 70},
    "array": {"row_count": 2, "column_count": 3, "row_spacing": 15, "column_spacing": 20, "rotation": 25, "xscale": 1.5, "yscale": 1.5},
}


@pytest.mark.parametrize("name", INSERTS)
@pytest.mark.parametrize("nested", [False, True])
def test_a_mirrored_block_is_drawn_and_saved_where_an_independent_reader_finds_it(tmp_path, name, nested):
    doc = new()
    leaf_block(doc)
    target = "LEAF"
    if nested:
        tree = doc.blocks.new("TREE", base_point=(2, 0))
        tree.add_blockref("LEAF", (12, 3), dxfattribs={**DOWN, "rotation": 40, "xscale": 0.5, "yscale": 0.5, "zscale": 0.5})
        tree.add_blockref("LEAF", (-9, 3), dxfattribs={"rotation": 15})
        target = "TREE"
    doc.modelspace().add_blockref(target, (30, 12, 4), dxfattribs={**DOWN, **INSERTS[name]})
    want = source_lines(doc.modelspace())
    d, _ = read(doc, tmp_path)
    assert only(d).position == [-30, 12, -4]
    same(drawn_lines(d), want)
    same(source_lines(written(d, tmp_path).modelspace()), want)


def test_attributes_of_a_mirrored_block_stay_at_their_place(tmp_path):
    doc = new()
    b = leaf_block(doc)
    b.add_attdef("NO", (2, 3), dxfattribs={"height": 1})
    b.add_attdef("NAME", (4, -2), dxfattribs={"height": 1})
    ref = doc.modelspace().add_blockref("LEAF", (30, 12), dxfattribs={**DOWN, "rotation": 20})
    ref.add_auto_attribs({"NO": "7", "NAME": "Oak"})
    ref.attribs[1].dxf.insert = ref.attribs[1].dxf.insert + Vec3(3, 2)
    want = {a.dxf.tag: a.ocs().to_wcs(a.dxf.insert) for a in ref.attribs}
    assert {tuple(a.dxf.extrusion) for a in ref.attribs} == {(0, 0, -1)}
    d, _ = read(doc, tmp_path)
    assert only(d).attributes[0]["shift"] is None
    out = written(d, tmp_path).modelspace()[0]
    assert {a.dxf.tag for a in out.attribs} == {"NO", "NAME"}
    for a in out.attribs:
        assert a.ocs().to_wcs(a.dxf.insert).isclose(want[a.dxf.tag], abs_tol=1e-6)


def text_corners(e, w):
    """Where the four corners of a text of the width `w` lie in the world when its letters are placed in its own plane."""
    r = Vec3.from_deg_angle(e.dxf.rotation)
    up = r.orthogonal()
    at = Vec3(e.dxf.align_point if e.dxf.halign or e.dxf.valign else e.dxf.insert)
    x0 = {0: 0.0, 1: -w / 2, 2: -w}[e.dxf.halign]
    return [e.ocs().to_wcs(at + r * x + up * y) for x, y in ((x0, 0), (x0 + w, 0), (x0 + w, e.dxf.height), (x0, e.dxf.height))]


@pytest.mark.parametrize("halign", [0, 1, 2])
@pytest.mark.parametrize("rotation", [0, 35, 180])
def test_a_mirrored_text_runs_backwards_over_the_same_box(tmp_path, halign, rotation):
    doc = new()
    a = {**DOWN, "insert": (12, 5, 2), "rotation": rotation, "height": 2, "style": "Standard"}
    if halign:
        a.update(halign=halign, align_point=(12, 5, 2))
    src = doc.modelspace().add_text("FLOOR", dxfattribs=a)
    d, _ = read(doc, tmp_path)
    t = only(d)
    assert d.tables["textstyles"].get(t.style)["backwards"] and not d.tables["textstyles"].get("Standard")["backwards"]
    g = shapes.build(t, make_context(Document(d, "test", "", "drawing", True)))[0]
    width = math.dist(g["box"][0], g["box"][1])
    want = text_corners(src, width)
    assert all(math.dist(p, (q.x, q.y)) < 1e-6 or i > 1 for i, (p, q) in enumerate(zip(g["box"], want)))
    side = [(want[3] - want[0]).x, (want[3] - want[0]).y]
    rise = [g["box"][3][0] - g["box"][0][0], g["box"][3][1] - g["box"][0][1]]
    assert side[0] * rise[0] + side[1] * rise[1] > 0.99 * math.hypot(*side) * math.hypot(*rise)
    assert t.position[2] == -2


def test_a_mirrored_text_that_already_runs_backwards_reads_forwards(tmp_path):
    doc = new()
    doc.modelspace().add_text("A", dxfattribs={**DOWN, "insert": (12, 5), "text_generation_flag": 2})
    doc.modelspace().add_text("B", dxfattribs={"insert": (12, 5), "text_generation_flag": 2})
    d, _ = read(doc, tmp_path)
    a, b = model(d)
    assert a.style == "Standard" and a.position == [-12, 5, 0]
    assert d.tables["textstyles"].get(b.style)["backwards"] and b.position == [12, 5, 0]
    assert len(d.tables["textstyles"]) == len(doc.styles) + 1


def test_a_mirrored_text_fitted_between_two_points_stays_between_them_and_readable(tmp_path):
    doc = new()
    doc.modelspace().add_text("WIDE", dxfattribs={**DOWN, "insert": (2, 5), "align_point": (12, 5), "halign": 5, "height": 2})
    d, _ = read(doc, tmp_path)
    t = only(d)
    g = shapes.build(t, make_context(Document(d, "test", "", "drawing", True)))[0]
    xs, ys = [p[0] for p in g["box"]], [p[1] for p in g["box"]]
    assert abs(min(xs) + 12) < 1e-6 and abs(max(xs) + 2) < 1e-6 and max(ys) > 6.9
    assert not d.tables["textstyles"].get(t.style)["backwards"] and g["box"][0][0] < g["box"][1][0]


def test_an_attribute_definition_is_turned_like_a_text(tmp_path):
    doc = new()
    doc.blocks.new("B").add_attdef("T", (4, 2, 1), dxfattribs={**DOWN, "rotation": 30, "height": 1})
    d, _ = read(doc, tmp_path)
    e = d.ents[d.spaces["block:B"][0]]
    assert e.position == [-4, 2, -1] and math.isclose(e.rotation, -math.radians(30))
    assert d.tables["textstyles"].get(e.style)["backwards"]


def mtext_box(insert, way, up, attachment, w, h):
    row, col = divmod(attachment - 1, 3)
    corner = Vec3(insert) - way * (w * col / 2) + up * (h * row / 2)
    pts = [corner, corner + way * w, corner + way * w - up * h, corner - up * h]
    return sorted((round(p.x, 6) + 0.0, round(p.y, 6) + 0.0) for p in pts)


@pytest.mark.parametrize("attachment", range(1, 10))
@pytest.mark.parametrize("way", [{"rotation": 5}, {"rotation": 140}, {"text_direction": (1, 0, 0)}, {"text_direction": (-1, 0.5, 0)}, {"text_direction": (0, 1, 0)}, {"text_direction": (0, -1, 0)}])
def test_a_mirrored_paragraph_fills_the_same_box_and_can_be_read(tmp_path, attachment, way):
    doc = new()
    src = doc.modelspace().add_mtext("one", dxfattribs={**DOWN, "insert": (12, 5, 1), "attachment_point": attachment, "width": 10, "char_height": 1, **way})
    ux = src.get_text_direction().normalize()
    want = mtext_box((12, 5), ux, Vec3(0, 0, -1).cross(ux), attachment, 10, 4)
    e = only(read(doc, tmp_path)[0])
    r = Vec3.from_angle(e.rotation)
    assert mtext_box(e.position, r, r.orthogonal(), e.attachment, 10, 4) == want
    assert e.position == [12, 5, 1]
    assert r.x > 1e-9 or (abs(r.x) <= 1e-9 and r.y > 0)


def pattern_lines(e):
    """Every line family of a DXF hatch in the world: a point, a direction and a step, told in one way."""
    ocs, out = e.ocs(), []
    for ln in e.pattern.lines:
        way = ocs.to_wcs(Vec3.from_deg_angle(ln.angle))
        step = ocs.to_wcs(Vec3(ln.offset))
        n = way.orthogonal()
        if not ln.dash_length_items and (way.y < -1e-9 or (abs(way.y) <= 1e-9 and way.x < 0)):
            way, n = -way, -n
        gap = abs(step.dot(n))
        place = ocs.to_wcs(Vec3(ln.base_point)).dot(n) % gap
        out.append((round(way.x, 4) + 0.0, round(way.y, 4) + 0.0, round(gap, 4), round(place, 3) % round(gap, 3), tuple(round(abs(v), 4) for v in ln.dash_length_items)))
    return sorted(out)


@pytest.mark.parametrize("name,angle", [("ANSI31", 0), ("ANSI31", 20), ("ANSI37", 10), ("ANSI33", 0), ("BRICK", 0), ("ESCHER", 15), ("AR-CONC", 0), ("USERS", 0)])
def test_the_pattern_of_a_mirrored_hatch_leans_the_other_way(tmp_path, name, angle):
    doc = new()
    h = doc.modelspace().add_hatch(dxfattribs=dict(DOWN))
    if name == "USERS":
        h.set_pattern_fill(name, definition=[(30, (1, 2), (0.5, 3), [2, -1]), (0, (0, 0), (0, 4), [])], pattern_type=2)
    else:
        h.set_pattern_fill(name, angle=angle, scale=2)
    h.paths.add_polyline_path([(10, 0), (30, 0), (30, 20), (10, 20)], is_closed=True)
    d, _ = read(doc, tmp_path)
    out = written(d, tmp_path).modelspace()[0]
    got, want = pattern_lines(out), pattern_lines(h)
    assert len(got) == len(want)
    for a, b in zip(got, want):
        assert a[:3] == pytest.approx(b[:3], abs=2e-3) and a[4] == pytest.approx(b[4], abs=2e-3)
        off = abs(a[3] - b[3])
        assert min(off, abs(a[2] - off)) < 5e-3


def test_a_mirrored_hatch_of_a_known_pattern_keeps_its_name(tmp_path):
    from app.doc import patterns

    doc = new()
    h = doc.modelspace().add_hatch(dxfattribs=dict(DOWN))
    k = patterns.scale_unit(True)
    f = patterns.LIBRARY["ANSI31"][0]
    a = math.radians(f["angle"])
    dx, dy = f["offset"]
    step = ((math.cos(a) * dx - math.sin(a) * dy) * k, (math.sin(a) * dx + math.cos(a) * dy) * k)
    h.set_pattern_fill("ANSI31", definition=[(f["angle"], (0, 0), step, [])])
    h.paths.add_polyline_path([(10, 0), (30, 0), (30, 20)], is_closed=True)
    e = only(read(doc, tmp_path)[0])
    assert e.pattern == "ANSI31" and not e.pattern_lines and abs(math.degrees(e.pattern_angle) % 180 - 90) < 1e-6


def test_a_gradient_runs_the_other_way(tmp_path):
    doc = new()
    h = doc.modelspace().add_hatch(dxfattribs=dict(DOWN))
    h.set_gradient((255, 0, 0), (0, 0, 255), rotation=30)
    h.paths.add_polyline_path([(10, 0), (30, 0), (30, 20)], is_closed=True)
    e = only(read(doc, tmp_path)[0])
    assert math.isclose(math.cos(e.gradient["angle"]), -math.cos(math.radians(30))) and math.isclose(math.sin(e.gradient["angle"]), 0.5)


@pytest.mark.parametrize("kind", ["linear", "aligned", "radius", "angular"])
def test_a_mirrored_dimension_and_its_picture_lie_at_their_world_place(tmp_path, kind):
    doc = ezdxf.new("R2018", setup=True)
    sp = doc.modelspace()
    a = {"dxfattribs": dict(DOWN)}
    if kind == "linear":
        made = sp.add_linear_dim(base=(20, 12), p1=(10, 2), p2=(30, 5), angle=20, **a)
    elif kind == "aligned":
        made = sp.add_aligned_dim(p1=(10, 2), p2=(30, 5), distance=4, **a)
    elif kind == "radius":
        made = sp.add_radius_dim(center=(20, 5), radius=6, angle=40, **a)
    else:
        made = sp.add_angular_dim_3p(base=(20, 14), center=(20, 2), p1=(30, 4), p2=(12, 9), **a)
    dim = made.render().dimension
    dim.dxf.extrusion = (0, 0, -1)
    ocs = OCS((0, 0, -1))
    for name in ("defpoint", "defpoint2", "defpoint3", "defpoint4"):
        if dim.dxf.hasattr(name):
            dim.dxf.set(name, ocs.to_wcs(dim.dxf.get(name)))
    want = source_lines(dim.virtual_entities())
    d, _ = read(doc, tmp_path)
    e = only(d)
    assert e.normal == [0, 0, 1] and e.block
    assert Vec3(e.def_point).isclose(dim.dxf.defpoint)
    assert Vec3(e.text_point).isclose(ocs.to_wcs(dim.dxf.text_midpoint))
    kids = [d.ents[h] for h in d.spaces["block:" + e.block]]
    same(drawn_lines(d, [k for k in kids if k.kind != "insert"]), source_lines(v for v in dim.virtual_entities() if v.dxftype() != "INSERT"))
    texts = [k for k in kids if k.kind == "mtext"]
    assert texts and all(Vec3(t.position).isclose(ocs.to_wcs(dim.dxf.text_midpoint), abs_tol=1e-6) for t in texts)
    out = written(d, tmp_path).modelspace()[0]
    same(source_lines(out.virtual_entities()), want)
    if kind in ("linear", "aligned"):
        from app.dim import measure

        size = Vec3(20, 3).magnitude if kind == "aligned" else 20 * math.cos(math.radians(20)) + 3 * math.sin(math.radians(20))
        assert math.isclose(measure.value_of(e), size, rel_tol=1e-9)


def test_a_multiline_keeps_its_vertices_and_changes_side(tmp_path):
    doc = new()
    src = doc.modelspace().add_mline([(0, 0), (10, 0), (10, 8)], dxfattribs={"scale_factor": 2.0})
    src.dxf.extrusion = (0, 0, -1)
    src.set_justification(0)
    src.update_geometry()
    want = source_lines(src.virtual_entities())
    d, _ = read(doc, tmp_path)
    from app.doc.kinds import mline

    e = only(d)
    got = [[mline.element_point(e, k, i) for i in range(3)] for k in range(2)]
    corners = {(round(p[0], 6), round(p[1], 6)) for ln in want for p in ln}
    assert {(round(p[0], 6) + 0.0, round(p[1], 6) + 0.0) for ln in got for p in ln} == corners


def test_tilted_planes_are_kept_and_named_in_the_report(tmp_path):
    doc = new()
    sp = doc.modelspace()
    tilt = {"extrusion": (0, -1, 0)}
    sp.add_circle((5, 6, 7), 2, dxfattribs=tilt)
    poly = sp.add_lwpolyline([(1, 2), (5, 2), (5, 9)], dxfattribs={**tilt, "elevation": 3})
    want = [tuple(poly.ocs().to_wcs((x, y, 3))) for x, y in ((1, 2), (5, 2), (5, 9))]
    d, report = read(doc, tmp_path)
    circle, line = model(d)
    middle = poly.ocs().to_wcs((5, 6, 7))
    assert circle.kind == "spline" and all(math.isclose(Vec3(p).distance(middle), 2) for p in circle.control_points[::2])
    assert line.kind == "polyline3d" and all(Vec3(a).isclose(b) for a, b in zip(line.points, want))
    assert any("2 objects in a tilted plane (1 circle, 1 lwpolyline)" in n for n in report.notes)
    out = written(d, tmp_path).modelspace()
    assert [e.dxftype() for e in out] == ["CIRCLE", "LWPOLYLINE"] and out[0].dxf.radius == 2
    assert out[0].ocs().to_wcs(out[0].dxf.center).isclose(poly.ocs().to_wcs((5, 6, 7)))


def test_a_clip_boundary_stored_from_behind_frames_the_right_side(tmp_path):
    doc = new()
    sheet = doc.paperspace()
    ring = sheet.add_lwpolyline([(-10, 10), (-60, 10), (-60, 50)], close=True, dxfattribs=dict(DOWN))
    vp = sheet.add_viewport((35, 30), (50, 40), (0, 0), 40)
    vp.dxf.clipping_boundary_handle = ring.dxf.handle
    vp.dxf.flags = vp.dxf.flags | 65536
    d, _ = read(doc, tmp_path)
    found = [e for e in d.ents.values() if e.kind == "viewport" and e.clip]
    assert [v["p"] for v in found[0].clip] == [[10, 10], [60, 10], [60, 50]]


def test_what_formcad_wrote_itself_comes_back_exactly(docs, tmp_path):
    from tests.interchange.common import draw_sample, model as shown, ok

    src = draw_sample(docs())
    path = tmp_path / "own.dxf"
    ok(src, "export", path=str(path))
    back = docs.open(path)
    drop = ("handle", "extra", "block", "sources", "reactors", "associativity", "box")

    def plain(e):
        return {k: v for k, v in e.items() if k not in drop and k not in ("loops",)}

    a, b = [plain(e) for e in shown(src)], [plain(e) for e in shown(back)]
    assert len(a) > 9 and len(a) == len(b)
    for x, y in zip(a, b):
        assert x["kind"] == y["kind"]
        for k in x:
            if isinstance(x[k], float):
                assert math.isclose(x[k], y[k], abs_tol=1e-9), (x["kind"], k)
            else:
                assert _near(x[k], y[k]), (x["kind"], k, x[k], y[k])


def _near(a, b):
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(a, b, abs_tol=1e-9)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_near(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_near(a[k], b[k]) for k in a)
    return a == b


def test_a_mirrored_drawing_reads_the_same_a_second_time(tmp_path):
    doc = new()
    sp = doc.modelspace()
    for make in KINDS.values():
        make(sp)
    leaf_block(doc)
    sp.add_blockref("LEAF", (30, 12), dxfattribs={**DOWN, "rotation": 20})
    sp.add_text("FLOOR", dxfattribs={**DOWN, "insert": (12, 5)})
    first, _ = read(doc, tmp_path)
    out = tmp_path / "again.dxf"
    dxf_write.write_file(first, str(out), "R2018")
    second, _ = dxf_read.read_file(str(out))
    a, b = [e.to_dict() for e in model(first)], [e.to_dict() for e in model(second)]
    skip = ("handle", "extra", "xdata", "loops")
    assert len(a) == len(b)
    for x, y in zip(a, b):
        assert all(_near(x[k], y[k]) for k in x if k not in skip), x["kind"]


def test_a_mirrored_pdf_sheet_lies_on_its_world_place(tmp_path):
    import pypdfium2

    pdf = pypdfium2.PdfDocument.new()
    pdf.new_page(612, 792)
    pdf.save(str(tmp_path / "sheet.pdf"))
    doc = new()
    sheet = doc.add_underlay_def(filename="sheet.pdf", fmt="pdf", name="1")
    doc.modelspace().add_underlay(sheet, insert=(10, 5, 0), scale=(2, 2, 2), rotation=30, dxfattribs=dict(DOWN))
    e = only(read(doc, tmp_path)[0])
    ocs = OCS((0, 0, -1))
    way = Vec3.from_deg_angle(30)
    want = [ocs.to_wcs(Vec3(10, 5)), ocs.to_wcs(Vec3(10, 5) + way * 17), ocs.to_wcs(Vec3(10, 5) + way.orthogonal() * 22)]
    assert all(Vec3(a).isclose(b, abs_tol=1e-6) for a, b in zip(e.corners, want))


@pytest.mark.parametrize("name", ["hatch of a polyline", "hatch of edges", "arc", "lwpolyline"])
def test_a_file_formcad_wrote_before_with_the_plane_still_facing_down_is_put_right(tmp_path, monkeypatch, name):
    from app.interchange import dxf_write, ocs

    monkeypatch.setattr(dxf_write, "_down", lambda n: False)
    doc = new()
    KINDS[name](doc.modelspace())
    want = source_lines(doc.modelspace())
    d, _ = read(doc, tmp_path)
    ocs.flip(d, only(d))
    only(d).normal = [0.0, 0.0, -1.0]
    old = written(d, tmp_path, name="old.dxf")
    assert tuple(old.modelspace()[0].dxf.extrusion) == (0, 0, -1)
    again, _ = dxf_read.read_file(str(tmp_path / "old.dxf"))
    same(drawn_lines(again), want)
