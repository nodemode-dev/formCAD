import math

import pytest

from tests.assembly.helpers import flat, pose
from tests.solids import kit

pytestmark = pytest.mark.kernel


def drilled(doc, *rows):
    kit.metric(doc)
    kit.box(doc, 60, 40, 20)
    for params, at in rows:
        kit.sketch(doc, "XY", ("POINT", at), offset=20)
        sketch = kit.tree(doc)["features"][-1]["id"]
        kit.add(doc, "hole", params, {"sketch": {"kind": "sketch", "id": sketch}})
    return doc


def assembly(engine, *placed):
    top = kit.metric(engine.new_doc("", "assembly"))
    for path, at in placed:
        top.post("/assembly/components", {"path": str(path), "transform": flat(pose(None, at)), "fixed": True})
    return top


def view(doc, direction, **more):
    made = doc.post("/drawviews", {"type": "base", "layout": "Layout1", "direction": direction, "scale": "1:1", "position": [120, 150], **more})
    doc.post("/space", {"tab": "Layout1"})
    return made


def test_a_hole_table_of_an_assembly_reads_countersinks_and_threads_and_leaves_out_hidden_plates(docs, engine, tmp_path, kernel):
    plate = drilled(docs(), ({"kind": "countersink", "size": "M6", "end": "through"}, "10,10"), ({"kind": "tapped", "size": "M8", "depth": 15, "thread_depth": 12}, "40,10"))
    plate.save(str(tmp_path / "plate.fcad"))
    top = assembly(engine, (tmp_path / "plate.fcad", (0, 0, 0)), (tmp_path / "plate.fcad", (0, 0, -50)))
    top.command("holetable", view=view(top, "top")["handle"], point=[250, 250])
    sizes = [row[-1]["text"] for row in top.only("table")["cells"][2:]]
    assert len(sizes) == 2
    assert any("6.60" in s and "CSK" in s and "12.40" in s for s in sizes)
    assert any(s.startswith("M8x1.25") and "12.00" in s for s in sizes)
    top.engine.raw("POST", top.url("/close"), json={"force": True})


def test_a_broken_out_section_shows_the_cut_face_down_to_its_depth(docs, kernel):
    part = kit.metric(docs())
    kit.box(part, 60, 40, 20)
    kit.sketch(part, "XY", ("POINT", "15,10"), offset=20)
    sketch = kit.tree(part)["features"][-1]["id"]
    kit.add(part, "hole", {"kind": "simple", "diameter": 6, "end": "through"}, {"sketch": {"kind": "sketch", "id": sketch}})
    front = view(part, "front")
    part.command("viewcutout", view=front["handle"], polygon=[[-25, -8], [-5, -8], [-5, 8], [-25, 8]], depth=10)
    faces = part.get("/drawviews/%d" % front["handle"], cache=True)["cache"]["faces"]
    assert sum(f["area"] for f in faces) == pytest.approx(20 * 16 - 6 * 16, rel=1e-6)


def test_a_quick_view_sits_where_it_was_placed_and_takes_a_balloon_for_every_part(docs, engine, tmp_path, kernel):
    for name, size in (("base", (60, 40, 10)), ("block", (20, 20, 15))):
        part = kit.metric(docs())
        kit.box(part, *size)
        part.save(str(tmp_path / ("%s.fcad" % name)))
    top = assembly(engine, (tmp_path / "base.fcad", (100, 0, 0)), (tmp_path / "block.fcad", (120, 10, 10)))
    quick = view(top, "front", mode="draft")
    x0, y0, x1, y1 = quick["bounds"]
    assert ((x0 + x1) / 2, (y0 + y1) / 2) == pytest.approx((120, 150), abs=0.01)
    assert math.isclose(x1 - x0, 60, abs_tol=0.01)
    top.command("autoballoon", view=quick["handle"], source={"self": True})
    assert sorted(b["text"] for b in top.entities("balloon")) == ["1", "2"]
    top.engine.raw("POST", top.url("/close"), json={"force": True})
