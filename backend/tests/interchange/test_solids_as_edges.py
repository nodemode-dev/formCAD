import math
from collections import Counter

import ezdxf
import pytest

from tests.interchange.common import metric, ok

pytestmark = pytest.mark.kernel


def solids(doc):
    return [e["handle"] for e in doc.entities() if e["kind"] == "solidbody"]


@pytest.fixture()
def plate(docs, kernel):
    doc = metric(docs())
    ok(doc, "box", corner=[0, 0, 0], size=[40, 30, 10])
    ok(doc, "cylinder", center=[20, 15, -5], radius=6, height=20)
    doc.post("/bodies/combine", {"op": "subtract", "handles": solids(doc)})
    ok(doc, "line", points=[[100, 0], [100, 7]])
    return doc


def test_a_drilled_plate_is_in_the_dxf_file_as_its_twelve_edges_and_two_circles(plate, tmp_path):
    path = tmp_path / "plate.dxf"
    out = ok(plate, "export", path=str(path))
    model = ezdxf.readfile(path).modelspace()
    assert Counter(e.dxftype() for e in model) == {"LINE": 9, "POLYLINE": 4, "CIRCLE": 2}
    assert sorted((round(e.dxf.center.x, 9), round(e.dxf.center.y, 9), round(e.dxf.center.z, 9), round(e.dxf.radius, 9)) for e in model.query("CIRCLE")) == [(20, 15, 0, 6), (20, 15, 10, 6)]
    lengths = sorted(round((e.dxf.end - e.dxf.start).magnitude, 9) for e in model.query("LINE"))
    upright = [[tuple(v) for v in e.points()] for e in model.query("POLYLINE")]
    lengths = sorted(lengths + [round(math.dist(*p), 9) for p in upright])
    assert lengths == [7] + [10] * 4 + [30] * 4 + [40] * 4
    assert any("edges only" in w for w in out["notes"]["warnings"]) and out["notes"]["converted"]["solidbody"] == 1
    assert len(solids(plate)) == 1 and len(plate.entities("line")) == 1


def test_solids_can_still_be_left_out_of_a_dxf_file(plate, tmp_path):
    path = tmp_path / "plate.dxf"
    ok(plate, "export", path=str(path), options={"solids": "leave"})
    assert [e.dxftype() for e in ezdxf.readfile(path).modelspace()] == ["LINE"]


def test_arcs_keep_the_side_they_are_on_and_tilted_circles_their_length(docs, kernel, tmp_path):
    doc = metric(docs())
    ok(doc, "box", corner=[0, 0, 0], size=[20, 20, 20])
    ok(doc, "cylinder", center=[20, 20, -5], radius=6, height=40)
    doc.post("/bodies/combine", {"op": "subtract", "handles": solids(doc)})
    path = tmp_path / "notch.dxf"
    ok(doc, "export", path=str(path))
    arcs = list(ezdxf.readfile(path).modelspace().query("ARC"))
    assert len(arcs) == 2
    for a in arcs:
        assert (a.dxf.center.x, a.dxf.center.y, a.dxf.radius) == pytest.approx((20, 20, 6))
        assert (a.dxf.start_angle % 360, a.dxf.end_angle % 360) == pytest.approx((180, 270))


def test_a_sloping_round_edge_comes_as_a_curve_through_the_right_points(docs, kernel):
    from app.doc.service import service
    from app.interchange import solidlines
    from app.solid import work

    doc = metric(docs())
    ok(doc, "cylinder", center=[0, 0, 0], radius=5, height=10)
    d = service.docs[doc.id].drawing
    e = next(e for e in d.entities("model") if e.kind == "solidbody")
    c = math.cos(0.5), math.sin(0.5)
    turned = work.kcall("transform", {"id": work.worker_id(d, e), "matrix": [1, 0, 0, 0, 0, c[0], -c[1], 0, 0, c[1], c[0], 0]}, 60)
    rows = solidlines.edges(turned["id"], turned["summary"])
    assert [r[0] for r in rows] == ["curve", "curve"]
    length = sum(math.dist(a, b) for a, b in zip(rows[0][1], rows[0][1][1:]))
    assert length == pytest.approx(10 * math.pi, rel=2e-3)
