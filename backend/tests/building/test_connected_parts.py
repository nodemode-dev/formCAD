import pytest

from tests.building.test_openings_and_floors_follow import add, raw, ring
from tests.support.engine import Refused


def model(doc):
    from app.building import model as M
    from app.doc.service import service

    return M.header(service.get(doc.id).drawing)


def drawn(doc, view):
    from app.building import sheets
    from app.doc.service import service

    d = service.get(doc.id).drawing
    S = sheets.header(d)
    return sheets.view_prims(model(doc), S, S["views"][view])


def view(doc, **what):
    return doc.post("/sheets/views", {"type": "plan", "storey": "L0", "scale": 100, "dims": False, **what})["result"]


def seen(prims):
    """The middles of the walls drawn, across the plan; walls of the same look share one id."""
    rows = [[q[1] for q in p["pts"]] for p in prims if p["k"] == "pg" and p["L"] in ("A-CUT", "A-DEMO")]
    return {round((min(r) + max(r)) / 2.0) for r in rows}


def test_a_plan_shows_a_ramp_with_its_slope_and_a_separator_as_a_line(doc):
    ring(doc)
    s = add(doc, kind="separator", start=[4000, 0], end=[4000, 8000])
    r = add(doc, kind="ramp", start=[12000, 0], width=1200, rise=600)
    got = drawn(doc, view(doc)["id"])
    assert [p["pts"] for p in got if p.get("e") == s] == [[[4000, 0], [4000, 8000]]]
    mine = [p for p in got if p.get("e") == r]
    assert {p["L"] for p in mine if p["k"] != "h"} <= {"A-STAIR", "A-CUT"} and [p["s"] for p in mine if p["k"] == "t"] == ["1:12"]
    xs = [q[0] for p in mine if p["k"] in ("pl", "pg") for q in p["pts"]]
    assert (min(xs), max(xs)) == pytest.approx((12000, 12000 + 7200), abs=1)


def test_each_view_of_a_sheet_keeps_its_own_phase(doc):
    add(doc, kind="wall", start=[0, 0], end=[4000, 0], status="existing")
    add(doc, kind="wall", start=[0, 3000], end=[4000, 3000], status="demolish")
    add(doc, kind="wall", start=[0, 6000], end=[4000, 6000])
    a, b, c = 0, 3000, 6000
    later = doc.post("/building/phases", {"name": "Later"})["result"]["id"]
    views = {k: view(doc, **v)["id"] for k, v in {"now": {}, "old": {"phase": "P1"}, "end": {"phase_filter": "complete"}, "later": {"phase": later}}.items()}
    assert {k: seen(drawn(doc, v)) for k, v in views.items()} == {"now": {a, b, c}, "old": {a, b}, "end": {a, c}, "later": {a, c}}
    doc.patch("/sheets/views/%s" % views["old"], {"phase": ""})
    assert seen(drawn(doc, views["old"])) == {a, b, c}
    with pytest.raises(Refused):
        view(doc, phase="P9")
    doc.delete("/building/phases/%s" % later)
    assert seen(drawn(doc, views["later"])) == {a, b, c}
    doc.patch("/sheets/views/%s" % views["later"], {"name": "Once later"})


def beam(doc, **more):
    return add(doc, kind="beam", start=[0, 0], end=[6000, 0], z=3000, profile="IPE300", **more)


def test_a_mark_given_to_a_member_is_its_name(doc):
    b = beam(doc, mark="GB-12")
    assert raw(doc, b)["name"] == "GB-12"
    doc.patch("/building/elements/%s" % b, {"mark": "GB-13"})
    assert raw(doc, b)["name"] == "GB-13"
    doc.patch("/building/elements/%s" % b, {"mark": ""})
    assert raw(doc, b)["name"] == "Beam %s" % b
    for bad in ({"mark": "two words"}, {"mark": "A1", "name": "B1"}):
        with pytest.raises(Refused):
            beam(doc, **bad)


def test_a_beam_gets_shorter_when_its_end_plate_gets_thicker(doc):
    from app.building import solids

    c = add(doc, kind="column", at=[0, 0], height=4000, profile="HEB300")
    b = beam(doc)
    joint = doc.post("/building/steel/connections", {"type": "endplate", "members": [c, b]})["result"]["id"]

    def reach():
        h = model(doc)
        return solids.Shapes(h).box(h["elements"][b])[0]

    first = reach()
    old = raw(doc, joint)["t"] if "t" in raw(doc, joint) else raw(doc, joint)["plate"]["t"]
    doc.patch("/building/elements/%s" % joint, {"t": old + 20} if "t" in raw(doc, joint) else {"plate": {**raw(doc, joint)["plate"], "t": old + 20}})
    assert reach() - first == pytest.approx(20, abs=0.01)


def test_a_copied_member_keeps_its_workshop_data(doc):
    b = beam(doc)
    doc.post("/building/steel/fabrication", {"ids": [b], "camber": 12})
    kept = raw(doc, b)["fab"]
    [n] = doc.post("/building/move", {"elements": [b], "dx": 0, "dy": 2000, "copy": True})["result"]["made"]
    assert kept and raw(doc, n)["fab"] == kept
    up = doc.post("/building/storeys", {"name": "One"})["result"]["id"]
    [m] = doc.post("/building/copy-to-storeys", {"elements": [b], "storeys": [up]})["result"]["made"]
    assert raw(doc, m)["fab"] == kept


def test_a_sheet_name_with_a_comma_becomes_a_layout():
    from app.building import sheets

    assert "," not in sheets._layout_name({"id": "S1", "number": "A-01", "name": "Plans, sections"})


def test_a_plate_sheet_shows_the_mark_of_the_cutting_file():
    from app.building import detailing as DT
    from app.building import fabrication as F
    from app.building import model as M
    from app.building import steelmarks

    h = M.blank()
    M.add(h, {"kind": "column", "at": [0, 0], "height": 4000, "profile": "HEB240"})
    M.add(h, {"kind": "beam", "start": [0, 0], "end": [6000, 0], "z": 4000, "profile": "IPE300"})
    DT.autopilot(h)
    steelmarks.number(h)
    name = F.lists(h)["pieces"][0]["marks"][0]
    said = [p["s"] for p in F.drawing(h, name.rsplit("-", 1)[0], name, 1.0) if p["k"] == "t"]
    assert any(s.startswith("%s (%s)" % (steelmarks.numbers(h)["of"][name], name)) for s in said), said
