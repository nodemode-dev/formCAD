import math

import pytest

from tests.support import geometry

near = geometry.close
SAYS = "no longer tied"


def plate(mm):
    mm.type("RECTANG", "0,0", "100,60")
    mm.type("DIMLINEAR", "0,0", "100,0", "50,-15")
    mm.type("DIMLINEAR", "100,0", "100,60", "115,30")
    mm.command("dimordinate", feature=[100, 0], leader=[100, -30], type="x")
    mm.command("dimaligned", p13=[0, 0], p14=[100, 60], location=[40, 50])


def lines(mm):
    mm.type("LINE", "0,0", "100,0", "100,60", "")
    mm.type("DIMLINEAR", "0,0", "100,0", "50,-15")
    mm.type("DIMLINEAR", "100,0", "100,60", "115,30")


def sizes(mm):
    return [round(e["measurement"], 6) for e in mm.entities("dimension")]


def ties(mm):
    return [sorted(e["associativity"]) for e in mm.entities("dimension")]


def said(mm):
    return any(SAYS in s for s in mm.last["history"])


ROUND = [("FILLET", "R", "8", "50,0", "100,30"), ("CHAMFER", "D", "8", "8", "50,0", "100,30")]


@pytest.mark.parametrize("edit", ROUND, ids=["fillet", "chamfer"])
def test_dimensions_of_a_plate_stay_on_the_corner_that_is_rounded_and_follow_it(mm, edit):
    plate(mm)
    before = sizes(mm)
    tied = ties(mm)
    mm.type(*edit)
    assert sizes(mm) == before == [100, 60, 100, round(math.hypot(100, 60), 6)]
    assert ties(mm) == tied and not said(mm)
    h = mm.only("lwpolyline")["handle"]
    mm.command("stretch", handles=[h], window=[[80, -5], [110, 65]], delta=[25, 0])
    assert sizes(mm) == [125, 60, 125, round(math.hypot(125, 60), 6)]
    mm.command("scale", handles=[h], base=[0, 0], factor=2)
    assert sizes(mm)[:3] == [250, 120, 250]
    for _ in range(3):
        mm.undo()
    assert sizes(mm) == before and ties(mm) == tied
    mm.command("stretch", handles=[h], window=[[80, -5], [110, 65]], delta=[10, 0])
    assert sizes(mm)[:3] == [110, 60, 110]


@pytest.mark.parametrize("edit", ROUND, ids=["fillet", "chamfer"])
def test_dimensions_of_two_lines_stay_on_the_corner_that_is_rounded_and_follow_it(mm, edit):
    lines(mm)
    mm.type(*edit)
    assert sizes(mm) == [100, 60] and ties(mm) == [["p13", "p14"]] * 2
    mm.command("move", handles=[e["handle"] for e in mm.entities() if e["kind"] in ("line", "arc") and abs(e.get("start", [100])[0] - e.get("end", [100])[0]) < 9], delta=[30, 0])
    assert sizes(mm) == [130, 60]


def test_a_radius_put_on_after_rounding_and_an_angle_put_on_before_both_follow(mm):
    mm.type("PLINE", "0,0", "100,0", "150,80", "")
    h = mm.only("lwpolyline")["handle"]
    mm.command("dimangular", handle=h, handle2=h, pick=[50, 0], pick2=[125, 40], location=[80, 20])
    angle = sizes(mm)
    mm.type("FILLET", "R", "10", "50,0", "125,40")
    assert sizes(mm) == angle and not said(mm) and len(ties(mm)[0]) == 4
    mm.command("stretch", handles=[h], window=[[140, 70], [160, 90]], delta=[-50, 0])
    a, b = (v["p"] for v in mm.only("lwpolyline")["vertices"][-2:])
    assert near(mm.only("dimension")["measurement"], math.pi - math.atan2(b[1] - a[1], b[0] - a[0]), 1e-9)


def test_a_vertex_put_in_before_the_corner_leaves_the_tie_in_place(mm):
    mm.type("RECTANG", "0,0", "100,60")
    mm.type("DIMLINEAR", "100,0", "100,60", "115,30")
    h = mm.only("lwpolyline")["handle"]
    mm.post("/grip", {"handle": h, "grip": "m0", "to": [50, -10], "option": "add_vertex"})
    assert ties(mm) == [["p13", "p14"]]
    mm.command("stretch", handles=[h], window=[[80, 50], [110, 65]], delta=[0, 20])
    assert sizes(mm) == [80]


def test_a_dimension_goes_with_the_end_that_is_trimmed_extended_or_stretched(mm):
    mm.type("PLINE", "0,0", "100,0", "")
    mm.type("DIMLINEAR", "0,0", "100,0", "50,-15")
    mm.type("LINE", "70,-20", "70,20", "")
    cut = mm.only("line")["handle"]
    mm.command("trim", edges=[cut], handle=mm.only("lwpolyline")["handle"], pick=[90, 0])
    assert sizes(mm) == [70] and ties(mm) == [["p13", "p14"]], mm.last
    h = mm.only("lwpolyline")["handle"]
    mm.command("stretch", handles=[h], window=[[60, -5], [80, 5]], delta=[15, 0])
    assert sizes(mm) == [85]


def test_a_line_cut_in_the_middle_keeps_the_overall_dimension_on_both_pieces(mm):
    mm.type("LINE", "0,0", "100,0", "")
    mm.type("DIMLINEAR", "0,0", "100,0", "50,-15")
    h = mm.only("line")["handle"]
    mm.command("break", handle=h, p1=[40, 0], p2=[60, 0])
    assert len(mm.entities("line")) == 2 and sizes(mm) == [100] and ties(mm) == [["p13", "p14"]]
    right = next(e for e in mm.entities("line") if max(e["start"][0], e["end"][0]) == 100)["handle"]
    mm.command("move", handles=[right], delta=[25, 0])
    assert sizes(mm) == [125]


def test_exploding_the_rounded_plate_and_joining_it_again_keeps_every_tie(mm):
    plate(mm)
    before, tied = sizes(mm), ties(mm)
    mm.type("FILLET", "R", "8", "50,0", "100,30")
    mm.command("explode", handles=[mm.only("lwpolyline")["handle"]])
    assert sizes(mm) == before and ties(mm) == tied and not said(mm)
    mm.command("join", handles=[e["handle"] for e in mm.entities() if e["kind"] in ("line", "arc")])
    assert mm.only("lwpolyline") and sizes(mm) == before and ties(mm) == tied and not said(mm)
    mm.command("stretch", handles=[mm.only("lwpolyline")["handle"]], window=[[80, -5], [110, 65]], delta=[25, 0])
    assert sizes(mm)[:3] == [125, 60, 125]


def test_a_radius_survives_explode_and_a_refillet_with_another_size(mm):
    mm.type("RECTANG", "0,0", "100,60")
    mm.type("FILLET", "R", "8", "50,0", "100,30")
    h = mm.only("lwpolyline")["handle"]
    mm.command("dimradius", handle=h, pick=[98, 2], location=[115, -15])
    mm.command("explode", handles=[h])
    assert sizes(mm) == [8] and ties(mm) == [["def_point", "p15"]]
    arc = mm.only("arc")["handle"]
    mm.command("scale", handles=[arc], base=[92, 8], factor=1.5)
    assert sizes(mm) == [12]


def test_a_dimension_whose_object_is_erased_says_that_it_is_no_longer_tied(mm):
    lines(mm)
    mm.command("erase", handles=[e["handle"] for e in mm.entities("line")])
    assert said(mm) and sizes(mm) == [100, 60] and ties(mm) == [[], []]
    assert sum(SAYS in s for s in mm.last["history"]) == 1


def test_a_pasted_dimension_is_tied_to_the_pasted_lines_and_not_to_the_old_ones(mm):
    lines(mm)
    mm.type(*ROUND[0])
    old = {e["handle"] for e in mm.entities()}
    mm.command("copyclip", handles=sorted(old))
    mm.command("pasteclip", point=[300, 0])
    new = [e for e in mm.entities() if e["handle"] not in old]
    assert sizes(mm) == [100, 60, 100, 60]
    ids = {e["handle"] for e in new}
    assert ids and all(v["h"] in ids and v.get("h2", v["h"]) in ids for e in new if e["kind"] == "dimension" for v in e["associativity"].values())
