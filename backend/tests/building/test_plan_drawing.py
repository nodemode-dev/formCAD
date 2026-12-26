import math

import pytest

BOX = [[0, 0], [10000, 0], [10000, 8000], [0, 8000]]


@pytest.fixture(autouse=True, scope="module")
def _mounted(engine):
    from app.main import ROUTERS, app
    from app.routers import planview

    if not any(r[0] == "app.routers.planview" for r in ROUTERS):
        app.include_router(planview.router, prefix="/api")


def add(doc, **what):
    return doc.post("/building/elements", what)["result"]["id"]


def ring(doc, corners=BOX, thickness=300, **more):
    return [add(doc, kind="wall", start=a, end=b, height=3000, thickness=thickness, **more) for a, b in zip(corners, corners[1:] + corners[:1])]


def plan(doc, **more):
    return doc.get("/building/plan", storey="L0", **more)


def item(doc, ident):
    return next(p for p in plan(doc)["picks"] if p["id"] == ident)


def area(r):
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(r, r[1:] + r[:1]))) / 2e6


def clear(doc, ident):
    return sorted(round(d["value"]) for d in doc.get("/building/plan/near", id=ident)["dims"] if d["what"] == "clear")


def face(wall, s, d=1000, end=0):
    return {"t": "face", "e": wall, "s": s, "end": end, "d": d}


def test_the_plan_shows_joined_walls_layers_door_swings_rooms_and_what_can_be_picked(doc):
    south, east, north, west = ring(doc, layers=[{"material": "Brick", "thickness": 100}, {"material": "Mineral wool", "thickness": 100}, {"material": "Concrete", "thickness": 100}])
    door = add(doc, kind="door", host=south, at=3000, width=900, height=2100)
    doc.post("/building/spaces", {"storey": "L0"})
    got = plan(doc)
    filled = [p for p in got["prims"] if p["k"] == "h" and p["L"] == "A-CUT-PATT"]
    by_area = sum(area(q) if i == 0 else -area(q) for p in filled for i, q in enumerate(sorted(p["loops"], key=area, reverse=True)))
    assert len({p.get("pattern") for p in filled}) == 3
    assert by_area == pytest.approx(10.3 * 8.3 - 9.7 * 7.7 - 0.9 * 0.3, abs=0.01)
    swing = next(p for p in got["prims"] if p["k"] == "a" and p["e"] == door)
    assert swing["r"] == 900 and abs(abs(swing["a1"] - swing.get("a0", 0)) - math.pi / 2) < 1e-6
    room = next(p for p in got["picks"] if p["kind"] == "space")
    assert room["area"] == pytest.approx(9.7 * 7.7, abs=1e-3)
    corners = {tuple(round(c) for c in p) for p in item(doc, south)["rings"][0]}
    assert {(-150, -150), (10150, -150), (9850, 150), (150, 150)} == corners


def test_an_empty_storey_has_a_plan_with_its_grid(doc):
    doc.post("/building/grids", {"axis": "x", "name": "1", "offset": 2000})
    got = plan(doc)
    assert got["picks"] == [] and any(p["k"] == "t" and p["s"] == "1" for p in got["prims"])


def test_a_length_typed_beside_a_picked_wall_moves_that_wall_and_the_corners_follow(doc):
    south, east, north, west = ring(doc)
    middle = add(doc, kind="wall", start=[4000, 0], end=[4000, 8000], thickness=100, height=3000)
    assert clear(doc, middle) == [3800, 5800]
    d = next(x for x in doc.get("/building/plan/near", id=middle)["dims"] if round(x["value"]) == 3800)
    doc.post("/building/plan/size", {"a": d["a"], "b": d["b"], "value": 3000, "move": middle})
    assert item(doc, middle)["a"][0] == pytest.approx(3200) and clear(doc, middle) == [3000, 6600]
    d = next(x for x in doc.get("/building/plan/near", id=east)["dims"] if x["what"] == "clear")
    doc.post("/building/plan/size", {"a": d["a"], "b": d["b"], "value": 8000, "move": east})
    assert item(doc, east)["a"] == [pytest.approx(3250 + 8000 + 150), 0] and item(doc, south)["b"][0] == pytest.approx(11400)
    doc.undo()
    assert item(doc, east)["a"][0] == pytest.approx(10000)


def test_a_length_typed_beside_a_door_slides_it_and_its_width_can_be_typed(doc):
    south = ring(doc)[0]
    door = add(doc, kind="door", host=south, at=3000, width=900, height=2100)
    dims = doc.get("/building/plan/near", id=door)["dims"]
    assert sorted(round(x["value"]) for x in dims) == [900, 2400, 6400]
    d = next(x for x in dims if round(x["value"]) == 2400)
    doc.post("/building/plan/size", {"a": d["a"], "b": d["b"], "value": 500, "move": door})
    assert item(doc, door)["a"][0] == pytest.approx(650)
    w = next(x for x in doc.get("/building/plan/near", id=door)["dims"] if x["what"] == "width")
    doc.post("/building/plan/size", {"a": w["a"], "b": w["b"], "value": 1100})
    assert [item(doc, door)[k][0] for k in ("a", "b")] == [pytest.approx(650), pytest.approx(1750)]


def test_a_dimension_in_the_plan_is_saved_shown_on_the_sheet_and_moves_the_far_wall(doc, engine, tmp_path):
    south, east, north, west = ring(doc)
    doc.post("/sheets/auto", {})
    n = doc.post("/building/plan/dims", {"storey": "L0", "refs": [face(west, 1), face(east, 1)], "at": [0, 9000]})["result"]
    assert [round(p["value"]) for p in plan(doc)["dims"][0]["parts"]] == [9700] and plan(doc)["box"][3] >= 9000
    doc.post("/sheets/publish", {"format": "dxf", "path": str(tmp_path / "set")})
    assert any("\n9700\n" in f.read_text(errors="replace").replace("\r", "") for f in (tmp_path / "set").glob("*.dxf"))
    doc.post("/building/plan/dims/%s/size" % n["id"], {"value": 12000})
    assert item(doc, east)["a"][0] == pytest.approx(12300) and item(doc, west)["a"][0] == 0
    doc.post("/save", {"path": str(tmp_path / "plan.fcad")})
    again = engine.open_doc(tmp_path / "plan.fcad")
    assert [round(p["value"]) for p in plan(again)["dims"][0]["parts"]] == [12000]


def test_a_locked_dimension_takes_the_other_wall_along_or_refuses(doc):
    south, east, north, west = ring(doc)
    one = add(doc, kind="wall", start=[4000, 0], end=[4000, 8000], thickness=100, height=3000)
    two = add(doc, kind="wall", start=[5600, 0], end=[5600, 8000], thickness=100, height=3000)
    n = doc.post("/building/plan/dims", {"storey": "L0", "refs": [face(one, -1), face(two, 1)], "at": [0, 4000], "locked": True})["result"]
    assert plan(doc)["dims"][0]["locked"] and round(plan(doc)["dims"][0]["parts"][0]["value"]) == 1500
    said = doc.post("/building/plan/drag", {"id": one, "by": [700, 0]})
    assert item(doc, two)["a"][0] == pytest.approx(6300) and "1500 mm is locked" in said["notes"][0]
    doc.undo()
    doc.post("/building/move", {"elements": [two], "dx": -300, "dy": 0})
    assert item(doc, one)["a"][0] == pytest.approx(3700)
    m = doc.post("/building/plan/dims", {"storey": "L0", "refs": [face(west, -1), face(one, 1)], "at": [0, 3000], "locked": True})["result"]
    k = doc.post("/building/plan/dims", {"storey": "L0", "refs": [face(two, -1), face(east, 1)], "at": [0, 3000], "locked": True})["result"]
    before = [item(doc, i)["a"] for i in (one, two, east, west)]
    doc.post("/building/plan/dims/%s/size" % n["id"], {"value": 2000})
    after = [item(doc, i)["a"][0] for i in (one, two, east, west)]
    assert after[1] - after[0] == pytest.approx(2100) and after[2] - after[1] == pytest.approx(before[2][0] - before[1][0]) and after[0] - after[3] == pytest.approx(before[0][0] - before[3][0])
    doc.patch("/building/plan/dims/%s" % n["id"], {"locked": False})
    doc.delete("/building/plan/dims/%s" % m["id"])
    doc.delete("/building/plan/dims/%s" % k["id"])
    doc.post("/building/plan/drag", {"id": two, "by": [500, 0]})
    assert item(doc, two)["a"][0] == pytest.approx(after[1] + 500) and item(doc, one)["a"][0] == pytest.approx(after[0])


def test_a_length_that_contradicts_the_locked_ones_is_refused_and_nothing_moves(doc, engine):
    south, east, north, west = ring(doc)
    one = add(doc, kind="wall", start=[4000, 0], end=[4000, 8000], thickness=100, height=3000)
    ids = [doc.post("/building/plan/dims", {"storey": "L0", "refs": [face(a, -1), face(b, 1)], "at": [0, 4000], "locked": True})["result"]["id"] for a, b in ((west, one), (one, east))]
    whole = {"storey": "L0", "refs": [face(west, -1), face(east, 1)], "at": [0, 5000], "locked": True}
    doc.post("/building/plan/dims", whole)
    assert engine.status_of("POST", doc.url("/building/plan/dims/%s/size" % ids[0]), json={"value": 5000}) == 400
    assert item(doc, one)["a"][0] == pytest.approx(4000)


def test_a_corner_grip_takes_both_walls_and_a_wall_that_ends_on_them(doc):
    south, east, north, west = ring(doc)
    tee = add(doc, kind="wall", start=[5000, 0], end=[5000, 4000], thickness=100, height=3000)
    doc.post("/building/plan/drag", {"id": south, "grip": "end", "to": [10000, -2000]})
    assert item(doc, south)["b"] == [10000, -2000] and item(doc, east)["a"] == [10000, -2000]
    assert item(doc, tee)["a"] == [pytest.approx(5000), pytest.approx(-1000)]


def test_a_door_is_dragged_along_its_wall_into_another_one_and_by_its_jamb(doc):
    south, east, *_ = ring(doc)
    door = add(doc, kind="door", host=south, at=3000, width=900, height=2100)
    doc.post("/building/plan/drag", {"id": door, "to": [5000, 200]})
    assert item(doc, door)["a"][0] == pytest.approx(4550)
    doc.post("/building/plan/drag", {"id": door, "grip": "right", "to": [5700, 0]})
    assert item(doc, door)["width"] == pytest.approx(1150)
    doc.post("/building/plan/drag", {"id": door, "to": [9900, 4000]})
    assert item(doc, door)["host"] == east


def test_walls_drawn_along_a_face_close_their_corners(doc):
    pts = [[0, 0], [6000, 0], [6000, 4000], [0, 4000]]
    made = []
    for i in range(4):
        made.append(doc.post("/building/plan/wall", {"storey": "L0", "thickness": 200, "start": pts[i], "end": pts[(i + 1) % 4], "line": "left", "prev": made[-1] if made else None, "first": made[0] if i == 3 else None})["result"]["id"])
    doc.post("/building/spaces", {"storey": "L0"})
    room = next(p for p in plan(doc)["picks"] if p["kind"] == "space")
    assert room["area"] == pytest.approx(24.0, abs=1e-3)


@pytest.mark.parametrize("line, inside", (("inner", 6.0 * 4.0), ("outer", 5.6 * 3.6), ("centre", 5.8 * 3.8)))
def test_a_rectangle_makes_four_walls_and_the_room_from_the_faces_asked_for(doc, line, inside):
    got = doc.command("bwallbox", a=[6000, 4000], b=[0, 0], line=line, thickness=200, room="Office")
    room = next(p for p in plan(doc)["picks"] if p["kind"] == "space")
    assert room["area"] == pytest.approx(inside, abs=1e-3) and room["name"] == "Office" and got
    doc.undo()
    assert plan(doc)["picks"] == []


def test_four_flips_bring_a_door_back(doc):
    south = ring(doc)[0]
    door = add(doc, kind="door", host=south, at=3000, width=900, height=2100)
    seen = []
    for _ in range(4):
        d = item(doc, door)
        seen.append((d.get("swing"), d.get("side") or "left"))
        doc.command("bflip", ids=[door])
    d = item(doc, door)
    assert len(set(seen)) == 4 and (d.get("swing"), d.get("side") or "left") == seen[0]


def test_an_agent_dimensions_types_a_length_and_locks_it(doc):
    south, east, north, west = ring(doc)
    doc.command("bplandim", points=[[150, 3000], [9850, 3000]], at=[0, 5000])
    d = plan(doc)["dims"][0]
    assert round(d["parts"][0]["value"]) == 9700
    doc.command("bdimlock", id=d["id"])
    doc.command("bdimsize", id=d["id"], value=5000)
    got = plan(doc)["dims"][0]
    assert got["locked"] and round(got["parts"][0]["value"]) == 5000 and item(doc, east)["a"][0] == pytest.approx(5300)
    doc.command("bdimdrop", id=d["id"])
    assert plan(doc)["dims"] == []


def test_dimensions_keep_their_walls_when_a_wall_is_turned(doc):
    south, east, north, west = ring(doc)
    doc.post("/building/plan/dims", {"storey": "L0", "refs": [face(west, 1), face(east, 1)], "at": [0, 5000]})
    doc.post("/building/plan/flip", {"ids": [east]})
    assert round(plan(doc)["dims"][0]["parts"][0]["value"]) == 9700
