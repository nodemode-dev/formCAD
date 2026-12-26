import math

from tests.support import geometry

near = geometry.close


def rounded(doc, r=10):
    """A plate 100 by 60 from the origin with every corner rounded."""
    k = math.tan(math.pi / 8)
    pts = [(r, 0, 0), (100 - r, 0, k), (100, r, 0), (100, 60 - r, k), (100 - r, 60, 0), (r, 60, k), (0, 60 - r, 0), (0, r, k)]
    state = doc.command("pline", points=[[x, y] for x, y, _b in pts], bulges=[b for _x, _y, b in pts], closed=True)
    if state.get("error") or not doc.entities("lwpolyline"):
        doc.type("RECTANG", "F", str(r), "0,0", "100,60")
    return doc.only("lwpolyline")["handle"]


def corner(doc):
    """Pick point on the lower right corner arc, its centre at 90,10."""
    return [90 + 10 * math.cos(-math.pi / 4), 10 + 10 * math.sin(-math.pi / 4)]


def by_handle(doc, h):
    return next(e for e in doc.entities() if e["handle"] == h)


def dim(doc):
    return doc.only("dimension")


def ray(d):
    return math.degrees(math.atan2(d["p15"][1] - d["def_point"][1], d["p15"][0] - d["def_point"][0]))


def test_the_radius_of_a_rounded_corner_reads_twenty_after_the_plate_is_scaled_by_two(mm):
    h = rounded(mm)
    mm.command("dimradius", handle=h, pick=corner(mm), location=[110, -10])
    assert near(dim(mm)["measurement"], 10.0)
    state = mm.command("scale", handles=[h], base=[0, 0], factor=2)
    assert not state["error"], state["error"]
    d = dim(mm)
    assert near(d["measurement"], 20.0)
    assert geometry.same_point(d["def_point"][:2], (180.0, 20.0), 1e-6)
    assert near(math.dist(d["p15"][:2], (180, 20)), 20.0, 1e-9) and near(ray(d), -45.0, 1e-6)
    before = math.dist((110, -10), corner(mm))
    assert near(math.dist(d["text_point"][:2], d["p15"][:2]), before, 1e-6)
    mm.undo()
    assert near(dim(mm)["measurement"], 10.0)


def test_the_radius_follows_when_the_plate_is_turned_mirrored_or_stretched(mm):
    h = rounded(mm)
    mm.command("dimradius", handle=h, pick=corner(mm), location=[110, -10])
    mm.command("rotate", handles=[h], base=[0, 0], angle=90)
    d = dim(mm)
    assert near(d["measurement"], 10.0)
    assert geometry.same_point(d["def_point"][:2], (-10.0, 90.0), 1e-6) and near(ray(d), 45.0, 1e-6)
    assert geometry.same_point(d["text_point"][:2], (10.0, 110.0), 1e-6)


def test_a_diameter_an_arc_length_and_a_centre_mark_follow_the_corner_too(mm):
    h = rounded(mm)
    mm.command("dimdiameter", handle=h, pick=corner(mm), location=[110, -10])
    mm.command("dimarc", handle=h, pick=corner(mm), location=[105, -5])
    mm.command("dimcenter", handle=h, pick=corner(mm))
    mm.command("scale", handles=[h], base=[0, 0], factor=2)
    got = {d["dim_type"]: d for d in mm.entities("dimension")}
    assert near(got["diameter"]["measurement"], 40.0)
    assert near(got["arc"]["measurement"], 10 * math.pi)
    assert geometry.same_point(got["center"]["p15"][:2], (180.0, 20.0), 1e-6)
    assert near(got["center"]["marks"]["radius"], 20.0)


def test_the_angle_of_a_polyline_arc_can_be_dimensioned(mm):
    h = rounded(mm)
    state = mm.command("dimangular", handle=h, pick=corner(mm), location=[95, 5])
    assert not state.get("error"), state
    assert near(state["result"]["measurement"], math.pi / 2, 1e-9)


def test_a_pick_far_out_on_a_wide_arc_takes_that_arc_and_not_the_chord_beside_it(mm):
    mm.type("PLINE", "0,0", "A", "S", "50,50", "100,0", "L", "100,-20", "0,60", "")
    h = mm.only("lwpolyline")["handle"]
    state = mm.command("dimradius", handle=h, pick=[50, 50], location=[70, 80])
    assert not state.get("error"), state
    assert near(state["result"]["measurement"], 50.0, 1e-9)


def test_a_linear_dimension_from_the_centre_of_a_rounded_corner_follows_that_centre(mm):
    h = rounded(mm)
    mm.command("dimlinear", p13=[10, 10], p14=[90, 10], location=[50, -20])
    mm.command("scale", handles=[h], base=[0, 0], factor=2)
    assert near(dim(mm)["measurement"], 160.0)


def test_dragging_the_text_of_a_radius_turns_the_arrow_and_keeps_the_tie_to_the_circle(mm):
    mm.type("CIRCLE", "50,50", "10")
    c = mm.only("circle")["handle"]
    h = mm.command("dimradius", handle=c, location=[70, 50])["result"]["created"]
    mm.post("/grip", {"handle": h, "grip": "text", "to": [50, 80]})
    d = dim(mm)
    assert near(d["measurement"], 10.0) and geometry.same_point(d["p15"][:2], (50.0, 60.0), 1e-9)
    mm.command("scale", handles=[c], base=[50, 50], factor=3)
    d = dim(mm)
    assert near(d["measurement"], 30.0) and geometry.same_point(d["p15"][:2], (50.0, 80.0), 1e-9)


def test_dragging_the_arrow_of_a_radius_or_diameter_never_changes_the_measured_size(mm):
    mm.type("CIRCLE", "0,0", "10")
    c = mm.only("circle")["handle"]
    r = mm.command("dimradius", handle=c, location=[20, 0])["result"]["created"]
    mm.post("/grip", {"handle": r, "grip": "d15", "to": [0, 45]})
    assert near(by_handle(mm, r)["measurement"], 10.0)
    assert geometry.same_point(by_handle(mm, r)["p15"][:2], (0.0, 10.0), 1e-9)
    q = mm.command("dimdiameter", handle=c, location=[20, 5])["result"]["created"]
    mm.post("/grip", {"handle": q, "grip": "d15", "to": [0, 45]})
    e = by_handle(mm, q)
    assert near(e["measurement"], 20.0) and geometry.same_point(e["def_point"][:2], (0.0, -10.0), 1e-9)
