import pytest

from tests.interchange.common import cmd, metric, ok

pytestmark = pytest.mark.kernel


@pytest.fixture()
def mixed(docs, kernel):
    doc = metric(docs())
    ok(doc, "box", corner=[0, 0, 0], size=[10, 20, 30])
    ok(doc, "line", points=[[0, 0], [50, 0]])
    ok(doc, "line", points=[[0, 0], [0, 50]])
    ok(doc, "text", text="note", point=[5, 5], height=2.5)
    return doc


@pytest.mark.parametrize("ext,name", [("step", "STEP"), ("iges", "IGES"), ("x_t", "Parasolid"), ("stl", "STL"), ("3mf", "3MF")])
def test_an_export_says_which_drawing_objects_are_not_in_the_file(mixed, tmp_path, ext, name):
    path = tmp_path / ("a." + ext)
    out = ok(mixed, "export", path=str(path))
    said = [w for w in out["notes"]["warnings"] if w.startswith("Not in the %s file" % name)]
    assert len(said) == 1 and "2 lines, 1 text" in said[0] and ".fcad" in said[0]
    lost = {r["what"]: r["count"] for r in out["notes"]["extra"]["left_out"] if r["fate"] == "lost"}
    assert lost["line"] == 2 and lost["text"] == 1
    assert b"note" not in path.read_bytes()


def test_the_list_can_be_asked_for_before_anything_is_written(mixed):
    got = ok(mixed, "filelosses", format="stl")["formats"]["stl"]
    assert {(r["what"], r["count"], r["fate"]) for r in got} >= {("line", 2, "lost"), ("text", 1, "lost"), ("SOLID", 1, "changed")}
    every = ok(mixed, "filelosses")["formats"]
    assert {"step", "dwg", "3dm", "ply"} <= set(every) and [r["text"] for r in every["dxf"]] == ["1 solid"]
    assert "Choose one of" in cmd(mixed, "filelosses", format="docx")["error"]


def test_a_drawing_that_fits_the_file_has_nothing_to_say(docs, kernel, tmp_path):
    doc = metric(docs())
    ok(doc, "box", corner=[0, 0, 0], size=[10, 20, 30])
    out = ok(doc, "export", path=str(tmp_path / "a.step"))
    assert out["notes"]["extra"]["left_out"] == [] and out["notes"]["warnings"] == []


def test_picked_bodies_are_written_without_a_word_about_the_rest(mixed, tmp_path):
    box = next(e["handle"] for e in mixed.entities() if e["kind"] == "solidbody")
    out = ok(mixed, "export", path=str(tmp_path / "a.step"), options={"bodies": [box]})
    assert not any(w.startswith("Not in") for w in out["notes"]["warnings"])
