import math

import ezdxf
import numpy as np
import pytest
from ezdxf.math import Matrix44, Vec3
from scipy.spatial import cKDTree

from app.display import flatten, shapes
from app.dim.regen import make_context
from app.doc import attribs, blockdefs, blockxf
from app.doc import entities as E
from app.doc.document import Document
from app.doc.model import Drawing
from app.interchange import dwgdoc, dwgread, dxf_read, dxf_write
from app.interchange.dwgcodec import writer
from tests.interchange.common import ok
from tests.interchange.test_mirrored_blocks import apart, far

DOWN = {"extrusion": (0, 0, -1)}
WORD = "HILL"
JUST = [(0, 0), (1, 0), (2, 0), (4, 0), (0, 1), (2, 1), (1, 2), (0, 2), (2, 3), (0, 3), (3, 0), (5, 0)]
DROP = 1.0 / 3.0


def unit_width():
    return draw_boxes(Drawing(), [E.Text(text=WORD, height=1.0)])[0][1][0]


def draw(d, ents):
    ctx = make_context(Document(d, "t", "", "drawing", d.metric))
    out = []
    stack = [shapes.build(e, ctx)[0] for e in ents]
    while stack:
        g = stack.pop()
        if g["type"] == "compound":
            stack += g["parts"]
        else:
            out.append(g)
    return out


def draw_boxes(d, ents):
    return [g["box"] for g in draw(d, ents) if g["type"] == "text"]


def draw_lines(d, ents):
    out = []
    for g in draw(d, ents):
        t = g["type"]
        if t == "line":
            out.append([g["p1"], g["p2"]])
        elif t == "arc":
            out.append(flatten.arc_pts(*g["c"], g["r"], g["a0"], flatten.ccw(g["a0"], g["a1"]), 180))
        elif t == "poly":
            pts = flatten.poly_pts(g["verts"], g["closed"])
            out.append(pts + pts[:1] if g["closed"] else pts)
    return out


def word_box(e, m, width):
    """The world corners of a TEXT or ATTRIB, from its DXF values alone."""
    x = e.dxf
    ha, va = x.get("halign", 0), x.get("valign", 0)
    at = Vec3(x.align_point if ha or va else x.insert)
    h, w, turn = x.height, width * x.height * x.get("width", 1.0), Vec3.from_deg_angle(x.get("rotation", 0.0))
    flags = x.get("text_generation_flag", 0)
    if ha in (3, 5):
        run = Vec3(x.align_point) - Vec3(x.insert)
        w, h, turn, at = run.magnitude, run.magnitude / width if ha == 3 else h, run.normalize(), Vec3(x.insert) + run / 2
        x0, y0 = -w / 2, 0.0
    else:
        x0 = {0: 0.0, 1: -w / 2, 2: -w, 4: -w / 2}[ha]
        y0 = -h / 2 if ha == 4 else {0: 0.0, 1: DROP * h, 2: -h / 2, 3: -h}[va]
    kx, ky = -1.0 if flags & 2 else 1.0, -1.0 if flags & 4 else 1.0
    corners = [at + turn * (px * kx) + turn.orthogonal() * (py * ky) for px in (x0, x0 + w) for py in (y0, y0 + h)]
    return [m.transform(e.ocs().to_wcs(p)) for p in corners]


def of_file(ents, width, m=None):
    """World lines and text boxes of DXF entities; blocks are taken through the matrices ezdxf gives."""
    from ezdxf import path as dxfpath

    m = m or Matrix44()
    lines, boxes = [], []
    for e in ents:
        t = e.dxftype()
        if t == "INSERT":
            for i, one in enumerate(e.multi_insert() if e.mcount > 1 else [e]):
                a, b = of_file(one.block(), width, one.matrix44() @ m)
                lines, boxes = lines + a, boxes + b
            boxes += [word_box(a, m, width) for a in e.attribs]
        elif t == "TEXT":
            boxes.append(word_box(e, m, width))
        elif t == "HATCH":
            lines += [[m.transform(p) for p in q.flattening(1e-4)] for q in dxfpath.from_hatch(e)]
        elif t != "ATTDEF":
            lines.append([m.transform(p) for p in dxfpath.make_path(e).flattening(1e-4)])
    return [[(p[0], p[1]) for p in ln] for ln in lines], [[(p[0], p[1]) for p in b] for b in boxes]


def match(got, want, near, tol):
    """Every wanted path or box is found once among those that are there."""
    middle = lambda paths: np.array([(np.min(p, 0) + np.max(p, 0)) / 2 for p in paths])
    assert len(got) == len(want)
    tree, taken = cKDTree(middle(got)), set()
    for w, close in zip(want, tree.query_ball_point(middle(want), 0.5)):
        hit = next((k for k in close if k not in taken and near(got[k], w) < tol), None)
        assert hit is not None, "nothing at %s, but %s" % (np.round(w, 3)[:4], [np.round(got[k], 3)[:4] for k in close][:3])
        taken.add(hit)


def justified(at, ha, va, rot):
    a = {"halign": ha, "valign": va, "rotation": rot, "height": 1.0}
    if ha or va:
        a["align_point"] = Vec3(at) + (Vec3.from_deg_angle(rot, 6) if ha in (3, 5) else Vec3())
    return a


def source():
    doc = ezdxf.new("R2018")
    leaf = doc.blocks.new("LEAF", base_point=(1, 1))
    leaf.add_line((0, 0), (6, 1))
    leaf.add_arc((3, 2), 2, 10, 130)
    leaf.add_arc((8, 2), 1.5, 200, 20, dxfattribs=dict(DOWN))
    leaf.add_lwpolyline([(0, 0, 0.5), (3, 4, 0), (5, 1, 0)], format="xyb", close=True)
    leaf.add_hatch(dxfattribs=dict(DOWN)).paths.add_polyline_path([(0, 0, 0.3), (4, 0, 0), (4, 3, 0)])
    leaf.add_text(WORD, dxfattribs={"insert": (2, 6), **justified((2, 6), 0, 0, 10)})
    leaf.add_text(WORD, dxfattribs={"insert": (2, 9), **justified((2, 9), 2, 2, 0), **DOWN})
    for i, (ha, va) in enumerate(JUST):
        at, rot = (12, 3 * i), (0, 25, 90)[i % 3]
        leaf.add_attdef("A%d" % i, at, WORD, dxfattribs=justified(at, ha, va, rot))
    tree = doc.blocks.new("TREE", base_point=(2, 0))
    values = {"A%d" % i: WORD for i in range(len(JUST))}
    for place, more in (((12, 3), {**DOWN, "rotation": 40}), ((-9, 3), {"rotation": 15}), ((40, 0), {"xscale": -1, "rotation": 200})):
        tree.add_blockref("LEAF", place, dxfattribs=more).add_auto_attribs(values)
    sp = doc.modelspace()
    grid = {"row_count": 2, "column_count": 2, "row_spacing": 60, "column_spacing": 70}
    for i, more in enumerate(({}, DOWN, {**DOWN, "rotation": 200}, {"xscale": -1}, {"yscale": -1, "rotation": 30}, {"xscale": -2, "yscale": 2, "zscale": 2, **DOWN},
                              {**DOWN, **grid, "rotation": 20}, {"xscale": -1, "yscale": -1, "rotation": 5})):
        side = -1 if more.get("extrusion") else 1
        sp.add_blockref("LEAF", (side * 300 * i, 0), dxfattribs=more).add_auto_attribs(values)
        if i < 6:
            sp.add_blockref("TREE", (side * 300 * i, 400), dxfattribs=more)
    hand = sp.add_blockref("LEAF", (0, 900), dxfattribs={"xscale": -1})
    for i, (ha, va) in enumerate(JUST):
        at = (-30, 900 + 4 * i)
        hand.add_attrib("A%d" % i, WORD, at, dxfattribs={**justified(at, ha, va, (0, 35)[i % 2]), "height": 1.5 if i % 4 else 1.0})
    for i, flags in enumerate((0, 2, 4, 6)):
        for j, (ha, va) in enumerate(JUST[:10]):
            at = (40 * j, 1100 + 30 * i)
            sp.add_text(WORD, dxfattribs={"insert": at, **justified(at, ha, va, 20 * j), "text_generation_flag": flags})
    return doc


def model(d):
    return [d.ents[h] for h in d.spaces["model"]]


def open_dxf(doc, path):
    doc.saveas(path)
    return dxf_read.read_file(str(path))[0]


def check(d, want):
    lines, boxes = want
    match(draw_boxes(d, model(d)), boxes, far, 0.02)
    match(draw_lines(d, model(d)), lines, apart, 0.05)


def check_exploded(d, want):
    lines, boxes, parts = *want, []
    for e in model(d):
        if e.kind != "insert":
            parts.append(e)
            continue
        parts += blockdefs.expand_insert(d, e, False) + [t for _a, t in attribs.shown_texts(d, e)]
    match(draw_boxes(d, parts), boxes, far, 0.02)
    match(draw_lines(d, parts), lines, apart, 0.05)


def test_a_drawing_of_mirrored_blocks_keeps_every_place_through_open_export_and_explode(tmp_path):
    width = unit_width()
    src = source()
    want = of_file(src.modelspace(), width)
    assert len(want[1]) > 300
    d = open_dxf(src, tmp_path / "in.dxf")
    check(d, want)
    check_exploded(d, want)
    for e in model(d):
        for _a, t in attribs.shown_texts(d, e) if e.kind == "insert" and e.scale[0] * e.scale[1] < 0 else ():
            assert blockxf.upright(t.rotation) and not d.tables["textstyles"].get(t.style)["backwards"]
    dxf_write.write_file(d, str(tmp_path / "out.dxf"), "R2018")
    out = ezdxf.readfile(tmp_path / "out.dxf")
    seen = of_file(out.modelspace(), width)
    match(seen[1], want[1], far, 0.02)
    match(seen[0], want[0], apart, 0.05)
    again = dxf_read.read_file(str(tmp_path / "out.dxf"))[0]
    check(again, want)
    check_exploded(again, want)
    assert [placed(e) for e in model(again)] == [placed(e) for e in model(d)]
    assert len(again.tables["textstyles"]) == len(d.tables["textstyles"])
    for year in (2000, 2018):
        path = str(tmp_path / ("out%d.dwg" % year))
        writer.write_dwg(ezdxf.readfile(tmp_path / "out.dxf"), path, year)
        back = dwgdoc.build(dwgread.read(path))[0]
        seen = of_file(back.modelspace(), width)
        match(seen[1], want[1], far, 0.02)
        match(seen[0], want[0], apart, 0.05)
        third = open_dxf(back, tmp_path / ("back%d.dxf" % year))
        check(third, want)


def placed(e):
    if e.kind != "insert":
        return e.kind, [round(v, 6) for v in e.position], round(e.rotation, 6), e.halign, e.valign, e.style
    return [("own" in a, [round(v, 6) + 0.0 for v in a["shift"] or []]) for a in e.attributes]


def test_an_attribute_of_formcad_itself_comes_back_without_a_place_of_its_own(docs, tmp_path):
    doc = docs()
    for i, just in enumerate(("Left", "Center", "Right", "Middle", "TL", "MR", "BC")):
        ok(doc, "attdef", tag="T%d" % i, default=WORD, point=[3, 5 * i], height=1.0, rotation=(0, 40, 90)[i % 3], justify=just)
    ok(doc, "block", name="PLATE", handles=doc.handles(), base=[0, 0], mode="delete")
    for i, (scale, turn) in enumerate((([1, 1], 0), ([-1, 1], 0), ([1, -1], 30), ([-2, 2], 200), ([-1, -1], 10))):
        ok(doc, "insert", name="PLATE", point=[100 * i, 0], scale=scale, rotation=turn, attributes={})
    for name in ("own.dxf", "own.dwg"):
        ok(doc, "export", path=str(tmp_path / name))
        back = docs.open(tmp_path / name) if name.endswith("dxf") else docs()
        if name.endswith("dwg"):
            ok(back, "import", path=str(tmp_path / name))
        found = [e for e in back.entities("insert") if e["owner"] == "model"]
        assert len(found) == 5
        for e in found:
            assert len(e["attributes"]) == 7
            assert all(a["shift"] is None and "own" not in a for a in e["attributes"])


def test_an_attribute_turned_by_hand_in_another_program_is_shown_turned_and_follows_its_block(tmp_path):
    doc = ezdxf.new("R2018")
    doc.blocks.new("TAG").add_attdef("NO", (2, 1), WORD, dxfattribs={"height": 1.0})
    ref = doc.modelspace().add_blockref("TAG", (10, 0))
    ref.add_attrib("NO", WORD, (14, 3), dxfattribs={"height": 2.0, "rotation": 60, "halign": 2, "align_point": (15, 4)})
    d = open_dxf(doc, tmp_path / "in.dxf")
    width = unit_width()
    want = of_file(doc.modelspace(), width)[1]
    (e,) = model(d)
    match(draw_boxes(d, [e]), want, far, 0.02)
    e.rotation = math.pi / 2
    turned = [[(10 - y, x - 10) for x, y in b] for b in want]
    match(draw_boxes(d, [e]), turned, far, 0.02)


@pytest.mark.parametrize("version", ["R12", "R2000", "R2018"])
def test_letters_that_run_backwards_or_upside_down_say_so_on_the_text(tmp_path, version):
    src = ezdxf.new("R2018")
    for i, flags in enumerate((0, 2, 4, 6)):
        src.modelspace().add_text(WORD, dxfattribs={"insert": (0, 5 * i), "text_generation_flag": flags})
        src.blocks.new("B%d" % i).add_attdef("T", (1, 1), WORD, dxfattribs={"text_generation_flag": flags})
        src.modelspace().add_blockref("B%d" % i, (9, 5 * i)).add_attrib("T", WORD, (10, 5 * i + 1), dxfattribs={"text_generation_flag": flags})
    d = open_dxf(src, tmp_path / "in.dxf")
    for _round in range(2):
        dxf_write.write_file(d, str(tmp_path / "out.dxf"), version)
        out = ezdxf.readfile(tmp_path / "out.dxf")
        assert [t.dxf.get("text_generation_flag", 0) for t in out.modelspace().query("TEXT")] == [0, 2, 4, 6]
        assert [r.attribs[0].dxf.get("text_generation_flag", 0) for r in out.modelspace().query("INSERT")] == [0, 2, 4, 6]
        assert [out.blocks.get("B%d" % i)[0].dxf.get("text_generation_flag", 0) for i in range(4)] == [0, 2, 4, 6]
        styles = len(d.tables["textstyles"])
        d = dxf_read.read_file(str(tmp_path / "out.dxf"))[0]
        assert len(d.tables["textstyles"]) == styles
