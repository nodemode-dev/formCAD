import pytest

from tests.building.test_openings_and_floors_follow import add, area, kinds, move, raw, ring
from tests.support.engine import Refused

IN = (10.0 - 0.3) * (8.0 - 0.3)


def cut(doc, x=4000):
    return add(doc, kind="separator", start=[x, 0], end=[x, 8000])


def test_a_separator_divides_a_room_and_both_parts_have_the_whole_area(doc):
    walls = ring(doc)
    line = cut(doc)
    ids = doc.post("/building/spaces", {"storey": "L0"})["result"]
    got = sorted(area(doc, i) for i in ids)
    assert got == pytest.approx([(4.0 - 0.15) * 7.7, (6.0 - 0.15) * 7.7], abs=2e-3)
    move(doc, walls[2], dy=1000)
    assert raw(doc, line)["end"] == [4000, 9000]
    assert sorted(area(doc, i) for i in ids) == pytest.approx([3.85 * 8.7, 5.85 * 8.7], abs=2e-3)
    move(doc, line, dx=1000)
    assert sorted(area(doc, i) for i in ids) == pytest.approx([4.85 * 8.7] * 2, abs=2e-3)
    doc.undo()
    assert sorted(area(doc, i) for i in ids) == pytest.approx([3.85 * 8.7, 5.85 * 8.7], abs=2e-3)


def test_a_separator_has_no_body_and_goes_through_a_saved_file(doc, engine, tmp_path):
    ring(doc)
    line = cut(doc)
    path = str(tmp_path / "rooms.fcad")
    doc.post("/save", {"path": path})
    again = engine.open_doc(path)
    row = next(e for e in again.get("/building")["elements"] if e["id"] == line)
    assert (row["kind"], row["start"], row["end"]) == ("separator", [4000, 0], [4000, 8000])


def offices(doc, **more):
    return doc.post("/building/room-types", {"name": "Office", "floor": {"thickness": 20, "material": "Oak"}, "ceiling": {"height": 2600, "thickness": 12.5}, "finishes": {"wall": "Paint", "floor": "Oak boards"}, **more})["result"]["id"]


def room(doc, tid):
    [i] = doc.post("/building/spaces", {"storey": "L0"})["result"]
    doc.post("/building/room-types/give", {"rooms": [i], "room_type": tid})
    return i


def test_a_room_type_makes_a_floor_and_a_ceiling_that_follow_the_room_and_the_type(doc):
    walls = ring(doc)
    tid = offices(doc)
    r = room(doc, tid)
    [floor], [ceiling] = kinds(doc, "slab"), kinds(doc, "ceiling")
    assert area(doc, floor["id"]) == pytest.approx(IN, abs=1e-3) and area(doc, ceiling["id"]) == pytest.approx(IN, abs=1e-3)
    got = raw(doc, floor["id"])
    assert (got["offset"], got["thickness"], got["material"]) == (20, 20, "Oak")
    assert raw(doc, ceiling["id"])["height"] == 2600
    assert raw(doc, r)["finishes"] == {"wall": "Paint", "floor": "Oak boards"}
    move(doc, walls[1], dx=2000)
    for e in (floor, ceiling):
        assert area(doc, e["id"]) == pytest.approx(11.7 * 7.7, abs=1e-3)
    doc.patch("/building/room-types/%s" % tid, {"floor": {"thickness": 65, "material": "Screed"}, "finishes": {"wall": "Tiles"}})
    got = raw(doc, floor["id"])
    assert (got["offset"], got["thickness"], got["material"]) == (65, 65, "Screed")
    assert raw(doc, r)["finishes"] == {"wall": "Tiles"}
    doc.post("/building/elements/delete", {"ids": [r]})
    assert kinds(doc, "slab") == kinds(doc, "ceiling") == []
    doc.undo()
    assert len(kinds(doc, "slab")) == len(kinds(doc, "ceiling")) == 1


def test_a_finish_given_by_hand_stays_and_a_floor_taken_out_by_hand_stays_out(doc):
    walls = ring(doc)
    tid = offices(doc)
    r = room(doc, tid)
    doc.patch("/building/elements/%s" % r, {"finishes": {"wall": "Brick", "floor": "Oak boards"}})
    doc.patch("/building/room-types/%s" % tid, {"finishes": {"wall": "Tiles", "floor": "Cork"}})
    assert raw(doc, r)["finishes"] == {"wall": "Brick", "floor": "Cork"}
    doc.post("/building/elements/delete", {"ids": [kinds(doc, "slab")[0]["id"]]})
    move(doc, walls[1], dx=500)
    assert kinds(doc, "slab") == [] and len(kinds(doc, "ceiling")) == 1
    doc.post("/building/room-types/give", {"rooms": [r], "room_type": tid})
    assert area(doc, kinds(doc, "slab")[0]["id"]) == pytest.approx(10.2 * 7.7, abs=1e-3)


def test_a_storey_copied_with_its_rooms_has_one_floor_for_each_room(doc):
    ring(doc)
    room(doc, offices(doc))
    up = doc.post("/building/storeys", {"name": "One"})["result"]["id"]
    doc.post("/building/copy-to-storeys", {"from": "L0", "storeys": [up]})
    assert sorted(e["storey"] for e in kinds(doc, "slab")) == ["L0", up]
    rows = {e["id"]: e for e in kinds(doc, "space")}
    assert {rows[e["room"]]["storey"] == e["storey"] for e in kinds(doc, "slab") + kinds(doc, "ceiling")} == {True}


def test_a_hole_in_a_room_is_a_hole_in_its_floor(doc):
    ring(doc)
    ring(doc, [[4000, 3000], [6000, 3000], [6000, 5000], [4000, 5000]], 200)
    tid = offices(doc)
    big = max(doc.post("/building/spaces", {"storey": "L0"})["result"], key=lambda i: area(doc, i))
    doc.post("/building/room-types/give", {"rooms": [big], "room_type": tid})
    floor = kinds(doc, "slab")[0]["id"]
    vol = doc.post("/bim/models/B/props", {"ids": [floor]})["elements"][0]["qtos"]["FormCAD_Volume"]["Volume_m3"]
    assert vol == pytest.approx((IN - 2.2 * 2.2) * 0.02, abs=2e-4)


def test_a_room_type_refuses_what_it_does_not_know(doc):
    for bad in ({"name": "A", "flor": {}}, {"name": "A", "floor": {"tickness": 3}}, {"name": ""}):
        with pytest.raises(Refused):
            doc.post("/building/room-types", bad)


def test_a_room_around_another_keeps_its_own_shape_when_a_wall_moves(doc):
    walls = ring(doc)
    ring(doc, [[4000, 3000], [6000, 3000], [6000, 5000], [4000, 5000]], 200)
    ids = doc.post("/building/spaces", {"storey": "L0"})["result"]
    move(doc, walls[1], dx=1000)
    rows = {e["id"]: e for e in kinds(doc, "space")}
    assert sorted(rows[i]["area_m2"] for i in ids) == pytest.approx([1.8 * 1.8, 10.7 * 7.7 - 2.2 * 2.2], abs=1e-3)
    assert not any(r.get("loose") for r in rows.values())
