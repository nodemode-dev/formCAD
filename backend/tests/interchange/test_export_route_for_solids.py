"""The export of the window writes solids as their edges, the kernel's own shape text, and says what a mesh file leaves out."""

from collections import Counter
from importlib.util import find_spec

import ezdxf
import pytest

from tests.interchange.common import metric, ok

pytestmark = [pytest.mark.kernel, pytest.mark.skipif(find_spec("app.interchange.solidlines") is None, reason="the modules for solids in files come with another change")]


@pytest.fixture()
def box(docs, kernel):
    doc = metric(docs())
    ok(doc, "box", corner=[0, 0, 0], size=[40, 30, 10])
    ok(doc, "line", points=[[100, 0], [100, 7]])
    return doc


def export(doc, path, **options):
    return doc.post("/interchange/export", {"path": str(path), "options": options})["notes"]


@pytest.mark.parametrize("name", ["box.dxf", "box.dwg"])
def test_solids_are_exported_as_edges_or_left_out(box, docs, tmp_path, name):
    told = export(box, tmp_path / name)
    assert told["converted"]["solidbody"] == 1 and any("edges only" in w for w in told["warnings"]) and not told["dropped"]
    kinds = Counter(e["kind"] for e in docs.open(tmp_path / name).entities())
    assert kinds["line"] + kinds["polyline3d"] == 13
    left = export(box, tmp_path / name, solids="leave")
    assert left["dropped"] == {"solidbody": 1}
    assert len(box.entities("solidbody")) == 1 and len(box.entities("line")) == 1


def test_a_saved_drawing_does_not_get_the_edges(box, tmp_path):
    box.post("/interchange/saveas", {"path": str(tmp_path / "saved.dxf")})
    assert len(ezdxf.readfile(tmp_path / "saved.dxf").modelspace()) == 1


def test_a_shape_file_is_offered_written_and_opened(engine, box, docs, tmp_path):
    offered = engine.get("/api/interchange/formats")
    assert ".brep" in [f["ext"] for f in offered["read"]] and ".brep" in [f["ext"] for f in offered["write"]]
    export(box, tmp_path / "box.brep")
    (body,) = docs.open(tmp_path / "box.brep").entities("solidbody")
    assert body["kind"] == "solidbody" and (tmp_path / "box.brep").stat().st_size > 1000


def test_a_mesh_file_says_that_the_line_is_not_in_it(box, tmp_path):
    for name in ("box.stl", "box.3mf"):
        assert any("line" in w and w.startswith("Not in") for w in export(box, tmp_path / name)["warnings"])
