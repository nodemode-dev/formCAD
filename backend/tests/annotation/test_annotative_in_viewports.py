import pytest

from tests.support import geometry

near = geometry.close


@pytest.fixture
def plan(mm):
    """A room of 6 by 4 m with a text, a dimension and a marker block that are 2.5, 2.5 and 8 mm on paper, seen at 1:50 and at 1:20."""
    mm.type("RECTANG", "0,0", "6000,4000")
    mm.type("CIRCLE", "0,0", "4")
    mm.command("block", name="MARK", handles=[mm.only("circle")["handle"]], base=[0, 0])
    for e in mm.entities("insert"):
        mm.command("erase", handles=[e["handle"]])
    mm.type("CANNOSCALE", "1:50")
    mm.type("TEXT", "1000,2000", "2.5", "0", "ROOM", "")
    mm.type("-INSERT", "MARK", "3000,2000", "1", "1", "0")
    mm.type("DIMLINEAR", "0,0", "6000,0", "3000,-500")
    made = [e["handle"] for e in mm.entities() if e["kind"] in ("text", "insert", "dimension") and e["owner"] == "model"]
    from app.doc.service import service

    d = service.get(mm.id).drawing
    for h in made:
        d.get(h).annotation_scales = ["1:50"]
    state = mm.command("objectscale", handles=made, scale="1:20")
    assert not state.get("error") and state["result"]["changed"] == 3, state
    mm.type("LAYOUT", "S", next(n for n in names(mm) if n != "Model"))
    a = mm.command("mview", corners=[[10, 10], [190, 190]])["result"]["created"][0]
    b = mm.command("mview", corners=[[200, 10], [400, 190]])["result"]["created"][0]
    for h, s in ((a, "1:50"), (b, "1:20")):
        state = mm.command("viewport.set", handle=h, scaleText=s, viewCenter=[3000, 1500])
        assert not state.get("error"), state
    return mm, a, b


def names(mm):
    return [r["name"] for r in mm.snapshot()["tables"]["layouts"]]


def seen(mm, vp):
    from app.display import layout_view
    from app.doc.service import service

    doc = service.get(mm.id)
    return {i["kind"]: i for i in layout_view.viewport_items(doc, doc.drawing.get(vp))}


def test_annotative_objects_have_their_paper_size_in_every_viewport(plan):
    mm, a, b = plan
    one, two = seen(mm, a), seen(mm, b)
    for got in (one, two):
        box = got["insert"]["bounds"]
        assert near(box[2] - box[0], 8.0, 1e-6)
        t = got["text"]["bounds"]
        assert 2.2 < t[3] - t[1] < 3.2
