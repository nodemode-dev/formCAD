"""A price that is typed counts as it is: nothing of a price remembered under the same name is mixed into it."""

import pytest

from tests.building.test_review_takeoff import add_set, box, sheet

ROOM = [[60, 60], [160, 60], [160, 220], [60, 220]]


def test_a_typed_price_does_not_take_the_waste_of_another_job(doc, docs, tmp_path):
    first = add_set(doc, sheet(tmp_path / "a.pdf", box(60, 60, 340, 220)))
    area = {"kind": "area", "name": "Oak boards", "set": first, "page": 1, "pts": ROOM}
    doc.post("/review/takeoff/items", {**area, "unit_cost": 20.0, "waste": 5.0})
    other = docs()
    area["set"] = add_set(other, sheet(tmp_path / "b.pdf", box(60, 60, 340, 220)))
    other.post("/review/takeoff/items", {**area, "unit_cost": 10.0})
    other.post("/review/takeoff/items", area)
    totals = [row["total"] for row in other.get("/review")["takeoff"]["items"]]
    assert totals == pytest.approx([160 * 10.0, 160 * 10.0], abs=2.0)


def test_a_waste_alone_takes_the_price_of_the_list_and_leaves_it_there(doc, tmp_path):
    area = {"kind": "area", "name": "Ash boards", "set": add_set(doc, sheet(tmp_path / "a.pdf", box(60, 60, 340, 220))), "page": 1, "pts": ROOM}
    doc.post("/review/takeoff/items", {**area, "unit_cost": 20.0, "labour": 3.0})
    doc.post("/review/takeoff/items", {**area, "waste": 10.0})
    doc.post("/review/takeoff/items", area)
    rows = doc.get("/review")["takeoff"]["items"]
    assert [(r["unit_cost"], r["labour"], r["waste"]) for r in rows] == [(20.0, 3.0, 0.0), (20.0, 3.0, 10.0), (20.0, 3.0, 0.0)]
