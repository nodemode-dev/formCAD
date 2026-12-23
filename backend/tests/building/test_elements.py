import csv
import math

import pytest

BOX = [[0, 0], [10000, 0], [10000, 8000], [0, 8000]]


def add(doc, **what):
    return doc.post("/building/elements", what)["result"]["id"]


def cubic(doc, ident):
    return doc.post("/bim/models/B/props", {"ids": [ident]})["elements"][0]["qtos"]["FormCAD_Volume"]["Volume_m3"]


def ring(doc, corners=BOX, **more):
    return [add(doc, kind="wall", start=a, end=b, **{"height": 3000, "thickness": 300, **more}) for a, b in zip(corners, corners[1:] + corners[:1])]


def rooms(doc):
    return {e["id"]: e for e in doc.get("/building")["elements"] if e["kind"] == "space"}


@pytest.mark.parametrize("roof, slope", [("flat", 30), ("single", 15), ("hip", 30), ("gable", 45)])
def test_a_roof_holds_its_plan_area_over_the_cosine_of_its_slope(doc, roof, slope):
    got = cubic(doc, add(doc, kind="roof", outline=BOX, roof=roof, slope=slope, thickness=200))
    assert got == pytest.approx(80.0 * 0.2 / (1.0 if roof == "flat" else math.cos(math.radians(slope))), rel=1e-4)


@pytest.mark.parametrize("profile, area, near", [
    ({"kind": "rect", "w": 300, "d": 500}, 0.15, 1e-6),
    ({"kind": "circle", "w": 400}, math.pi * 0.04, 0.01),
    ({"kind": "rect", "w": 300, "d": 300, "t": 10}, 0.3 ** 2 - 0.28 ** 2, 1e-4),
    ({"kind": "i", "w": 200, "d": 400, "tw": 10, "tf": 20}, 2 * 0.2 * 0.02 + 0.36 * 0.01, 1e-4),
])
def test_a_column_holds_the_area_of_its_profile_times_its_height(doc, profile, area, near):
    assert cubic(doc, add(doc, kind="column", at=[3000, 3000], height=3000, profile=profile)) == pytest.approx(area * 3.0, rel=near)


def test_a_sloping_beam_is_as_long_as_its_axis(doc):
    level = add(doc, kind="beam", start=[0, 0], end=[4000, 0], z=3000, profile={"kind": "rect", "w": 200, "d": 400})
    sloping = add(doc, kind="beam", start=[0, 5000], end=[4000, 5000], z=3000, z2=6000, profile={"kind": "rect", "w": 200, "d": 400})
    assert cubic(doc, level) == pytest.approx(0.08 * 4.0, rel=1e-4)
    assert cubic(doc, sloping) == pytest.approx(0.08 * 5.0, rel=1e-3)


def test_openings_take_their_own_shape_out_of_a_wall_and_shared_space_only_once(doc):
    wall = add(doc, kind="wall", start=[0, 0], end=[8000, 0], thickness=200, height=3000)
    add(doc, kind="opening", host=wall, at=1500, width=1000, height=1000, sill=500)
    assert cubic(doc, wall) == pytest.approx((24.0 - 1.0) * 0.2, abs=1e-4)
    add(doc, kind="opening", host=wall, at=2000, width=1000, height=1000, sill=500)
    assert cubic(doc, wall) == pytest.approx((24.0 - 1.5) * 0.2, abs=1e-4)
    add(doc, kind="opening", host=wall, at=5000, width=1000, height=1000, sill=500, form="round")
    assert cubic(doc, wall) == pytest.approx((24.0 - 1.5 - math.pi / 4.0) * 0.2, abs=2e-3)


def test_a_stair_well_leaves_the_slab_and_comes_back_with_undo(doc):
    slab = add(doc, kind="slab", outline=BOX, thickness=250)
    add(doc, kind="opening", host=slab, outline=[[1000, 1000], [4000, 1000], [4000, 2200], [1000, 2200]])
    assert cubic(doc, slab) == pytest.approx((80.0 - 3.6) * 0.25, abs=1e-4)
    doc.undo()
    assert cubic(doc, slab) == pytest.approx(20.0, abs=1e-4)


def test_a_gable_wall_grows_up_to_the_roof_it_is_attached_to(doc):
    roof = add(doc, kind="roof", outline=[[-1000, 0], [9000, 0], [9000, 12000], [-1000, 12000]], roof="gable", slope=30, thickness=200, offset=3000)
    wall = add(doc, kind="wall", start=[0, 6000], end=[8000, 6000], thickness=200, height=3000)
    before = cubic(doc, wall)
    doc.post("/building/attach", {"elements": [wall], "target": roof, "end": "top"})
    raised = cubic(doc, wall)
    doc.post("/building/attach", {"elements": [wall], "detach": True})
    assert before == cubic(doc, wall) == pytest.approx(4.8, abs=1e-4)
    slope = math.tan(math.radians(30))
    triangle, strip = 8.0 * 4.0 * slope / 2.0, 8.0 * 1.0 * slope
    assert raised == pytest.approx((24.0 + triangle + strip) * 0.2, rel=0.02)


def test_a_wall_bound_to_the_next_storey_follows_its_level(doc):
    upper = doc.post("/building/storeys", {"name": "Upper", "elevation": 3000, "height": 3000})["result"]["id"]
    wall = add(doc, kind="wall", start=[0, 0], end=[5000, 0], thickness=200, top={"storey": upper, "offset": -200})
    assert cubic(doc, wall) == pytest.approx(5.0 * 0.2 * 2.8, abs=1e-4)
    doc.patch("/building/storeys/%s" % upper, {"elevation": 3600})
    assert cubic(doc, wall) == pytest.approx(5.0 * 0.2 * 3.4, abs=1e-4)


def test_a_storey_put_in_between_lifts_the_ones_above(doc):
    for name, level in (("One", 3000), ("Two", 6000)):
        doc.post("/building/storeys", {"name": name, "elevation": level, "height": 3000})
    doc.post("/building/storeys/insert", {"ref": "L1", "where": "below", "height": 2500, "name": "Mezzanine"})
    levels = {s["name"]: s["elevation"] for s in doc.get("/building")["storeys"]}
    assert levels == {"Level 0": 0.0, "Mezzanine": 3000.0, "One": 5500.0, "Two": 8500.0}


def test_a_room_measures_what_lies_between_its_walls(doc):
    ring(doc, [[0, 0], [10000, 0], [10000, 4000], [6000, 4000], [6000, 8000], [0, 8000]])
    doc.post("/building/spaces", {"storey": "L0"})
    (room,) = rooms(doc).values()
    area = 9.7 * 3.7 + 5.7 * 4.0
    cells = dict(zip([c["key"] for c in doc.get("/building/schedules/space")["columns"]], doc.get("/building/schedules/space")["rows"][0]["cells"]))
    assert room["area_m2"] == pytest.approx(area, abs=0.01)
    assert cells["perimeter_m"] == pytest.approx(2 * (9.7 + 7.7), abs=0.01)
    assert cells["volume_m3"] == pytest.approx(area * cells["height"] / 1000.0, abs=0.05)


def test_a_zone_adds_up_its_rooms_and_forgets_a_deleted_one(doc):
    ring(doc)
    inner = add(doc, kind="wall", start=[4000, 0], end=[4000, 8000], thickness=100, height=3000)
    doc.post("/building/spaces", {"storey": "L0"})
    both = sorted(rooms(doc), key=lambda i: rooms(doc)[i]["area_m2"])
    small, large = (4.0 - 0.15 - 0.05) * 7.7, (6.0 - 0.15 - 0.05) * 7.7
    doc.post("/building/zones", {"name": "Tenant", "kind": "rental", "spaces": both})
    assert doc.get("/building/zones")["zones"][0]["area_m2"] == pytest.approx(small + large, abs=0.02)
    doc.post("/building/elements/delete", {"ids": [both[0]]})
    zone = doc.get("/building/zones")["zones"][0]
    assert zone["rooms"] == 1 and zone["area_m2"] == pytest.approx(large, abs=0.02)
    assert inner in {e["id"] for e in doc.get("/building")["elements"]}


def test_a_width_typed_in_the_door_schedule_changes_the_wall_and_the_exported_table(doc, tmp_path):
    wall = add(doc, kind="wall", start=[0, 0], end=[6000, 0], thickness=200, height=3000)
    door = add(doc, kind="door", host=wall, at=2000, width=900, height=2100)
    doc.patch("/building/schedules/door", {"id": door, "key": "width", "value": 1200})
    assert cubic(doc, wall) == pytest.approx((18.0 - 1.2 * 2.1) * 0.2, abs=1e-4)
    path = tmp_path / "doors.csv"
    doc.post("/building/schedules/door/export", {"path": str(path)})
    rows = list(csv.DictReader(path.read_text(encoding="utf-8-sig").splitlines()))
    assert len(rows) == 1 and rows[0]["Mark"] == door and float(rows[0]["Width"]) == 1200.0


def test_a_type_in_use_is_replaced_not_lost(doc):
    thin, thick = (doc.post("/building/types", {"kind": "wall", "name": name, "layers": [{"material": "Concrete", "thickness": t}]})["result"]["id"] for name, t in (("Thin", 100), ("Thick", 300)))
    wall = add(doc, kind="wall", start=[0, 0], end=[4000, 0], height=2500, type=thin)
    assert cubic(doc, wall) == pytest.approx(1.0, abs=1e-4)
    doc.engine.delete(doc.url("/building/types/%s?into=%s" % (thin, thick)))
    assert cubic(doc, wall) == pytest.approx(3.0, abs=1e-4)


def test_moved_and_copied_walls_keep_their_doors(doc):
    wall = add(doc, kind="wall", start=[0, 0], end=[6000, 0], thickness=200, height=3000)
    add(doc, kind="door", host=wall, at=2000, width=900, height=2100)
    doc.post("/building/move", {"elements": [wall], "dx": 0, "dy": 5000, "copy": True})
    kinds = sorted(e["kind"] for e in doc.get("/building")["elements"])
    walls = [e["id"] for e in doc.get("/building")["elements"] if e["kind"] == "wall"]
    assert kinds == ["door", "door", "wall", "wall"]
    assert [cubic(doc, w) for w in walls] == pytest.approx([(18.0 - 1.89) * 0.2] * 2, abs=1e-4)


def test_a_mass_becomes_storeys_with_the_programme_and_its_shared_areas(doc):
    made = doc.post("/building/mass", {"programme": [{"name": "Office", "area": 600}], "storeys": 3, "ratio": 1.5})["result"]
    mass = made["id"] if isinstance(made, dict) and "id" in made else [e["id"] for e in doc.get("/building")["elements"] if e["kind"] == "mass"][0]
    doc.post("/building/mass/%s/convert" % mass, {"wall_thickness": 300, "slab_thickness": 200, "roof": "flat"})
    slabs = [cubic(doc, e["id"]) / 0.2 for e in doc.get("/building")["elements"] if e["kind"] == "slab"]
    shared = 0.15
    assert len(slabs) == 3 and slabs == pytest.approx([600.0 * (1.0 + shared) / 3.0] * 3, rel=0.02)


def test_a_plan_on_paper_has_the_scale_it_names(doc, tmp_path):
    from tests.support.dxf import Dxf

    ring(doc)
    view = doc.post("/sheets/views", {"type": "plan", "storey": "L0", "scale": 50})["result"]["id"]
    sheet = doc.post("/sheets/layout", {"views": [view], "paper": "A1"})["result"][0]["id"]
    (path,) = doc.post("/sheets/publish", {"format": "dxf", "path": str(tmp_path / "out"), "sheets": [sheet]})["files"]
    cut = [p.points(10) for p in Dxf.read(path).entities("LWPOLYLINE") if p.layer == "A-CUT"]
    xs, ys = [q[0] for p in cut for q in p], [q[1] for p in cut for q in p]
    assert (max(xs) - min(xs), max(ys) - min(ys)) == pytest.approx((10300 / 50, 8300 / 50), abs=0.01)
