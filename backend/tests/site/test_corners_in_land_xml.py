import math

import pytest

from app.site import align

M = 1000.0
HEAD = '<?xml version="1.0"?><LandXML xmlns="http://www.landxml.org/schema/LandXML-1.2" version="1.2"><Units><Metric linearUnit="meter" angularUnit="decimal degrees"/></Units><Alignments>'


def file_of(name, *parts, more=""):
    return HEAD + '<Alignment name="%s" length="1" staStart="0"><CoordGeom>%s</CoordGeom>%s</Alignment></Alignments></LandXML>' % (name, "".join(parts), more)


def ne(p):
    return "%.4f %.4f" % (p[1], p[0])


def line(a, b, attrs=""):
    return "<Line %s><Start>%s</Start><End>%s</End></Line>" % (attrs, ne(a), ne(b))


def chain(pts):
    return "".join(line(a, b) for a, b in zip(pts, pts[1:]))


def nearest(al, p):
    return min(math.hypot(q["x"] / M - p[0], q["y"] / M - p[1]) for q in align.walk(al, 100.0))


ROADS = {
    "corner": [(0, 0), (100, 0), (100, 50)],
    "zigzag": [(500000, 4000000), (500100, 4000000), (500150, 4000080), (500150, 4000200), (500090, 4000230)],
    "slight": [(0, 0), (100, 0), (200, 0.3), (300, 0.3)],
    "nearly back": [(0, 0), (100, 0), (3, 12)],
    "straight point": [(0, 0), (50, 0), (100, 0), (100, 50)],
}


@pytest.mark.parametrize("name", list(ROADS))
def test_a_road_of_lines_keeps_every_corner_where_the_file_puts_it(name):
    pts = ROADS[name]
    d = align.from_landxml(file_of(name, chain(pts)))
    assert d["left_out"] == []
    al = d["alignments"][0]
    end = align.walk(al, 100.0)[-1]
    assert (end["x"] / M, end["y"] / M) == pytest.approx(pts[-1], abs=0.001)
    assert max(nearest(al, p) for p in pts) < 0.06
    run = sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))
    s = align.stations(al)
    assert (s[-1] - s[0]) / M == pytest.approx(run, abs=0.02 * len(pts))


def test_a_corner_between_a_line_and_a_curve_leaves_the_road_out_by_name():
    curve = '<Curve rot="ccw" radius="50" length="%.6f"><Start>%s</Start><Center>%s</Center><End>%s</End></Curve>' % (25 * math.pi, ne((100, 0)), ne((50, 0)), ne((50, 50)))
    d = align.from_landxml(file_of("Kinked", line((0, 0), (100, 0)), curve))
    assert d["alignments"] == [] and d["left_out"][0]["name"] == "Kinked" and "part 2 would end" in d["left_out"][0]["why"]


def test_lines_that_do_not_join_leave_the_road_out():
    d = align.from_landxml(file_of("Gap", line((0, 0), (100, 0)), line((100, 9), (100, 50))))
    assert d["alignments"] == [] and "do not join" in d["left_out"][0]["why"]


def test_a_smooth_road_with_rounded_numbers_and_a_short_first_part_stays():
    a = math.radians(40)
    p = [(0, 0), (0.70, 0.01), (0.70 + 80, 1.15)]
    d = align.from_landxml(file_of("Short start", chain(p)))
    assert d["left_out"] == []
    end = align.walk(d["alignments"][0], 1000.0)[-1]
    assert (end["x"] / M, end["y"] / M) == pytest.approx(p[-1], abs=0.06)
    q1, q2 = (100, 0), (100 + 80 * math.sin(a), 80 * (1 - math.cos(a)))
    q3 = (q2[0] + 300 * math.cos(a), q2[1] + 300 * math.sin(a))
    curve = '<Curve rot="ccw" radius="80.00" length="55.85"><Start>%s</Start><End>%s</End></Curve>' % (ne(q1), ne(q2))
    d = align.from_landxml(file_of("Smooth", line((0, 0), q1), curve, line(q2, q3)))
    assert d["left_out"] == [] and [e["type"] for e in d["alignments"][0]["elements"]] == ["line", "arc", "line"]


def test_a_cornered_road_in_feet_can_be_changed_afterwards(engine, tmp_path):
    path = tmp_path / "feet.xml"
    path.write_text(file_of("Feet", chain(ROADS["nearly back"])).replace('<Metric linearUnit="meter"', '<Imperial linearUnit="foot"'), encoding="utf-8")
    doc = engine.new_doc(template="bim")
    doc.post("/site/landxml/import", {"path": str(path)})
    a = doc.get("/site")["alignments"][0]
    doc.put("/site/alignments/" + a["id"], {"elements": a["elements"], "start": a["start"], "bearing": a["bearing"]})
    end = doc.get("/site/alignments/" + a["id"], step=1000)["axis"][-1]
    assert (end[1] / 304.8, end[2] / 304.8) == pytest.approx((3, 12), abs=0.01)


def test_a_cornered_road_goes_through_the_program_and_comes_back(engine, tmp_path):
    path, out = tmp_path / "in.xml", tmp_path / "out.xml"
    pts = ROADS["zigzag"]
    path.write_text(file_of("Zigzag", chain(pts), more='<Profile><ProfAlign name="p"><PVI>0 5</PVI><PVI>380 9</PVI></ProfAlign></Profile>'), encoding="utf-8")
    ends = []
    for source in (path, out):
        doc = engine.new_doc(template="bim")
        assert doc.post("/site/landxml/import", {"path": str(source)})["result"]["left_out"] == []
        s = doc.get("/site")
        a, o = s["alignments"][0], s["geo"]["origin"]
        got = doc.get("/site/alignments/" + a["id"], step=1000)["axis"][-1]
        ends.append((got[1] / M + o[0], got[2] / M + o[1]))
        corners = doc.post("/site/do/corners", {"id": a["id"]})["result"]["corners"]
        assert [(c["x"] / M + o[0], c["y"] / M + o[1]) for c in corners] == [pytest.approx(p, abs=0.003) for p in pts]
        assert doc.post("/site/do/alignment_save", {"id": a["id"], "corners": corners})["result"]["id"] == a["id"]
        doc.post("/site/landxml/export", {"path": str(out)})
    assert ends[0] == pytest.approx(pts[-1], abs=0.002) and ends[1] == pytest.approx(pts[-1], abs=0.002)
