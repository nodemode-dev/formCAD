"""Find Holes and Pockets names the stock that no hole or pocket takes away, and its operations take it off without a rapid in the metal."""
import numpy as np
import pytest

from tests.manufacture.controls import Block, read
from tests.manufacture.test_no_rapid_into_material import FEEDS, SAYS, crashes
from tests.manufacture.test_toolpath_bosses_and_open_sides import boss, pocket
from tests.manufacture.test_toolpath_found_features import drill_hole, part  # noqa: F401
from tests.solids import kit

pytestmark = pytest.mark.kernel


def setup_of(p, **offsets):
    return p.post("/cam/setups", {"label": "Top", "wcs": {"origin_on": "custom", "origin": [0, 0, 0]}, "stock": {"kind": "from_model", "offsets": offsets}})["id"]


def add(p, setup, features=None):
    made = p.post("/cam/features", {"setup": setup, "features": features})
    for op in made["ops"]:
        p.put("/cam/ops/%s" % op["id"], {"feeds": FEEDS})
    return made


def left(p, setup, lo, hi, cell=0.5):
    tools = {t["number"]: t["diameter"] / 2.0 for t in p.get("/cam")["tools"]}
    b = Block(lo, hi, cell)
    c = read(p.post("/cam/preview", {"post": "fanuc", "setup": setup})["text"], "fanuc")
    assert c.faults == []
    for s in c.steps:
        if s.kind in (1, 2, 3):
            b.pass_over(s.points(0.05), tools[s.tool] - 0.01, True)
    return b


def test_stock_above_the_part_is_named_and_faced_off(part):  # noqa: F811
    pocket(part, 6, ("RECTANG", "15,12", "45,38"))
    setup = setup_of(part, zmax=3.0)
    seen = part.get("/cam/features", setup=setup)
    assert any("3 mm of stock lies on top" in n and n.startswith("T1") for n in seen["notes"])
    made = add(part, setup)
    assert [o["type"] for o in made["ops"]] == ["face", "pocket"]
    hits, warnings = crashes(part, setup, 23.0)
    assert hits == [] and warnings == []
    b = left(part, setup, (0, 0, 0), (60, 50, 23))
    assert b.z[np.ix_(b.x < 14, b.y < 50)].max() == pytest.approx(20.0, abs=0.001) and b.z.min() == pytest.approx(14.0, abs=0.001)


@pytest.mark.parametrize("above", [0.0, 3.0])
def test_a_plate_with_two_bosses_is_cleared_around_them(part, above):  # noqa: F811
    boss(part, 18, 25, 8, 20, 20)
    boss(part, 44, 25, 6, 20, 12)
    drill_hole(part, 18, 25, 40, kind="simple", diameter=6, end="through")
    setup = setup_of(part, zmax=above)
    seen = part.get("/cam/features", setup=setup)
    assert any("Z20" in n and "%g mm of stock" % (20 + above) in n for n in seen["notes"]), seen["notes"]
    made = add(part, setup)
    assert {o["type"] for o in made["ops"]} >= {"pocket", "drill"} and ("face" in {o["type"] for o in made["ops"]}) == (above > 0)
    hits, warnings = crashes(part, setup, 40.0 + above)
    assert hits == [] and warnings == []
    b = left(part, setup, (0, 0, 0), (60, 50, 40 + above))
    X, Y = np.meshgrid(b.x, b.y, indexing="ij")
    one, two = np.hypot(X - 18, Y - 25), np.hypot(X - 44, Y - 25)
    plate = (one > 9) & (two > 7)
    assert b.z[plate].max() <= 20.001 and b.z[plate].min() >= 19.999
    assert b.z[(one < 7.5) & (one > 4)].min() == pytest.approx(40.0, abs=0.001)
    assert b.z[two < 5.5].min() == pytest.approx(32.0, abs=0.001) == b.z[two < 5.5].max()


def test_stock_outside_the_outline_is_offered_and_only_cut_when_chosen(part):  # noqa: F811
    setup = setup_of(part, xmin=4.0, xmax=4.0, ymin=4.0, ymax=4.0)
    seen = part.get("/cam/features", setup=setup)
    row = next(f for f in seen["features"] if f["kind"] == "outside")
    assert any("outside the outline" in n for n in seen["notes"])
    made = add(part, setup)
    assert made["ops"] == [] and any(n.startswith("Not added. " + row["id"]) for n in made["notes"])
    assert [o["type"] for o in add(part, setup, [row["id"]])["ops"]] == ["contour"]
    b = left(part, setup, (-4, -4, 0), (64, 54, 20))
    X, Y = np.meshgrid(b.x, b.y, indexing="ij")
    inside = (X > 0) & (X < 60) & (Y > 0) & (Y < 50)
    assert b.z[inside].min() == pytest.approx(20.0) and b.z[~inside].max() <= 0.001
    assert not any(SAYS in w for w in part.post("/cam/preview", {"post": "fanuc"})["warnings"])


def test_a_slope_is_named_and_a_plain_block_is_not(part, docs):  # noqa: F811
    plain = part.get("/cam/features", setup=setup_of(part))
    assert plain["features"] == [] and plain["notes"] == []
    wedge = kit.metric(docs())
    kit.extrude(wedge, kit.sketch(wedge, "XZ", ("PLINE", "0,0", "60,0", "60,8", "30,20", "0,20", "C")), 40)
    seen = wedge.get("/cam/features", setup=setup_of(wedge))
    assert any("slanted or round" in n for n in seen["notes"]), seen
