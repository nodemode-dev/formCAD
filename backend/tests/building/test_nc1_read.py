"""NC1 files come into the model as the pieces they describe: solids are measured, and the files are written again and compared."""
import math

import pytest

from app.building import detailing as DT
from app.building import model as M
from app.building import nc1 as NC
from app.building import ncread
from app.building import solids
from app.building import steel as S


def volume(h, eid):
    s = solids.Shapes(h).solid(h["elements"][eid])
    return s.volume()


def same(a, b):
    A, B = NC.parse(a), NC.parse(b)
    spots = lambda p: sorted((q["face"], round(q["x"], 1) + 0.0, round(q["y"], 1) + 0.0, q["d"], q.get("slot", 0.0), round(q.get("slot_angle", 0.0), 1)) for q in p["holes"])
    rings = lambda p: sorted((c["face"], sorted((round(q["x"], 1) + 0.0, round(q["y"], 1) + 0.0) for q in c["pts"][:-1])) for c in p["contours"] if c["block"] == "AK")
    assert spots(A) == spots(B)
    assert rings(A) == rings(B)
    for k in ("profile", "code", "grade", "length", "height", "width", "web_start", "web_end", "flange_start", "flange_end"):
        assert A["header"][k] == pytest.approx(B["header"][k], abs=0.02) if isinstance(A["header"][k], float) else A["header"][k] == B["header"][k], k


def joined():
    h = M.blank()
    c = M.add(h, {"kind": "column", "at": [0, 0], "height": 4000, "profile": "HEB300", "rotation": 90})["id"]
    g = M.add(h, {"kind": "beam", "start": [0, 0], "end": [6000, 0], "z": 3500, "profile": "IPE400"})["id"]
    s = M.add(h, {"kind": "beam", "start": [3000, 0], "end": [3000, 4000], "z": 3500, "profile": "UB254X146X31", "cuts": [{"type": "angle", "end": "end", "web": 25, "flange_angle": 10}]})["id"]
    u = M.add(h, {"kind": "beam", "start": [4500, 0], "end": [4500, 3000], "z": 3400, "profile": "UPN200", "cuts": [{"type": "cope", "end": "end", "flange": "top", "length": 90, "depth": 40, "radius": 12}]})["id"]
    DT.autopilot(h, {"beam_column": "endplate"})
    return h, (c, g, s, u)


def test_pieces_written_by_the_app_come_back_as_the_same_pieces():
    h, ids = joined()
    for eid in ids:
        text = NC.member(h, h["elements"][eid])
        k = M.blank()
        got = ncread.bring(k, [("a.nc1", text)])
        row = got["made"][0]
        assert row["different"] == [], (eid, row)
        same(text, NC.member(k, k["elements"][row["member"]]))
        assert volume(k, row["member"]) == pytest.approx(volume(h, eid), rel=2e-4)


FILE = """ST
  7
  12
  1
  GIRT-4
  S275JR
  3
  HE 200 A
  I
     2500.00
      190.00
      200.00
       10.00
        6.50
       18.00
     42.300
      1.140
      0.000
      0.000
      0.000
      0.000
  -
  -
  -
  -
AK
  v       0.00u       0.00       0.00
       2500.00        0.00       0.00
       2500.00      190.00       0.00
        120.00      190.00       0.00
        120.00      150.00       0.00
          0.00      150.00       0.00
          0.00        0.00       0.00
BO
  v     200.00s      95.00      22.00       0.00
  v    2400.00s      60.00      18.00       0.00l     40.00       0.00      90.00
  o    1000.00s      50.00      14.00       0.00
  u    1000.00s     150.00      14.00       0.00
EN
"""


def test_a_file_from_elsewhere_gives_three_members_with_the_volume_worked_out_by_hand(doc, tmp_path):
    f = tmp_path / "girt.nc1"
    f.write_text(FILE)
    out = doc.post("/building/steel/nc1/import", {"paths": [str(f)], "at": [1000, 2000]})["result"]
    assert out["members"] == 3 and out["made"][0]["profile"] == "HEA200" and out["made"][0]["different"] == [] and out["left"] == []
    from app.doc.service import service

    h = M.header(service.get(doc.id).drawing)
    first = h["elements"][out["made"][0]["member"]]
    assert first["start"] == [1000.0, 2000.0] and first["grade"] == "S275JR"
    steel = 2500 * (2 * 200 * 10 + 170 * 6.5)
    cope = 120 * (200 * 10 + 30 * 6.5)
    holes = 6.5 * (math.pi * 11 ** 2 + math.pi * 9 ** 2 + 40 * 18) + 2 * 10 * math.pi * 7 ** 2
    assert volume(h, first["id"]) == pytest.approx(steel - cope - holes, rel=1e-4)
    parts = doc.get("/building/steel/marks")["parts"]
    assert [p["count"] for p in parts if p["what"] == "member"] == [3]
    doc.post("/undo")
    assert not [e for e in M.header(service.get(doc.id).drawing)["elements"].values() if e["kind"] == "beam"]


def test_what_cannot_be_taken_over_is_said():
    plate = {"name": "P1", "w": 200.0, "h": 150.0, "t": 10.0, "holes": [{"x": 50.0, "y": 0.0, "d": 22.0}], "outline": None, "grade": "S355"}
    shaped = {**plate, "outline": [(-100, -75), (100, -75), (0, 75), (-100, -75)]}
    h = M.blank()
    out = ncread.bring(h, [("flat.nc1", NC.plate(plate)), ("shaped.nc1", NC.plate(shaped)), ("broken.nc1", "hello")])
    assert [m["file"] for m in out["made"]] == ["flat.nc1"] and {x["file"] for x in out["left"]} == {"shaped.nc1", "broken.nc1"}
    assert volume(h, out["made"][0]["member"]) == pytest.approx(200 * 150 * 10 - math.pi * 121 * 10, rel=1e-3)
    odd = FILE.replace("  o    1000.00s", "  h    1000.00s")
    assert "missing" in ncread.bring(M.blank(), [("x.nc1", odd)])["made"][0]["different"][0]


@pytest.mark.parametrize("said,name,code,high,wide", [("HE200B", "HEB200", "I", 200, 200), ("IPE 300", "IPE300", "I", 300, 150), ("L100*100*10", "L100X10", "L", 100, 100), ("RHS200*100*8", "RHS200X100X8", "M", 200, 100), ("W12X26", "W12X26", "I", 309.9, 164.8), ("CHS168.3*8", "CHS168.3X8", "RO", 168.3, 168.3)])
def test_the_usual_spellings_of_a_profile_are_known(said, name, code, high, wide):
    assert ncread.profile_of({"profile": said, "code": code, "height": high, "width": wide, "web": 0.0, "flange": 0.0})["name"] == name
    assert name in S.catalogue()


def test_the_same_steps_are_commands_and_each_is_undone_at_once(doc, tmp_path):
    (tmp_path / "a.nc1").write_text(FILE)
    assert doc.command("bnc1in", paths=[str(tmp_path)])["result"]["members"] == 3
    doc.post("/building/elements", {"kind": "column", "at": [9000, 0], "height": 3000, "profile": "HEB200"})
    made = doc.command("bsteelset")["result"]
    assert made["assemblies"] == 2 and len(doc.get("/sheets")["sheets"]) == made["sheets"]
    assert {r["revision"] for r in doc.command("bsteelissue", text="First")["result"]["issued"]} == {"A"}
    doc.post("/undo")
    assert {s["state"] for s in doc.get("/building/steel/set")["sheets"]} == {"new"}
    doc.post("/undo")
    assert doc.get("/sheets")["sheets"] == []
