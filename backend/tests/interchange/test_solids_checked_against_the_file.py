import math

import numpy as np
import pytest

from tests.interchange.common import metric, ok


def solids(doc):
    return [e for e in doc.entities() if e["kind"] == "solidbody"]


def neutral(doc, tmp_path):
    from app.interchange.brep import stepin

    path = tmp_path / "one.step"
    ok(doc, "export", path=str(path))
    return stepin.read(str(path))


@pytest.fixture()
def shape(docs, kernel, tmp_path):
    def make(kind):
        doc = metric(docs())
        if kind == "box":
            ok(doc, "box", corner=[5, 6, 7], size=[10, 20, 30])
        elif kind == "sphere":
            ok(doc, "sphere", center=[50, -20, 5], radius=8)
        elif kind == "cone":
            ok(doc, "cone", center=[10, 0, 3], radius=9, height=12)
        elif kind == "torus":
            ok(doc, "torus", center=[3, 90, 0], major=20, minor=4)
        else:
            ok(doc, "box", corner=[0, 0, 0], size=[40, 30, 10])
            ok(doc, "cylinder", center=[20, 15, -5], radius=6, height=20)
            doc.post("/bodies/combine", {"op": "subtract", "handles": [e["handle"] for e in solids(doc)]})
        return doc

    return make


@pytest.mark.kernel
@pytest.mark.parametrize("kind,volume", [("box", 6000.0), ("sphere", 4 / 3 * math.pi * 512), ("cone", math.pi * 81 * 4), ("torus", 2 * math.pi ** 2 * 20 * 16), ("drilled", 12000 - 360 * math.pi)])
def test_the_volume_of_a_file_is_found_from_its_faces_alone(shape, tmp_path, kind, volume):
    from app.interchange.brep import measure

    body = neutral(shape(kind), tmp_path)
    got = measure.volume(body)
    assert got is not None and got[0] == pytest.approx(volume, rel=2e-3)
    assert body.extra["turned"] == []


@pytest.mark.kernel
def test_a_file_whose_faces_say_the_wrong_side_is_out_still_becomes_a_sound_solid_of_the_right_size(shape, tmp_path):
    from app.interchange.brep import bring
    from app.interchange.brep.model import Node
    from app.interchange.errors import Report
    from app.solid import work

    body = neutral(shape("drilled"), tmp_path)
    for f in list(body.faces())[:3]:
        f.same = not f.same
    report = Report()
    d = bring.drawing(Node("plate", [body]), "plate.x_t", "x_t", report)
    (e,) = [e for e in d.entities("model") if e.kind == "solidbody"]
    assert e.summary["valid"] and e.summary["closed"]
    assert work.mass_properties(d, e)["volume"] == pytest.approx(12000 - 360 * math.pi, rel=1e-6)
    assert report.extra["check"]["compared"] == 1 and not report.extra["check"]["bad"] and not report.warnings


@pytest.mark.kernel
def test_a_solid_that_comes_in_smaller_than_its_file_is_named_with_both_volumes(shape, tmp_path):
    from app.interchange.brep import check, model
    from app.interchange.errors import Report

    doc = shape("box")
    body = neutral(doc, tmp_path)
    for f in body.faces():
        f.surface = model.scaled(f.surface, 1.2)
        for lp in f.loops:
            lp.edges = [(model.Edge(model.Vertex(e.v0.p * 1.2), model.Vertex(e.v1.p * 1.2), model.scaled(e.curve, 1.2), e.same), fwd) for e, fwd in lp.edges]
    from app.doc.service import service

    d = service.docs[doc.id].drawing
    ents = [e for e in d.entities("model") if e.kind == "solidbody"]
    report = Report()
    res = check.compare(d, [body], ents)
    check.said(d, res, report)
    (row,) = res["bad"]
    assert row["why"] == "volume" and row["made"] == pytest.approx(6000) and row["file"] == pytest.approx(6000 * 1.728, rel=1e-3)
    assert "42 percent less" in report.warnings[0] and "6000 mm³" in report.warnings[0]


@pytest.mark.kernel
def test_every_parasolid_import_says_that_the_volume_was_compared(docs, shape, tmp_path):
    path = tmp_path / "plate.x_t"
    ok(shape("drilled"), "export", path=str(path))
    out = ok(metric(docs()), "import", path=str(path))
    assert out["report"]["extra"]["check"] == {"bodies": 1, "compared": 1, "bad": [], "open": 0}
    assert any("volume of 1 solid agrees" in n for n in out["report"]["notes"])


def test_a_long_thread_line_is_followed_through_all_its_turns():
    from app.interchange.brep import evalgeo as E
    from app.interchange.brep import measure

    ts = np.linspace(0, 20 * math.pi, 201)
    pts = [np.array([3 * math.cos(t), 3 * math.sin(t), t / 10]) for t in ts]
    s, C = E.cubic(pts)
    c = E.Spline1(3, C, None, np.concatenate([[s[0]], np.repeat(s, 3), [s[-1]]]))
    assert measure.place(c, pts[0]) == c.lo and measure.place(c, pts[-1]) == c.hi
