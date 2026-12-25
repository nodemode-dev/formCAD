import json
import math

import numpy as np
import pytest

from app.doc import attribs
from app.doc import entities as E
from tests.interchange.common import ok

GRID = {"rows": 2, "cols": 3, "row_spacing": 9.0, "col_spacing": 14.0}
CASES = [((1, 1), 0.0), ((2, -2), 25.0), ((-1, 1), 70.0), ((1.5, 0.5), -40.0)]


def segments(doc, handles):
    shown = {i["h"]: i for i in json.loads(doc.engine.raw("GET", doc.url("/display")).text)["items"]}
    out = []
    for h in handles:
        g = shown[h]["geom"]
        out += [[*p["p1"], *p["p2"]] for p in (g["parts"] if g["type"] == "compound" else [g])]
    return np.array(out)


def placed(doc, kind="insert"):
    (h,) = [e["handle"] for e in doc.entities(kind) if e["owner"] == "model"]
    return h


def same(got, want):
    order = lambda a: a[np.lexsort(np.round(a, 6).T)]
    assert got.shape == want.shape
    assert np.allclose(order(got), order(want), atol=1e-6)


def moved(m, segs):
    p = np.c_[segs.reshape(-1, 2), np.ones(len(segs) * 2)] @ np.asarray(m).T
    return p[:, :2].reshape(-1, 4)


def about(p, linear):
    p = np.array(p, float)
    linear = np.array(linear, float)
    return np.c_[linear, p - linear @ p]


def turn(deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [[c, -s], [s, c]]


def grid(doc, scale, angle):
    ok(doc, "line", points=[[1, 2], [6, 3]])
    ok(doc, "block", name="TICK", handles=doc.handles(), base=[0, 0], mode="delete")
    ok(doc, "insert", name="TICK", point=[30, 10], scale=list(scale), rotation=angle, array=dict(GRID))
    h = placed(doc)
    assert len(segments(doc, [h])) == 6
    return h


@pytest.mark.parametrize("scale, angle", CASES)
def test_mirror_scale_and_rotate_move_every_copy_of_an_arrayed_block(doc, scale, angle):
    h = grid(doc, scale, angle)
    slope = 2 * math.degrees(math.atan2(2, 5))
    steps = [
        ("rotate", {"base": [3, 4], "angle": 35}, about((3, 4), turn(35))),
        ("scale", {"base": [3, 4], "factor": 2.5}, about((3, 4), np.eye(2) * 2.5)),
        ("mirror", {"p1": [3, 4], "p2": [8, 6], "erase": True}, about((3, 4), np.array(turn(slope)) @ np.diag([1, -1]))),
    ]
    for name, args, m in steps:
        want = moved(m, segments(doc, [h]))
        ok(doc, name, handles=[h], **args)
        h = placed(doc)
        same(segments(doc, [h]), want)


def test_mirroring_a_copy_leaves_the_spacing_of_the_first_block_alone(doc):
    h = grid(doc, (1, 1), 0.0)
    before = segments(doc, [h])
    ok(doc, "mirror", handles=[h], p1=[0, 0], p2=[1, 0], erase=False)
    other = next(e["handle"] for e in doc.entities("insert") if e["handle"] != h)
    same(segments(doc, [h]), before)
    same(segments(doc, [other]), moved(about((0, 0), np.diag([1, -1])), before))


@pytest.mark.parametrize("scale, angle", CASES[1:3])
def test_an_arrayed_block_is_adjusted_once_when_pasted_nested_inserted_and_exploded(docs, scale, angle):
    doc = docs()
    h = grid(doc, scale, angle)
    first = moved(about((0, 0), np.diag([-1, 1])), segments(doc, [h]))
    ok(doc, "mirror", handles=[h], p1=[0, 0], p2=[0, 1], erase=True)
    ref = placed(doc)
    ok(doc, "copybase", handles=[ref], base=[0, 0])
    other = docs()
    ok(other, "pasteclip", point=[7, -3])
    same(segments(other, [placed(other)]), moved([[1, 0, 7], [0, 1, -3]], first))
    ok(doc, "block", name="OUTER", handles=[ref], base=[0, 0], mode="delete")
    ok(doc, "insert", name="OUTER", point=[5, 6], scale=[-2, 2], rotation=20)
    outer = placed(doc)
    want = moved(np.c_[np.array(turn(20)) @ np.diag([-2, 2]), [5, 6]], first)
    same(segments(doc, [outer]), want)
    ok(doc, "explode", handles=[outer])
    inner = placed(doc)
    same(segments(doc, [inner]), want)
    ok(doc, "explode", handles=[inner])
    left = [e for e in doc.entities() if e["owner"] == "model"]
    assert {e["kind"] for e in left} == {"line"}
    same(segments(doc, [e["handle"] for e in left]), want)


@pytest.mark.parametrize("scale", [(1, 1), (-1, 1), (1, -1), (-2, 2), (-1, -1)])
@pytest.mark.parametrize("own", [0, 30, -50, 90, 150, 180])
@pytest.mark.parametrize("angle", [0, 25, 90, 200])
def test_the_text_of_an_attribute_runs_along_its_mirrored_line_and_is_not_turned_over(scale, own, angle):
    m = np.array(turn(angle)) @ np.diag(scale)
    adef = E.AttDef(position=[2, 1, 0], tag="NO", height=1.0, rotation=math.radians(own))
    t = attribs.reference_text(adef, "7", (m[0, 0], m[1, 0], m[0, 1], m[1, 1], 5.0, 6.0))
    along = m @ [math.cos(adef.rotation), math.sin(adef.rotation)]
    along /= np.hypot(*along)
    got = np.array([math.cos(t.rotation), math.sin(t.rotation)])
    assert abs(along[0] * got[1] - along[1] * got[0]) < 1e-9
    if np.linalg.det(m) > 0:
        assert along @ got > 0
    else:
        readable = lambda v: v[0] > 1e-9 or (v[0] > -1e-9 and v[1] > 0)
        assert readable(got) == readable([math.cos(adef.rotation), math.sin(adef.rotation)])
