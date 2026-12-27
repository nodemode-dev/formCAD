import math

import pytest

BOX = [[0, 0], [10000, 0], [10000, 8000], [0, 8000]]


def add(doc, **what):
    return doc.post("/building/elements", what)["result"]["id"]


def ring(doc, corners=BOX, thickness=300, **more):
    return [add(doc, kind="wall", start=a, end=b, height=3000, thickness=thickness, **more) for a, b in zip(corners, corners[1:] + corners[:1])]


def raw(doc, ident):
    from app.building import model as M
    from app.doc.service import service

    return M.header(service.get(doc.id).drawing)["elements"][ident]


def place(doc, ident):
    from app.building import walls

    o = raw(doc, ident)
    return walls.at(raw(doc, o["host"]), o["at"])[0]


def area(doc, ident):
    from app.building import model as M

    return abs(M.area(raw(doc, ident)["outline"])) / 1e6


def cubic(doc, ident):
    return doc.post("/bim/models/B/props", {"ids": [ident]})["elements"][0]["qtos"]["FormCAD_Volume"]["Volume_m3"]


def kinds(doc, kind):
    return [e for e in doc.get("/building")["elements"] if e["kind"] == kind]


def move(doc, *ids, dx=0, dy=0, **more):
    return doc.post("/building/move", {"elements": list(ids), "dx": dx, "dy": dy, **more})


@pytest.mark.parametrize("way", (1, -1))
@pytest.mark.parametrize("which", range(4))
def test_a_window_stays_where_it_is_when_any_neighbouring_wall_moves(doc, which, way):
    corners = BOX[::way]
    walls = ring(doc, corners)
    windows = [add(doc, kind="window", host=w, at=3500, width=1200, height=1200, sill=900) for w in walls]
    before = [place(doc, w) for w in windows]
    a, b = corners[which], corners[(which + 1) % 4]
    dx, dy = (0, 1000) if a[1] == b[1] else (1000, 0)
    move(doc, walls[which], dx=dx, dy=dy)
    after = [place(doc, w) for w in windows]
    for i in range(4):
        shift = (dx, dy) if i == which else (0, 0)
        assert after[i] == pytest.approx((before[i][0] + shift[0], before[i][1] + shift[1]), abs=0.01), i
    doc.undo()
    assert [place(doc, w) for w in windows] == pytest.approx(before)


def test_a_window_that_no_longer_fits_stays_inside_its_wall_and_is_named(doc):
    walls = ring(doc)
    window = add(doc, kind="window", host=walls[1], at=900, width=1200, height=1200, sill=900)
    got = move(doc, walls[0], dy=1000)
    assert place(doc, window) == pytest.approx((10000, 1600))
    assert any(window in n and "700 mm" in n for n in got["notes"])


def test_a_wall_is_not_made_shorter_than_its_door_and_nothing_is_lost(doc):
    from tests.support.engine import Refused

    walls = ring(doc)
    door = add(doc, kind="door", host=walls[1], at=4000, width=1800, height=2100)
    with pytest.raises(Refused) as no:
        move(doc, walls[0], dy=6800)
    assert door in str(no.value)
    assert raw(doc, walls[0])["start"] == [0, 0] and raw(doc, door)["at"] == 4000


def test_a_wall_that_is_edited_pulled_or_turned_keeps_its_door_in_place(doc):
    wall = add(doc, kind="wall", start=[0, 0], end=[8000, 0], thickness=200, height=3000, layers=[{"material": "Brick", "thickness": 50}, {"material": "Concrete", "thickness": 150, "function": "structure"}])
    door = add(doc, kind="door", host=wall, at=5000, width=900, height=2100)
    doc.patch("/building/elements/%s" % wall, {"start": [2000, 0]})
    assert place(doc, door) == pytest.approx((5000, 0))
    doc.post("/building/pushpull", {"element": wall, "face": "start", "distance": 1000})
    assert place(doc, door) == pytest.approx((5000, 0)) and raw(doc, door)["at"] == pytest.approx(4000)
    doc.post("/building/walls/turn", {"elements": [wall]})
    d = raw(doc, door)
    assert place(doc, door) == pytest.approx((5000, 0)) and (d["side"], d["swing"]) == ("right", "right")
    move(doc, wall, dx=1500, dy=700)
    assert place(doc, door) == pytest.approx((6500, 700))


def test_corners_stay_closed_when_a_wall_moves_aslant(doc):
    walls = ring(doc)
    move(doc, walls[0], dx=700, dy=-1000)
    w = [raw(doc, i) for i in walls]
    assert w[0]["start"] == [0, -1000] == w[3]["end"] and w[0]["end"] == [10000, -1000] == w[1]["start"]


def test_a_wall_in_line_with_a_moved_one_does_not_tilt(doc):
    one, two = add(doc, kind="wall", start=[0, 0], end=[4000, 0]), add(doc, kind="wall", start=[4000, 0], end=[9000, 0])
    got = move(doc, one, dy=1000)
    assert raw(doc, two)["start"] == [4000, 0] and any(two in n for n in got["notes"])


@pytest.mark.parametrize("side, size", [("outer", 10.3 * 8.3), ("middle", 80.0), ("inner", 9.7 * 7.7)])
def test_a_floor_made_from_walls_follows_them(doc, side, size):
    walls = ring(doc)
    slab, = doc.post("/building/from-walls", {"kind": "slab", "storey": "L0", "side": side, "thickness": 200})["result"]["made"]
    assert area(doc, slab) == pytest.approx(size, abs=1e-6)
    grown = {"outer": 11.3 * 8.3, "middle": 88.0, "inner": 10.7 * 7.7}[side]
    move(doc, walls[1], dx=1000)
    assert area(doc, slab) == pytest.approx(grown, abs=1e-6) and cubic(doc, slab) == pytest.approx(grown * 0.2, abs=1e-3)
    doc.undo()
    assert area(doc, slab) == pytest.approx(size, abs=1e-6)
    doc.patch("/building/elements/%s" % walls[0], {"thickness": 500})
    t = {"outer": 0.1, "middle": 0.0, "inner": -0.1}[side] * {"outer": 10.3, "middle": 10, "inner": 9.7}[side]
    assert area(doc, slab) == pytest.approx(size + t, abs=1e-6)


def test_a_drawn_floor_keeps_its_edges_until_it_is_told_to_follow(doc):
    walls = ring(doc)
    slab = add(doc, kind="slab", outline=[[0, 0], [10000, 0], [10000, 5000], [0, 5000]])
    move(doc, walls[1], dx=1000)
    assert area(doc, slab) == pytest.approx(50.0)
    doc.undo()
    assert doc.post("/building/edges", {"elements": [slab]})["result"]["edges"][slab] == 3
    move(doc, walls[1], dx=1000)
    move(doc, walls[2], dy=1000)
    assert area(doc, slab) == pytest.approx(55.0)
    doc.post("/building/edges", {"elements": [slab], "free": True})
    move(doc, walls[1], dx=1000)
    assert area(doc, slab) == pytest.approx(55.0)


def test_a_roof_from_walls_keeps_its_overhang_and_its_gables(doc):
    walls = ring(doc)
    roof, = doc.post("/building/from-walls", {"kind": "roof", "storey": "L0", "roof": "gable", "slope": 45, "thickness": 200, "offset": 3000, "overhang": 500})["result"]["made"]
    assert area(doc, roof) == pytest.approx(11.3 * 9.3)
    move(doc, walls[2], dy=2000)
    assert area(doc, roof) == pytest.approx(11.3 * 11.3)
    assert cubic(doc, roof) == pytest.approx(11.3 * 11.3 * 0.2 / math.cos(math.radians(45)), rel=1e-4)
    doc.post("/building/edges", {"elements": [roof], "side": "outer", "overhang": 1000})
    assert area(doc, roof) == pytest.approx(12.3 * 12.3)


@pytest.mark.parametrize("more, offset", [({}, 3000), ({"offset": 0}, 0), ({"offset": 2800}, 2800)])
def test_a_roof_without_a_height_lies_on_top_of_its_walls(doc, more, offset):
    ring(doc)
    roof, = doc.post("/building/from-walls", {"kind": "roof", "storey": "L0", "roof": "gable", **more})["result"]["made"]
    assert raw(doc, roof)["offset"] == pytest.approx(offset)


def test_a_ceiling_of_one_room_follows_a_partition(doc):
    ring(doc)
    inner = add(doc, kind="wall", start=[4000, 0], end=[4000, 8000], thickness=100, height=3000)
    ceiling, = doc.post("/building/from-walls", {"kind": "ceiling", "storey": "L0", "at": [2000, 4000]})["result"]["made"]
    doc.post("/building/spaces", {"storey": "L0"})
    assert area(doc, ceiling) == pytest.approx(3.8 * 7.7)
    move(doc, inner, dx=3000)
    assert area(doc, ceiling) == pytest.approx(6.8 * 7.7)
    assert sorted(r["area_m2"] for r in kinds(doc, "space")) == pytest.approx([round(2.8 * 7.7, 3), round(6.8 * 7.7, 3)])


def test_a_room_whose_middle_a_wall_passes_is_still_that_room(doc):
    walls = ring(doc)
    doc.post("/building/spaces", {"storey": "L0"})
    move(doc, walls[1], dx=-6000)
    room, = kinds(doc, "space")
    assert room["area_m2"] == pytest.approx(3.7 * 7.7, abs=0.002) and not room.get("loose")


def test_two_rooms_that_become_one_are_not_counted_twice(doc):
    ring(doc)
    inner = add(doc, kind="wall", start=[4000, 0], end=[4000, 8000], thickness=100, height=3000)
    doc.post("/building/spaces", {"storey": "L0"})
    got = doc.post("/building/elements/delete", {"ids": [inner]})
    rooms = kinds(doc, "space")
    assert max(r["area_m2"] for r in rooms) == pytest.approx(9.7 * 7.7, abs=0.002)
    assert [bool(r.get("loose")) for r in sorted(rooms, key=lambda r: -r["area_m2"])] == [False, True] and got["notes"]


def test_a_floor_under_a_curved_wall_follows_it(doc):
    straight = [add(doc, kind="wall", start=a, end=b, thickness=200, height=3000) for a, b in (([0, 0], [6000, 0]), ([6000, 0], [6000, 6000]), ([0, 6000], [0, 0]))]
    curved = add(doc, kind="wall", start=[6000, 6000], end=[0, 6000], bulge=1.0, thickness=200, height=3000)
    slab, = doc.post("/building/from-walls", {"kind": "slab", "storey": "L0", "side": "middle"})["result"]["made"]
    half = math.pi * 9 / 2
    assert area(doc, slab) == pytest.approx(36 + half, rel=0.003)
    move(doc, straight[0], dy=-1000)
    assert area(doc, slab) == pytest.approx(42 + half, rel=0.003)
    move(doc, curved, dy=1000)
    assert area(doc, slab) == pytest.approx(48 + half, rel=0.003)


def test_a_split_wall_keeps_its_windows_volume_and_floor(doc):
    walls = ring(doc)
    slab, = doc.post("/building/from-walls", {"kind": "slab", "storey": "L0"})["result"]["made"]
    windows = [add(doc, kind="window", host=walls[0], at=s, width=1000, height=1000, sill=900) for s in (2000, 8000)]
    before, whole = [place(doc, w) for w in windows], cubic(doc, walls[0])
    parts = doc.post("/building/walls/%s/split" % walls[0], {"at": [5000, 40]})["result"]["walls"]
    assert [raw(doc, w)["host"] for w in windows] == parts and [place(doc, w) for w in windows] == pytest.approx(before)
    assert sum(cubic(doc, p) for p in parts) == pytest.approx(whole, abs=1e-3)
    assert area(doc, slab) == pytest.approx(10.3 * 8.3)
    move(doc, parts[1], walls[1], dx=0, dy=-1000)
    assert area(doc, slab) == pytest.approx(10.3 * 8.3 + 5.0 * 1.0 + 0.15, abs=0.2)


def test_a_split_arc_is_the_same_arc(doc):
    from app.building import walls as W

    wall = add(doc, kind="wall", start=[0, 0], end=[6000, 0], bulge=0.5, thickness=200, height=3000)
    whole = raw(doc, wall)
    at = W.at(whole, W.length(whole) * 0.3)[0]
    parts = [raw(doc, i) for i in doc.post("/building/walls/%s/split" % wall, {"at": list(at)})["result"]["walls"]]
    radius = lambda w: math.dist(w["start"], w["end"]) / (2 * math.sin(2 * math.atan(abs(w["bulge"]))))  # noqa: E731
    assert [radius(p) for p in parts] == pytest.approx([radius(whole)] * 2, rel=1e-6)
    assert sum(4 * math.atan(p["bulge"]) for p in parts) == pytest.approx(4 * math.atan(0.5), rel=1e-6)


def test_walls_are_trimmed_and_lengthened_to_a_corner(doc):
    one = add(doc, kind="wall", start=[0, 0], end=[5000, 0], thickness=200)
    two = add(doc, kind="wall", start=[6000, -2000], end=[6000, 4000], thickness=200)
    door = add(doc, kind="door", host=two, at=4000, width=900, height=2100)
    spot = place(doc, door)
    doc.post("/building/walls/trim", {"storey": "L0", "near": [1000, 0], "near2": [6000, 3000]})
    assert raw(doc, one)["end"] == [6000, 0] and raw(doc, two)["start"] == [6000, 0]
    assert place(doc, door) == pytest.approx(spot)
    third = add(doc, kind="wall", start=[2000, 1000], end=[2000, 3000], thickness=200)
    doc.post("/building/walls/trim", {"first": third, "near": [2000, 2000], "second": one, "near2": [2000, 0], "both": False})
    assert raw(doc, third)["start"] == [2000, 0] and raw(doc, one)["end"] == [6000, 0]


def test_a_typed_length_takes_the_wall_at_that_end_along(doc):
    walls = ring(doc)
    slab, = doc.post("/building/from-walls", {"kind": "slab", "storey": "L0", "side": "middle"})["result"]["made"]
    doc.post("/building/walls/%s/length" % walls[0], {"length": 12500})
    assert raw(doc, walls[1])["start"] == [12500, 0] and raw(doc, walls[2])["start"] == [12500, 8000]
    assert area(doc, slab) == pytest.approx(100.0)


def test_what_stands_on_a_storey_takes_its_new_height(doc):
    upper = doc.post("/building/storeys", {"name": "Upper", "elevation": 3000, "height": 3000})["result"]["id"]
    wall = add(doc, kind="wall", start=[0, 0], end=[5000, 0], thickness=200)
    low = add(doc, kind="wall", start=[0, 3000], end=[5000, 3000], thickness=200, height=1200)
    column = add(doc, kind="column", at=[2000, 2000], profile={"kind": "rect", "w": 300, "d": 300})
    stair = add(doc, kind="stair", start=[0, 1000], direction=0)
    doc.patch("/building/storeys/%s" % upper, {"elevation": 3600})
    assert cubic(doc, wall) == pytest.approx(5 * 0.2 * 3.6, abs=1e-4) and cubic(doc, column) == pytest.approx(0.09 * 3.6, abs=1e-4)
    assert cubic(doc, low) == pytest.approx(5 * 0.2 * 1.2, abs=1e-4)
    s = raw(doc, stair)
    assert s["rise"] == 3600 and 160 < s["rise"] / s["risers"] < 190
    doc.patch("/building/storeys/L0", {"height": 3000})
    levels = {x["name"]: x["elevation"] for x in doc.get("/building")["storeys"]}
    assert levels["Upper"] == 3000 and cubic(doc, wall) == pytest.approx(3.0, abs=1e-4)


def test_copied_storeys_have_floors_that_follow_their_own_walls(doc):
    upper = doc.post("/building/storeys", {"name": "Upper", "elevation": 3000, "height": 3000})["result"]["id"]
    walls = ring(doc)
    slab, = doc.post("/building/from-walls", {"kind": "slab", "storey": "L0", "side": "middle"})["result"]["made"]
    add(doc, kind="window", host=walls[0], at=3000)
    doc.post("/building/copy-to-storeys", {"from": "L0", "storeys": [upper]})
    other, = [e["id"] for e in kinds(doc, "slab") if e["storey"] == upper]
    east, = [e["id"] for e in kinds(doc, "wall") if e["storey"] == upper and raw(doc, e["id"])["start"] == [10000, 0]]
    move(doc, east, dx=2000)
    assert (area(doc, slab), area(doc, other)) == pytest.approx((80.0, 96.0))
    assert len(kinds(doc, "window")) == 2


def test_ties_are_kept_in_the_file(doc, engine, tmp_path):
    walls = ring(doc)
    slab, = doc.post("/building/from-walls", {"kind": "slab", "storey": "L0"})["result"]["made"]
    path = tmp_path / "house.fcad"
    doc.post("/save", {"path": str(path)})
    again = engine.open_doc(path)
    move(again, walls[1], dx=1000)
    assert area(again, slab) == pytest.approx(11.3 * 8.3)


def test_dimensions_keep_their_places_on_moved_split_and_turned_walls(doc):
    from app.building import annotate
    from app.building import model as M
    from app.doc.service import service

    walls = ring(doc)
    window = add(doc, kind="window", host=walls[0], at=7000, width=1000, height=1000, sill=900)
    refs = [{"t": "corner", "a": [walls[0], -1], "b": [walls[3], -1]}, {"t": "jamb", "e": window, "x": -1, "s": -1}, {"t": "face", "e": walls[0], "s": -1, "end": 1, "d": 1000.0}, {"t": "corner", "a": [walls[0], -1], "b": [walls[1], -1]}]
    view = doc.post("/sheets/views", {"type": "plan", "storey": "L0", "scale": 50})["result"]["id"]
    doc.post("/sheets/views/%s/notes" % view, {"type": "dim", "refs": refs, "at": [0, -2000]})
    d = service.get(doc.id).drawing

    def xs():
        h, v = M.header(d), d.header["SHEETS"]["views"][view]
        return [round(annotate.place(h, v, r)[0], 3) for r in v["notes"][0]["refs"]]

    assert xs() == [-150, 6500, 9000, 10150]
    move(doc, walls[3], dx=-1000)
    assert xs() == [-1150, 6500, 9000, 10150]
    doc.post("/building/walls/%s/split" % walls[0], {"at": [4000, 0]})
    assert xs() == [-1150, 6500, 9000, 10150]
    new = [e["id"] for e in kinds(doc, "wall")][-1]
    doc.post("/building/walls/turn", {"elements": [walls[0], new]})
    assert xs() == [-1150, 6500, 9000, 10150]
    doc.undo()
    assert xs() == [-1150, 6500, 9000, 10150]
