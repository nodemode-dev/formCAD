"""A step is noticed however the person does it: files under any name in any folder, and only what the step asks for."""
import pytest

from tests.support.engine import Doc

BASE = "/api/demos/courses"


def writing(kernel):
    from app.demos.courses.catalogue import COURSES

    return [(c.id, l.id, n) for c in COURSES for l in c.lessons if l.kernel is kernel for n, s in enumerate(l.steps) if s.writes]


@pytest.fixture()
def begin(engine):
    made = []

    def start(course, lesson, step=0):
        got = engine.post("%s/%s/%s/start" % (BASE, course, lesson), {"step": step})
        d = Doc(engine, got["doc"])
        made.append(d)

        def look(**more):
            return engine.post("%s/%s/%s/look" % (BASE, course, lesson), {"doc": d.id, "step": step, "mark": got["mark"], **more})
        return d, look

    yield start
    for d in made:
        engine.raw("POST", d.url("/close"), json={"force": True})


def saved_elsewhere(begin, tmp_path, monkeypatch, course, lesson, step):
    from app.demos.courses.catalogue import lesson as find
    from app.demos.courses.kit import Desk
    from app.doc.service import service

    d, look = begin(course, lesson, step)
    assert look()["passed"] == 0
    place = tmp_path / "Meine Dateien, neu"
    place.mkdir()
    (place / "notes.txt").write_text("nothing to do with it")
    assert look()["passed"] == 0
    monkeypatch.setattr(Desk, "target", lambda self, name: str(place / ("a b.c" + name[name.rindex("."):])))
    find(course, lesson).steps[step].do(Desk(service.get(d.id)))
    saved = next(p for p in place.iterdir() if p.name != "notes.txt")
    assert look(made=["Saved %s · 2 comments" % saved] if course == "review" else [])["passed"] == 1


@pytest.mark.parametrize("course, lesson, step", writing(False))
def test_a_file_saved_under_another_name_is_noticed_without_a_message(begin, tmp_path, monkeypatch, course, lesson, step):
    saved_elsewhere(begin, tmp_path, monkeypatch, course, lesson, step)


@pytest.mark.kernel
@pytest.mark.parametrize("course, lesson, step", writing(True))
def test_a_model_saved_under_another_name_is_noticed_without_a_message(begin, kernel, tmp_path, monkeypatch, course, lesson, step):
    saved_elsewhere(begin, tmp_path, monkeypatch, course, lesson, step)


def test_a_price_of_an_earlier_try_does_not_do_the_step(begin):
    d, _ = begin("takeoff", "bid", 2)
    assert {i["unit_cost"] for i in d.get("/review")["takeoff"]["items"]} == {42.0, 9.5}
    _, look = begin("takeoff", "bid")
    assert look()["passed"] == 0


def test_only_a_true_size_of_the_large_room_is_a_checked_size(begin):
    d, look = begin("review", "markup", 3)
    page = {"set": d.get("/review")["sets"][0]["id"], "page": 1, "kind": "dimension", "text": ""}
    d.post("/review/marks", {**page, "pts": [[74, 175], [199.66, 175]]})
    assert look()["passed"] == 0
    d.post("/review/marks", {**page, "pts": [[74, 150], [141.2, 151]]})
    assert look()["passed"] == 1


def test_the_beams_go_all_the_way_round(begin):
    d, look = begin("steel", "frame", 1)
    ring = [[0, 0], [6000, 0], [6000, 6000], [0, 6000], [0, 0]]
    for n in (0, 2, 1):
        d.post("/building/elements", {"kind": "beam", "start": ring[n], "end": ring[n + 1], "z": 4000, "profile": "IPE300"})
        assert look()["passed"] == 0
    d.post("/building/elements", {"kind": "beam", "start": ring[3], "end": ring[4], "z": 4000, "profile": "IPE300"})
    assert look()["passed"] == 1
