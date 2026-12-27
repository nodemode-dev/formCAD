import pytest

from tests.building.test_openings_and_floors_follow import add, area, cubic, kinds, move, raw, ring
from tests.support.engine import Refused


def drawn(doc):
    from app.building import geometry as G
    from app.building import model as M
    from app.doc.service import service

    return {p["id"] for p in G.build(M.header(service.get(doc.id).drawing))}


def states(doc):
    return {e["id"]: e["status"] for e in doc.get("/building")["elements"]}


def show(doc, phase="", keep=""):
    return doc.post("/building/phases/show", {"phase": phase, "filter": keep})["result"]


def test_phases_of_your_own_say_what_is_new_existing_and_demolished_at_each_time(doc):
    a = add(doc, kind="wall", start=[0, 0], end=[4000, 0], status="existing")
    b = add(doc, kind="wall", start=[0, 3000], end=[4000, 3000], status="demolish")
    c = add(doc, kind="wall", start=[0, 6000], end=[4000, 6000])
    two = doc.post("/building/phases", {"name": "Extension"})["result"]["id"]
    assert [(p["name"], p["built"], p["demolished"]) for p in doc.get("/building/phases")["list"]] == [("Existing", 2, 0), ("New construction", 1, 1), ("Extension", 0, 0)]
    show(doc, two)
    d = add(doc, kind="wall", start=[0, 9000], end=[4000, 9000])
    doc.post("/building/phases/give", {"elements": [a], "demolished": two})
    assert {k: v for k, v in states(doc).items() if k != b} == {a: "demolish", c: "existing", d: "new"}
    assert drawn(doc) == {a, c, d}
    show(doc, "", "complete")
    assert drawn(doc) == {c, d}
    show(doc, "", "before")
    assert drawn(doc) == {a, c}
    show(doc, "", "changes")
    assert drawn(doc) == {a, d}
    show(doc, "P2", "all")
    assert drawn(doc) == {a, b, c} and states(doc)[b] == "demolish" and states(doc)[a] == "existing"
    show(doc, "P1")
    assert drawn(doc) == {a, b} and states(doc)[b] == "new"
    doc.undo()
    assert drawn(doc) == {a, b, c}


def test_a_status_given_by_hand_sets_the_phases_and_wrong_phases_are_refused(doc):
    w = add(doc, kind="wall", start=[0, 0], end=[4000, 0])
    door = add(doc, kind="door", host=w, at=2000)
    doc.post("/building/phases", {"name": "Later"})
    doc.patch("/building/elements/%s" % w, {"status": "existing"})
    assert (raw(doc, w)["phase"], raw(doc, w).get("demolished")) == ("P1", None)
    doc.patch("/building/elements/%s" % w, {"status": "demolish"})
    assert (raw(doc, w)["phase"], raw(doc, w)["demolished"]) == ("P1", "P2")
    for bad in ({"phase": "P2", "demolished": "P1"}, {"phase": "P9"}):
        with pytest.raises(Refused):
            doc.patch("/building/elements/%s" % w, bad)
    doc.post("/building/phases/give", {"elements": [w], "demolished": "P3"})
    assert raw(doc, door)["demolished"] == "P3"
    got = doc.delete("/building/phases/P3")["result"]
    assert got["into"] == "P2" and raw(doc, w)["demolished"] == "P2"


def test_rooms_have_the_walls_of_their_own_phase(doc):
    ring(doc, status="existing")
    old = add(doc, kind="wall", start=[5000, 0], end=[5000, 8000], thickness=300, height=3000, status="existing")
    doc.post("/building/phases", {"name": "Later"})
    show(doc, "P1")
    before = doc.post("/building/spaces", {"storey": "L0"})["result"]
    assert [area(doc, i) for i in before] == pytest.approx([4.7 * 7.7] * 2, abs=1e-3)
    show(doc, "P2")
    doc.post("/building/phases/give", {"elements": [old], "demolished": "P2"})
    assert [area(doc, i) for i in before] == pytest.approx([4.7 * 7.7] * 2, abs=1e-3)
    [whole] = doc.post("/building/spaces", {"storey": "L0"})["result"]
    assert area(doc, whole) == pytest.approx(9.7 * 7.7, abs=1e-3)
    assert not any(e.get("loose") for e in kinds(doc, "space"))


def test_a_new_wall_does_not_join_one_that_is_taken_down(doc):
    w = add(doc, kind="wall", start=[0, 0], end=[5000, 0], thickness=200, height=3000)
    add(doc, kind="wall", start=[0, 0], end=[0, 5000], thickness=400, height=3000, status="demolish")
    assert cubic(doc, w) == pytest.approx(5.0 * 0.2 * 3.0, rel=1e-6)


def test_a_view_with_its_own_phase_draws_it_and_leaves_the_building_as_it_is(doc):
    from app.building import drawings, phases
    from app.building import model as M
    from app.doc.service import service

    a = add(doc, kind="wall", start=[0, 0], end=[4000, 0], status="existing")
    b = add(doc, kind="wall", start=[0, 3000], end=[4000, 3000])
    h = M.header(service.get(doc.id).drawing)

    def cut(**o):
        got = drawings.plan(phases.view(h, o), "L0", 100, {"cut": 1200})
        return {p["e"] for p in got if p.get("e") and p["L"].startswith("A-CUT")}

    assert cut() == {a, b}
    assert cut(phase="P1") == {a}
    assert cut(phase_filter="changes") == {b}
    assert M.header(service.get(doc.id).drawing)["options"] == {"sets": {}, "active": {}}


def test_a_closed_workset_holds_and_a_hidden_one_leaves_only_the_view(doc):
    w = add(doc, kind="wall", start=[0, 0], end=[4000, 0], thickness=200, height=3000)
    core = doc.post("/building/worksets", {"name": "Core"})["result"]["id"]
    doc.post("/building/worksets/give", {"elements": [w], "workset": "Core"})
    doc.patch("/building/worksets/%s" % core, {"locked": True})
    for do in (lambda: doc.patch("/building/elements/%s" % w, {"height": 2000}), lambda: move(doc, w, dx=500), lambda: doc.post("/building/elements/delete", {"ids": [w]}), lambda: doc.delete("/building/worksets/%s" % core)):
        with pytest.raises(Refused) as err:
            do()
        assert "Core" in str(err.value)
    doc.patch("/building/worksets/%s" % core, {"locked": False, "visible": False, "active": True})
    v = add(doc, kind="wall", start=[0, 5000], end=[4000, 5000])
    assert raw(doc, v)["workset"] == core and drawn(doc) == set()
    assert cubic(doc, w) == pytest.approx(2.4)
    assert doc.get("/building/worksets")["list"][1]["elements"] == 2


def test_the_new_functions_are_commands_and_last_in_a_file(doc, engine, tmp_path):
    ring(doc)
    ok = lambda name, /, **a: (lambda r: (r["error"] == "" or pytest.fail(r["error"]), r)[1])(doc.command(name, **a))
    ok("bseparator", start=[4000, 0], end=[4000, 8000])
    ok("bspaces")
    rooms = [e["id"] for e in kinds(doc, "space")]
    ok("broomtype", name="Office", floor={"thickness": 20}, ceiling={"height": 2500}, rooms=rooms)
    ok("bramp", start=[12000, 0], rise=600, width=1500)
    ok("bphase", add="Later", now="Later")
    ok("bworkset", add="Core", ids=rooms)
    path = str(tmp_path / "all.fcad")
    doc.post("/save", {"path": path})
    b, was = engine.open_doc(path).get("/building"), doc.get("/building")
    assert all(b[k] == was[k] for k in ("elements", "phases", "worksets", "room_types"))
    assert b["counts"] == {"wall": 4, "separator": 1, "space": 2, "slab": 2, "ceiling": 2, "ramp": 1}
    assert b["phases"]["now"] == "P3" and b["worksets"]["list"][1]["elements"] == 6
