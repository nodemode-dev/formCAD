import math

import pytest

from tests.meshsim import helpers as h

pytestmark = [pytest.mark.kernel, pytest.mark.mesher]

F, L, B, H = 100.0, 100.0, 10.0, 10.0
Z = B * H * H / 6.0


@pytest.fixture(scope="module")
def beam(engine, kernel, mesher):
    doc = h.metric(engine.new_doc())
    body = h.box(doc, [L, B, H])
    mat = h.record(doc, "material", E=200e9, nu=0.3, rho=7850.0)
    load = h.record(doc, "load", type="force", value=F, direction=[0, 0, -1], select={"plane": {"axis": "x", "value": L}})
    fix = h.record(doc, "fixture", type="fixed", select={"plane": {"axis": "x", "value": 0}})
    sid = h.record(doc, "study", type="static", geometry={"body": body}, material=mat, loads=[load], fixtures=[fix], mesh={"maxh_mm": 4})
    h.solved(doc, sid)
    yield doc, sid
    engine.raw("POST", doc.url("/close"), json={"force": True})


@pytest.mark.parametrize("x", [30.0, 50.0, 70.0])
def test_the_stress_read_on_the_face_and_inside_a_beam_is_m_over_z_within_three_percent(beam, x):
    doc, sid = beam
    top, bottom, half = h.probe(doc, sid, [(x, B / 2, H), (x, B / 2, 0.0), (x, B / 2, 0.75 * H)])
    want = F * (L - x) / Z * 1e6
    assert top["stress_pa"]["xx"] == pytest.approx(want, rel=0.03)
    assert bottom["stress_pa"]["xx"] == pytest.approx(-want, rel=0.03)
    assert half["stress_pa"]["xx"] == pytest.approx(want / 2, rel=0.05)
    assert top["von_mises_pa"] == pytest.approx(want, rel=0.03)
    assert top["principal_pa"][0] == pytest.approx(want, rel=0.03)


def test_the_colours_of_the_picture_carry_the_same_stress_as_the_probe(beam):
    doc, sid = beam
    shown = doc.get("/sim/studies/%s/result/display" % sid, field="vm")
    pts = [shown["positions"][i:i + 3] for i in range(0, len(shown["positions"]), 3)]
    rows = [(p, v) for p, v in zip(pts, shown["values"]) if 25 < p[0] < 75 and abs(p[2] - H) < 1e-6 and 1 < p[1] < 9]
    assert len(rows) > 10
    for p, v in rows:
        assert v == pytest.approx(F * (L - p[0]) / Z * 1e6, rel=0.05)


def test_the_shear_in_the_middle_of_the_height_is_three_halves_of_the_mean(beam):
    doc, sid = beam
    mid = h.probe(doc, sid, [(50.0, y, H / 2) for y in (3.0, 5.0, 7.0)])
    mean = sum(abs(p["stress_pa"]["xz"]) for p in mid) / 3
    assert mean == pytest.approx(1.5 * F / (B * H) * 1e6, rel=0.08)
    assert math.isfinite(mean)
