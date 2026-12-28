"""Turning programs are read block by block as a lathe would, and the insert is swept over a bar to see which part comes out."""
import json
import math
import re

import numpy as np
import pytest

from tests.manufacture.helpers import Mill, box_triangles, open_mesh

NOSE = 0.8
PROFILE = {"units": "diameter", "pts": [[0, 0], [0, 20], [-20, 20], [-30, 30], [-45, 30], [-45, 38], [-50, 38]]}
CUT = {"vc": 150, "fpr": 0.2, "max_rpm": 3000}
KNOWN = {"fanuc_lathe": {"G0", "G1", "G18", "G21", "G28", "G32", "G40", "G50", "G54", "G96", "G97", "G99"}, "lathe_linuxcnc": {"G0", "G1", "G7", "G18", "G21", "G33", "G40", "G43", "G49", "G54", "G90", "G95", "G96", "G97"}}


def wanted(z):
    return 10.0 if z > -20 else 10.0 - (z + 20) / 2 if z > -30 else 15.0 if z > -45 else 19.0


@pytest.fixture()
def lathe(docs, tmp_path):
    doc = open_mesh(docs, tmp_path, box_triangles((-20, -20, -60), (20, 20, 0)), "bar")
    m = Mill(doc, machine="lathe", stock={"kind": "cylinder", "diameter": 40, "length": 60})
    m.tool(1, "insert", 8.0, insert={"nose_radius": NOSE, "tip_angle": 55.0, "lead_angle": 93.0}, coolant="flood")
    m.tool(2, "groove", 3.0)
    m.tool(3, "thread", 8.0)
    return m


def read(text, post):
    """The moves as (kind, radius and z before, radius and z after, feed, tool), with every block checked."""
    lines = [ln for ln in text.splitlines()]
    a = post == "fanuc_lathe"
    if a:
        assert lines[0] == lines[-1] == "%" and re.match(r"O\d{4} \(", lines[1])
        lines = lines[2:-1]
    pos, motion, feed, spin, tool, limit, coolant, moves, ended = [None, None], None, None, None, None, None, False, [], False
    for ln in lines:
        s = re.sub(r"\([^()]*\)", "", ln).strip()
        assert "(" not in s and not ended
        if not s:
            continue
        words = re.findall(r"([A-Z])(-?\d*\.?\d+\.?)", s)
        assert "".join(p + q for p, q in words) == s.replace(" ", ""), s
        g = [p + q for p, q in words if p == "G"]
        assert set(g) <= KNOWN[post], s
        w = dict((p, q) for p, q in words if p not in "GM")
        m = {p + q for p, q in words if p == "M"}
        if a:
            assert all("." in w[k] for k in "XZUWF" if k in w), s
        if "G28" in g:
            assert set(w) <= {"U", "W"} and all(float(v) == 0 for v in w.values())
            pos["UW".index(next(iter(w)))] = 200.0
            motion = None
            continue
        if "G50" in g:
            limit = float(w["S"])
            continue
        if "T" in w:
            assert spin is None and not coolant
            if a:
                assert pos == [200.0, 200.0] and w["T"][:2] == w["T"][2:]
            tool = int(w["T"][:2]) if a else int(w["T"])
        if "G96" in g:
            assert limit or "D" in w, "constant surface speed without a limit"
        if m & {"M3", "M4"}:
            assert float(w["S"]) > 0
            spin = w["S"]
        if "M5" in m:
            spin = None
        coolant = (coolant or "M8" in m) and "M9" not in m
        ended = "M30" in m
        for code in g:
            if code in ("G0", "G1", "G32", "G33"):
                motion = code
        if not set(w) & {"X", "Z"}:
            continue
        end = [float(w["X"]) / 2 if "X" in w else pos[0], float(w["Z"]) if "Z" in w else pos[1]]
        if "F" in w:
            feed = float(w["F"])
        if motion == "G33":
            feed = float(w["K"])
        if motion != "G0":
            assert spin and feed and tool, s
        moves.append((motion, tuple(pos), tuple(end), feed, tool))
        pos = end
    assert ended and spin is None and not coolant
    return moves


def turn(moves, nose, stock=20.0, step=0.02):
    """The bar left after the round nose has passed; a rapid may never reach the standing bar."""
    z = np.arange(-50.0, 0.5, step)
    bar = np.full(len(z), stock)
    for kind, a, b, _, _ in moves:
        if None in a:
            continue
        n = max(1, int(math.dist(a, b) / 0.05))
        for k in range(n + 1):
            x, zc = (a[0] + (b[0] - a[0]) * k / n) + nose, (a[1] + (b[1] - a[1]) * k / n) + nose
            i0, i1 = np.searchsorted(z, (zc - nose, zc + nose))
            if i0 == i1:
                continue
            under = np.maximum(x - np.sqrt(np.maximum(nose ** 2 - (z[i0:i1] - zc) ** 2, 0.0)), 0.0)
            if kind == "G0":
                assert (bar[i0:i1] - under).max() < 0.02, (a, b)
            else:
                bar[i0:i1] = np.minimum(bar[i0:i1], under)
    return z, bar


@pytest.mark.parametrize("post", ["fanuc_lathe", "lathe_linuxcnc"])
def test_a_bar_turned_with_a_touched_off_insert_has_the_drawn_diameters_and_taper(lathe, post):
    lathe.op("turn_face", 1, None, dict(CUT, z_front=0.5))
    lathe.op("turn_rough", 1, None, dict(CUT, profile=json.dumps(PROFILE), doc=2.0, allowance=0.3, z_front=0.0))
    lathe.op("turn_finish", 1, None, dict(CUT, profile=json.dumps(PROFILE), z_front=0.0))
    text = lathe.post(post)[1]
    assert "Tool zero is the tip" in text
    z, bar = turn(read(text, post), NOSE)
    for lo, hi in ((-18.5, -0.1), (-29.5, -21.0), (-43.5, -31.0)):
        part = (z > lo) & (z < hi)
        assert np.abs(bar[part] - [wanted(q) for q in z[part]]).max() < 0.012
    assert (bar - [min(wanted(q), 20.0) for q in z])[z < 0].min() > -0.012


def test_the_program_from_before_still_runs_on_the_nose_centre(lathe):
    a = lathe.op("turn_finish", 1, None, dict(CUT, profile=json.dumps(PROFILE), z_front=0.0, tool_point="centre"))
    text = lathe.post("fanuc_lathe", ops=[a])[1]
    assert "centre of the nose, radius 0.8" in text
    assert min(m[2][0] for m in read(text, "fanuc_lathe") if -15 < m[2][1] < -5 or -21 < m[2][1] < -19) == pytest.approx(10.8, abs=0.02)


@pytest.mark.parametrize("post", ["fanuc_lathe", "lathe_linuxcnc"])
def test_a_groove_a_parting_cut_and_a_thread_read_right_and_pecks_come_back_above_the_bottom(lathe, post):
    lathe.op("turn_groove", 2, None, dict(CUT, z_start=-30.0, width=5.0, bottom_diameter=24.0, allowance=0.1, peck=2.0))
    lathe.op("turn_thread", 3, None, {"major_diameter": 40.0, "pitch": 1.5, "z_start": 0.0, "z_end": -18.0, "passes": 6, "spring_passes": 1, "vc": 100, "max_rpm": 2000})
    lathe.op("turn_partoff", 2, None, dict(CUT, z=-50.0))
    moves = read(lathe.post(post)[1], post)
    deep = {}
    for kind, a, b, feed, tool in moves:
        if tool != 2 or None in a:
            continue
        key = round(b[1], 3)
        if kind == "G0" and b[0] < 20.0:
            assert a[1] == pytest.approx(b[1])
            assert b[0] >= min(deep.get(key, 20.0), 20.0) + 0.1
        if kind == "G1":
            deep[key] = min(deep.get(key, 20.0), b[0])
    assert min(deep.values()) == pytest.approx(0.0, abs=1e-6)
    threads = [m for m in moves if m[0] in ("G32", "G33")]
    assert len(threads) == 7 and all(m[3] == 1.5 and m[1][0] == m[2][0] for m in threads)
    assert threads[-1][1][0] == pytest.approx(20.0 - 0.6134 * 1.5, abs=0.001)


def test_a_milling_operation_is_refused_by_the_lathe_post(lathe):
    from tests.support.engine import Refused

    lathe.tool(5, "flat", 6.0)
    oid = lathe.op("contour", 5, {"kind": "rect", "min": [-10, -10], "max": [10, 10]}, heights={"bottom": -2})
    with pytest.raises(Refused) as err:
        lathe.post("fanuc_lathe", ops=[oid])
    assert "turning operations" in err.value.body or "straight moves" in err.value.body
