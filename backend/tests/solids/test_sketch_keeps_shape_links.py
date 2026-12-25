import pytest

from tests.solids import kit

pytestmark = pytest.mark.kernel


def test_converted_edges_follow_the_part_and_pull_the_sketch_along(doc):
    kit.metric(doc)
    base = kit.rectangle(doc, 0, 0, 80, 50)
    fid = kit.extrude(doc, base, 10)
    [body] = kit.bodies(doc)
    top = None
    for pid in range(1, 40):
        r = doc.engine.raw("GET", doc.url("/direct/face/%d/%d" % (body["handle"], pid)))
        if r.status_code == 200 and (r.json().get("normal") or [0, 0, 0])[2] > 0.999:
            top = pid
    sketch = kit.sketch(doc, "XY", offset=10)
    out = doc.command("sketchconvert", sketch=sketch, faces=[{"body": body["handle"], "face": top}])
    assert not out["error"], out["error"]
    made = out["result"]
    assert len(made["handles"]) == 4 and made["linked"] == made["handles"]
    width = next(e["handle"] for e in doc.entities("lwpolyline"))
    doc.command("dcaligned", refs=[[width, "s0"]])
    label = doc.last["result"]["label"]
    for want in (120, 60):
        doc.put("/parameters/%s" % label, {"expr": str(want)})
        lines = [e for e in doc.entities("line") if e["handle"] in made["handles"]]
        xs = [p[0] for e in lines for p in (e["start"], e["end"])]
        ys = [p[1] for e in lines for p in (e["start"], e["end"])]
        assert max(xs) - min(xs) == pytest.approx(want, abs=1e-7) and max(ys) - min(ys) == pytest.approx(50, abs=1e-7)
    assert kit.status(doc, fid) == "ok"
    kit.extrude(doc, sketch, 5)
    assert kit.volume(doc) == pytest.approx(60 * 50 * 15, rel=1e-7)
    doc.put("/parameters/%s" % label, {"expr": "90"})
    assert kit.volume(doc) == pytest.approx(90 * 50 * 15, rel=1e-7)
    doc.undo()
    assert kit.volume(doc) == pytest.approx(60 * 50 * 15, rel=1e-7)
