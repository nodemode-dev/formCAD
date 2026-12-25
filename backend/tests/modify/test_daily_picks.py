import math

import pytest

from tests.modify.draw import ent, ends, line, lines_matching, newest, tag
from tests.support import geometry


def kinds(doc) -> list:
    return sorted(e["kind"] for e in doc.entities() if e["owner"] == "model")


def test_erase_last_after_a_hatch_takes_the_hatch_and_leaves_its_outline(doc):
    doc.type("RECTANG", "0,0", "10,10")
    doc.type("HATCH", "5,5", "")
    assert kinds(doc) == ["hatch", "lwpolyline"]
    doc.type("ERASE", "L", "")
    assert kinds(doc) == ["lwpolyline"]


def test_last_is_the_newest_object_after_the_draw_order_was_changed(doc):
    a = line(doc, "0,0", "10,0")
    b = line(doc, "0,5", "10,5")
    doc.type("DRAWORDER", tag(b), "", "B")
    doc.type("ERASE", "L", "")
    assert doc.handles() == [a]


def test_coordinates_typed_at_select_objects_pick_the_object_there(doc):
    a = line(doc, "0,0", "10,0")
    b = line(doc, "0,5", "10,5")
    doc.type("ERASE", "5,0", "")
    assert doc.handles() == [b] and a != b


@pytest.mark.parametrize("corners, gone", [(("-1,-1", "11,1"), 1), (("8,-1", "12,6"), 0), (("12,6", "8,-1"), 2)])
def test_two_corners_typed_on_empty_ground_make_a_window_or_a_crossing(doc, corners, gone):
    line(doc, "0,0", "10,0")
    line(doc, "0,5", "10,5")
    doc.type("ERASE", *corners, "")
    assert len(doc.handles()) == 2 - gone


def test_a_corner_is_rounded_by_typing_both_pick_points(doc):
    doc.type("RECTANG", "0,0", "10,10")
    doc.type("FILLET", "R", "2", "5,0", "10,5")
    [e] = doc.entities()
    assert [tuple(round(c, 6) for c in v["p"]) for v in e["vertices"]] == [(0, 0), (8, 0), (10, 2), (10, 10), (0, 10)]
    assert abs(e["vertices"][1]["bulge"] - math.tan(math.pi / 8)) < 1e-9


def test_a_fence_selects_text_and_blocks_it_crosses(doc):
    doc.type("TEXT", "10,0", "2", "0", "Hall", "")
    door_block(doc)
    assert kinds(doc) == ["insert", "text"]
    keep = line(doc, "0,9", "30,9")
    doc.type("ERASE", "F", "0,1", "30,1", "", "")
    assert kinds(doc) == ["line"] and ent(doc, keep)


def ladder(doc) -> int:
    a = line(doc, "0,0", "20,0")
    line(doc, "5,-5", "5,5")
    line(doc, "15,-5", "15,5")
    return a


CUT = [((0, 0), (5, 0)), ((15, 0), (20, 0)), ((5, -5), (5, 5)), ((15, -5), (15, 5))]


def test_quick_trim_takes_two_empty_picks_as_a_fence(doc):
    ladder(doc)
    doc.type("TRIM")
    doc.pick(point=[10, 2], handle=None)
    assert doc.last["expect"] == "point"
    doc.point(10, -2)
    assert doc.last["active"]
    doc.type("")
    assert lines_matching(doc, CUT)


def test_quick_trim_follows_a_path_drawn_with_the_mouse(doc):
    ladder(doc)
    doc.type("TRIM")
    doc.pick(point=[10, 3], handle=None, path=[[10, 3], [10.5, 1], [9.5, -1], [10, -3]])
    doc.type("")
    assert lines_matching(doc, CUT)


def test_quick_extend_takes_every_object_as_boundary_without_asking(doc):
    a = line(doc, "0,0", "10,0")
    line(doc, "25,-5", "25,5")
    doc.type("EXTEND")
    doc.pick(point=[9, 0], handle=a)
    doc.type("")
    assert geometry.same_point(ends(ent(doc, a))[1], (25, 0))


def test_standard_mode_still_asks_for_the_boundaries_first(doc):
    a = line(doc, "0,0", "10,0")
    line(doc, "15,-5", "15,5")
    far = line(doc, "25,-5", "25,5")
    doc.type("TRIMEXTENDMODE", "0")
    try:
        doc.type("EXTEND", tag(far), "")
        doc.pick(point=[9, 0], handle=a)
        doc.type("")
    finally:
        doc.type("TRIMEXTENDMODE", "1")
    assert geometry.same_point(ends(ent(doc, a))[1], (25, 0))


def test_match_properties_changes_each_object_as_it_is_picked(doc):
    doc.type("-LAYER", "M", "WALLS", "")
    a = line(doc, "0,0", "10,0")
    doc.type("-LAYER", "S", "0", "")
    b = line(doc, "0,5", "10,5")
    c = line(doc, "0,9", "10,9")
    doc.type("MATCHPROP")
    doc.pick(point=[5, 0], handle=a)
    doc.pick(point=[5, 5], handle=b)
    assert ent(doc, b)["layer"] == "WALLS" and ent(doc, c)["layer"] == "0"
    doc.type("")
    assert doc.idle()


def test_several_hot_grips_move_together_in_one_undo_step(doc):
    doc.type("RECTANG", "0,0", "40,30")
    h = newest(doc)
    doc.post("/grip", {"handle": h, "grip": [{"handle": h, "grip": "v1"}, {"handle": h, "grip": "v2"}], "to": [60, 0]})
    assert [tuple(v["p"]) for v in ent(doc, h)["vertices"]] == [(0, 0), (60, 0), (60, 30), (0, 30)]
    doc.post("/undo")
    assert [tuple(v["p"]) for v in ent(doc, h)["vertices"]] == [(0, 0), (40, 0), (40, 30), (0, 30)]


def test_hot_grips_take_the_touching_end_of_another_selected_object_along(doc):
    a = line(doc, "0,0", "10,0")
    b = line(doc, "10,0", "10,10")
    c = line(doc, "0,20", "10,20")
    doc.put("/selection", {"handles": [a, b, c]})
    doc.post("/grip", {"handle": a, "grip": [{"handle": a, "grip": "end"}, {"handle": c, "grip": "end"}], "to": [15, 0]})
    assert ends(ent(doc, a))[1][:2] == (15, 0) and ends(ent(doc, b))[0][:2] == (15, 0) and ends(ent(doc, c))[1][:2] == (15, 20)


def door_block(doc) -> None:
    doc.type("RECTANG", "3,-2", "7,2")
    doc.type("-BLOCK", "D1", "3,-2", "L", "")
    doc.type("-INSERT", "D1", "3,-2", "1", "1", "0")


def test_a_wall_line_is_trimmed_at_the_edges_of_a_block(doc):
    door_block(doc)
    a = line(doc, "0,0", "10,0")
    doc.type("TRIM", "5,0", "")
    assert lines_matching(doc, [((0, 0), (3, 0)), ((7, 0), (10, 0))]) and ent(doc, a)


def test_a_line_is_extended_to_the_edge_of_a_block(doc):
    door_block(doc)
    a = line(doc, "0,0", "2,0")
    doc.type("EXTEND", "1.9,0", "")
    assert geometry.same_point(ends(ent(doc, a))[1], (3, 0))


def test_joining_many_polylines_at_once_needs_no_second_selection(doc):
    for a, b in (("0,0", "10,0"), ("10,0", "10,5"), ("10,5", "0,5")):
        line(doc, a, b)
    doc.type("PEDIT", "M", "ALL", "", "Y", "J", "0", "")
    [e] = doc.entities()
    assert [tuple(v["p"]) for v in e["vertices"]] in ([(0, 0), (10, 0), (10, 5), (0, 5)], [(0, 5), (10, 5), (10, 0), (0, 0)])
