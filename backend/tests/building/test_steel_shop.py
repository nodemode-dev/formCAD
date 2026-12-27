"""Shop data of steel read back by a reader of its own, written from the public DSTV description, and checked against the solids."""
import math
import re

import manifold3d as mf
import numpy as np
import pytest

from app.building import detailing as DT
from app.building import fabrication as F
from app.building import model as M
from app.building import nc1 as NC
from app.building import solids
from app.building import steel as S
from app.building import steelmarks as K
from app.building import steelsections


def house(*members):
    h = M.blank()
    return (h, *(M.add(h, m)["id"] for m in members))


def beam(a, b, profile, z=4000.0, **more):
    return {"kind": "beam", "start": list(a), "end": list(b), "z": z, "profile": profile, **more}


def column(at, profile, **more):
    return {"kind": "column", "at": list(at), "height": 6000, "profile": profile, **more}


def read(text):
    """Blocks of a DSTV file: header lines, holes with every slot as the ring of its two round ends, contours as points with the arcs drawn out."""
    head, holes, loops, block, face = [], [], [], "", "v"
    for raw in text.splitlines():
        if raw[:2].strip() and not raw.startswith("  "):
            block = raw.strip()
            continue
        if block == "ST":
            head.append(raw.strip())
        elif block == "BO":
            f, *v = re.findall(r"[ovuh](?=\s)|-?\d+\.\d+", raw)
            v = [float(q) for q in v]
            ends = [(v[0], v[1])]
            assert v[3] == 0.0
            if len(v) > 4:
                a = math.radians(v[6])
                ends.append((v[0] + v[4] * math.cos(a), v[1] + v[4] * math.sin(a)))
            holes.append((f, v[2], ends))
        elif block in ("AK", "IK"):
            m = re.match(r"\s*([ovuh])?\s+(-?\d+\.\d+)[ous]?\s+(-?\d+\.\d+)\s+(-?\d+\.\d+)", raw)
            if m[1]:
                loops.append((block, m[1], []))
            loops[-1][2].append((float(m[2]), float(m[3]), float(m[4])))
    return head, holes, [(b, f, drawn(p)) for b, f, p in loops]


def drawn(points):
    out = [points[0][:2]]
    for (x0, y0, r), (x1, y1, _r) in zip(points, points[1:]):
        if r:
            dx, dy = x1 - x0, y1 - y0
            chord = math.hypot(dx, dy)
            off = math.sqrt(max(r * r - chord * chord / 4.0, 0.0)) * (1 if r > 0 else -1)
            cx, cy = (x0 + x1) / 2.0 - dy / chord * off, (y0 + y1) / 2.0 + dx / chord * off
            a0 = math.atan2(y0 - cy, x0 - cx)
            turn = 2.0 * math.asin(min(1.0, chord / 2.0 / abs(r))) * (1 if r > 0 else -1)
            out += [(cx + abs(r) * math.cos(a0 + turn * k / 60), cy + abs(r) * math.sin(a0 + turn * k / 60)) for k in range(1, 60)]
        out.append((x1, y1))
    assert math.dist(out[0], out[-1]) < 0.01
    return out


def area(p):
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, p[1:])) / 2.0


def solid(h, eid):
    return solids.Shapes(h).solid(h["elements"][eid])


def filled(body, point):
    tiny = mf.Manifold.cube([0.4, 0.4, 0.4], True).translate([float(c) for c in point])
    return (body ^ tiny).volume() > 0.032


def frame(h, eid):
    """X along the piece from its cut start, Y up the web, Z towards the front, right-handed as the standard draws it; and the back lower corner."""
    e = h["elements"][eid]
    start, _end = DT.cut_axis(h, e)
    _a, t, _side, up = S.frame(h, e)
    front = np.cross(t, up)
    return start - up * e["profile"]["d"] / 2.0 - front * e["profile"]["w"] / 2.0, t, up, front


def test_every_section_has_the_weight_its_standard_prints():
    rows = steelsections.sections()
    cat = S.catalogue()
    assert len(cat) > 450
    for name, v in rows.items():
        worked = S.area(v) * 7.85e-3
        assert worked == pytest.approx(v["listed"], rel=0.03 if name[0] == "C" and name[1].isdigit() else 0.015), name
    known = {"HEA450": 140, "HEB1000": 314, "HEM300": 238, "UB457X191X67": 67.1, "UC203X203X46": 46.1, "PFC200X90X30": 29.7, "W12X26": 26 * 1.488, "W36X150": 150 * 1.488, "HSS6X6X1/4": 19.02 * 1.488, "L100X10": 15.0, "IPE300": 42.2}
    for name, kg in known.items():
        assert cat[name]["mass"] == pytest.approx(kg, rel=0.004), name


def test_a_slot_stands_in_the_file_where_it_is_in_the_plate():
    h, c, b = house(column((0, 0), "HEB300"), beam((0, 0), (0, 6000), "IPE400"))
    cn = M.add(h, {"kind": "connection", "type": "fin", "members": [c, b], "bolts": {"rows": 3, "cols": 1, "d": 20}, "slot": 24, "grout": 0})
    pl = DT.all_parts(h)[cn["id"]]["plates"][0]
    _head, holes, _loops = read(NC.plate(pl))
    assert len(holes) == 3
    for face, d, ends in holes:
        assert d == 22.0 and len(ends) == 2 and math.dist(*ends) == pytest.approx(24.0)
        mid = np.mean(ends, axis=0)
        assert any(math.dist(mid, (q["x"] + pl["w"] / 2.0, q["y"] + pl["h"] / 2.0)) < 0.02 for q in pl["holes"])


def test_a_grout_hole_is_a_whole_circle_and_a_plate_header_is_a_sheet():
    h, c = house(column((0, 0), "UC254X254X89"))
    cn = M.add(h, {"kind": "connection", "type": "baseplate", "members": [c], "grout": 80, "plate": {"t": 30, "w": 500, "h": 450}})
    head, _holes, loops = read(NC.plate(DT.all_parts(h)[cn["id"]]["plates"][0]))
    ring = next(p for b, _f, p in loops if b == "IK")
    assert area(ring) == pytest.approx(-math.pi * 40.0 ** 2, rel=0.002)
    assert (head[7], [float(v) for v in head[8:13]]) == ("B", [500.0, 450.0, 0.0, 0.0, 30.0]) and float(head[14]) == pytest.approx(235.5)


@pytest.mark.parametrize("length,lost", [(80, 0.0), (300, None)])
def test_copes_with_a_radius_and_an_angled_end_are_cut_the_same_in_the_file_and_in_the_solid(length, lost):
    h, b = house(beam((0, 0), (3000, 0), "UB406X178X60", cuts=[{"type": "cope", "end": "start", "flange": "top", "length": 100, "depth": 60, "radius": 15}, {"type": "cope", "end": "end", "flange": "bottom", "length": length, "depth": 40},
                                                                {"type": "angle", "end": "end", "web": 20}]))
    e = h["elements"][b]
    _head, _holes, loops = read(NC.member(h, e))
    web = next(p for _b, f, p in loops if f == "v")
    d = e["profile"]["d"]
    lost = 40 * length - math.tan(math.radians(20)) * (d * d - (d - 40) ** 2) / 2.0 if lost is None else lost
    want = 3000 * d - (100 * 60 - (1 - math.pi / 4) * 15 ** 2) - math.tan(math.radians(20)) * d * d / 2.0 - lost
    assert area(web) == pytest.approx(want, rel=0.0005)
    o, t, up, front = frame(h, b)
    turned = solid(h, b).translate([float(-v) for v in o]).transform(np.column_stack([np.vstack([t, up, front]), [0, 0, 0]]))
    assert turned.slice(e["profile"]["w"] / 2.0).area() == pytest.approx(area(web), rel=0.0005)
    for face, y in (("o", d - 1.0), ("u", 1.0)):
        flange = next(p for _b, f, p in loops if f == face)
        got = turned.transform(np.array([[1, 0, 0, 0], [0, 0, 1, 0], [0, -1, 0, 0]], float)).slice(-y)
        assert got.area() == pytest.approx(area(flange), rel=0.001)


@pytest.mark.parametrize("end,sign", [("start", 1), ("end", -1)])
def test_an_angled_end_takes_off_the_whole_triangle_and_has_the_sign_of_the_standard(end, sign):
    h, b = house(beam((0, 0), (3000, 0), "IPE400"))
    whole = solid(h, b).volume()
    M.edit(h, b, {"cuts": [{"type": "angle", "end": end, "web": 45}]})
    body = solid(h, b)
    section = whole / 3000.0
    assert whole - body.volume() == pytest.approx(section * 200.0, rel=1e-6)
    head, _holes, loops = read(NC.member(h, h["elements"][b]))
    cuts = [float(v) for v in head[16:20]]
    assert cuts == [45.0 if end == "start" else 0.0, -45.0 if end == "end" else 0.0, 0.0, 0.0] and not loops
    M.edit(h, b, {"cuts": [{"type": "angle", "end": end, "flange_angle": 15}]})
    slant = [float(v) for v in read(NC.member(h, h["elements"][b]))[0][18:20]]
    assert [abs(v) for v in slant] == ([15.0, 0.0] if end == "start" else [0.0, 15.0])
    o, t, up, front = frame(h, b)
    x = 5.0 if end == "start" else 2995.0
    far = filled(solid(h, b), o + t * x + up * 5.0 + front * 178.0)
    near = filled(solid(h, b), o + t * x + up * 5.0 + front * 2.0)
    assert far != near and far == ((slant[0] if end == "start" else -slant[1]) > 0)


def test_the_holes_of_a_channel_are_through_its_web_and_right_handed_in_the_file():
    h, c, b = house(column((0, 0), "HEA300"), beam((0, 0), (6000, 0), "PFC300X90X41"))
    M.add(h, {"kind": "connection", "type": "fin", "members": [c, b], "bolts": {"rows": 3, "cols": 1, "d": 20, "pitch": 70}})
    M.edit(h, c, {"rotation": 90})
    body, plain = solid(h, b), solid({**h, "elements": {b: h["elements"][b]}}, b)
    e = h["elements"][b]
    first, last = DT.cut_axis(h, e)
    away = plain.volume() / 6000.0 * float(np.linalg.norm(last - first)) - body.volume()
    assert away == pytest.approx(3 * math.pi * 11.0 ** 2 * 9.0, rel=0.02)
    _head, holes, _loops = read(NC.member(h, e))
    _a, t, side, up = S.frame(h, e)
    zero = first + up * e["profile"]["d"] / 2.0 - side * e["profile"]["w"] / 2.0
    assert len(holes) == 3 and {f for f, _d, _e in holes} == {"v"}
    for _f, _d, ends in holes:
        at = zero + t * ends[0][0] - up * ends[0][1] + side * 4.5
        assert not filled(body, at) and filled(body, at + t * 13.0)


def frame_of_three():
    h, c1, c2, c3 = house(*(column((x, 0), "UC254X254X89") for x in (0, 6000, 12000)))
    b1 = M.add(h, beam((0, 0), (6000, 0), "UB305X165X40"))["id"]
    b2 = M.add(h, beam((12000, 0), (6000, 0), "UB305X165X40"))["id"]
    DT.autopilot(h, {"caps": False})
    return h, (c1, c2, c3), (b1, b2)


def test_equal_parts_share_one_mark_with_a_quantity_before_they_are_numbered():
    h, (c1, c2, c3), (b1, b2) = frame_of_three()
    files = dict(NC.pieces(h))
    assert b2 not in files and read(files[b1])[0][5] == "2" and read(files[c1])[0][5] == "2" and c3 not in files and read(files[c2])[0][5] == "1"
    L = F.lists(h)
    rows = {r["mark"]: r for r in L["members"]}
    assert rows[b1]["ids"] == [b1, b2] and rows[b1]["count"] == 2 and rows[b1]["mass_kg"] == pytest.approx(2 * rows[b1]["each_kg"], abs=0.01) and L["totals"]["members"] == 5
    assert {tuple(a["ids"]) for a in L["assemblies"]} == {(b1, b2), (c1, c3), (c2,)}


def test_a_member_turned_end_for_end_is_the_same_piece_and_a_mirrored_one_is_not():
    cope = {"type": "cope", "flange": "top", "length": 100, "depth": 40}
    h, a, b, c, d, e = house(beam((0, 0), (3000, 0), "UB305X165X40", cuts=[{**cope, "end": "start"}]), beam((0, 1000), (3000, 1000), "UB305X165X40", cuts=[{**cope, "end": "end"}]),
                             beam((0, 2000), (3000, 2000), "UB305X165X40", cuts=[{**cope, "end": "start", "flange": "bottom"}]), beam((0, 3000), (3000, 3000), "PFC200X75X23", cuts=[{**cope, "end": "start"}]),
                             beam((0, 4000), (3000, 4000), "PFC200X75X23", cuts=[{**cope, "end": "end"}]))
    of = K.numbers(h)["of"]
    assert of[a] == of[b] == of[c] and of[d] != of[e]
    turned = M.add(h, beam((0, 5000), (3000, 5000), "PFC200X75X23", cuts=[{**cope, "end": "end", "flange": "bottom"}]))["id"]
    assert K.numbers(h)["of"][turned] == K.numbers(h)["of"][d]
    M.edit(h, b, {"grade": "S275"})
    assert K.numbers(h)["of"][b] != K.numbers(h)["of"][a]


def test_marks_stay_when_something_else_changes():
    h, (c1, c2, c3), (b1, b2) = frame_of_three()
    K.number(h)
    N = K.numbers(h)
    of, whole = N["of"], N["assembly_of"]
    assert of[b1] == of[b2] and of[c1] == of[c3] != of[c2] and whole[b1] == whole[b2] and whole[c1] == whole[c3] != whole[c2]
    files = dict(NC.pieces(h))
    assert read(files[of[b1]])[0][3:6] == [of[b1], "S355", "2"] and len(files) == len(N["parts"])
    assert sum(int(read(t)[0][5]) for t in files.values()) == 5 + sum(len(P["plates"]) for P in DT.all_parts(h).values())
    M.edit(h, b2, {"cuts": [{"type": "notch", "end": "start", "flange": "top", "length": 90}]})
    M.add(h, beam((0, 9000), (4000, 9000), "HEA200"))
    assert K.numbers(h)["changed"] == 4
    K.number(h)
    after = K.numbers(h)
    assert after["changed"] == 0 and after["of"][b2] != of[b1]
    assert {k: v for k, v in after["of"].items() if k in of and k != b2} == {k: v for k, v in of.items() if k != b2}
    assert {k: v for k, v in after["assembly_of"].items() if k in whole and k != b2} == {k: v for k, v in whole.items() if k != b2}


def test_the_lists_state_gross_and_net_and_the_bars_are_cut_from_stock():
    h, c, b = house(column((0, 0), "HEB300"), beam((0, 0), (6000, 0), "IPE400", cuts=[{"type": "cope", "end": "end", "flange": "top", "length": 100, "depth": 50}]))
    M.edit(h, c, {"rotation": 90})
    M.add(h, {"kind": "connection", "type": "fin", "members": [c, b], "bolts": {"rows": 4, "cols": 1, "d": 20, "pitch": 70}})
    row = next(m for m in F.lists(h)["members"] if m["mark"] == b)
    length = 6000.0 - 150.0 - 10.0
    lost = 180 * 13.5 * 100 + 8.6 * (50 - 13.5) * 100 + 4 * math.pi * 11 ** 2 * 8.6
    assert row["length_mm"] == length and row["mass_kg"] == pytest.approx(66.3 * length / 1000.0, abs=0.02)
    assert row["mass_kg"] - row["net_kg"] == pytest.approx(lost * 7.85e-6, abs=0.02)

    for x in (0, 500, 1000):
        M.add(h, beam((x, 9000), (x, 12900), "IPE400"))
    cut = F.cutting(h, [6000, 12000], 5.0)
    ipe = [q for q in cut["bars"] if q["profile"] == "IPE400"]
    assert sorted(len(q["pieces"]) for q in ipe) == [1, 3] or sorted(len(q["pieces"]) for q in ipe) == [2, 2]
    for q in ipe:
        assert sum(p["length_mm"] for p in q["pieces"]) + 5.0 * (len(q["pieces"]) - 1) + q["rest_mm"] == pytest.approx(q["stock_mm"])


def test_the_nc1_command_writes_the_files_of_the_shop(doc, tmp_path):
    c = doc.post("/building/elements", column((0, 0), "HEB300"))["result"]["id"]
    b = doc.post("/building/elements", beam((0, 0), (0, 6000), "IPE400"))["result"]["id"]
    doc.post("/building/steel/connections", {"type": "fin", "members": [c, b]})
    doc.post("/building/steel/connections", {"type": "baseplate", "members": [c]})
    doc.post("/building/steel/marks", {})
    doc.command("bnc1", folder=str(tmp_path / "nc"))
    files = {p.stem: read(p.read_text())[0] for p in (tmp_path / "nc").glob("*.nc1")}
    marks = doc.get("/building/steel/marks")
    assert set(files) == {g["mark"] for g in marks["parts"]} and len(files) == 4
    assert {v[6] for v in files.values()} == {"HEB300", "IPE400", "PL10", "PL25"}


def test_the_reader_takes_the_lines_of_the_published_description():
    got = NC.parse("ST\n  1\n  2\n  3\n  4\n  S235\n  1\n  PL20\n  B\n  2000.00\n  400.00\nBO\n  v100.00u100.00 18.0 0.0\n  v 100.00u100.00s18.0 12.0\n  v 1512.00o 144.00 24.00 0.00l 100.00 60.00 10.00\n"
                   "AK\n  v 100.00u 200.00 0.00\n 100.00 140.00 -20.00\n 100.00 120.00t -20.00\n 80.00 120.00 0.00\n 0.00 120.00 0.00\n 0.00 0.00 0.00\n 300.00 0.00 0.00\n 300.00 200.00 0.00\n 100.00 200.00 0.00\nEN\n")
    assert [(q["x"], q["y"], q["d"], q["depth"]) for q in got["holes"]] == [(100, 100, 18, 0), (100, 100, 18, 12), (1512, 144, 24, 0)]
    assert (got["holes"][2]["slot"], got["holes"][2]["slot_w"], got["holes"][2]["slot_angle"]) == (100, 60, 10)
    ring = NC.traced([(p["x"], p["y"], p["r"]) for p in got["contours"][0]["pts"]])
    assert area(ring) == pytest.approx(300 * 200 - 100 * 80 + (1 - math.pi / 4) * 400, rel=0.0005)


def test_a_shop_drawing_shows_the_cut_shape_the_heights_of_the_holes_and_the_leg_of_the_weld():
    from app.building import drawings as D

    h, c, g = house(column((0, 0), "HEB300", rotation=90), beam((0, 0), (5000, 0), "IPE400"))
    s = M.add(h, beam((2500, 0), (2500, 3000), "UB254X146X31", cuts=[{"type": "angle", "end": "end", "web": 25}]))["id"]
    DT.autopilot(h, {"beam_column": "endplate"})
    K.number(h)
    seen = D._member(h, s, 10)[0]
    front = next(q for q in seen if q["k"] == "pg")["pts"]
    d, L = 251.4, np.linalg.norm(np.subtract(*DT.cut_axis(h, h["elements"][s])))
    assert min(abs(x - (L - d * math.tan(math.radians(25)))) + abs(y) for x, y in front) < 0.01
    said = [q["s"] for q in seen if q["k"] == "t"]
    assert any("2 x d22 in the web" in q for q in said) and any(q.startswith(K.numbers(h)["of"][s]) for q in said) and "45" in said
    whole = [q["s"] for q in D.assembly(h, g, 20) if q["k"] == "t"]
    assert "z6" in whole and any(q == "Assembly B101, 1 off" for q in whole) and "2327" in whole


def test_an_angle_brace_is_bolted_through_its_leg_and_holds_what_the_standard_gives_one_leg():
    from app.building import strength

    h, c, b = house(column((0, 0), "HEB200", rotation=90), beam((0, 0), (4000, 0), "L100X10", z=300, z2=3300))
    DT.autopilot(h, {"bases": False, "caps": False})
    cn = next(e for e in h["elements"].values() if e["kind"] == "connection")
    M.edit(h, cn["id"], {"forces": {"N": 150}})
    e = h["elements"][b]
    first, last = DT.cut_axis(h, e)
    plain = solid({**h, "elements": {b: e}}, b).volume() / float(np.linalg.norm(np.subtract(*S.axis(h, e)))) * float(np.linalg.norm(last - first))
    assert plain - solid(h, b).volume() == pytest.approx(3 * math.pi * 11 ** 2 * 10, rel=0.02)
    clash = solid(h, b) ^ DT.solid(h, h["elements"][cn["id"]], bolts=False)
    assert clash.volume() < 1.0
    row = next(r for r in strength.all_rows(h) if r["check"] == "brace at the bolts (one leg)")
    beta = 0.5 + 0.2 * (70 / 22 - 2.5) / 2.5
    assert row["resistance"] == pytest.approx(beta * (S.catalogue()["L100X10"]["area"] - 220) * 490 / 1.25 / 1000, rel=0.02)


def test_a_connection_added_by_hand_copes_the_beam_it_carries(doc):
    main = doc.post("/building/elements", beam((0, 0), (6000, 0), "UB533X210X92"))["result"]["id"]
    small = doc.post("/building/elements", beam((3000, 0), (3000, 4000), "UB305X165X40"))["result"]["id"]
    got = doc.post("/building/steel/connections", {"type": "fin", "members": [main, small], "bolts": {"rows": 3, "cols": 1, "d": 20, "pitch": 70}})["result"]
    assert got["copes"] == 1
    from app.building.model import header
    from app.doc.service import service

    h = header(service.get(doc.id).drawing)
    assert (solid(h, main) ^ solid(h, small)).volume() < 1.0 and (solid(h, main) ^ DT.solid(h, h["elements"][got["id"]], bolts=False)).volume() < 1.0
    assert all(r["ok"] for r in DT.checks(h))
