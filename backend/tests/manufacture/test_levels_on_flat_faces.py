import pytest

from tests.manufacture.helpers import Mill, dist_to_polygon, inside, open_mesh, prism_triangles, rect, sample_points

STEP = [(0.0, 0.0), (60.0, 0.0), (60.0, 5.0), (30.0, 5.0), (30.0, 15.0), (0.0, 15.0)]
WIDE = 40.0


def step_part(docs, tmp_path, diameter=6.0, profile=STEP, zmax=5.0):
    m = Mill(open_mesh(docs, tmp_path, prism_triangles(profile, 0.0, WIDE), "step"), stock={"kind": "from_model", "offsets": {"zmax": zmax}})
    m.tool(1, "flat", diameter)
    return m


def lowest_over(program, x0, x1, radius):
    """The lowest the tool stands with its whole width over a strip of the part."""
    pts = [p for p in sample_points(program.cutting(), seg=1.0) if x0 + radius <= p[0] <= x1 - radius and 0 <= p[1] <= WIDE]
    assert pts
    return min(p[2] for p in pts)


def roughed(m, params=None, heights=None):
    oid = m.op("adaptive3d", 1, None, params or {}, heights=heights or {})
    program, _ = m.post()
    state = next(o for o in m.doc.get("/cam")["ops"] if o["id"] == oid)["state"]
    return program, state


def test_3d_roughing_cuts_the_level_that_lies_exactly_on_a_flat_face(docs, tmp_path):
    m = step_part(docs, tmp_path)
    program, state = roughed(m, {"stepdown": 5.0, "stock_to_leave": 0.0, "optimal_load": 2.0}, {"bottom": 5.0})
    assert state["status"] == "ok" and state["warnings"] == []
    assert lowest_over(program, 30, 60, 3) == pytest.approx(5.0, abs=0.01)
    assert lowest_over(program, 0, 30, 3) == pytest.approx(15.0, abs=0.01)


@pytest.mark.parametrize("params, leave", [({}, 0.3), ({"stock_to_leave": 0.5, "stock_to_leave_floor": 0.2}, 0.7), ({"stepdown": 7.0}, 0.3)])
def test_3d_roughing_leaves_only_the_stock_to_leave_on_every_flat_face(docs, tmp_path, params, leave):
    m = step_part(docs, tmp_path, 10.0)
    program, state = roughed(m, params)
    assert state["warnings"] == []
    assert lowest_over(program, 30, 60, 5) == pytest.approx(5.0 + leave, abs=0.01)
    assert lowest_over(program, 0, 30, 5) == pytest.approx(15.0 + leave, abs=0.01)


def test_3d_roughing_says_which_level_the_tool_did_not_fit_into(docs, tmp_path):
    slot = [(0.0, 0.0), (60.0, 0.0), (60.0, 20.0), (34.0, 20.0), (34.0, 5.0), (26.0, 5.0), (26.0, 20.0), (0.0, 20.0)]
    m = step_part(docs, tmp_path, 10.0, slot, 1.0)
    _, state = roughed(m, {"stepdown": 5.0})
    assert any("levels were not cut" in w and "Z " in w for w in state["warnings"])


def test_waterline_finishing_goes_round_the_foot_of_a_wall_that_stands_on_a_flat_face(docs, tmp_path):
    m = step_part(docs, tmp_path)
    m.op("waterline", 1, None, {"stepdown": 5.0, "tolerance": 0.01}, heights={"bottom": 5.0})
    program, _ = m.post()
    top = rect(0, 0, 30, WIDE)
    foot = [p for p in sample_points(program.cutting(), seg=1.0) if abs(p[2] - 5.0) < 0.01 and 31 <= p[0] <= 34 and 0 <= p[1] <= WIDE]
    assert foot and min(dist_to_polygon(p, top) for p in foot) == pytest.approx(3.0, abs=0.02)
    assert not any(inside(p, top) and p[2] < 14.9 for p in sample_points(program.cutting(), seg=1.0))
