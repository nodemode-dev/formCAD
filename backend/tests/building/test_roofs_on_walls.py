"""A roof made from walls lies on its own walls, also with an overhang and when the storey grows."""
import math

import pytest

from tests.building.test_openings_and_floors_follow import add, raw


def house(doc, x, high):
    pts = [[x, 0], [x + 10000, 0], [x + 10000, 8000], [x, 8000]]
    return [add(doc, kind="wall", start=a, end=b, thickness=300, height=high) for a, b in zip(pts, pts[1:] + pts[:1])]


def lies_at(doc, roof):
    """The height of the underside over the outer face of the wall."""
    e = raw(doc, roof)
    over = max(abs(r.get("o") or 0) for r in e["bound"] if r)
    return e["offset"] + over * math.tan(math.radians(e["slope"]))


@pytest.mark.parametrize("over,slope", [(0, 30), (500, 30), (800, 45)])
def test_the_eaves_come_down_by_what_the_slope_falls_over_the_overhang(doc, over, slope):
    house(doc, 0, 2600)
    roof, = doc.post("/building/from-walls", {"kind": "roof", "storey": "L0", "roof": "hip", "slope": slope, "overhang": over})["result"]["made"]
    assert raw(doc, roof)["offset"] == pytest.approx(2600 - over * math.tan(math.radians(slope)))


def test_two_houses_each_get_a_roof_on_their_own_walls(doc):
    house(doc, 0, 2500)
    house(doc, 20000, 4500)
    made = doc.post("/building/from-walls", {"kind": "roof", "storey": "L0", "roof": "gable", "slope": 30, "overhang": 400})["result"]["made"]
    fall = 400 * math.tan(math.radians(30))
    assert sorted(raw(doc, r)["offset"] for r in made) == pytest.approx([2500 - fall, 4500 - fall])


def test_a_roof_with_an_overhang_goes_up_with_its_storey(doc):
    house(doc, 0, 3000)
    roof, = doc.post("/building/from-walls", {"kind": "roof", "storey": "L0", "roof": "hip", "slope": 30, "overhang": 500})["result"]["made"]
    before = raw(doc, roof)["offset"]
    storey = next(s for s in doc.get("/building")["storeys"] if s["id"] == "L0")
    doc.patch("/building/storeys/L0", {"height": storey["height"] + 400})
    assert raw(doc, roof)["offset"] == pytest.approx(before + 400)
