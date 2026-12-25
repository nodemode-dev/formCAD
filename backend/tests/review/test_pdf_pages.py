"""New PDF files from pages of others, read back with another library."""
import os

import numpy as np
import pypdfium2 as pdfium
import pytest
from pypdf import PdfReader

from tests.review import pdfs
from tests.review.pdfs import MM
from tests.support.engine import Refused

W, H = 420.0, 297.0


def rich(path, tag, n=3):
    """Three sheets with a bookmark per sheet, a link from the first to the last through a named place, a field, a layer and labels."""
    at = 4 + 2 * n
    page = [3 + 2 * i for i in range(n)]
    more = [b"<< /Type /Outlines /First %d 0 R /Last %d 0 R /Count %d >>" % (at + 1, at + n, n)]
    for i in range(n):
        near = (b"/Next %d 0 R " % (at + 2 + i) if i + 1 < n else b"") + (b"/Prev %d 0 R " % (at + i) if i else b"")
        more.append(b"<< /Title (%s %d) /Parent %d 0 R %s/Dest [%d 0 R /Fit] >>" % (tag.encode(), i + 1, at, near, page[i]))
    w = at + n + 1
    more += [b"<< /Type /Annot /Subtype /Widget /FT /Tx /T (Job) /V (%s) /DA (/F1 10 Tf 0 g) /Rect [500 500 600 520] /P 3 0 R /F 4 >>" % tag.encode(), b"<< /Type /Annot /Subtype /Link /Rect [10 10 90 40] /Dest (last) >>", b"<< /Type /OCG /Name (Grid %s) >>" % tag.encode()]
    catalog = b"/Outlines %d 0 R /AcroForm << /Fields [%d 0 R] >> /PageLabels << /Nums [0 << /S /D /P (%s-) >>] >> /OCProperties << /OCGs [%d 0 R] /D << /Order [%d 0 R] >> >> /Names << /Dests << /Names [(last) [%d 0 R /Fit]] >> >>" % (at, w, tag.encode(), w + 2, w + 2, page[-1])
    data = pdfs.sheets(n, catalog=catalog, more=more, words=lambda i: "%s sheet %d with enough words" % (tag, i + 1), pages={0: b"/Annots [%d 0 R %d 0 R]" % (w, w + 1)})
    path.write_bytes(data)
    return path


def texts(path):
    return [p.extract_text().strip() for p in PdfReader(str(path)).pages]


def goes_to(r, a):
    d = a.get_object().get("/Dest")
    if isinstance(d, str):
        d = r.named_destinations[d].dest_array
    return next(i for i, p in enumerate(r.pages) if p.indirect_reference.idnum == list.__getitem__(d, 0).idnum)


def outline(r, rows=None):
    return [outline(r, o) if isinstance(o, list) else (o.title, r.get_destination_page_number(o)) for o in (r.outline if rows is None else rows)]


def test_two_sets_become_one_file_with_all_that_belongs_to_their_pages(doc, tmp_path):
    a, b = pdfs.add_set(doc, rich(tmp_path / "a.pdf", "A")), pdfs.add_set(doc, rich(tmp_path / "b.pdf", "B"))
    pdfs.mark(doc, b, "rect", [[50, 50], [90, 80]], 2, text="look")
    out = tmp_path / "all.pdf"
    got = doc.post("/review/combine", {"path": str(out), "items": [{"set": a}, {"set": b}]})
    assert got["pages"] == 6
    r = PdfReader(str(out), strict=True)
    assert [t.split(" with")[0] for t in texts(out)] == ["A sheet 1", "A sheet 2", "A sheet 3", "B sheet 1", "B sheet 2", "B sheet 3"]
    assert [x for x in outline(r) if isinstance(x, list)] == [[("A 1", 0), ("A 2", 1), ("A 3", 2)], [("B 1", 3), ("B 2", 4), ("B 3", 5)]]
    assert [x[0] for x in outline(r) if isinstance(x, tuple)] == ["a", "b"]
    assert r.page_labels == ["A-1", "A-2", "A-3", "B-1", "B-2", "B-3"]
    assert sorted(f["/V"] for f in r.get_fields().values()) == ["A", "B"]
    links = [[x for x in r.pages[i]["/Annots"] if x.get_object()["/Subtype"] == "/Link"][0] for i in (0, 3)]
    assert [goes_to(r, x) for x in links] == [2, 5]
    oc = r.trailer["/Root"]["/OCProperties"]
    assert [g.get_object()["/Name"] for g in oc["/OCGs"]] == ["Grid A", "Grid B"] and len(oc["/D"]["/Order"]) == 2
    assert [x.get_object()["/Contents"] for x in r.pages[4]["/Annots"]] == ["look"]


def test_pages_are_put_in_order_turned_left_out_and_doubled_and_the_review_follows(doc, tmp_path):
    sid = pdfs.add_set(doc, rich(tmp_path / "a.pdf", "A"))
    doc.post("/review/sets/%s/pages/1/calibrate" % sid, {"scale": 100, "all_pages": True})
    m1, m2 = pdfs.mark(doc, sid, "arrow", [[50, 60], [90, 80]], 1), pdfs.mark(doc, sid, "rect", [[10, 20], [30, 60]], 3)
    p = doc.post("/review/punch", {"title": "x", "set": sid, "page": 1, "at": [100, 50]})["result"]["id"]
    t = doc.post("/review/takeoff/items", {"kind": "area", "name": "Floor", "set": sid, "page": 3, "pts": [[0, 0], [100, 0], [100, 100], [0, 100]]})["result"]["id"]
    out = tmp_path / "new.pdf"
    before = doc.get("/review")["takeoff"]["items"][0]["quantity"]
    doc.post("/review/sets/%s/arrange" % sid, {"path": str(out), "pages": [3, {"page": 1, "turn": 90}, {"blank": [100, 200]}, 3], "use": True})
    r = PdfReader(str(out), strict=True)
    assert [s.split(" with")[0] for s in texts(out)] == ["A sheet 3", "A sheet 1", "", "A sheet 3"]
    assert r.pages[1].rotation == 90 and float(r.pages[2].mediabox.width) == pytest.approx(100 * MM, abs=0.01)
    assert outline(r) == [("A 1", 1), ("A 3", 0)] and r.page_labels == ["A-3", "A-1", "3", "A-3"]
    R = doc.get("/review")
    now = {m["id"]: m for m in R["marks"]}
    assert (now[m1["id"]]["page"], now[m2["id"]]["page"]) == (2, 1) and len(now) == 3
    assert np.allclose(now[m1["id"]]["pts"], [[H - 60, 50], [H - 80, 90]], atol=0.01)
    pi = next(x for x in R["punch"] if x["id"] == p)
    assert pi["page"] == 2 and pi["at"] == pytest.approx([H - 50, 100], abs=0.01)
    it = next(x for x in R["takeoff"]["items"] if x["id"] == t)
    assert it["page"] == 1 and it["quantity"] == before
    pdf = pdfium.PdfDocument(str(out))
    assert pdf[1].get_size() == pytest.approx((H * MM, W * MM), abs=0.1)
    pdf.close()
    doc.undo()
    R = doc.get("/review")
    assert len(R["sets"][0]["pages"]) == 3 and R["sets"][0]["path"].endswith("a.pdf") and {m["id"]: m["page"] for m in R["marks"]} == {m1["id"]: 1, m2["id"]: 3}


def test_work_on_a_page_is_not_left_out_without_asking(doc, tmp_path):
    sid = pdfs.add_set(doc, rich(tmp_path / "a.pdf", "A"))
    pdfs.mark(doc, sid, "rect", [[10, 20], [30, 60]], 2)
    body = {"path": str(tmp_path / "n.pdf"), "pages": [1, 3], "use": True}
    with pytest.raises(Refused, match="would be left out"):
        doc.post("/review/sets/%s/arrange" % sid, body)
    assert not (tmp_path / "n.pdf").exists()
    doc.post("/review/sets/%s/arrange" % sid, {**body, "drop": True})
    assert not pdfs.marks(doc) and len(doc.get("/review")["sets"][0]["pages"]) == 2
    with pytest.raises(Refused, match="file of the set"):
        doc.post("/review/sets/%s/arrange" % sid, {"path": str(tmp_path / "n.pdf"), "pages": [1]})


def test_a_set_is_cut_at_its_bookmarks_and_the_parts_hold_nothing_of_the_others(doc, tmp_path):
    sid = pdfs.add_set(doc, rich(tmp_path / "a.pdf", "A"))
    (tmp_path / "out").mkdir()
    got = doc.post("/review/sets/%s/split" % sid, {"folder": str(tmp_path / "out"), "by": "bookmark"})["files"]
    assert [os.path.basename(f["path"]) for f in got] == ["a - A 1.pdf", "a - A 2.pdf", "a - A 3.pdf"]
    second = PdfReader(got[1]["path"], strict=True)
    assert [s.split(" with")[0] for s in texts(got[1]["path"])] == ["A sheet 2"] and outline(second) == [("A 2", 0)]
    assert not second.get_fields() and "/Annots" not in second.pages[0]
    assert (tmp_path / "out" / "a - A 2.pdf").stat().st_size < (tmp_path / "a.pdf").stat().st_size


def test_flattened_markups_look_the_same_and_leave_nothing_to_pick(doc, tmp_path):
    sid = pdfs.add_set(doc, rich(tmp_path / "a.pdf", "A"))
    for kind, pts in (("cloud", [[50, 50], [90, 80]]), ("highlight", [[100, 100], [160, 110]]), ("textbox", [[200, 100], [260, 130]])):
        pdfs.mark(doc, sid, kind, pts, 2, text="flat %s" % kind)
    live, flat = tmp_path / "live.pdf", tmp_path / "flat.pdf"
    doc.post("/review/sets/%s/annotated" % sid, {"path": str(live)})
    got = doc.post("/review/sets/%s/annotated" % sid, {"path": str(flat), "flatten": True})
    assert got["annotations"] == 3
    r = PdfReader(str(flat), strict=True)
    assert not r.pages[1].get("/Annots") and "flat textbox" in r.pages[1].extract_text()
    assert {a.get_object()["/Subtype"] for a in r.pages[0]["/Annots"]} == {"/Widget", "/Link"} and len(r.outline) == 3
    px = []
    for path in (live, flat):
        pdf = pdfium.PdfDocument(str(path))
        px.append(np.asarray(pdf[1].render(scale=1.5).to_numpy()).astype(int))
        pdf.close()
    assert np.abs(px[0] - px[1]).max() <= 2
    with pytest.raises(Refused, match="Choose another file name"):
        doc.post("/review/sets/%s/annotated" % sid, {"path": str(tmp_path / "a.pdf"), "flatten": True})


@pytest.mark.parametrize("markups", [True, False])
def test_chosen_pages_go_to_the_printer_with_or_without_markups(doc, tmp_path, monkeypatch, markups):
    from app.output import printers

    sent = {}
    monkeypatch.setattr(printers, "find", lambda name: {"name": printers.PREFIX + "Office", "queue": "Office", "uri": ""} if name == "Printer: Office" else None)
    monkeypatch.setattr(printers, "send", lambda target, pdf, pages, title, copies: sent.update(pdf=pdf, png=[p[:8] for p in pages()], copies=copies) or "Sent to Office.")
    sid = pdfs.add_set(doc, rich(tmp_path / "a.pdf", "A"))
    pdfs.mark(doc, sid, "textbox", [[200, 100], [260, 130]], 3, text="printed note")
    got = doc.post("/review/sets/%s/print" % sid, {"printer": "Printer: Office", "pages": "1, 3", "copies": 2, "markups": markups})
    assert got == {"printed": "Office", "message": "Sent to Office.", "pages": 2} and sent["copies"] == 2 and sent["png"] == [b"\x89PNG\r\n\x1a\n"] * 2
    (tmp_path / "sent.pdf").write_bytes(sent["pdf"])
    said = texts(tmp_path / "sent.pdf")
    assert said[0].startswith("A sheet 1") and "A sheet 3" in said[1] and ("printed note" in said[1]) is markups
    with pytest.raises(Refused, match="pages 1 to 3"):
        doc.post("/review/sets/%s/print" % sid, {"printer": "Printer: Office", "pages": "4"})
