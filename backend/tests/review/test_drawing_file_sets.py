import pytest

from tests.review.pdfs import add_set


@pytest.fixture()
def plan(engine, tmp_path):
    other = engine.new_doc("Plan")
    other.run("LINE", "0,0", "8000,0", "8000,5000", "0,5000", "C")
    path = tmp_path / "plan.dxf"
    other.post("/save", {"path": str(path)})
    engine.post("/api/docs/%s/close" % other.id, {"force": True})
    return path


def test_a_drawing_as_a_set_is_read_without_opening_it_as_a_document_of_its_own(engine, doc, plan):
    def shown():
        state = engine.get("/api/docs")
        return [d["id"] for d in state["docs"]], state["active"]

    before = shown()
    sid = add_set(doc, plan)
    page = doc.get("/review")["sets"][0]["pages"][0]
    inch = 25.4
    assert page["w"] * page["scale"] == pytest.approx(8000 * 1.04 * inch, rel=1e-6) and page["h"] * page["scale"] == pytest.approx((5000 + 0.04 * 8000) * inch, rel=1e-6)
    doc.get("/review/sets/%s/pages/1.png" % sid)
    assert doc.get("/review/sets/%s/pages/1/text" % sid)["lines"] == []
    assert shown() == before


def test_a_drawing_that_cannot_be_read_says_so(doc, tmp_path):
    bad = tmp_path / "bad.dxf"
    bad.write_text("not a drawing", encoding="utf-8")
    answer = doc.engine.raw("POST", "/api/docs/%s/review/sets" % doc.id, json={"path": str(bad)})
    assert answer.status_code == 400 and answer.json()["detail"]
