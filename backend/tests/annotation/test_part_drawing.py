import re

import pytest

from tests.solids import kit

pytestmark = pytest.mark.kernel


def rounded_plate(doc, s=1.0):
    def at(*rows):
        return [",".join("%.9g" % (v * s) for v in p) for p in rows]

    doc.type("PARTSKETCH", "XY")
    doc.type("RECTANG", *at((0, 0), (120, 80)))
    doc.command("fillet", polyline=True, handle=doc.entities("lwpolyline")[-1]["handle"], radius=10 * s)
    doc.type("PARTSKETCHDONE")
    base = kit.extrude(doc, kit.tree(doc)["features"][-1]["label"], 12 * s)
    top = kit.face_ref(base, "cap:end")
    kit.sketch(doc, "XY", *[("POINT", p) for p in at((15, 15), (105, 15), (105, 65), (15, 65))], face=top)
    kit.add(doc, "hole", {"kind": "counterbore", "size": "M6", "end": "through"}, {"sketch": {"id": kit.tree(doc)["features"][-1]["id"]}})
    kit.extrude(doc, kit.sketch(doc, "XY", ("CIRCLE", at((60, 40))[0], "%.9g" % (15 * s)), face=top), 20 * s)
    kit.cut(doc, kit.sketch(doc, "XY", ("RECTANG", *at((40, 68), (80, 80))), face=top), 5 * s)
    return base


def draw(doc, **args):
    out = doc.command("partdrawing", **args)
    assert not out.get("error"), out["error"]
    return out["result"]


def written(doc, result):
    """What every ordinate of the sheet says, by view and axis, and all other dimensions."""
    names = {h: n for n, h in result["views"].items()}
    have = {e["handle"]: e for e in doc.entities("dimension")}
    rows, rest = {}, []
    for h in result["dimensions"]:
        e = have[h]
        if e["dim_type"] == "ordinate":
            rows.setdefault((names[e["marks"]["dim_view"]], e["marks"]["ordinate"]), []).append(round(abs(e["measurement"]) * lfac(doc, e), 3))
        else:
            rest.append((e["dim_type"], round(e["measurement"] * lfac(doc, e), 3), e["text_override"]))
    return {k: sorted(v) for k, v in rows.items()}, sorted(rest)


def lfac(doc, e):
    from app.doc.service import service

    return float(service.get(doc.id).drawing.tables["dimstyles"].get(e["style"])["vars"].get("DIMLFAC", 1.0))


def test_one_command_dimensions_every_step_corner_and_hole_of_a_plate_once(doc):
    kit.metric(doc)
    rounded_plate(doc)
    out = draw(doc)
    rows, rest = written(doc, out)
    assert rows == {("top", "x"): [0, 15, 40, 60, 80, 105, 120], ("top", "y"): [0, 15, 40, 65, 68, 80], ("front", "y"): [0, 7, 12, 32]}
    assert rest == [("diameter", 30, ""), ("radius", 10, "4x <>")]
    notes = [e["text_override"] for e in doc.entities("dimension") if e["handle"] in out["callouts"]]
    assert notes == ["4x ⌀6.60 THRU, CBORE ⌀11.00 x 6.80 DEEP"]


def test_the_sheet_carries_name_scale_material_and_mass_and_everything_lies_inside_its_border(doc):
    kit.metric(doc)
    rounded_plate(doc)
    doc.command("material", handles=[kit.bodies(doc)[0]["handle"]], material="6082")
    mass = kit.mass(doc)["mass"]
    out = draw(doc, values={"IDNO": "P-100"})
    block = next(e for e in doc.entities("insert") if e["handle"] == out["title"])
    told = {a["tag"]: a["value"] for a in block["attributes"]}
    assert told["MATERIAL"] == "Aluminium 6082" and told["SCALE"] == out["scale"] and told["IDNO"] == "P-100"
    assert float(re.match(r"[\d.]+", told["MASS"]).group()) == pytest.approx(mass * 1000, rel=1e-3)
    boxes = {v["handle"]: v["bounds"] for v in doc.get("/drawviews")["views"]}
    seen = [boxes[h] for h in out["views"].values()]
    assert all(10 <= b[0] and 50 <= b[1] and b[2] <= 410 and b[3] <= 287 for b in seen)
    assert not any(a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3] for i, a in enumerate(seen) for b in seen[i + 1:])


def test_a_part_in_inches_is_dimensioned_in_inches(doc):
    rounded_plate(doc, 1 / 25.4)
    out = draw(doc)
    rows, _rest = written(doc, out)
    assert rows[("top", "x")] == pytest.approx([0, 0.591, 1.575, 2.362, 3.15, 4.134, 4.724], abs=2e-3)
    assert out["projection"] == "third" and "B" in out["paper"]


def test_a_turned_part_gets_lengths_along_its_axis_and_every_diameter(doc):
    kit.metric(doc)
    label = kit.sketch(doc, "XZ", ("PLINE", "0,0", "0,20", "60,20", "60,30", "80,30", "80,15", "140,15", "140,0", "C"))
    doc.command("featrevolve", sketch=label, params={"axis": "x"})
    rows, rest = written(doc, draw(doc))
    assert rows == {("front", "x"): [0, 60, 80, 140]} or rows == {("top", "x"): [0, 60, 80, 140]}
    assert sorted(v for _k, v, _t in rest) == [30, 40, 60]


def test_the_sheet_follows_when_the_part_changes(doc):
    kit.metric(doc)
    base = rounded_plate(doc)
    out = draw(doc)
    doc.command("featedit", id=base, params={"depth1": 18})
    doc.command("viewupdate", all=True)
    rows, _rest = written(doc, out)
    assert rows[("front", "y")] == [0, 13, 18, 38]


def test_without_a_part_or_with_a_wrong_word_nothing_is_made(doc):
    before = len(doc.get("/layouts")["layouts"])
    assert "Model a part first" in doc.command("partdrawing")["error"]
    assert "papper" in doc.command("partdrawing", papper="A3")["error"]
    assert len(doc.get("/layouts")["layouts"]) == before


def test_ordinates_of_a_rounded_plate_start_at_its_true_edges(doc):
    kit.metric(doc)
    rounded_plate(doc)
    view = doc.post("/drawviews", {"type": "base", "layout": "Layout1", "direction": "top", "scale": "1:1", "position": [120, 150]})
    doc.post("/space", {"tab": "Layout1"})
    made = doc.command("viewordinate", view=view["handle"], what="holes")["result"]["created"]
    have = {e["handle"]: e for e in doc.entities("dimension")}
    assert sorted(round(abs(have[h]["measurement"]), 3) for h in made if have[h]["marks"]["ordinate"] == "x") == [0, 15, 60, 105]


def test_an_angle_bracket_names_its_countersink_only_in_the_hole_note(doc):
    kit.metric(doc)
    base = kit.extrude(doc, kit.sketch(doc, "XZ", ("PLINE", "0,0", "80,0", "80,8", "8,8", "8,60", "0,60", "C")), 50)
    assert kit.status(doc, base) == "ok"
    kit.sketch(doc, "YZ", ("POINT", "-25,40"), offset=8)
    kit.add(doc, "hole", {"kind": "countersink", "size": "M8", "end": "through"}, {"sketch": {"id": kit.tree(doc)["features"][-1]["id"]}})
    out = draw(doc)
    rows, _rest = written(doc, out)
    values = sorted({v for row in rows.values() for v in row})
    assert values == [0, 8, 25, 40, 50, 60, 80]
    assert ["CSK" in e["text_override"] for e in doc.entities("dimension") if e["handle"] in out["callouts"]] == [True]
