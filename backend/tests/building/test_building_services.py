import math

import pytest

from tests.support.dxf import Dxf


def add(doc, **what):
    return doc.post("/building/elements", what)["result"]["id"]


def litres(doc, ident):
    return doc.post("/bim/models/B/props", {"ids": [ident]})["elements"][0]["qtos"]["FormCAD_Volume"]["Volume_m3"] * 1000.0


def ring(doc, corners, **more):
    return [add(doc, kind="wall", storey="L0", start=a, end=b, height=3000, **more) for a, b in zip(corners, corners[1:] + corners[:1])]


BOX = [[0, 0], [10000, 0], [10000, 8000], [0, 8000]]


def rooms(doc):
    return sorted(e["area_m2"] for e in doc.get("/building")["elements"] if e["kind"] == "space")


def test_walls_that_meet_share_no_volume_and_a_curved_wall_takes_a_door(doc):
    walls = ring(doc, BOX, thickness=300)
    inner = add(doc, kind="wall", storey="L0", start=[4000, 0], end=[4000, 8000], thickness=120, height=3000)
    assert sum(litres(doc, w) for w in walls) == pytest.approx((10.3 * 8.3 - 9.7 * 7.7) * 3000.0, abs=1.0)
    assert litres(doc, inner) == pytest.approx(0.12 * 7.7 * 3000.0, abs=1.0)
    bent = add(doc, kind="wall", storey="L0", start=[20000, 0], end=[26000, 0], bulge=1.0, thickness=200, height=3000)
    whole = litres(doc, bent)
    assert whole == pytest.approx(math.pi * 3.0 * 0.2 * 3000.0, rel=0.005)
    add(doc, kind="door", storey="L0", near=[23000, -2900], width=900, height=2100)
    assert whole - litres(doc, bent) == pytest.approx(0.9 * 2.1 * 0.2 * 1000.0, rel=0.03)


def test_overall_dimensions_of_a_plan_leave_out_doors_that_swing_outwards(doc, tmp_path):
    walls = ring(doc, BOX, thickness=300)
    for i, w in enumerate(walls):
        add(doc, kind="door", host=w, at=2000, side="right" if i % 2 else "left")
        add(doc, kind="door", host=w, at=6000, side="left" if i % 2 else "right")
    view = doc.post("/sheets/views", {"type": "plan", "storey": "L0"})["result"]["id"]
    sheet = doc.post("/sheets/layout", {"views": [view], "paper": "A1"})["result"][0]["id"]
    files = doc.post("/sheets/publish", {"format": "dxf", "path": str(tmp_path / "out"), "sheets": [sheet]})["files"]
    lengths = sorted(e.text(1) for e in Dxf.read(files[0]).entities("TEXT") if e.layer == "A-DIMS")
    assert lengths == ["10300", "8300"]


def test_a_copied_storey_brings_its_doors_windows_openings_bars_and_joints(doc):
    for name in ("One", "Two"):
        doc.post("/building/storeys", {"name": name, "height": 3000})
    walls = ring(doc, BOX, thickness=300)
    add(doc, kind="door", host=walls[0], at=2000)
    add(doc, kind="window", host=walls[0], at=6000)
    slab = add(doc, kind="slab", storey="L0", outline=BOX, thickness=200)
    add(doc, kind="opening", host=slab, outline=[[2000, 2000], [4000, 2000], [4000, 4000], [2000, 4000]])
    doc.post("/building/steel/mesh", {"slab": slab})
    column = add(doc, kind="column", at=[5000, 4000], profile="HEA200", height=3000)
    beam = add(doc, kind="beam", start=[5000, 4000], end=[9000, 4000], z=3000, profile="IPE300")
    doc.post("/building/steel/connections", {"type": "fin", "members": [column, beam]})

    def on(storey):
        return sorted(e["kind"] for e in doc.get("/building")["elements"] if e["storey"] == storey)

    alone = doc.post("/building/copy-to-storeys", {"elements": [walls[0]], "storeys": ["L1"]})["result"]
    assert len(alone["made"]) == 3 and on("L1") == ["door", "wall", "window"]
    doc.post("/building/copy-to-storeys", {"from": "L0", "storeys": ["L1", "L2"]})
    assert on("L1") == on("L2") == on("L0")
    assert doc.get("/building/steel/rebar/checks")["cover"] == []


def test_changing_a_type_changes_its_elements_but_not_a_value_set_on_one(doc):
    layers = [{"material": "Brick", "thickness": 100}, {"material": "Mineral wool", "thickness": 150, "function": "insulation"}, {"material": "Concrete", "thickness": 100, "function": "structure"}]
    kind = doc.post("/building/types", {"kind": "wall", "name": "Outer", "layers": layers})["result"]["id"]
    door = doc.post("/building/types", {"kind": "door", "name": "Way in", "width": 1000, "height": 2100})["result"]["id"]
    wall = add(doc, kind="wall", storey="L0", start=[0, 0], end=[10000, 0], height=3000, type=kind)
    one, other = (add(doc, kind="door", storey="L0", near=[x, 0], type=door) for x in (2000, 6000))
    doc.patch("/building/elements/" + other, {"width": 1500})
    full = litres(doc, wall)
    layers[1]["thickness"] = 250
    doc.patch("/building/types/" + kind, {"layers": layers})
    doc.patch("/building/types/" + door, {"width": 1200, "height": 2200})
    assert full == pytest.approx((30.0 - 2.1 - 3.15) * 350.0, abs=1.0)
    assert litres(doc, wall) == pytest.approx((30.0 - 1.2 * 2.2 - 1.5 * 2.2) * 450.0, abs=1.0)


def test_rooms_follow_a_moved_wall(doc):
    ring(doc, BOX, thickness=300)
    inner = add(doc, kind="wall", storey="L0", start=[5000, 0], end=[5000, 8000], thickness=120, height=3000)
    doc.post("/building/spaces", {"storey": "L0"})
    doc.patch("/building/elements/" + inner, {"start": [4000, 0], "end": [4000, 8000]})
    assert rooms(doc) == pytest.approx([(4.0 - 0.15 - 0.06) * 7.7, (6.0 - 0.15 - 0.06) * 7.7], abs=0.01)


def supply(doc, flows):
    system = doc.post("/systems/systems", {"name": "Air", "type": "supply"})["result"]["id"]
    doc.post("/systems/equipment", {"kind": "air handler", "system": system, "at": [0, 0, 2000], "size": [1000, 1000, 1000]})
    doc.post("/systems/runs", {"kind": "duct", "system": system, "path": [[0, 0, 2500], [12000, 0, 2500]], "d": 400})
    for i, q in enumerate(flows):
        x = 4000 * (i + 1)
        doc.post("/systems/equipment", {"kind": "terminal", "system": system, "at": [x, 3000, 2350], "flow": q})
        doc.post("/systems/runs", {"kind": "duct", "system": system, "path": [[x, 0, 2500], [x, 3000, 2500]], "d": 200})
    return system


def test_duct_flows_add_up_towards_the_fan_and_losses_follow_the_textbook(doc):
    system = supply(doc, [0.05, 0.1, 0.15])
    net = doc.get("/systems/network/" + system)
    main = sorted(s["flow"] for s in net["sections"] if s["length_m"] == 4.0)
    assert main == pytest.approx([0.15, 0.25, 0.3])
    assert net["problems"] == []

    first = next(s for s in net["sections"] if s["flow"] == pytest.approx(0.05))
    speed = 0.05 / (math.pi * 0.2**2 / 4.0)
    reynolds = speed * 0.2 / 1.516e-5
    f = 0.02
    for _ in range(50):
        f = (-2.0 * math.log10(0.00009 / 0.2 / 3.7 + 2.51 / (reynolds * math.sqrt(f)))) ** -2
    assert first["pa_per_m"] == pytest.approx(f / 0.2 * 1.204 * speed**2 / 2.0, rel=0.03)
    assert sum(x["pa"] for x in first["fittings"]) == pytest.approx(1.0 * 1.204 * speed**2 / 2.0, rel=0.01)


def test_a_routed_duct_goes_round_a_column_and_under_a_beam(doc):
    add(doc, kind="column", storey="L0", at=[5000, 0], height=3000, profile={"kind": "rect", "w": 600, "d": 600})
    add(doc, kind="beam", storey="L0", start=[7000, -3000], end=[7000, 3000], profile={"kind": "rect", "w": 300, "d": 500})
    system = doc.post("/systems/systems", {"name": "Air", "type": "supply"})["result"]["id"]
    straight = {"kind": "duct", "system": system, "d": 300, "path": [[0, 0, 2700], [10000, 0, 2700]]}
    run = doc.post("/systems/runs", straight)["result"]["id"]
    assert {c["a"] for c in doc.get("/systems/clashes")["structure"]} == {run}
    doc.delete("/systems/runs/" + run)
    got = doc.post("/systems/route", {"system": system, "kind": "duct", "d": 300, "from": [0, 0, 2700], "to": [10000, 0, 2700], "low": 2000, "high": 2700})["result"]
    assert got["path"][0] == [0, 0, 2700] and got["path"][-1] == [10000, 0, 2700]
    assert doc.get("/systems/clashes")["structure"] == []


def test_voltage_drop_and_phase_loads_match_a_sum_by_hand(doc):
    board = doc.post("/electrical/panels", {"name": "DB", "at": [0, 0, 0], "phases": 3})["result"]["id"]
    near, far = (doc.post("/electrical/devices", {"kind": "heater", "at": [x, 0, 0], "load": 2300, "pf": 1.0})["result"]["id"] for x in (10000, 20000))
    doc.post("/electrical/settings", {"slack": 0})
    doc.post("/electrical/circuits", {"panel": board, "devices": [near, far], "cable": {"size": 4}, "breaker": 25})
    motor = doc.post("/electrical/devices", {"kind": "motor", "at": [0, 5000, 0], "load": 6000, "pf": 0.8})["result"]["id"]
    doc.post("/electrical/circuits", {"panel": board, "devices": [motor]})
    report = doc.get("/electrical")["report"]
    heaters = next(c for c in report["circuits"] if c["devices"] == 2)
    assert heaters["amps"] == pytest.approx(20.0)
    assert heaters["drop_v"] == pytest.approx(2 * 20 * 23.7 / 4 * 0.010 + 2 * 10 * 23.7 / 4 * 0.010, abs=0.01)
    assert sorted(report["panels"][0][k] for k in ("a_w", "b_w", "c_w")) == pytest.approx([2000, 2000, 6600])


def test_heat_a_heated_room_gives_its_cold_neighbour_arrives_there(doc):
    ring(doc, BOX, thickness=200, external=True)
    add(doc, kind="wall", storey="L0", start=[5000, 0], end=[5000, 8000], thickness=200, height=3000)
    doc.post("/building/spaces", {"storey": "L0"})
    zones = doc.get("/perform")["zones"]
    cold = doc.post("/perform/systems", {"type": "none", "zones": [zones[0]["id"]]})["result"]["id"]
    assert cold
    got = {z["id"]: z for z in doc.post("/perform/heat", {"outside": -5})["zones"]}
    a, b = got[zones[0]["id"]], got[zones[1]["id"]]
    assert a["heat_w"] == pytest.approx(0.0, abs=0.2) and b["temperature"] == 20
    assert -5 < a["temperature"] < 20
    u = 1.0 / (0.26 + 0.2 / 1.95)
    assert b["to_neighbours_w"] == pytest.approx(u * 7.8 * 3.0 * (20 - a["temperature"]), rel=0.01)
    assert a["to_neighbours_w"] == pytest.approx(-b["to_neighbours_w"], abs=0.2)
