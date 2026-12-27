"""Beams that meet their support at a slant, and end plates at the top of a column, measured on the solids."""
import math

import numpy as np
import pytest

from app.building import detailing as DT
from app.building import geometry as G
from app.building import model as M
from app.building import nc1 as NC
from app.building import strength


def frame(turn, primary="IPE400", secondary="IPE300", drop=0.0, flip=False):
    h = M.blank()
    p = M.add(h, {"kind": "beam", "start": [0, 0], "end": [8000, 0], "z": 3000, "profile": primary})["id"]
    far = [4000 + 4000 * math.sin(math.radians(turn)), 4000 * math.cos(math.radians(turn))]
    a, b = [4000, 0], far
    s = M.add(h, {"kind": "beam", "start": b if flip else a, "end": a if flip else b, "z": 3000 - drop, "profile": secondary})["id"]
    return h, p, s


def shared(h, a, b):
    drilled = DT.holes(h)
    A, B = (G.other_solid(h, h["elements"][i], drilled) if i[:2] != "CN" else DT.solid(h, h["elements"][i], bolts=False) for i in (a, b))
    return (A ^ B).volume()


@pytest.mark.parametrize("flip", [False, True])
@pytest.mark.parametrize("turn", [0, 20, -30, 45, -50, 60])
def test_a_beam_at_a_slant_stops_before_the_beam_that_carries_it(turn, flip):
    h, p, s = frame(turn, flip=flip)
    out = DT.autopilot(h)
    assert out["made"] == {"fin": 1} and out["skipped"] == []
    cn = next(e["id"] for e in h["elements"].values() if e["kind"] == "connection")
    assert shared(h, p, s) < 1.0 and shared(h, cn, p) < 1.0 and shared(h, cn, s) < 1.0
    assert [r for r in DT.checks(h) if not r["ok"]] == []
    solid = G.other_solid(h, h["elements"][s], {})
    near = np.asarray(solid.to_mesh64().vert_properties)[:, 1].min()
    assert near == pytest.approx(8.6 / 2 + 10, abs=0.3)
    text = NC.parse(NC.member(h, h["elements"][s]))
    if turn:
        saw = text["header"]["flange_end" if flip else "flange_start"]
        assert abs(saw) == pytest.approx(abs(turn), abs=0.01)
    assert strength.check(h, {**h["elements"][cn], "forces": {"V": 50, "N": 0, "M": 0}})


def test_a_beam_added_by_hand_without_a_cut_is_reported_and_a_flat_joint_is_named():
    h, p, s = frame(45)
    M.add(h, {"kind": "connection", "type": "fin", "members": [p, s], "bolts": {"rows": 2, "cols": 1, "d": 16, "pitch": 70}})
    bad = [r["check"] for r in DT.checks(h) if not r["ok"]]
    assert "beam clear of its support" in bad
    h, p, s = frame(70)
    out = DT.autopilot(h)
    assert out["total"] == 0 and out["skipped"][0]["members"] == [p, s] and "20 degrees" in out["skipped"][0]["why"]


@pytest.mark.parametrize("above", [False, True])
def test_an_extended_end_plate_ends_with_its_column(above):
    h = M.blank()
    c = M.add(h, {"kind": "column", "at": [0, 0], "height": 3000, "profile": "HEB300", "rotation": 90})["id"]
    b = M.add(h, {"kind": "beam", "start": [0, 0], "end": [6000, 0], "z": 3000, "profile": "IPE400"})["id"]
    if above:
        h["storeys"].append({"id": "L1", "name": "Level 1", "elevation": 3000.0, "height": 3000.0})
        M.add(h, {"kind": "column", "storey": "L1", "at": [0, 0], "height": 3000, "profile": "HEB300", "rotation": 90})
    cn = M.add(h, {"kind": "connection", "type": "moment", "members": [c, b], "forces": {"V": 60, "N": 0, "M": 80}})
    pl = DT.parts(h, cn)["plates"][0]
    top = pl["c"][2] + pl["h"] / 2.0
    xs = sorted({q["x"] for q in NC.parse(NC.member(h, h["elements"][c]))["holes"]})
    failing = [r for r in DT.checks(h) if not r["ok"] and r["check"] == "hole clear of the end of the member"]
    if above:
        assert top == pytest.approx(3000 + 90) and len(xs) == 4 and xs[-1] > 3000 and len(failing) == 1
        return
    assert top == pytest.approx(3000) and pl["h"] == pytest.approx(400 + 90)
    assert xs == pytest.approx([3000 - 400 - 45, 3000 - 400 + 13.5 + 40, 3000 - 13.5 - 40]) and failing == []
    rows = {r["check"]: r for r in strength.check(h, cn)}
    pair = 2 * 0.9 * 800 * 245 / 1.25 / 1000
    assert rows["moment on the bolt rows"]["resistance"] <= pair * (400 - 13.5 / 2 - 13.5 - 40) / 1000 + 0.01
