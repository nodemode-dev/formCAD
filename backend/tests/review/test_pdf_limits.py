"""A PDF, whatever is wrong with it, neither blocks the document nor runs without end."""

import threading
import time

import pytest
from pypdf import PdfReader

from tests.review import pdfs
from tests.support.engine import Refused


def endless(path):
    """Ten levels of forms that each draw the next one twelve times: a few hundred bytes, billions of drawings."""
    more = [pdfs.stream(b"/X Do " * 12, b"/Type /XObject /Subtype /Form /BBox [0 0 900 900] /Resources << /XObject << /X %d 0 R >> >>" % (7 + i)) for i in range(10)]
    more.append(pdfs.stream(b"0 0 m 9 9 l S", b"/Type /XObject /Subtype /Form /BBox [0 0 900 900]"))
    data = pdfs.sheets(more=more).replace(b"/Resources << /Font << /F1 5 0 R >> >>", b"/Resources << /XObject << /X 6 0 R >> >>", 1)
    path.write_bytes(pdfs.build([o.split(b" 0 obj\n", 1)[1] for o in data.split(b"\nendobj\n")[:-1]]).replace(b"0.5 w 28 28", b"/X Do 28 28", 1))
    return path


def test_markups_go_into_a_pdf_whose_bookmarks_run_in_a_circle(doc, tmp_path):
    more = [b"<< /Type /Outlines /First 7 0 R /Last 8 0 R /Count 2 >>", b"<< /Title (A) /Parent 6 0 R /Next 8 0 R /Dest [3 0 R /Fit] >>", b"<< /Title (B) /Parent 6 0 R /Prev 7 0 R /Next 7 0 R /Dest [3 0 R /Fit] >>"]
    src = tmp_path / "circle.pdf"
    src.write_bytes(pdfs.sheets(catalog=b"/Outlines 6 0 R", more=more))
    sid = pdfs.add_set(doc, src)
    pdfs.mark(doc, sid, "rect", [[50, 50], [90, 80]])
    out = tmp_path / "out.pdf"
    t = time.monotonic()
    doc.post("/review/sets/%s/annotated" % sid, {"path": str(out)})
    assert time.monotonic() - t < 15.0
    assert len(PdfReader(str(out)).pages[0]["/Annots"]) == 1
    assert len(doc.get("/review/sets/%s/outline" % sid)["items"]) == 2


def test_a_page_that_never_ends_is_stopped_and_the_drawing_can_be_saved_meanwhile(doc, tmp_path, monkeypatch):
    monkeypatch.setenv("FORMCAD_PDF_LIMIT", "3")
    good, bad = tmp_path / "good.pdf", endless(tmp_path / "bad.pdf")
    good.write_bytes(pdfs.sheets())
    sid = pdfs.add_set(doc, good)
    said = {}

    def add():
        try:
            pdfs.add_set(doc, bad)
        except Refused as err:
            said["add"] = err

    t = threading.Thread(target=add)
    t.start()
    time.sleep(0.5)
    began = time.monotonic()
    doc.save(tmp_path / "work.fcad")
    pdfs.mark(doc, sid, "rect", [[50, 50], [90, 80]])
    assert time.monotonic() - began < 2.0
    assert t.is_alive()
    t.join(40)
    assert said["add"].status == 400 and "was stopped" in said["add"].body
    assert len(doc.get("/review")["sets"]) == 1
    assert doc.engine.raw("GET", doc.url("/review/sets/%s/pages/1.png" % sid)).status_code == 200


@pytest.mark.parametrize("cut", [0.3, 0.7])
def test_a_cut_pdf_is_refused_or_repaired_but_never_lost(doc, tmp_path, cut):
    whole = pdfs.sheets(3)
    src = tmp_path / "cut.pdf"
    src.write_bytes(whole[: int(len(whole) * cut)])
    before = src.read_bytes()
    try:
        sid = pdfs.add_set(doc, src)
        pdfs.mark(doc, sid, "rect", [[50, 50], [90, 80]])
        doc.post("/review/sets/%s/annotated" % sid, {"path": str(tmp_path / "out.pdf")})
        assert len(PdfReader(str(tmp_path / "out.pdf")).pages[0]["/Annots"]) == 1
    except Refused as err:
        assert err.status == 400
    assert src.read_bytes() == before
