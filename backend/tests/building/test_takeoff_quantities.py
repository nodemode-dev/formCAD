import math

import pytest

from tests.building.test_elements import add
from tests.building.test_review_takeoff import box, sheet
from tests.support.engine import Refused

FT, SQ = 0.3048, [[60, 60], [160, 60], [160, 160], [60, 160]]


@pytest.fixture()
def plan(doc, tmp_path):
    return doc.post("/review/sets", {"path": sheet(tmp_path / "plan.pdf", box(60, 60, 340, 220))})["result"]["id"]


def scale(doc, sid, **how):
    return doc.post("/review/takeoff/scale", {"set": sid, "pages": [1], **(how or {"scale": 100})})["result"]


def measure(doc, sid, kind="area", pts=SQ, **more):
    return doc.post("/review/takeoff/items", {"set": sid, "page": 1, "kind": kind, "pts": pts, "name": more.pop("name", "Thing %s" % len(items(doc))), **more})["result"]["id"]


def items(doc):
    return {r["id"]: r for r in doc.get("/review")["takeoff"]["items"]}


def square(x, y, a):
    return [[x, y], [x + a, y], [x + a, y + a], [x, y + a]]


def test_cut_outs_that_overlap_or_leave_the_area_are_taken_off_once(doc, plan):
    scale(doc, plan)
    both = measure(doc, plan, holes=[square(70, 70, 20), square(80, 80, 20)])
    over = measure(doc, plan, holes=[square(150, 150, 20)])
    plain = measure(doc, plan, holes=[square(70, 70, 20), square(100, 100, 10)])
    bow = measure(doc, plan, pts=[[60, 60], [160, 160], [160, 60], [60, 160]])
    got = items(doc)
    assert got[both]["quantity"] == pytest.approx(100 - (4 + 4 - 1), abs=1e-6)
    assert got[over]["quantity"] == pytest.approx(100 - 1, abs=1e-6)
    assert got[plain]["quantity"] == pytest.approx(100 - 5, abs=1e-6)
    assert got[bow]["quantity"] == pytest.approx(2 * (10 * 5 / 2), abs=1e-6)
    assert [got[i]["issue"] for i in (both, over, plain, bow)] == [["holes"], ["holes"], [], ["crossed"]]


def test_a_stretched_print_is_measured_with_a_scale_each_way(doc, plan):
    scale(doc, plan, points=[[60, 60], [160, 60]], distance="10m", axis="x")
    scale(doc, plan, points=[[60, 60], [60, 160]], distance=12000, axis="y")
    area = measure(doc, plan)
    slant = measure(doc, plan, "length", [[60, 60], [160, 160]])
    got = items(doc)
    assert got[area]["quantity"] == pytest.approx(10 * 12, abs=1e-6)
    assert got[slant]["quantity"] == pytest.approx(math.hypot(10, 12), abs=1e-6)
    doc.post("/review/sets/%s/pages/1/calibrate" % plan, {"scale": 100})
    assert items(doc)[area]["quantity"] == pytest.approx(100, abs=1e-6)


def test_a_measurement_without_a_scale_or_across_two_scales_says_so(doc, plan):
    lost = measure(doc, plan, unit_cost=10)
    t = doc.get("/review")["takeoff"]
    assert t["uncounted"] == 1 and t["items"][0]["quantity"] is None and t["items"][0]["issue"] == ["scale"]
    scale(doc, plan)
    doc.post("/review/sets/%s/pages/1/scale-region" % plan, {"box": [[100, 100], [300, 280]], "scale": 20})
    inside = measure(doc, plan, pts=square(110, 110, 50))
    got = items(doc)
    assert got[lost]["issue"] == ["region"] and got[lost]["quantity"] == pytest.approx(100)
    assert got[inside]["issue"] == [] and got[inside]["quantity"] == pytest.approx(1.0)


def test_walls_drops_and_roofs_follow_hand_formulas(doc, plan):
    scale(doc, plan)
    run = [[60, 60], [160, 60], [160, 110]]
    wall = measure(doc, plan, "length", run, gives="area", depth="2.7m", sides=2, openings=[{"w": 900, "h": 2100, "n": 2}, {"w": 1200, "h": "1.2m"}])
    footing = measure(doc, plan, "length", run, gives="volume", depth=300, width=600)
    pipe = measure(doc, plan, "length", run, drop=2800, drops=3)
    roof = measure(doc, plan, slope="4:12")
    steep = measure(doc, plan, slope="30°")
    got = items(doc)
    assert got[wall]["quantity"] == pytest.approx(2 * (15 * 2.7 - 2 * 0.9 * 2.1 - 1.2 * 1.2), abs=1e-6)
    assert got[footing]["quantity"] == pytest.approx(15 * 0.3 * 0.6, abs=1e-6)
    assert got[pipe]["quantity"] == pytest.approx(15 + 3 * 2.8, abs=1e-6)
    assert got[roof]["quantity"] == pytest.approx(100 * math.sqrt(1 + (4 / 12) ** 2), abs=1e-6)
    assert got[steep]["quantity"] == pytest.approx(100 / math.cos(math.radians(30)), abs=1e-6)
    bare = measure(doc, plan, "length", run, gives="area")
    assert items(doc)[bare]["quantity"] is None and items(doc)[bare]["issue"] == ["height"]


def test_repeats_waste_and_packs_give_what_is_bought(doc, plan):
    scale(doc, plan)
    tiles = measure(doc, plan, times=3, waste=10, pack=1.44, unit_cost=20, labour=5,
                    formulas=[{"name": "Adhesive", "expr": "a*4", "unit": "kg", "unit_cost": 0.5, "labour": 0, "pack": 25}, {"name": "Trim", "expr": "p", "unit": "m", "unit_cost": 2}])
    r = items(doc)[tiles]
    boxes = math.ceil(330 / 1.44)
    assert r["quantity"] == pytest.approx(300) and r["order"] == pytest.approx(boxes * 1.44)
    assert r["material"] == pytest.approx(round(boxes * 1.44 * 20, 2)) and r["labour_cost"] == pytest.approx(330 * 5)
    assert [m["quantity"] for m in r["materials"]] == [1200, 120]
    assert r["line_total"] == pytest.approx(round(boxes * 1.44 * 20, 2) + 1650 + 600 + 240)


def test_a_formula_that_divides_by_nothing_does_not_lock_the_takeoff(doc, plan):
    scale(doc, plan)
    bad = measure(doc, plan, formulas=[{"name": "Lifts", "expr": "q/d", "unit": "each"}, {"name": "Film", "expr": "a", "unit": "m2"}])
    r = items(doc)[bad]
    assert r["issue"] == ["formula"] and r["materials"][0]["note"] and r["materials"][1]["quantity"] == 100


def test_feet_change_the_numbers_and_never_the_money(doc, plan):
    scale(doc, plan)
    area = measure(doc, plan, unit_cost=37.5, labour=4.2, waste=5)
    slab = measure(doc, plan, depth=150, unit_cost=180)
    line = measure(doc, plan, "length", [[60, 60], [160, 60]], unit_cost=3)
    before = doc.get("/review")["takeoff"]["total"]
    doc.put("/review/takeoff/units", {"units": "imperial", "currency": "gbp"})
    t, got = doc.get("/review")["takeoff"], items(doc)
    assert (t["total"], t["currency"]) == (before, "GBP")
    assert (got[area]["quantity"], got[area]["unit"]) == (pytest.approx(100 / FT ** 2), "ft2")
    assert (got[slab]["quantity"], got[slab]["unit"]) == (pytest.approx(15 / (3 * FT) ** 3), "yd3")
    assert (got[line]["quantity"], got[line]["unit"]) == (pytest.approx(10 / FT), "ft")
    doc.patch("/review/takeoff/items/%s" % area, {"unit": "m2"})
    assert items(doc)[area]["unit_cost"] == pytest.approx(37.5) and doc.get("/review")["takeoff"]["total"] == before


def test_a_remembered_price_fits_the_unit_it_is_used_in(doc, plan):
    scale(doc, plan)
    measure(doc, plan, name="Remembered render", unit_cost=20)
    again = measure(doc, plan, name="Remembered render", unit="ft2")
    assert items(doc)[again]["unit_cost"] == pytest.approx(20 * FT ** 2)


def test_every_summary_adds_up_to_the_total(doc, plan):
    scale(doc, plan)
    for i in range(7):
        measure(doc, plan, "length", [[60, 60], [160 + i, 60]], name="Run %d" % (i % 3), unit_cost=0.0125 * (i + 1), labour=0.0125, trade=("Plumbing", "plumbing", "")[i % 3], storey="L%d" % (i % 2), assembly="A" if i % 2 else "")
    total = doc.get("/review")["takeoff"]["total"]
    for by in ("trade", "storey", "zone", "assembly", "name", "sheet"):
        s = doc.get("/review/takeoff/summary", by=by)
        assert s["total"] == total == round(sum(g["material"] + g["labour"] for g in s["groups"]), 2)
        assert all(g["total"] == round(sum(n["total"] for n in g["lines"]), 2) for g in s["groups"])
    assert round(sum(g["total"] for g in s["order"]), 2) == total
    b = doc.get("/review/takeoff/bid", overhead=7.3, profit=3.1, tax=19)
    assert b["direct"] == total and b["total"] == round(b["direct"] + b["overhead"] + b["profit"] + b["tax"], 2)


def test_items_are_copied_to_another_sheet_and_changed_together(doc, plan, tmp_path):
    scale(doc, plan)
    upper = doc.post("/review/sets", {"path": sheet(tmp_path / "upper.pdf", box(60, 60, 340, 220))})["result"]["id"]
    room = measure(doc, plan, name="Room", holes=[square(70, 70, 10)])
    made = doc.post("/review/takeoff/copy", {"ids": [room], "to": [{"set": upper, "page": 1}], "values": {"storey": "Upper"}})["result"]
    assert made["unscaled"] and items(doc)[made["items"][0]]["quantity"] is None
    doc.post("/review/takeoff/scale", {"set": upper, "pages": [1], "scale": 50})
    r = items(doc)[made["items"][0]]
    assert (r["quantity"], r["storey"]) == (pytest.approx(99 / 4), "Upper")
    doc.patch("/review/takeoff/items", {"ids": [room, r["id"]], "values": {"trade": "Floors", "colour": "3", "pattern": "lines"}})
    assert {(x["trade"], x["colour"], x["pattern"]) for x in items(doc).values()} == {("Floors", "3", "lines")}
    doc.undo()
    assert {x["trade"] for x in items(doc).values()} == {None}


def test_the_building_gives_net_quantities_by_storey_and_keeps_its_prices(doc):
    doc.post("/building/storeys", {"name": "Upper", "elevation": 3000, "height": 3000})
    wall = add(doc, kind="wall", start=[0, 0], end=[6000, 0], thickness=200, height=3000)
    add(doc, kind="door", host=wall, at=2000, width=900, height=2100)
    add(doc, kind="beam", start=[0, 0], end=[4000, 0], z=3000, z2=6000)
    add(doc, kind="railing", path=[[0, 0], [3000, 0], [3000, 4000]])
    add(doc, kind="roof", outline=[[0, 0], [10000, 0], [10000, 8000], [0, 8000]], roof="gable", slope=30, thickness=200, offset=3000)
    doc.post("/review/takeoff/model")
    got = {r["name"].split()[0]: r for r in items(doc).values()}
    assert got["Walls"]["quantity"] == pytest.approx(6 * 3 - 0.9 * 2.1, abs=1e-3)
    assert got["Beams"]["quantity"] == pytest.approx(5.0, abs=1e-6)
    assert got["Railings"]["quantity"] == pytest.approx(7.0, abs=1e-6)
    assert got["Roofs"]["quantity"] == pytest.approx(80 / math.cos(math.radians(30)), rel=1e-3)
    assert got["Walls"]["storey"] == "Level 0"
    doc.patch("/review/takeoff/items/%s" % got["Walls"]["id"], {"unit_cost": 55, "trade": "Masonry"})
    doc.post("/review/takeoff/model")
    again = next(r for r in items(doc).values() if r["name"].startswith("Walls"))
    assert (again["unit_cost"], again["trade"]) == (55, "Masonry")


def test_a_wall_measured_on_the_drawing_is_compared_with_the_building(doc, plan):
    scale(doc, plan)
    add(doc, kind="wall", start=[0, 0], end=[10000, 0], thickness=200, height=3000)
    doc.post("/review/takeoff/model")
    name = next(iter(items(doc).values()))["name"]
    measure(doc, plan, "length", [[60, 60], [159, 60]], name="Block wall", gives="area", depth=3000, match=name)
    row = doc.get("/review/takeoff/compare")["rows"][0]
    assert (row["model"], row["measured"], row["ok"]) == (pytest.approx(30.0), pytest.approx(29.7), True)
    assert row["percent"] == pytest.approx(-1.0, abs=0.01)


def test_wrong_input_is_refused_in_words(doc, plan):
    for bad in ({"slope": "steep"}, {"depth": "3 cubits"}, {"times": -1}, {"unit": "furlong"}, {"pattern": "stars"}, {"gives": "count"}):
        with pytest.raises(Refused) as err:
            measure(doc, plan, **bad)
        assert err.value.status == 400


def test_a_new_issue_changes_the_repeated_amount_and_the_summary(doc, tmp_path):
    shell = box(60, 60, 340, 220) + box(300, 235, 410, 287) + [(200 + 6 * i, 70 + 9 * j, 204 + 6 * i, 72 + 9 * j) for i in range(20) for j in range(3)]
    sets = [doc.post("/review/sets", {"path": sheet(tmp_path / ("%s.pdf" % n), shell + [(x, 60, x, 220)])})["result"]["id"] for n, x in (("old", 160), ("new", 170))]
    for sid in sets:
        scale(doc, sid)
    measure(doc, sets[0], name="Slab", pts=[[60, 60], [160, 60], [160, 220], [60, 220]], depth=100, times=3, unit_cost=100, trade="Concrete", storey="Typical")
    row = doc.post("/review/takeoff/revision", {"a_set": sets[0], "a_page": 1, "b_set": sets[1], "b_page": 1, "align": "none"})["rows"][0]
    was, now = 10 * 16 * 0.1 * 3, 11 * 16 * 0.1 * 3
    assert (row["a"], row["b"]) == (pytest.approx(was, abs=0.05), pytest.approx(now, abs=0.1))
    doc.post("/review/takeoff/revision/carry", {"a_set": sets[0], "b_set": sets[1], "pairs": [{"a_page": 1, "b_page": 1}], "align": "none"})
    s = doc.get("/review/takeoff/summary", by="storey")
    assert s["superseded"] == 1 and [g["name"] for g in s["groups"]] == ["Typical"]
    assert s["total"] == pytest.approx(now * 100, abs=10)
