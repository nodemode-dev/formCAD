"""Steel values with a wrong name are refused, joints are cut free of what they meet, and what a check finds is said at once."""
import math

import pytest

from app.building import detailing as DT
from app.building import geometry as G
from app.building import model as M
from app.building import nc1 as NC
from tests.automation.mcp_client import outside_agents, tool
from tests.support.engine import Refused

STEEL = "/building/steel/"


def shared(h, a, b):
    drilled = DT.holes(h)
    A, B = (G.other_solid(h, h["elements"][i], drilled) if i[:2] != "CN" else DT.solid(h, h["elements"][i], bolts=False) for i in (a, b))
    return (A ^ B).volume()


def joint(primary, secondary, turn=0.0, rise=0.0, drop=0.0, flip=False):
    h = M.blank()
    p = M.add(h, {"kind": "beam", "start": [0, 0], "end": [8000, 0], "z": 5000, "profile": primary})["id"]
    at, far = [4000, 0], [4000 + 4000 * math.sin(math.radians(turn)), 4000 * math.cos(math.radians(turn))]
    z = 5000 - drop
    raw = {"start": far, "end": at, "z": z + rise, "z2": z} if flip else {"start": at, "end": far, "z": z, "z2": z + rise}
    s = M.add(h, {"kind": "beam", "profile": secondary, **raw})["id"]
    out = DT.autopilot(h)
    cn = next((e["id"] for e in h["elements"].values() if e["kind"] == "connection"), None)
    return h, p, s, cn, out


@pytest.mark.parametrize("primary,secondary,drop", [("W16X40", "W18X50", 0), ("W16X40", "HSS6X6X1/4", 0), ("W16X40", "W18X50", -20), ("IPE400", "IPE450", 0), ("IPE400", "IPE450", 30), ("UB457X191X67", "UB533X210X82", 0), ("HEB300", "IPE360", 0), ("IPE400", "IPE200", 180)])
def test_the_fin_plate_of_a_deep_beam_stays_between_the_flanges_of_its_carrier(primary, secondary, drop):
    h, p, s, cn, out = joint(primary, secondary, drop=drop)
    assert out["problems"] == [] and out["made"] == {"fin": 1}
    assert shared(h, cn, p) < 1.0 and shared(h, cn, s) < 1.0 and shared(h, p, s) < 1.0
    assert [r for r in DT.checks(h) if not r["ok"]] == []


@pytest.mark.parametrize("flip", [False, True])
@pytest.mark.parametrize("turn,rise", [(30, 600), (60, 700), (-45, -500), (0, 900), (20, -900)])
def test_a_beam_that_slopes_and_turns_is_cut_along_the_face_it_meets(turn, rise, flip):
    h, p, s, cn, out = joint("IPE400", "IPE300", turn, rise, flip=flip)
    assert out["problems"] == [] and out["total"] == 1
    assert shared(h, p, s) < 1.0 and shared(h, cn, p) < 1.0 and shared(h, cn, s) < 1.0
    solid = G.other_solid(h, h["elements"][s], {}).to_mesh64().vert_properties
    assert solid[:, 1].min() == pytest.approx(8.6 / 2 + 10, abs=0.3)
    NC.parse(NC.member(h, h["elements"][s]))


def on_column(profile, turn, rise, rotation):
    h = M.blank()
    c = M.add(h, {"kind": "column", "at": [0, 0], "height": 6000, "profile": "HEB240", "rotation": rotation})["id"]
    b = M.add(h, {"kind": "beam", "start": [0, 0], "end": [4000 * math.sin(math.radians(turn)), 4000 * math.cos(math.radians(turn))], "z": 4000, "z2": 4000 + rise, "profile": profile})["id"]
    out = DT.autopilot(h)
    return h, c, b, next(e["id"] for e in h["elements"].values() if e["kind"] == "connection" and e["type"] in ("fin", "gusset")), out


@pytest.mark.parametrize("profile,turn,rise,rotation", [("IPE300", 0, 2300, 0), ("IPE300", 15, -1200, 0), ("IPE300", -35, 2300, 90), ("HEA200", 15, 2300, 90), ("UPE200", -35, -1200, 90), ("L100X10", 15, -1200, 0),
                                                       ("IPE300", 15, 400, 90), ("HEA200", -35, 0, 90), ("IPE300", 50, 400, 37), ("IPE160", 0, 400, 0)])
def test_beams_and_braces_that_slope_and_turn_stay_clear_of_their_column(profile, turn, rise, rotation):
    h, c, b, cn, out = on_column(profile, turn, rise, rotation)
    assert out["problems"] == [] and h["elements"][cn]["type"] == ("gusset" if abs(rise) > 1000 else "fin")
    assert shared(h, c, b) < 50 and shared(h, cn, c) < 50 and shared(h, cn, b) < 50


def test_a_gusset_that_runs_into_a_column_flange_is_named():
    h, c, b, cn, out = on_column("IPE300", 50, -1200, 0)
    assert shared(h, cn, c) > 1000 and [r["check"] for r in out["problems"]] == ["plates clear of the support"]


def test_a_beam_on_a_falling_carrier_is_coped_for_the_height_it_meets_and_a_steep_one_is_named():
    h = M.blank()
    p = M.add(h, {"kind": "beam", "start": [-4000, 0], "end": [4000, 0], "z": 3700, "z2": 4300, "profile": "IPE400"})["id"]
    s = M.add(h, {"kind": "beam", "start": [0, 0], "end": [0, 4000], "z": 4000, "profile": "IPE300"})["id"]
    steep = M.add(h, {"kind": "beam", "start": [2000, 0], "end": [2000, 4000], "z": 4150, "z2": 6000, "profile": "IPE300"})["id"]
    out = DT.autopilot(h)
    assert out["problems"] == [] and out["made"] == {"fin": 1} and shared(h, p, s) < 1
    assert max(q["depth"] for q in h["elements"][s]["cuts"] if q["type"] == "cope") < 80
    assert [q["members"] for q in out["skipped"]] == [[p, steep]] and "steeper" in out["skipped"][0]["why"]


def test_a_brace_that_runs_through_a_beam_is_named_and_one_that_stays_clear_is_not():
    def frame(top):
        h = M.blank()
        for x in (0, 6000):
            M.add(h, {"kind": "column", "at": [x, 0], "height": 4000, "profile": "HEB200", "material": "Steel"})
        beam = M.add(h, {"kind": "beam", "start": [0, 0], "end": [6000, 0], "z": 3900, "profile": "IPE300"})["id"]
        brace = M.add(h, {"kind": "beam", "start": [0, 0], "end": [6000, 0], "z": 400, "z2": top, "profile": "L80X8"})["id"]
        DT.autopilot(h)
        return beam, brace, [r for r in DT.checks(h) if r["check"].startswith("brace clear") and not r["ok"]]

    beam, brace, rows = frame(3900)
    assert (brace, beam) in {(r["connection"], r["part"]) for r in rows} and all(r["overlap_mm3"] > 50 for r in rows)
    assert not [r for r in frame(3300)[2] if r["check"] == "brace clear of another member"]


def test_a_plate_through_a_flange_is_named_by_the_check():
    h = M.blank()
    p = M.add(h, {"kind": "beam", "start": [0, 0], "end": [8000, 0], "z": 5000, "profile": "W16X40"})["id"]
    s = M.add(h, {"kind": "beam", "start": [4000, 0], "end": [4000, 4000], "z": 5000, "profile": "W18X50"})["id"]
    M.add(h, {"kind": "connection", "type": "fin", "members": [p, s], "end": "start", "bolts": {"rows": 6, "cols": 1, "d": 20, "pitch": 70}})
    row = next(r for r in DT.checks(h) if r["check"] == "plates clear of the support")
    assert not row["ok"] and row["overlap_mm3"] > 1000


def test_what_the_check_finds_is_in_the_answer_of_the_joints_and_of_the_drawings(doc):
    for x in (0, 5000):
        doc.post("/building/elements", {"kind": "column", "at": [x, 0], "height": 4000, "profile": "HEB240"})
    doc.post("/building/elements", {"kind": "beam", "start": [5, -103], "end": [5005, -103], "z": 4000, "profile": "IPE300"})
    joints = doc.post(STEEL + "autopilot", {"rules": {}})["result"]
    assert joints["failing"] == len(joints["problems"]) > 0 and all(r["connection"] and r["check"] for r in joints["problems"])
    made = doc.post(STEEL + "set")["result"]
    assert made["failing"] == joints["failing"] and made["problems"]
    assert doc.get(STEEL + "set")["failing"] == joints["failing"]
    with pytest.raises(Refused, match="check finds"):
        doc.post(STEEL + "set/issue")
    assert doc.post(STEEL + "set/issue", {"anyway": True})["result"]["issued"]


@pytest.mark.parametrize("tail,body,word", [
    ("cuts", {"member": "B1", "flang": "top"}, "flang"), ("cuts", {"member": "B1", "add": {"type": "cope", "depht": 40}}, "depth"), ("cuts", {"member": "B1", "cuts": [{"type": "cope", "flang": "top"}]}, "flange"),
    ("cuts", {"membre": "B1"}, "member"), ("autopilot", {"rules": {"beam_colum": "clip"}}, "beam_column"), ("autopilot", {"beam_column": "clip"}, "rules"), ("connections", {"type": "baseplate", "members": ["C2"], "bolt": {}}, "bolts"),
    ("connections", {"type": "baseplate", "members": ["C2"], "bolts": {"row": 3}}, "rows"), ("connections", {"type": "baseplate", "members": ["C2"], "plate": {"thick": 30}}, "thick"), ("rule", {"template": {"type": "fin", "bolts": {"dia": 20}}}, "dia"),
    ("rebar/place", {"host": "B1", "botom": 4}, "bottom"), ("rebar/rules", {"lapp": 40}, "lap"), ("fabrication", {"cambre": 10}, "camber"), ("sheet", {"membre": "B1"}, "member"), ("set", {"papr": "A3"}, "paper"), ("marks", {"membr": "B1"}, "member")])
def test_a_misspelt_steel_value_is_refused_with_the_right_name(doc, tail, body, word):
    doc.post("/building/elements", {"kind": "beam", "start": [0, 0], "end": [5000, 0], "z": 4000, "profile": "IPE300", "cuts": [{"type": "notch", "end": "end", "flange": "top", "length": 80}]})
    doc.post("/building/elements", {"kind": "column", "at": [0, 3000], "height": 4000, "profile": "HEB240"})
    before = doc.get(STEEL + "marks")
    with pytest.raises(Refused, match=word) as err:
        (doc.put if tail == "rebar/rules" else doc.post)(STEEL + tail, body)
    assert err.value.status == 400 and doc.get(STEEL + "marks") == before


@pytest.mark.parametrize("what,values,word", [("cuts", {"member": "B1", "flang": "top", "depht": 40}, "cuts"), ("cuts", {"member": "B1", "cuts": [{"type": "cope", "depht": 40}]}, "depth"), ("autopilot", {"beam_colum": "clip"}, "beam_column"),
                                              ("nc1", {"foldr": "/tmp"}, "folder"), ("cut_list", {"stok": [6000]}, "stock"), ("number", {"agian": True}, "again"), ("lists", {"pth": "/tmp/a.xlsx"}, "path"), ("rebar_place", {"host": "B1", "botom": 3}, "bottom")])
def test_an_agent_that_misspells_a_steel_value_is_told(engine, what, values, word):
    doc = engine.new_doc("Agent", "bim")
    outside_agents(engine, "allowed")
    doc.post("/building/elements", {"kind": "beam", "start": [0, 0], "end": [5000, 0], "z": 4000, "profile": "IPE300", "cuts": [{"type": "notch", "end": "end", "flange": "top", "length": 80}]})
    rev = doc.get("/building")["rev"]
    try:
        answer = tool(engine, "steel_edit", {"document": doc.id, "what": what, "values": values})["result"]
    finally:
        outside_agents(engine, "ask")
    assert answer.get("isError") and word in str(answer)
    assert doc.get("/building")["rev"] == rev
    doc.post("/close", {"force": True})


def test_the_command_asks_before_it_issues_a_joint_that_cannot_be_built(doc):
    for x in (0, 5000):
        doc.post("/building/elements", {"kind": "column", "at": [x, 0], "height": 4000, "profile": "HEB240"})
    doc.post("/building/elements", {"kind": "beam", "start": [5, -103], "end": [5005, -103], "z": 4000, "profile": "IPE300"})
    doc.post(STEEL + "autopilot", {"rules": {}})
    doc.type("BSTEELSET")
    assert any("The check finds" in str(x) for x in doc.output())
    doc.type("BSTEELISSUE", "First", "No")
    assert doc.idle() and all(r["state"] == "new" for r in doc.get(STEEL + "set")["sheets"])
    doc.type("BSTEELISSUE", "First", "Yes")
    assert doc.idle() and all(r["state"] == "issued" for r in doc.get(STEEL + "set")["sheets"])
