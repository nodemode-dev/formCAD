import pytest

from tests.solids import kit

pytestmark = pytest.mark.kernel
SHAPES = {
    "angle": (["0,0", "60,0", "60,3", "3,3", "3,40", "0,40"], 3),
    "channel": (["0,0", "40,0", "40,20", "38,20", "38,2", "2,2", "2,20", "0,20"], 2),
    "zed": (["0,0", "20,0", "20,20", "40,20", "40,22", "18,22", "18,2", "0,2"], 2),
}


@pytest.mark.parametrize("shape", sorted(SHAPES))
@pytest.mark.parametrize("length", [15, 40, 250])
def test_the_ends_of_a_profile_are_not_taken_for_walls_as_thick_as_it_is_long(doc, shape, length):
    points, wall = SHAPES[shape]
    kit.metric(doc)
    kit.extrude(doc, kit.sketch(doc, "XY", ("PLINE", *points, "C")), length)
    doc.put("/plastic/rule", {"nominal_wall": wall, "wall_min": wall * 0.8, "wall_max": wall * 1.5})
    out = doc.post("/plastic/checks", {})
    assert out["wall"]["max"] <= wall * 1.45 and out["wall"]["min"] == pytest.approx(wall, rel=0.05)
    assert not [f for f in out["findings"] if f.get("tag") in ("thick", "thin")]
