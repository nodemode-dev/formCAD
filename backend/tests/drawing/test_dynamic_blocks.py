import pytest

from tests.support import geometry

near = geometry.close


@pytest.fixture
def mm(engine):
    return engine.new_doc(template="drawing-mm-a3")


def inside(doc, block):
    from app.doc.service import service

    return {e.kind: e.handle for e in service.get(doc.id).drawing.entities("block:" + block)}


@pytest.fixture
def desk(mm):
    """A desk of 100 by 40 with a lamp and a mark; its values are length, swivel, side, look, seats and named sizes."""
    mm.type("RECTANG", "0,0", "100,40")
    mm.type("CIRCLE", "50,20", "5")
    mm.type("LINE", "60,10", "80,10", "")
    mm.command("block", name="DESK", handles=[e["handle"] for e in mm.entities() if e["kind"] in ("lwpolyline", "circle", "line")], base=[0, 0])
    for e in mm.entities("insert"):
        mm.command("erase", handles=[e["handle"]])
    h = inside(mm, "DESK")
    data = {
        "parameters": [
            {"type": "linear", "name": "Length", "base": [0, 0], "end": [100, 0], "min": 60, "max": 200, "increment": 10},
            {"type": "flip", "name": "Side", "base": [50, 0], "axis": [0, 1]},
            {"type": "visibility", "name": "Look", "base": [10, 45], "states": [{"name": "Lamp", "members": [h["circle"], h["lwpolyline"]]}, {"name": "Plain", "members": [h["lwpolyline"]]}]},
            {"type": "lookup", "name": "Size", "base": [30, 45], "rows": [{"label": "Small", "values": {"Length": 80}}, {"label": "Large", "values": {"Length": 160}}]},
            {"type": "rotation", "name": "Swivel", "base": [50, 20], "radius": 12},
        ],
        "actions": [
            {"type": "stretch", "param": "Length", "frame": [90, -5, 110, 45], "members": [h["lwpolyline"]]},
            {"type": "rotate", "param": "Swivel", "base": [50, 20], "members": [h["line"]]},
            {"type": "flip", "param": "Side", "base": [50, 0]},
        ],
    }
    state = mm.command("dynblock.define", name="DESK", data=data)
    assert not state.get("error"), state
    mm.type("-INSERT", "DESK", "1000,0", "1", "1", "0")
    ref = mm.only("insert")["handle"]
    return mm, ref


def grips(doc, h):
    [row] = doc.post("/grips/read", {"handles": [h]})["sets"]
    return row


def shown(doc, h):
    """What the reference draws: exploded in a copy that is undone again."""
    doc.command("explode", handles=[h])
    out = [e for e in doc.entities() if e["kind"] != "insert" and e["owner"] == "model"]
    doc.undo()
    return out


def width(doc, h):
    xs = [v["p"][0] for e in shown(doc, h) if e["kind"] == "lwpolyline" for v in e["vertices"]]
    return max(xs) - min(xs)


def grip(doc, h, name, to, **more):
    return doc.post("/grip", {"handle": h, "grip": "dyn:" + name, "to": to, **more})


def test_the_grips_of_a_dynamic_block_are_offered_beside_the_insertion_point(desk):
    mm, h = desk
    row = grips(mm, h)
    by = {g["id"]: g for g in row["grips"]}
    assert by["ins"]["p"] == [1000.0, 0.0]
    assert by["dyn:Length"]["p"] == [1100.0, 0.0] and by["dyn:Length"]["kind"] == "distance"
    assert by["dyn:Look"]["kind"] == "state" and by["dyn:Side"]["kind"] == "flip"
    assert [p["name"] for p in row["dynamic"]["properties"]] == ["Length", "Side", "Look", "Size", "Swivel"]


def test_dragging_the_end_grip_stretches_in_the_allowed_steps_and_undo_puts_it_back(desk):
    mm, h = desk
    seen = grip(mm, h, "Length", [1143, 7], preview=True)
    assert near(seen["value"], 140.0) and len(seen["items"]) == 3
    assert near(width(mm, h), 100.0)
    done = grip(mm, h, "Length", [1143, 7])
    assert near(done["values"]["Length"], 140.0) and near(width(mm, h), 140.0)
    grip(mm, h, "Length", [1500, 0])
    assert near(width(mm, h), 200.0)
    grip(mm, h, "Length", [1100, 0], value=70)
    assert near(width(mm, h), 70.0)
    for _ in range(3):
        mm.undo()
    assert near(width(mm, h), 100.0)


def test_the_grip_works_on_a_turned_and_scaled_reference(desk):
    mm, h = desk
    mm.command("rotate", handles=[h], base=[1000, 0], angle=90)
    mm.command("scale", handles=[h], base=[1000, 0], factor=2)
    done = grip(mm, h, "Length", [1000, 320])
    assert near(done["values"]["Length"], 160.0)
    ys = [v["p"][1] for e in shown(mm, h) if e["kind"] == "lwpolyline" for v in e["vertices"]]
    assert near(max(ys), 320.0, 1e-6) and near(min(ys), 0.0, 1e-6)


def test_visibility_flip_and_swivel_change_what_is_drawn(desk):
    mm, h = desk
    grip(mm, h, "Look", [1010, 45])
    assert sorted(e["kind"] for e in shown(mm, h)) == ["line", "lwpolyline"]
    grip(mm, h, "Side", [1050, 0])
    [mark] = [e for e in shown(mm, h) if e["kind"] == "line"]
    assert sorted(p[0] for p in (mark["start"], mark["end"])) == pytest.approx([1020.0, 1040.0])
    grip(mm, h, "Side", [1050, 0])
    grip(mm, h, "Swivel", [1050, 60])
    [mark] = [e for e in shown(mm, h) if e["kind"] == "line"]
    assert geometry.same_point(mark["start"][:2], (1060.0, 30.0), 1e-9)


def test_a_named_size_sets_the_length_and_a_free_length_reads_custom(desk):
    mm, h = desk
    mm.command("dynblock.set", handle=h, name="Size", value="Large")
    assert near(width(mm, h), 160.0)
    done = grip(mm, h, "Length", [1080, 0])
    assert done["values"]["Size"] == "Small"
    done = grip(mm, h, "Length", [1130, 0])
    assert done["values"]["Size"] == "Custom"
    assert not mm.command("resetblock", handles=[h]).get("error")
    assert near(width(mm, h), 100.0) and mm.only("insert")["block"] == "DESK"


def test_a_row_of_copies_grows_with_the_dragged_length(mm):
    mm.type("CIRCLE", "0,0", "5")
    mm.command("block", name="ROW", handles=[mm.only("circle")["handle"]], base=[0, 0])
    h = mm.only("insert")["handle"]
    mm.command("dynblock.define", name="ROW", data={"parameters": [{"type": "linear", "name": "Run", "base": [0, 0], "end": [0, 20]}], "actions": [{"type": "array", "param": "Run", "column_distance": 20}]})
    done = grip(mm, h, "Run", [3, 85])
    assert near(done["values"]["Run"], 85.0)
    ys = sorted(e["center"][1] for e in shown(mm, h))
    assert ys == pytest.approx([0, 20, 40, 60, 80])


def test_the_other_grip_modes_move_the_whole_reference_and_a_locked_layer_refuses(desk):
    mm, h = desk
    mm.post("/grip", {"handle": h, "grip": "dyn:Length", "mode": "move", "to": [1100, 50]})
    assert mm.only("insert")["position"][:2] == [1000.0, 50.0]
    mm.type("-LAYER", "LO", mm.only("insert")["layer"], "")
    assert mm.engine.status_of("POST", mm.url("/grip"), json={"handle": h, "grip": "dyn:Length", "to": [1150, 50]}) == 400


def test_the_values_are_kept_in_the_saved_file(desk, tmp_path):
    mm, h = desk
    grip(mm, h, "Length", [1140, 0])
    path = tmp_path / "desk.fcad"
    mm.post("/save", {"path": str(path)})
    again = mm.engine.open_doc(path)
    ref = again.only("insert")["handle"]
    [length] = [p for p in grips(again, ref)["dynamic"]["properties"] if p["name"] == "Length"]
    assert near(length["value"], 140.0)
    grip(again, ref, "Length", [1090, 0])
    assert near(width(again, ref), 90.0)


def test_the_length_grip_goes_to_the_other_side_with_the_flipped_desk(desk):
    mm, h = desk
    grip(mm, h, "Side", [1050, 0])
    by = {g["id"]: g for g in grips(mm, h)["grips"]}
    assert by["dyn:Length"]["p"] == pytest.approx([1000.0, 0.0])
    grip(mm, h, "Length", [960, 3])
    xs = [v["p"][0] for e in shown(mm, h) if e["kind"] == "lwpolyline" for v in e["vertices"]]
    assert (min(xs), max(xs)) == pytest.approx((960.0, 1100.0))
