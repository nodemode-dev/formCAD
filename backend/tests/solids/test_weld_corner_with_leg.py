import pytest

from tests.solids import kit

pytestmark = pytest.mark.kernel
TUBE = {"shape": "rect_tube", "w": 40, "h": 40, "t": 3}
WALL = 40 * 40 - 34 * 34
RAILS = [[[0, 0, 0], [500, 0, 0]], [[0, 0, 0], [0, 400, 0]]]


def frame(doc, lines, **args):
    kit.metric(doc)
    doc.command("weldframe", lines=lines, profile=dict(TUBE), **args)
    return kit.tree(doc)["features"][-1]


def test_two_mitred_rails_stand_on_a_leg_at_one_corner(doc):
    made = frame(doc, RAILS + [[[0, 0, 0], [0, 0, -300]]])
    assert made["state"]["status"] == "ok", made["state"]
    assert kit.volume(doc) == pytest.approx(WALL * (500 + 400 + 300 - 20), rel=1e-6)
    lo, hi = kit.extents(doc)
    assert lo == pytest.approx([-20, -20, -300], abs=1e-6) and hi == pytest.approx([500, 400, 20], abs=1e-6)
    assert kit.mass(doc)["bodies"][0]["valid"]


def test_a_whole_table_frame_keeps_the_length_of_every_tube(doc):
    a, b, c, d = [0, 0, 0], [600, 0, 0], [600, 400, 0], [0, 400, 0]
    legs = [[p, [p[0], p[1], -300]] for p in (a, b, c, d)]
    made = frame(doc, [[a, b], [b, c], [c, d], [d, a]] + legs)
    assert made["state"]["status"] == "ok", made["state"]
    assert kit.volume(doc) == pytest.approx(WALL * (2 * 600 + 2 * 400 + 4 * 280), rel=1e-6)


def test_a_third_member_in_the_plane_of_the_miter_is_refused_in_words(doc):
    made = frame(doc, RAILS + [[[0, 0, 0], [-300, -300, 0]]])
    assert made["state"]["status"] == "error" and "plane of the miter" in made["state"]["message"]
