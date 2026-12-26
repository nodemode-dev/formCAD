"""Every mill post is read back by a strict control that shares no code with the app, and compared move by move with the toolpath."""
import math

import pytest

from tests.manufacture.controls import rapids_through_material, read
from tests.manufacture.job import RADII, everyday_job

POSTS = ("fanuc", "haas", "linuxcnc", "mach3", "grbl", "sinumerik", "conversational")
CYCLES = {"drill": 15.0, "dwell": 23.0, "peck": 31.0, "chip": 39.0}


@pytest.fixture()
def job(docs, tmp_path):
    m, ops = everyday_job(docs, tmp_path)
    paths = {name: m.doc.get("/cam/ops/%s/toolpath" % oid)["moves"] for name, oid in ops.items()}
    return m, ops, paths


def cuts_wanted(moves):
    pos, out = None, []
    for m in moves:
        if m[0] in ("rapid", "feed"):
            if m[0] == "feed" and math.dist(pos, m[1:4]) > 1e-3:
                out.append((1, pos, tuple(m[1:4]), None))
            pos = tuple(m[1:4])
        elif m[0] == "arc":
            out.append((2 if m[1] == "cw" else 3, pos, tuple(m[2:5]), tuple(m[5:8])))
            pos = tuple(m[2:5])
    return out


def sweep(start, end, centre, kind):
    a = math.atan2(end[1] - centre[1], end[0] - centre[0]) - math.atan2(start[1] - centre[1], start[0] - centre[0])
    a %= 2 * math.pi
    if a < 1e-6 or a > 2 * math.pi - 1e-6:
        return 2 * math.pi
    return a if kind == 3 else 2 * math.pi - a


def same_path(steps, wanted, tol):
    got = [s for s in steps if s.kind in (1, 2, 3) and not s.cycle and math.dist(s.start, s.end) + (s.centre is not None) > 1e-3]
    assert len(got) == len(wanted)
    for s, (kind, start, end, centre) in zip(got, wanted):
        assert s.kind == kind and math.dist(s.start, start) < tol and math.dist(s.end, end) < tol, (s.line, s.start, s.end, start, end)
        if centre is not None:
            assert math.dist(s.centre[:2], centre[:2]) < tol
            r = math.dist(start[:2], centre[:2])
            assert abs(abs(s.sweep()) - sweep(start, end, centre, kind)) * r < 3 * tol


def test_each_control_reads_the_whole_job_and_cuts_what_was_planned(job):
    m, ops, paths = job
    for post in POSTS:
        for units in ("mm", "in"):
            names = [n for n in ops if post != "grbl" or n != "comp"]
            text = m.post(post, units=units, ops=[ops[n] for n in names])[1]
            c = read(text, post)
            assert c.faults == [], (post, units, c.faults[:5])
            milled = [w for n in names if n not in CYCLES for w in cuts_wanted(paths[n])]

            def drilled(s):
                return any(math.dist(p[:2], (x, y)) < 0.002 for p in (s.start, s.end) if None not in p for x in CYCLES.values() for y in (60.0, 75.0))

            others = [s for s in c.steps if s.kind == "dwell" or not drilled(s)]
            same_path(others, milled, 0.001 if units == "mm" else 0.005 if post == "conversational" else 0.0024)
            assert rapids_through_material(c.steps, (0, 0, -20), (100, 100, 0), RADII) == [], (post, units)
            for name, x in CYCLES.items():
                for y in (60.0, 75.0):
                    hole = [s for s in c.steps if s.kind == 1 and math.dist(s.end[:2], (x, y)) < 0.002]
                    assert min(s.end[2] for s in hole) == pytest.approx(-10.0, abs=0.002)
                    assert max(s.start[2] for s in hole) == pytest.approx(2.0, abs=0.002)
                    assert all(s.feed == pytest.approx(120.0, abs=0.2) for s in hole)
                    if post != "grbl":
                        assert [s.cycle for s in hole] == [name], (post, name)
            dwell = [s.feed for s in c.steps if s.kind == "dwell"]
            assert dwell == ([0.5, 0.5] if post in ("fanuc", "haas", "linuxcnc", "mach3", "grbl") else [])


def test_a_tool_that_stays_is_not_changed_again_and_its_coolant_runs_while_it_cuts(job):
    m, ops, _ = job
    for post in ("fanuc", "haas", "linuxcnc", "mach3", "sinumerik", "conversational"):
        c = read(m.post(post)[1], post)
        order = [s.tool for s in c.steps if s.kind == 1]
        assert [t for i, t in enumerate(order) if i == 0 or order[i - 1] != t] == [1, 2, 3, 2]
        homes = [s for s in c.steps if s.kind == 0 and s.end[2] == c.home and s.start[2] != c.home]
        assert len(homes) == (5 if post in ("fanuc", "haas", "sinumerik", "conversational") else 0)
        if post not in ("sinumerik", "conversational"):
            assert all(s.coolant == (s.tool in (1, 3)) for s in c.steps if s.kind in (1, 2, 3))


def test_the_way_to_the_start_is_first_across_at_the_change_height_or_first_up(job):
    m, _, _ = job
    for post in POSTS:
        c = read(m.post(post, ops=["O2"])[1], post)
        moves = [s for s in c.steps if s.kind == 0]
        a, b = moves[:2] if post in ("linuxcnc", "mach3", "grbl") else moves[1:3]
        up_first = post in ("linuxcnc", "mach3", "grbl")
        assert (a.end[0] is None) == up_first
        assert b.end[2] == pytest.approx(15.0) and b.end[0] is not None


def test_holes_are_reached_above_the_clearance_and_not_along_the_retract_plane(job):
    m, ops, _ = job
    for post in POSTS:
        c = read(m.post(post, ops=[ops["peck"]])[1], post)
        across = [s for s in c.steps if s.kind == 0 and None not in s.start and math.dist(s.start[:2], s.end[:2]) > 1.0]
        assert across and all(min(s.start[2], s.end[2]) == pytest.approx(15.0) or s.start[2] == c.home for s in across)


def test_a_tiny_arc_never_becomes_a_full_circle():
    from app.cam import toolpath as T
    from app.cam import post as P

    path = T.Toolpath([T.tool_change(1, 5000, "t"), T.spindle(5000), T.rapid(10, 0, 5), T.feed(10, 0, -1, 100), T.arc("ccw", 10.0 * math.cos(2e-5), 10.0 * math.sin(2e-5), -1, 0, 0, -1, 300), T.arc("ccw", -10, 0, -1, 0, 0, -1, 300), T.rapid(-10, 0, 5)])
    setup = {"id": "S1", "wcs": {"slot": 1}, "machine": "mill3"}
    for post in POSTS:
        c = read(P.generate([{"setup": setup, "op": {"id": "O1"}, "toolpath": path, "tool": {}}], post)["text"], post)
        assert c.faults == []
        assert sum(abs(s.sweep()) for s in c.steps if s.kind in (2, 3)) == pytest.approx(math.pi, abs=1e-3)


def test_a_part_that_has_to_be_turned_over_stops_the_program_with_the_spindle_off(docs, tmp_path):
    m, ops = everyday_job(docs, tmp_path, compensation=False)
    for name in ("pocket", "adaptive", "face"):
        m.doc.put("/cam/ops/%s" % ops[name], {"enabled": False})
    second = m.doc.post("/cam/setups", {"machine": "mill3", "wcs": {"origin_on": "custom", "origin": [0, 100, -20], "slot": 1, "z": [0, 0, -1], "x": [1, 0, 0]}, "stock": {"kind": "from_model"}, "safe": {"clearance": 15, "retract": 5, "feed": 2}})["id"]
    m.setup = second
    m.op("contour", 1, {"kind": "rect", "min": [10, 10], "max": [90, 90]}, {"side": "outside"}, heights={"bottom": -3.0})
    for post in POSTS:
        text = m.post(post)[1]
        c = read(text, post)
        assert c.faults == [] and "again" in text
        stops = [s for s in c.stops if s[1] == "M0"]
        assert len(stops) == (5 if post == "grbl" else 1)
        assert not any(s[3] for s in stops)
