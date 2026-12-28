import math

import pytest

from app.site import align

M = 1000.0
HEAD = '<?xml version="1.0"?><LandXML xmlns="http://www.landxml.org/schema/LandXML-1.2" version="1.2"><Units><Metric linearUnit="meter" angularUnit="decimal degrees"/></Units><Alignments>'


def file_of(*roads):
    return HEAD + "".join('<Alignment name="%s" length="1" staStart="0"><CoordGeom>%s</CoordGeom></Alignment>' % r for r in roads) + "</Alignments></LandXML>"


def ne(p):
    return "%.6f %.6f" % (p[1], p[0])


def road(turn, sweep, attrs="", radius=True, r=80.0, lead=100.0):
    """A line to the east, a curve of the given sweep in degrees, and a line on, with only start and end on the curve."""
    s, a = (1 if turn == "ccw" else -1), math.radians(sweep)
    p0, p1 = (500000.0, 4000000.0), (500000.0 + lead, 4000000.0)
    p2 = (p1[0] + r * math.sin(a), p1[1] + s * r * (1 - math.cos(a)))
    p3 = (p2[0] + 50 * math.cos(a), p2[1] + s * 50 * math.sin(a))
    line = lambda a, b: "<Line><Start>%s</Start><End>%s</End></Line>" % (ne(a), ne(b))
    curve = '<Curve rot="%s" %s %s><Start>%s</Start><End>%s</End></Curve>' % (turn, 'radius="%s"' % r if radius else "", attrs, ne(p1), ne(p2))
    return line(p0, p1) + curve + line(p2, p3), p3, r * a


def ends(al):
    p = align.walk(al, 5000.0)[-1]
    return p["x"] / M, p["y"] / M


@pytest.mark.parametrize("turn", ["cw", "ccw"])
@pytest.mark.parametrize("sweep", [2, 60, 135, 200, 300])
def test_a_curve_with_start_end_and_radius_alone_gets_its_true_length(turn, sweep):
    geom, last, length = road(turn, sweep)
    d = align.from_landxml(file_of(("A", geom)))
    assert d["left_out"] == []
    assert d["alignments"][0]["elements"][1]["length"] / M == pytest.approx(length, abs=1e-3)
    assert ends(d["alignments"][0]) == pytest.approx(last, abs=0.002)


def test_a_curve_without_a_radius_takes_it_from_its_angle_or_length():
    for attrs in ('delta="75"', 'length="%.6f"' % (80 * math.radians(75))):
        geom, last, length = road("ccw", 75, attrs, radius=False)
        e = align.from_landxml(file_of(("A", geom)))["alignments"][0]["elements"][1]
        assert (e["radius"] / M, e["length"] / M) == pytest.approx((80, length), abs=1e-3)


def test_a_long_way_round_is_told_by_the_angle_when_no_line_comes_before():
    a = math.radians(250)
    curve = '<Curve rot="ccw" radius="80" delta="250"><Start>%s</Start><End>%s</End></Curve>' % (ne((0, 0)), ne((80 * math.sin(a), 80 * (1 - math.cos(a)))))
    d = align.from_landxml(file_of(("A", curve)))
    assert d["alignments"][0]["elements"][0]["length"] / M == pytest.approx(80 * a, abs=1e-3)
    assert ends(d["alignments"][0]) == pytest.approx((80 * math.sin(a), 80 * (1 - math.cos(a))), abs=0.002)


@pytest.mark.parametrize("unit, value", [("radians", math.radians(250.5125)), ("grads", 250.5125 / 0.9), ("decimal dd.mm.ss", 250.3045)])
def test_the_angle_of_a_curve_is_read_in_the_unit_of_the_file(unit, value):
    a = math.radians(250.5125)
    curve = '<Curve rot="cw" radius="80" delta="%r"><Start>%s</Start></Curve>' % (value, ne((0, 0)))
    far = '<Curve rot="cw" radius="80" delta="%r"><Start>%s</Start><End>%s</End></Curve>' % (value, ne((0, 0)), ne((80 * math.sin(a), -80 * (1 - math.cos(a)))))
    for text in (curve, far):
        d = align.from_landxml(file_of(("A", text)).replace("decimal degrees", unit))
        assert d["alignments"][0]["elements"][0]["length"] / M == pytest.approx(80 * a, abs=2e-3)


def test_a_road_that_cannot_be_read_is_left_out_by_name_and_the_rest_comes_in(engine, tmp_path):
    good, _, _ = road("cw", 60)
    far = '<Curve rot="cw" radius="10"><Start>0 0</Start><End>0 100</End></Curve>'
    chain = "<Line><Start>0 0</Start><End>0 100</End></Line><IrregularLine><Start>0 100</Start><End>0 200</End></IrregularLine>"
    path = tmp_path / "roads.xml"
    path.write_text(file_of(("Good", good), ("Too far", far), ("No shape", '<Spiral rot="cw"><Start>0 0</Start><End>0 9</End></Spiral>'), ("By points", chain)), encoding="utf-8")
    doc = engine.new_doc(template="bim")
    r = doc.post("/site/landxml/import", {"path": str(path)})["result"]
    assert [a["name"] for a in doc.get("/site")["alignments"]] == ["Good"]
    assert [x["name"] for x in r["left_out"]] == ["Too far", "No shape", "By points"] and all(x["why"] for x in r["left_out"])


SHEETS = [(0.0101, 0.01, 20, s, {}) for s in (0, 50, 100, 200)] + [(0.0101, 0.01, 20, s, {"template": "lane"}) for s in (0, 20, 25)] + [(0.031, 0.01, 20, 0, {}), (0.013, -0.02, 10, 200, {}), (0.004, 0.0, 40, 0, {}), (0.0101, 0.01, 20, 0, {"paper": "A3"}), (0.0101, 0.01, 20, 0, {"vexag": 2}), (0.031, 0.01, 10, 0, {"paper": "A0"})]


@pytest.mark.parametrize("grade, tilt, every, scale, more", SHEETS)
def test_no_section_reaches_into_the_next_one(grade, tilt, every, scale, more):
    from app.site import corridor, store, templates
    from app.site import plansheets as PS

    more = dict(more)
    St = store.blank()
    pts = [[x * M, y * M, (100.93 + tilt * x + 0.004 * y) * M] for x in range(-50, 301, 10) for y in range(-60, 61, 10)]
    ground = store.add_surface(St, "", {"points": pts})["id"]
    St["alignments"]["AL1"] = align.norm({"name": "Road", "corners": [{"x": 0, "y": 0}, {"x": 235 * M, "y": 0}], "profile": [[0, 100.95 * M], [235 * M, (100.95 + 235 * grade) * M]]})
    c = corridor.make(St, {"alignment": "AL1", "surface": ground, "regions": [{"assembly": templates.find(St, more.pop("template", "country"))}]})["id"]
    for r in corridor.sections_of(St["corridors"][c]):
        at = [p[0] for p in r["design"]]
        assert (r["ground"][0][0], r["ground"][-1][0]) == pytest.approx((min(at), max(at)), abs=1.0)
    plan = PS._pages(St, {"corridor": c, "every": every * M, **more, **({"scale": scale} if scale else {})})
    for v in plan["views"]:
        k, high = float(v["scale"]), v["cell"][1]
        for p in PS.section_view(St, {**v, "name": "x"}):
            ys = [q[1] for q in p.get("pts") or [p["p"]]]
            if p["k"] == "t":
                ys.append(ys[0] + p["h"] * k * (1 if p["al"].startswith("b") else -1))
            assert math.floor((min(ys) + 1e-6) / high) == math.floor((max(ys) - 1e-6) / high), (v["scale"], p)
