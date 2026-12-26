import math

import pytest

from tests.building.test_openings_and_floors_follow import BOX, add, cubic, move, raw, ring
from tests.support.engine import Refused


def body(doc, ident):
    from app.building import model as M
    from app.building import solids
    from app.doc.service import service

    h = M.header(service.get(doc.id).drawing)
    return solids.Shapes(h).solid(h["elements"][ident])


def test_a_solid_ramp_holds_half_its_rise_over_its_run(doc):
    r = add(doc, kind="ramp", start=[1000, 2000], direction=90, width=1500, rise=500, slope=100 / 12, thickness=0)
    s = body(doc, r)
    assert s.volume() / 1e9 == pytest.approx(0.5 * 0.5 * 6.0 * 1.5, rel=1e-6)
    assert s.bounding_box() == pytest.approx((250, 2000, 0, 1750, 8000, 500), abs=1e-3)


@pytest.mark.parametrize("shape, end", [("straight", (39050.0, 0.0)), ("l", (19525 - 750, 18750.0)), ("u", (0.0, 1500.0))])
def test_a_ramp_gets_landings_where_a_flight_would_rise_too_far(doc, shape, end):
    r = add(doc, kind="ramp", start=[0, 0], width=1500, rise=3000, slope=100 / 12, shape=shape, thickness=0)
    got = doc.get("/building/ramps/%s" % r)
    assert (got["flights"], got["landings"], got["problems"], got["slope"]) == (4, 3, [], "1:12.0")
    flights = sum((750.0 * i + 375.0) * 9000.0 * 1500.0 for i in range(4))
    deep = 1525.0
    landings = [750 * i * deep * 1500.0 for i in (1, 2, 3)]
    if shape == "u":
        landings[1] *= 2
    s = body(doc, r)
    assert s.volume() == pytest.approx(flights + sum(landings), rel=1e-6)
    if shape == "straight":
        assert got["end"] == pytest.approx([4 * 9000 + 3 * deep, 0], abs=0.1)
    if shape == "u":
        assert got["end"] == pytest.approx([0, 1500], abs=0.1)
    assert s.bounding_box()[5] == pytest.approx(3000)
    assert len(s.decompose()) == 1


def test_a_ramp_plate_is_as_thick_as_said_square_to_its_slope(doc):
    r = add(doc, kind="ramp", start=[0, 0], width=1000, rise=1000, flight=0, slope=25, thickness=200)
    whole = 0.2 * math.hypot(4.0, 1.0) * 1.0
    deep = 0.2 * math.hypot(4.0, 1.0) / 4.0
    assert cubic(doc, r) == pytest.approx(whole - deep * deep * 4.0 / 2.0, rel=1e-4)


def test_a_steep_ramp_is_said_and_railings_and_the_slab_above_go_along(doc):
    up = doc.post("/building/storeys", {"name": "One", "elevation": 3000})["result"]["id"]
    slab = add(doc, kind="slab", storey=up, outline=[[-5000, -5000], [40000, -5000], [40000, 5000], [-5000, 5000]], thickness=200)
    made = doc.post("/building/elements", {"kind": "ramp", "start": [0, 0], "width": 1200, "rise": 3000, "slope": 12})
    r = made["result"]["id"]
    assert any("1:8.3" in n and "1:12" in n for n in made["notes"])
    assert any(p["id"] == r for p in doc.get("/building/check")["problems"])
    rail = add(doc, kind="railing", host=r, side="left")
    assert body(doc, rail).bounding_box()[5] == pytest.approx(4000, abs=1)
    before = cubic(doc, slab)
    [hole] = doc.post("/building/stair-opening", {"stair": r})["result"]["openings"]
    assert before - cubic(doc, slab) == pytest.approx(abs(sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(raw(doc, hole)["outline"], raw(doc, hole)["outline"][1:] + raw(doc, hole)["outline"][:1]))) / 2e6 * 0.2, abs=2e-3)
    with pytest.raises(Refused):
        add(doc, kind="ramp", start=[0, 0], shape="round")


@pytest.mark.parametrize("angle", (15, -15))
def test_a_leaning_wall_is_as_thick_as_said_and_stands_over_by_its_angle(doc, angle):
    w = add(doc, kind="wall", start=[0, 0], end=[6000, 0], height=3000, thickness=200, slant=angle)
    a = math.radians(15)
    assert cubic(doc, w) == pytest.approx(6.0 * 3.0 / math.cos(a) * 0.2, rel=1e-4)
    b = body(doc, w).bounding_box()
    half, over = 100 / math.cos(a), 3000 * math.tan(a)
    assert (b[1], b[4]) == pytest.approx((-half, half + over) if angle > 0 else (-half - over, half), abs=0.01)


def test_the_walls_around_a_room_close_at_every_height_when_one_leans(doc):
    walls = ring(doc, thickness=200)
    doc.patch("/building/elements/%s" % walls[0], {"slant": -20})
    bodies = [body(doc, w) for w in walls]
    out = 3000 * math.tan(math.radians(20))
    for z in (10.0, 1500.0, 2990.0):
        rings = None
        for s in bodies:
            rings = s.slice(z) if rings is None else rings + s.slice(z)
        polys = sorted((abs(sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(r, [*r[1:], r[0]]))) / 2 for r in rings.to_polygons()), reverse=True)
        half = 100 / math.cos(math.radians(20))
        k = z / 3000 * out
        assert len(polys) == 2
        assert polys[0] == pytest.approx(10200 * (8000 + 100 + half + k), rel=1e-6)
        assert polys[1] == pytest.approx(9800 * (8000 - 100 - half + k), rel=1e-6)
    for i, a in enumerate(bodies):
        for b in bodies[i + 1:]:
            assert (a ^ b).volume() == pytest.approx(0, abs=100)


def test_a_window_in_a_leaning_wall_leans_with_it_and_leaves_no_rest(doc):
    w = add(doc, kind="wall", start=[0, 0], end=[6000, 0], height=3000, thickness=200, slant=10)
    full = cubic(doc, w)
    o = add(doc, kind="window", host=w, at=3000, width=1000, height=1200, sill=900)
    assert full - cubic(doc, w) == pytest.approx(1.0 * 1.2 / math.cos(math.radians(10)) * 0.2, rel=1e-4)
    b, k = body(doc, o).bounding_box(), math.tan(math.radians(10))
    assert (b[2], b[5]) == pytest.approx((900, 2100), abs=0.01)
    assert b[1] + b[4] == pytest.approx(k * 3000, abs=0.1)


def test_a_curved_wall_does_not_lean(doc):
    with pytest.raises(Refused):
        add(doc, kind="wall", start=[0, 0], end=[6000, 0], bulge=0.3, slant=10)


@pytest.mark.parametrize("over", (0, 100, 400))
@pytest.mark.parametrize("roof", ("gable", "hip", "single", "flat"))
def test_walls_attached_to_a_roof_reach_it_and_share_no_space_with_it(doc, roof, over):
    walls = ring(doc, thickness=200)
    r = add(doc, kind="roof", roof=roof, slope=35 if roof != "flat" else 0, offset=2700, outline=[[x + (over if x else -over), y + (over if y else -over)] for x, y in BOX])
    got = doc.post("/building/attach", {"elements": walls})["result"]
    assert (sorted(got["attached"]), got["missed"]) == (sorted(walls), [])
    top = body(doc, r)
    for w in walls:
        assert (body(doc, w) ^ top).volume() < 1000
        assert (body(doc, w).translate([0, 0, 1.0]) ^ top).volume() > 5e5


def test_a_plan_marks_each_flight_with_an_arrow_and_the_slope_once(doc):
    from app.building import model as M
    from app.building import ramps
    from app.doc.service import service

    r = add(doc, kind="ramp", start=[0, 0], width=1200, rise=1500, slope=100 / 12)
    h = M.header(service.get(doc.id).drawing)
    got = ramps.plan(h, h["elements"][r], 50)
    assert [p["pts"] for p in got if p.get("arrow")] == [[[0, 0], [pytest.approx(9000), 0]], [[pytest.approx(10525), 0], [pytest.approx(19525), 0]]]
    assert [p["s"] for p in got if p["k"] == "t"] == ["1:12"]
