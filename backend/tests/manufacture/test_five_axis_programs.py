"""Five-axis toolpaths are measured against the surface they were made for, and their programs are read back with the tool direction worked out from the words."""
import math
import re

import numpy as np
import pytest

from tests.manufacture.helpers import Mill, box_triangles, open_mesh

POSTS = ("linuxcnc_5axis", "fanuc_5axis", "sinumerik_5axis", "conversational_5axis")
NUM = r"([-+]?\d*\.?\d+\.?)"
WALL = [[[10, 20, -15], [90, 20, -15]], [[10, 26, 0], [90, 26, 0]]]


@pytest.fixture()
def mill(docs, tmp_path):
    doc = open_mesh(docs, tmp_path, box_triangles((0, 0, -20), (100, 100, 0)), "block")
    m = Mill(doc, machine="mill5")
    m.tool(1, "flat", 10.0, flute_length=30.0)
    m.tool(2, "ball", 8.0)
    return m


def read(text, post):
    """Every positioning block as (rapid, tip, tool direction, feed, tip control on), or the change height as None for Z."""
    pos, k, ac = [None] * 3, np.array([0.0, 0.0, 1.0]), [0.0, 0.0]
    tip, feed, rapid, spin, out = post == "linuxcnc_5axis", None, True, False, []
    letters = {"fanuc_5axis": ("I", "J", "K"), "sinumerik_5axis": ("A3=", "B3=", "C3="), "conversational_5axis": ("TX", "TY", "TZ")}.get(post)
    for ln in text.splitlines():
        s = re.sub(r"\([^()]*\)", "", ln).split(";")[0].strip()
        if post.startswith("conv"):
            s = re.sub(r"^\d+ ", "", s)
        up = "SUPA" in s or "G28" in s or "M91" in s
        if re.search(r"\bM3\b", s):
            spin = True
        if re.search(r"\bM5\b", s):
            spin = False
        if "G43.5" in s or s in ("TRAORI", "L M128"):
            assert pos[2] == 999.0, "tip control starts away from the change height"
            tip = True
        if s in ("TRAFOOF", "L M129") or s == "G49" or s.startswith("G43 "):
            tip = post == "linuxcnc_5axis"
        if up:
            assert not tip, "the machine height is reached with tip control on"
            pos[2] = 999.0
            continue
        if s.startswith(("BEGIN", "END", "CYCL", "TOOL", "M", "D", "T")) or not re.match(r"(G0|G1|G43|L|LN)\b", s):
            continue
        rest, turn = s, None
        if letters:
            v = [re.search(r"(?:^| )%s%s" % (re.escape(q), NUM), s) for q in letters]
            if all(v):
                assert tip, "a tool direction without tip control"
                turn = np.array([float(q.group(1)) for q in v])
                turn = turn / np.linalg.norm(turn)
                for q in v:
                    rest = rest.replace(q.group(0), " ")
        for i, a in enumerate("AC"):
            q = re.search(r" %s%s" % (a, NUM), rest)
            if q:
                ac[i] = float(q.group(1))
                a_, c_ = map(math.radians, ac)
                turn = np.array([math.sin(a_) * math.sin(c_), math.sin(a_) * math.cos(c_), math.cos(a_)])
                if post != "linuxcnc_5axis":
                    assert pos[2] == 999.0 and not tip
        moved = False
        for i, a in enumerate("XYZ"):
            q = re.search(r" %s%s" % (a, NUM), rest)
            if q:
                pos[i], moved = float(q.group(1)), True
        q = re.search(r" F%s" % NUM, rest)
        if q:
            feed = float(q.group(1))
        k = k if turn is None else turn
        rapid = "FMAX" in s if post.startswith("conv") else not s.startswith("G1")
        if moved:
            assert rapid or (spin and feed)
            out.append((rapid, tuple(pos), k, feed, tip))
    assert not spin
    return out


def wanted(moves):
    return [(m[0] == "rapid", np.array(m[1:4]), np.array(m[-1]["ax"])) for m in moves if m[0] in ("rapid", "feed")]


def compare(program, moves):
    got = [m for m in program if m[1][2] != 999.0 and None not in m[1]]
    want = wanted(moves)
    cuts, asked = [m for m in got if not m[0]], [m for m in want if not m[0]]
    assert len(cuts) == len(asked)
    for (_, p, k, f, tip), (_, q, a) in zip(cuts, asked):
        assert tip and math.dist(p, q) < 0.001
        assert math.degrees(math.acos(min(1.0, float(np.dot(k, a / np.linalg.norm(a)))))) < 0.002


def test_a_leaning_wall_is_cut_by_the_flank_and_every_post_writes_the_same_tool_direction(mill):
    oid = mill.op("swarf", 1, {"kind": "ruled", "rails": WALL}, {"side": "negative", "protect_floor": False})
    moves = mill.doc.get("/cam/ops/%s/toolpath" % oid)["moves"]
    lean = np.array([0.0, 6.0, 15.0]) / math.hypot(6, 15)
    normal = np.array([0.0, 15.0, -6.0]) / math.hypot(6, 15)
    cuts = [m for m in moves if m[0] == "feed"][1:]
    assert len(cuts) > 50
    side = {round(float(np.dot(np.array(m[1:4]) - np.array([0, 20, -15]), normal)), 4) for m in cuts}
    assert len(side) == 1 and abs(side.pop()) == pytest.approx(5.0, abs=0.001)
    assert all(np.allclose(m[-1]["ax"], lean, atol=1e-5) for m in cuts)
    assert min(m[1] for m in cuts) <= 11.001 and max(m[1] for m in cuts) >= 89.999
    for post in POSTS:
        compare(read(mill.post(post, ops=[oid])[1], post), moves)


def test_a_ball_follows_a_twisted_surface_at_its_radius_with_the_stated_scallop(mill):
    along = np.linspace(10, 90, 41)
    rails = [[[x, 20, -6 + 2 * math.sin(x / 15)] for x in along], [[x, 60, -6 - 3 * math.cos(x / 18)] for x in along]]
    oid = mill.op("flowline", 2, {"kind": "ruled", "rails": rails}, {"side": "up", "scallop": 0.02, "lead": 8.0, "step": 2.0})
    moves = mill.doc.get("/cam/ops/%s/toolpath" % oid)["moves"]
    a, b = (np.array(r, dtype=float) for r in rails)
    s = np.linspace(0, 1, 801)
    legs = [np.linalg.norm(np.diff(r, axis=0), axis=1) for r in (a, b)]
    at = lambda r, d: np.stack([np.interp(s * d.sum(), np.concatenate([[0], np.cumsum(d)]), r[:, i]) for i in range(3)], axis=1)
    pa, pb = at(a, legs[0]), at(b, legs[1])
    v = np.linspace(0, 1, 161)[:, None, None]
    cloud = (pa * (1 - v) + pb * v).reshape(-1, 3)
    from scipy.spatial import cKDTree

    tree = cKDTree(cloud)
    cuts = [m for m in moves if m[0] == "feed" and m[-1]["k"] == "cut"]
    centre = np.array([np.array(m[1:4]) + 4.0 * np.array(m[-1]["ax"]) for m in cuts])
    d = tree.query(centre)[0]
    assert np.abs(d - 4.0).max() < 0.02
    for post in POSTS:
        compare(read(mill.post(post, ops=[oid])[1], post), moves)


def test_a_ball_that_does_not_fit_into_a_crease_says_how_deep_it_cuts(mill):
    rails = [[[10, 20, -4], [50, 20, -14], [90, 20, -4]], [[10, 60, -4], [50, 60, -14], [90, 60, -4]]]
    oid = mill.op("flowline", 2, {"kind": "ruled", "rails": rails}, {"side": "up", "scallop": 0.05, "step": 2.0})
    done = mill.doc.post("/cam/generate", {"ops": [oid], "wait": True})["results"][oid]
    assert any("cuts up to 0.1" in w for w in done["warnings"]), done["warnings"]


def test_the_side_of_a_block_is_faced_from_the_side_and_the_table_turns_back_for_the_next_operation(mill):
    side = mill.op("indexed", 1, None, {"base": "face", "base_params": '{"depth": 1.0}', "a": -90.0, "c": 0.0})
    top = mill.op("contour", 1, {"kind": "rect", "min": [10, 10], "max": [90, 90]}, {"side": "outside", "stepdown": 5.0}, heights={"bottom": -4.0})
    moves = mill.doc.get("/cam/ops/%s/toolpath" % side)["moves"]
    cuts = [m for m in moves if m[0] == "feed"]
    assert all(np.allclose(m[-1]["ax"], [0, -1, 0], atol=1e-6) for m in cuts)
    assert max(m[2] for m in cuts) == pytest.approx(1.0, abs=1e-6)
    assert -26.0 < min(m[3] for m in cuts) <= -15.0 and -5.0 <= max(m[3] for m in cuts) < 6.0
    assert min(m[1] for m in cuts) <= 0.0 and max(m[1] for m in cuts) >= 100.0
    assert all(m[2] < 0.0 for m in moves if m[0] == "rapid")
    for post in POSTS:
        program = read(mill.post(post, ops=[side, top])[1], post)
        flat = [i for i, m in enumerate(program) if not m[0] and m[2][2] > 0.999]
        tilted = [i for i, m in enumerate(program) if not m[0] and m[2][1] < -0.999]
        assert tilted and flat and max(tilted) < min(flat)
        assert min(program[i][1][2] for i in flat) == pytest.approx(-4.0)
        if post != "linuxcnc_5axis":
            assert all(not program[i][4] for i in flat)


def test_a_three_axis_post_refuses_a_tilted_tool(mill):
    from tests.support.engine import Refused

    oid = mill.op("indexed", 1, None, {"base": "face", "base_params": '{"depth": 1.0}', "a": -90.0, "c": 0.0})
    for post in ("fanuc", "linuxcnc", "sinumerik", "conversational"):
        with pytest.raises(Refused) as err:
            mill.post(post, ops=[oid])
        assert "rotary" in err.value.body
