import pytest

from tests.building.test_openings_and_floors_follow import add, area, kinds, raw
from tests.support.engine import Refused

OUTER, FULL = [0, 0, 10000, 8000], 9.8 * 7.8


def rect(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def walls(doc, *box):
    q = rect(*box)
    return doc.post("/building/elements/batch", {"elements": [{"kind": "wall", "start": a, "end": b, "thickness": 200, "height": 3000} for a, b in zip(q, q[1:] + q[:1])]})["result"]


def around(doc, *box, **more):
    return doc.post("/building/plan/box", {"a": box[:2], "b": box[2:], "line": "centre", "thickness": 200, "room": "", **more})


def rooms(doc):
    return {e["id"]: e for e in kinds(doc, "space")}


def size(box, d):
    return (box[2] - box[0] + d) * (box[3] - box[1] + d) / 1e6


CORES = {"middle": [[4000, 3000, 6000, 5000]], "off the middle": [[5000, 4000, 8000, 7000]], "two": [[1500, 3000, 3000, 5000], [4000, 3000, 6500, 5000]], "large": [[1000, 1000, 9000, 7000]]}


@pytest.mark.parametrize("name", CORES)
def test_walls_around_inside_a_room_make_a_core_and_the_room_keeps_the_rest(doc, engine, tmp_path, name):
    cores = CORES[name]
    [first] = around(doc, *OUTER)["result"]["rooms"]
    doc.patch("/building/elements/%s" % first, {"name": "Hall"})
    made = [around(doc, *c)["result"] for c in cores]
    assert all(len(m["walls"]) == 4 and len(m["rooms"]) == 1 for m in made)

    def right(d):
        got = rooms(d)
        assert got[first]["name"] == "Hall" and not any(e.get("loose") for e in got.values()) and len(got) == 1 + len(cores)
        assert got[first]["area_m2"] == pytest.approx(FULL - sum(size(c, 200) for c in cores), abs=2e-3)
        assert [got[m["rooms"][0]]["area_m2"] for m in made] == pytest.approx([size(c, -200) for c in cores], abs=2e-3)

    right(doc)
    doc.undo(len(cores))
    assert rooms(doc)[first]["area_m2"] == pytest.approx(FULL, abs=2e-3)
    doc.redo(len(cores))
    right(doc)
    path = str(tmp_path / "core.fcad")
    doc.post("/save", {"path": path})
    again = engine.open_doc(path)
    right(again)
    again.post("/building/move", {"elements": [again.get("/building")["elements"][0]["id"]], "dx": 0, "dy": 0})
    right(again)


@pytest.mark.parametrize("name", CORES)
def test_single_walls_and_find_rooms_give_the_same(doc, name):
    walls(doc, *OUTER)
    [first] = doc.post("/building/spaces", {"storey": "L0"})["result"]
    for c in CORES[name]:
        q = rect(*c)
        for a, b in zip(q, q[1:] + q[:1]):
            add(doc, kind="wall", start=a, end=b, thickness=200)
    rest = FULL - sum(size(c, 200) for c in CORES[name])
    assert rooms(doc)[first]["area_m2"] == pytest.approx(rest, abs=2e-3)
    more = doc.post("/building/spaces", {"storey": "L0"})["result"]
    assert len(more) == len(CORES[name]) and rooms(doc)[first]["area_m2"] == pytest.approx(rest, abs=2e-3)
    assert doc.post("/building/spaces", {"storey": "L0"})["result"] == []


@pytest.mark.parametrize("core_first", (True, False))
def test_a_click_makes_the_one_room_that_was_clicked(doc, core_first):
    core = [3000, 3000, 6000, 5000]
    walls(doc, *OUTER), walls(doc, *core)
    spots = {"core": [4500, 4000], "hall": [1000, 1000]}
    for k in list(spots)[::1 if core_first else -1]:
        doc.post("/building/rooms/at", {"storey": "L0", "at": spots[k], "name": k})
        with pytest.raises(Refused):
            doc.post("/building/rooms/at", {"storey": "L0", "at": spots[k], "name": "again"})
    assert {e["name"]: e["area_m2"] for e in rooms(doc).values()} == {"core": pytest.approx(size(core, -200), abs=2e-3), "hall": pytest.approx(FULL - size(core, 200), abs=2e-3)}


@pytest.mark.parametrize("core, inside, rest", [([3000, 0, 6000, 5000], 2.8 * 4.8, FULL - 3.2 * 5.0), ([0, 0, 4000, 6000], 3.8 * 5.8, FULL - 4.0 * 6.0), ([4000, 2000, 10000, 8000], 5.8 * 5.8, FULL - 6.0 * 6.0)])
@pytest.mark.parametrize("room_first", (True, False))
def test_a_core_against_a_wall_leaves_the_room_the_larger_rest(doc, core, inside, rest, room_first):
    if room_first:
        around(doc, *OUTER, name="Hall")
        doc.patch("/building/elements/%s" % list(rooms(doc))[0], {"name": "Hall"})
    else:
        walls(doc, *OUTER)
    x0, y0, x1, y1 = core
    q = [[x0, y0], [x0, y1], [x1, y1], [x1, y0]] if y0 == 0 else [[x1, y0], [x0, y0], [x0, y1]]
    if x0 == 0:
        q = q[1:]
    for a, b in zip(q, q[1:]):
        add(doc, kind="wall", start=a, end=b, thickness=200)
    doc.post("/building/spaces", {"storey": "L0"})
    got = rooms(doc)
    assert sorted(e["area_m2"] for e in got.values()) == pytest.approx([inside, rest], abs=2e-3)
    big = max(got.values(), key=lambda e: e["area_m2"])
    if room_first:
        assert big["name"] == "Hall"


def test_walls_around_where_a_room_stands_already_keep_the_walls_and_say_so(doc):
    around(doc, 3000, 3000, 6000, 5000)
    got = around(doc, *OUTER)
    assert len(got["result"]["walls"]) == 4 and got["result"]["rooms"] == [] and "No room was added" in " ".join(got["notes"])
    [ring] = doc.post("/building/spaces", {"storey": "L0"})["result"]
    assert rooms(doc)[ring]["area_m2"] == pytest.approx(FULL - 3.2 * 2.2, abs=2e-3)


def short(doc, gap):
    doc.post("/building/elements/batch", {"elements": [{"kind": "wall", "start": a, "end": b, "thickness": t, "height": 3000} for a, b, t in
             [*((a, b, 200) for q in [rect(100, 100, 10900, 7900)] for a, b in zip(q, q[1:] + q[:1])), ([4000, 200], [4000, 7800 - gap], 100), ([4050, 4000], [10800, 4000], 100)]]})


@pytest.mark.parametrize("gap", (50, 100, 400))
@pytest.mark.parametrize("side, hand", [("outer", 88.0 - 6.95 * 3.95), ("middle", 10.8 * 7.8 - 6.9 * 3.9)])
def test_a_floor_beside_a_partition_that_ends_short_has_no_slanting_edge(doc, side, hand, gap):
    short(doc, gap)
    got = doc.post("/building/from-walls", {"kind": "slab", "storey": "L0", "at": [2000, 3000], "side": side})
    [floor] = got["result"]["made"]
    q = raw(doc, floor)["outline"]
    assert area(doc, floor) == pytest.approx(hand, abs=2e-3) and len(q) == 6
    assert all(min(abs(a[0] - b[0]), abs(a[1] - b[1])) < 0.01 for a, b in zip(q, q[1:] + q[:1]))
    assert all(raw(doc, floor)["bound"]) and any("ends %d mm before the next wall" % gap in n for n in got["notes"])
    kitchen = doc.post("/building/from-walls", {"kind": "slab", "storey": "L0", "at": [7000, 2000], "side": "outer"})
    assert "notes" not in kitchen and area(doc, kitchen["result"]["made"][0]) == pytest.approx(7.05 * 4.05, abs=2e-3)


def test_rooms_keep_their_names_when_the_wall_between_them_moves_far(doc):
    walls(doc, *OUTER)
    mid = add(doc, kind="wall", start=[5000, 0], end=[5000, 8000], thickness=200)
    left, right = sorted(doc.post("/building/spaces", {"storey": "L0"})["result"], key=lambda i: raw(doc, i)["outline"][0][0] + raw(doc, i)["outline"][2][0])
    for dx, wide in ((2500, 7500), (-5000, 2500)):
        doc.post("/building/move", {"elements": [mid], "dx": dx, "dy": 0})
        assert [rooms(doc)[i]["area_m2"] for i in (left, right)] == pytest.approx([(wide - 200) * 7.8 / 1000, (9800 - wide) * 7.8 / 1000], abs=2e-3)


def named(doc):
    return {e["name"]: (e["area_m2"], bool(e.get("loose"))) for e in rooms(doc).values()}


def test_a_core_that_is_moved_divided_and_taken_away_leaves_the_room_its_name(doc):
    around(doc, *OUTER, room="Hall")
    core = around(doc, 4000, 3000, 6000, 5000, room="Lift")["result"]["walls"]
    near = lambda a, b=False: (pytest.approx(a, abs=2e-3), b)
    assert named(doc) == {"Hall": near(FULL - 4.84), "Lift": near(3.24)}
    doc.post("/building/move", {"elements": core, "dx": -2500, "dy": 1500})
    assert named(doc) == {"Hall": near(FULL - 4.84), "Lift": near(3.24)}
    add(doc, kind="wall", start=[2300, 4500], end=[2300, 6500], thickness=100)
    assert named(doc) == {"Hall": near(FULL - 4.84), "Lift": near((3400 - 2350) * 1.8 / 1000)}
    doc.undo()
    doc.post("/building/elements/delete", {"ids": core})
    assert named(doc)["Hall"] == near(FULL)


def test_a_turned_core_and_one_of_separators_count_as_cores_too(doc):
    around(doc, *OUTER, room="Hall")
    q = [[5000, 2500], [6500, 4000], [5000, 5500], [3500, 4000]]
    for a, b in zip(q, q[1:] + q[:1]):
        add(doc, kind="wall", start=a, end=b, thickness=200)
    side = 1.5 * 2 ** 0.5
    assert named(doc)["Hall"][0] == pytest.approx(FULL - (side + 0.2) ** 2, abs=3e-3)
    r = rect(7500, 1000, 9000, 2000)
    for a, b in zip(r, r[1:] + r[:1]):
        add(doc, kind="separator", start=a, end=b)
    doc.post("/building/rooms/at", {"storey": "L0", "at": [8000, 1500], "name": "Desk"})
    assert named(doc)["Desk"][0] == pytest.approx(1.5, abs=2e-3) and named(doc)["Hall"][0] == pytest.approx(FULL - (side + 0.2) ** 2 - 1.5, abs=4e-3)


def test_the_floor_of_a_room_type_opens_when_a_core_is_drawn_into_the_room(doc):
    [first] = around(doc, *OUTER)["result"]["rooms"]
    doc.post("/building/room-types", {"name": "Hall", "floor": {"thickness": 20}})
    doc.post("/building/room-types/give", {"rooms": [first], "room_type": "Hall"})
    around(doc, 4000, 3000, 6000, 5000)
    [floor] = kinds(doc, "slab")
    got = doc.post("/bim/models/B/props", {"ids": [floor["id"]]})["elements"][0]["qtos"]["FormCAD_Volume"]["Volume_m3"]
    assert got == pytest.approx((FULL - 4.84) * 0.02, abs=2e-4)
