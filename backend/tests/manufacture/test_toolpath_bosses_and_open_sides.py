import numpy as np
import pytest

from tests.manufacture.test_toolpath_found_features import X, Y, assert_right, assert_told_apart, block, disc, drill_hole, machined, part, run, shrunk, tool_library, warned  # noqa: F401, F811
from tests.solids import kit

pytestmark = pytest.mark.kernel
HOLE = -99.0


def boss(doc, x, y, r, z, height):
    kit.extrude(doc, kit.sketch(doc, "XY", ("CIRCLE", "%g,%g" % (x, y), "%g" % r), offset=z), height)


def pocket(doc, depth, *drawing):
    kit.cut(doc, kit.sketch(doc, "XY", *drawing, offset=20), depth, flip=True)


def through(done, *holes):
    for x, y, d in holes:
        low = disc(x, y, 0.9 * d) & (done["left"] <= 0)
        assert low[disc(x, y, 0.9 * d)].all()
        done["left"][low] = HOLE


def assert_untouched(done, finished):
    assert_told_apart(done, finished)
    assert not any(warned(op) for op in done["ops"].values())
    assert float((shrunk(finished) - done["left"]).max()) <= 0.05


@pytest.mark.parametrize("wall", [5.0, 1.0])
def test_a_boss_with_a_hole_is_drilled_and_stays_whole(part, wall):
    boss(part, 30, 25, 3 + wall, 20, 10)
    drill_hole(part, 30, 25, 30, kind="simple", diameter=6, end="through")
    done = machined(part, 30)
    assert [o["type"] for o in done["ops"].values()] == ["pocket", "drill"]
    finished = np.where(disc(30, 25, 6), HOLE, np.where(disc(30, 25, 6 + 2 * wall), 30.0, 20.0))
    assert_untouched(done, finished)
    assert float(done["left"][~disc(30, 25, 8 + 2 * wall)].max()) <= 20.05


def test_a_boss_with_a_counterbore_on_a_pocket_floor(part):
    pocket(part, 8, ("RECTANG", "5,5", "55,45"), ("CIRCLE", "30,25", "9"))
    drill_hole(part, 30, 25, 20, kind="counterbore", diameter=6, cbore_diameter=12, cbore_depth=4, end="through")
    done = machined(part, 20)
    through(done, (30, 25, 6))
    finished = np.where(block(0, 5, 5, 55, 45) & ~disc(30, 25, 18), 12.0, 20.0)
    finished = np.where(disc(30, 25, 6), HOLE, np.where(disc(30, 25, 12), 16.0, finished))
    assert_untouched(done, finished)
    assert_right(done, finished, corners=16.0)


def test_a_round_pocket_keeps_its_pin(part):
    pocket(part, 8, ("CIRCLE", "30,25", "20"), ("CIRCLE", "36,25", "3"))
    done = machined(part, 20)
    assert [o["type"] for o in done["ops"].values()] == ["pocket"]
    finished = np.where(disc(30, 25, 40) & ~disc(36, 25, 6), 12.0, 20.0)
    assert_untouched(done, finished)
    (op,) = done["ops"].values()
    left = float((done["left"] - finished > 0.05).sum()) / 16.0
    assert any("too wide for part" in w for w in op["state"]["warnings"]) == (left > 60.0)
    if left > 60.0:
        part.post("/cam/tools", {"tool": {"kind": "flat", "diameter": 8, "number": 50}})
        part.put("/cam/ops/%s" % op["id"], {"tool": 50})
        done = run(part, op["setup"], 20)
        assert not any("too wide" in w for w in done["ops"][op["id"]]["state"]["warnings"])
    assert_right(done, finished, corners=4.0)


def test_a_wide_end_on_the_far_side_is_left_for_the_other_setup(part):
    drill_hole(part, 30, 25, 20, kind="simple", diameter=6, end="through")
    kit.cut(part, kit.sketch(part, "XY", ("CIRCLE", "30,25", "7"), offset=0), 6)
    assert kit.volume(part) == pytest.approx(60000 - np.pi * (9 * 14 + 49 * 6), rel=1e-6)
    assert_untouched(machined(part, 20), np.where(disc(30, 25, 6), HOLE, 20.0))


def test_two_blind_holes_on_one_axis_leave_the_web_between_them(part):
    drill_hole(part, 30, 25, 20, kind="simple", diameter=10, depth=8, end="blind")
    kit.cut(part, kit.sketch(part, "XY", ("CIRCLE", "30,25", "3"), offset=6), 6, flip=True)
    done = machined(part, 20)
    assert_right(done, np.where(disc(30, 25, 10), 12.0, 20.0))


def test_a_step_with_a_boss_on_it_and_a_slot_open_at_both_ends(part):
    pocket(part, 6, ("RECTANG", "30,-5", "65,55"), ("CIRCLE", "46,25", "4"))
    pocket(part, 5, ("RECTANG", "-5,18", "30,32"))
    finished = np.where(block(0, 30, -5, 65, 55) & ~disc(46, 25, 8), 14.0, 20.0)
    finished = np.where(block(0, -5, 18, 30, 32), 15.0, finished)
    assert_right(machined(part, 20), finished, corners=24.0)


@pytest.mark.parametrize("gap", [1.5, 3.0, 8.0])
@pytest.mark.parametrize("thing", ["boss", "wall"])
def test_an_open_side_carried_into_what_stands_beyond_a_channel_is_warned_of(part, gap, thing):
    """The floor at 14 ends at a deep channel; something as high as the part stands on the far side."""
    pocket(part, 6, ("RECTANG", "10,-5", "35,55"))
    if thing == "wall":
        pocket(part, 15, ("RECTANG", "35,-5", "%g,55" % (35 + gap)))
        beyond = np.where(X < 35 + gap, 5.0, 20.0)
    else:
        pocket(part, 15, ("RECTANG", "35,-5", "65,55"), ("CIRCLE", "%g,25" % (43 + gap), "8"))
        beyond = np.where(disc(43 + gap, 25, 16), 20.0, 5.0)
    finished = np.where(X < 10, 20.0, np.where(X < 35, 14.0, beyond))
    done = machined(part, 20)
    assert_told_apart(done, finished)


def boxed_tools(part, *rows):
    tool_library(part.engine, *rows)
    return part


@pytest.mark.parametrize("gap", [1.5, 3.0, 8.0])
@pytest.mark.parametrize("thing", ["boss", "wall"])
def test_the_run_out_of_an_open_side_stops_at_what_stands_beyond(part, gap, thing):
    pocket(part, 6, ("RECTANG", "10,-5", "35,55"))
    if thing == "wall":
        pocket(part, 15, ("RECTANG", "35,-5", "%g,55" % (35 + gap)))
        beyond = np.where(X < 35 + gap, 5.0, 20.0)
    else:
        pocket(part, 15, ("RECTANG", "35,-5", "65,55"), ("CIRCLE", "%g,25" % (43 + gap), "8"))
        beyond = np.where(disc(43 + gap, 25, 16), 20.0, 5.0)
    finished = np.where(X < 10, 20.0, np.where(X < 35, 14.0, beyond))
    done = machined(part, 20)
    assert_untouched(done, finished)
    floor = X < 34.75
    assert float((done["left"] - finished)[(X > 10.25) & floor].max()) <= 0.05
    for op in done["ops"].values():
        assert op["heights"]["bottom"] < 14 or not any("too wide" in w for w in op["state"]["warnings"])


@pytest.mark.parametrize("off", [6.0, 12.0])
def test_the_cutter_of_a_pocket_passes_between_a_pin_and_the_wall(part, off):
    pocket(part, 8, ("CIRCLE", "30,25", "20"), ("CIRCLE", "%g,25" % (30 + off), "3"))
    done = machined(part, 20)
    finished = np.where(disc(30, 25, 40) & ~disc(30 + off, 25, 6), 12.0, 20.0)
    assert_right(done, finished, corners=4.0)


def test_a_wide_pocket_with_a_narrow_arm_gets_a_second_thinner_cutter(part):
    boxed_tools(part, (1, "flat", 16), (2, "flat", 4))
    pocket(part, 6, ("CIRCLE", "38,25", "19"))
    pocket(part, 6, ("RECTANG", "4,22.4", "30,27.6"))
    done = machined(part, 20)
    assert [o["type"] for o in done["ops"].values()] == ["pocket", "rest"]
    finished = np.where(disc(38, 25, 38) | block(0, 4, 22.4, 30, 27.6), 14.0, 20.0)
    assert_right(done, finished, corners=6.0)


def test_sharp_corners_alone_do_not_bring_a_thinner_cutter(part):
    boxed_tools(part, (1, "flat", 16), (2, "flat", 4))
    pocket(part, 6, ("RECTANG", "10,10", "50,40"))
    assert [(o["type"], o["tool"]) for o in machined(part, 20)["ops"].values()] == [("pocket", 1)]


@pytest.mark.parametrize("tip", [90, 118, 140])
@pytest.mark.parametrize("deep", [4, 10])
def test_a_drilled_blind_hole_reaches_its_depth_and_never_leaves_its_cone(part, tip, deep):
    drill_hole(part, 30, 25, 20, kind="simple", diameter=6, depth=deep, end="blind", tip_angle=tip)
    done = machined(part, 20)
    assert [o["type"] for o in done["ops"].values()] == ["drill"]
    away = np.hypot(X - 30, Y - 25)
    finished = np.where(away <= 3, 20.0 - deep - (3 - away) / np.tan(np.radians(tip / 2)), 20.0)
    assert_untouched(done, finished)
    high = (done["left"] - finished)[away <= 2.7]
    assert float(high.max()) <= 0.05 + 3 * abs(1 / np.tan(np.radians(59)) - 1 / np.tan(np.radians(tip / 2)))
    if tip == 118:
        assert_right(done, finished)


def test_a_thin_flat_blind_hole_is_not_drilled_through_its_floor(part):
    boxed_tools(part, (1, "flat", 1), (3, "drill", 2))
    drill_hole(part, 30, 25, 20, kind="simple", diameter=2, depth=5, end="blind")
    assert_untouched(machined(part, 20), np.where(disc(30, 25, 2), 15.0, 20.0))


def test_what_cannot_be_reached_from_this_side_is_mentioned_once(part):
    setup = part.post("/cam/setups", {"label": "Top", "wcs": {"origin_on": "custom", "origin": [0, 0, 0]}})["id"]
    told = lambda: [n for n in part.post("/cam/features", {"setup": setup})["notes"] if "cannot be reached" in n]
    pocket(part, 8, ("CIRCLE", "15,25", "10"), ("CIRCLE", "15,25", "3"))
    assert told() == []
    drill_hole(part, 40, 25, 20, kind="simple", diameter=6, end="through")
    assert told() == []
    kit.cut(part, kit.sketch(part, "XY", ("CIRCLE", "40,25", "7"), offset=0), 6)
    assert len(told()) == 1
