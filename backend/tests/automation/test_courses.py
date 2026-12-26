"""Every step of every lesson: the engine sees that it is open, carries it out, and sees that it is done; the files a course ends with are read back."""
import csv
import math
import xml.etree.ElementTree as ET
import zipfile

import pytest

from tests.support.engine import Doc, Refused

BASE = "/api/demos/courses"


@pytest.fixture()
def pupil(engine):
    made = []

    class Pupil:
        def __init__(self, course, lesson, step=0):
            self.at = "%s/%s/%s" % (BASE, course, lesson)
            got = engine.post(self.at + "/start", {"step": step})
            self.doc = Doc(engine, got["doc"])
            made.append(self.doc)
            self.step, self.mark, self.waiting, self.files, self.over = got["step"], got["mark"], got["waiting"], [], False

        def ask(self, what, **more):
            got = engine.post("%s/%s" % (self.at, what), {"doc": self.doc.id, "step": self.step, "mark": self.mark, **more})
            self.step, self.mark, self.over = got["step"], got["mark"], got.get("over", False)
            self.files += got.get("files", [])
            return got

    yield Pupil
    for d in made:
        engine.raw("POST", d.url("/close"), json={"force": True})


def courses(engine):
    return engine.get(BASE)["courses"]


def plain(kernel):
    from app.demos.courses.catalogue import COURSES

    return [(c.id, l.id) for c in COURSES for l in c.lessons if l.kernel is kernel]


def walk(engine, pupil, course, lesson):
    total = len(next(l for c in courses(engine) if c["id"] == course for l in c["lessons"] if l["id"] == lesson)["steps"])
    p = pupil(course, lesson)
    assert p.step == 0 and not p.waiting
    seen = 0
    while not p.over:
        assert p.ask("look")["passed"] == 0, "step %d counts as done before it was" % (p.step + 1)
        assert p.ask("do")["passed"] >= 1, "step %d is not done after it was carried out" % (seen + 1)
        seen += 1
        assert seen <= total
    assert p.step == total
    return p


@pytest.mark.parametrize("course, lesson", plain(False))
def test_each_step_is_open_then_carried_out_then_done(engine, pupil, course, lesson):
    walk(engine, pupil, course, lesson)


@pytest.mark.kernel
@pytest.mark.parametrize("course, lesson", plain(True))
def test_each_step_on_a_solid_is_open_then_carried_out_then_done(engine, kernel, pupil, course, lesson):
    walk(engine, pupil, course, lesson)


def test_there_is_a_course_for_every_trade_and_each_ends_with_a_file():
    from app.demos.courses.catalogue import COURSES

    assert [c.id for c in COURSES] == ["plan", "bracket", "pushpull", "print", "building", "review", "takeoff", "civil", "steel", "agents"]
    assert all(2 <= len(c.lessons) <= 5 and all(2 <= len(l.steps) <= 11 for l in c.lessons) for c in COURSES)
    assert all(any(s.writes for l in c.lessons for s in l.steps) for c in COURSES)
    texts = [t for c in COURSES for l in c.lessons for s in l.steps for t in (c.title, c.line, c.end, l.title, l.line, s.title, s.text)]
    assert all(t.strip() and "\u2014" not in t for t in texts)


def test_a_wrong_drawing_does_not_pass_and_the_right_one_drawn_by_hand_does(pupil):
    p = pupil("plan", "plan")
    p.doc.type("LINE", "0,0", "100,0", "")
    assert p.ask("look")["step"] == 0
    p.doc.type("RECTANG", "0,0", "6000,4000")
    assert p.ask("look")["step"] == 1
    p.doc.type("RECTANG", "7000,0", "8000,1000")
    assert p.ask("look")["step"] == 1
    p.doc.type("RECTANG", "200,200", "5800,3800")
    assert p.ask("look")["step"] == 3


def test_a_step_done_for_the_person_is_one_undo_and_can_be_done_again(pupil):
    p = pupil("steel", "frame")
    p.ask("do")
    kinds = lambda: [e["kind"] for e in p.doc.get("/building")["elements"]]
    assert kinds() == ["column"] * 4
    p.doc.post("/undo")
    assert kinds() == []
    p.step = 0
    assert p.ask("do")["step"] == 1 and kinds() == ["column"] * 4


def test_a_lesson_starts_again_at_the_step_where_it_was_left(pupil):
    p = pupil("plan", "plan", 4)
    assert p.step == 4
    assert p.doc.kinds() == {"lwpolyline": 2, "line": 1, "dimension": 1}
    assert p.doc.entities("dimension")[0]["measurement"] == pytest.approx(6000)
    assert p.ask("look")["step"] == 4


def test_a_lesson_on_solids_waits_for_the_kernel_and_is_prepared_when_it_comes(engine, monkeypatch):
    from app.demos import service

    monkeypatch.setattr(service, "_kernel", lambda: False)
    at = BASE + "/pushpull/copies"
    got = engine.post(at + "/start", {})
    d = Doc(engine, got["doc"])
    try:
        assert got["waiting"] and got["mark"] is None
        assert engine.post(at + "/prepare", {"doc": d.id})["waiting"]
        assert engine.post(BASE + "/bracket/bracket/start", {})["waiting"] is False
        built = []
        monkeypatch.setattr(service, "_kernel", lambda: True)
        monkeypatch.setattr(service, "_build", lambda l, doc, step: built.append((l.id, doc.id, step)))
        got = engine.post(at + "/prepare", {"doc": d.id})
        assert built == [("copies", d.id, 0)] and not got["waiting"]
    finally:
        engine.raw("POST", d.url("/close"), json={"force": True})


def test_the_plan_comes_out_at_its_scale_on_the_sheet_and_the_takeoff_measures_true_sizes(engine, pupil):
    from pypdf import PdfReader
    from pypdf.generic import ContentStream

    p = walk(engine, pupil, "plan", "sheet")
    reader = PdfReader(p.files[0])
    page = reader.pages[0]
    assert (float(page.mediabox.width), float(page.mediabox.height)) == pytest.approx((420 / 25.4 * 72, 297 / 25.4 * 72), abs=0.5)
    drawn = [[float(v) / 72 * 25.4 for v in o] for o, op in ContentStream(page.get_contents(), reader).operations if op in (b"m", b"l")]
    long = [abs(b[0] - a[0]) for a, b in zip(drawn, drawn[1:]) if abs(a[1] - b[1]) < 1e-3]
    assert any(v == pytest.approx(6000 / 50, abs=0.01) for v in long) and any(v == pytest.approx(5600 / 50, abs=0.01) for v in long)
    t = walk(engine, pupil, "takeoff", "measure")
    got = {i["name"]: i for i in t.doc.get("/review")["takeoff"]["items"]}
    assert got["Floor"]["quantity"] == pytest.approx(3.36 * 3.6, rel=0.001)
    assert got["Corner beads"]["quantity"] == 4
    with zipfile.ZipFile(t.files[0]) as z:
        assert any(n.startswith("xl/worksheets/") for n in z.namelist())


def test_the_civil_course_reads_the_ground_true_and_balances_the_pad(engine, pupil):
    from app.demos.courses import samples

    with open(samples.ground_csv(), encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    x, y = 60.0, 50.0
    z = next(float(r["Elevation"]) for r in rows if float(r["Easting"]) == x and float(r["Northing"]) == y)
    p = walk(engine, pupil, "civil", "ground")
    spot = p.doc.post("/site/do/spots", {"points": [[x * 1000, y * 1000]], "surface": ""})["result"]["spots"][0]
    assert spot["z"] / 1000 == pytest.approx(z, abs=0.002)
    pad = p.doc.get("/site")["pads"][0]
    v = p.doc.get("/site/pads/%s/volume" % pad["id"])
    assert v["cut_m3"] == pytest.approx(v["fill_m3"], abs=0.5) and v["cut_m3"] > 1
    root = ET.parse(p.files[0]).getroot()
    assert len(root.findall(".//{*}Surface")) == 1


@pytest.mark.kernel
def test_the_box_of_the_course_has_its_walls_floor_and_lid(engine, kernel, pupil):
    p = walk(engine, pupil, "pushpull", "box")
    sizes = sorted(p.doc.get("/solids/%d/massprops" % b["handle"])["volume"] for b in p.doc.get("/solids")["bodies"])
    corners = (4 - math.pi) * 25
    assert sizes == pytest.approx([120 * 80 * 3, (120 * 80 - corners) * 50 - 114 * 74 * 47], rel=1e-6)


def test_an_agent_lists_opens_and_checks_a_lesson_by_command(engine, doc):
    got = doc.command("lesson", action="list")["result"]["courses"]
    assert len(got) == 10 and got[0]["lessons"][0]["steps"][0] == "Draw the outside of the walls"
    made = doc.command("lesson", action="open", course="plan", lesson="plate", step=3)["result"]
    other = Doc(engine, engine.get("/api/docs/%s" % made["doc"]))
    try:
        assert len(other.entities("circle")) == 4
        told = other.command("lesson", action="look", course="plan", lesson="plate")["result"]
        assert (told["step"], told["of"], told["next"]["title"]) == (3, 5, "Make the plate 40 longer")
    finally:
        engine.raw("POST", other.url("/close"), json={"force": True})
    assert "There is no lesson nothing" in doc.command("lesson", action="open", course="plan", lesson="nothing")["error"]


def test_an_unknown_lesson_and_a_finished_one_are_refused_in_plain_words(engine, pupil):
    with pytest.raises(Refused, match="There is no course tea"):
        engine.post(BASE + "/tea/pot/start", {})
    p = pupil("agents", "lines", 9)
    assert p.ask("look")["over"]
    with pytest.raises(Refused, match="finished"):
        p.ask("do")


def test_the_start_page_names_the_courses_as_the_engine_does(engine, repo):
    text = (repo / "frontend/src/ui/guide/sessions/index.ts").read_text(encoding="utf-8")
    for c in courses(engine):
        assert "id: '%s', title: '%s', line: '%s'" % (c["id"], c["title"], c["line"]) in text


def test_a_lesson_opens_on_its_place_clear_of_the_card(engine):
    got = engine.post(BASE + "/plan/plan/start", {"beside": 0.25})
    d = Doc(engine, got["doc"])
    try:
        view = d.snapshot()["view"]
        assert view["height"] == pytest.approx(6400) and view["center"][:2] == pytest.approx([3000 + 0.25 * 6400, 2000])
    finally:
        engine.raw("POST", d.url("/close"), json={"force": True})
