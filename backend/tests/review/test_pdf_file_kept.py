"""Saving markups keeps the rest of the file: structure, protection, and what others changed meanwhile."""

import csv

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.constants import UserAccessPermissions
from pypdf.generic import NameObject, NumberObject

from tests.review import pdfs
from tests.support.engine import Refused


def annots(path, page=0, password=None):
    return [a.get_object() for a in PdfReader(str(path), password=password).pages[page].get("/Annots", [])]


def save(doc, sid, path):
    return doc.post("/review/sets/%s/annotated" % sid, {"path": str(path)})


@pytest.mark.parametrize("stream_xref", [False, True])
def test_bookmarks_links_fields_labels_and_layers_stay(doc, tmp_path, stream_xref):
    more = [b"<< /Type /Outlines /First 9 0 R /Last 9 0 R /Count 1 >>", b"<< /Title (Plans) /Parent 8 0 R /Dest [5 0 R /Fit] >>",
            b"<< /Type /Annot /Subtype /Widget /FT /Tx /T (Job) /V (4711) /Rect [500 500 600 520] /P 3 0 R /F 4 >>", b"<< /Type /Annot /Subtype /Link /Rect [10 10 90 40] /Dest [5 0 R /Fit] >>", b"<< /Type /OCG /Name (Grid) >>"]
    catalog = b"/Outlines 8 0 R /AcroForm << /Fields [10 0 R] >> /PageLabels << /Nums [0 << /S /D /P (A-) /St 7 >>] >> /OCProperties << /OCGs [12 0 R] /D << /OFF [12 0 R] >> >>"
    src = tmp_path / "a.pdf"
    src.write_bytes(pdfs.sheets(2, page=b"/Annots [10 0 R 11 0 R]", catalog=catalog, more=more, stream_xref=stream_xref))
    before = src.read_bytes()
    sid = pdfs.add_set(doc, src)
    pdfs.mark(doc, sid, "cloud", [[50, 50], [90, 80]], text="check")
    for n in range(2):
        pdfs.mark(doc, sid, "line", [[50, 50], [90, 80 + n]], 2)
        save(doc, sid, src)
    assert src.read_bytes().startswith(before)
    r = PdfReader(str(src), strict=True)
    assert [o.title for o in r.outline] == ["Plans"] and r.page_labels == ["A-7", "A-8"]
    assert r.get_form_text_fields() == {"Job": "4711"} and r.trailer["/Root"]["/OCProperties"]["/D"]["/OFF"][0].get_object()["/Name"] == "Grid"
    assert [str(a["/Subtype"]) for a in annots(src)] == ["/Widget", "/Link", "/Square"]
    assert len(annots(src, 1)) == 4
    assert doc.get("/review/sets/%s/outline" % sid)["items"] == [{"title": "Plans", "page": 2, "level": 0}]
    links = doc.get("/review/sets/%s/pages/1/links" % sid)["links"]
    assert links[0]["page"] == 2 and links[0]["box"] == pytest.approx([10 / pdfs.MM, 297 - 40 / pdfs.MM, 90 / pdfs.MM, 297 - 10 / pdfs.MM], abs=0.02)


@pytest.mark.parametrize("how", ["RC4-128", "AES-128", "AES-256"])
def test_a_protected_pdf_asks_for_its_password_and_stays_protected(doc, tmp_path, how):
    plain, src = tmp_path / "p.pdf", tmp_path / "a.pdf"
    plain.write_bytes(pdfs.sheets())
    w = PdfWriter(clone_from=str(plain))
    w.encrypt("geheim", "owner", permissions_flag=UserAccessPermissions.PRINT, algorithm=how)
    w.write(str(src))
    for given in ("", "falsch"):
        with pytest.raises(Refused) as err:
            pdfs.add_set(doc, src, password=given)
        assert err.value.status == 423 and "geheim" not in err.value.body
    sid = pdfs.add_set(doc, src, password="geheim")
    pdfs.mark(doc, sid, "textbox", [[50, 50], [110, 80]], text="Pr\u00fcfen \u4f60")
    save(doc, sid, src)
    assert "geheim" not in str(doc.get("/review"))
    r = PdfReader(str(src))
    assert r.is_encrypted and not r.decrypt("nein") and r.decrypt("geheim")
    a = r.pages[0]["/Annots"][0].get_object()
    look = a["/AP"]["/N"].get_data()
    assert a["/Contents"] == "Pr\u00fcfen \u4f60" and any(paint in look for paint in (b"Tf", b" f", b" l S"))
    assert "SHEET A-001" in r.pages[0].extract_text()
    assert [t["text"] for t in doc.get("/review/sets/%s/pages/1/text" % sid)["lines"]] == ["SHEET A-001 SCALE 1:100 GROUND FLOOR"]


def test_changes_another_program_made_to_the_file_are_taken_over(doc, tmp_path):
    src = tmp_path / "a.pdf"
    src.write_bytes(pdfs.sheets())
    sid = pdfs.add_set(doc, src)
    ids = {t: pdfs.mark(doc, sid, "rect", [[50 + 50 * i, 50], [90 + 50 * i, 80]], text=t)["id"] for i, t in enumerate(("keep", "moved", "both", "gone"))}
    save(doc, sid, src)
    assert not doc.get("/review")["sets"][0]["stale"]
    w = PdfWriter(clone_from=str(src))
    rows = w.pages[0]["/Annots"]
    by = {str(a.get_object()["/Contents"]): a.get_object() for a in rows}
    from pypdf.generic import ArrayObject, FloatObject, TextStringObject

    for t in ("moved", "both"):
        by[t][NameObject("/Rect")] = ArrayObject([FloatObject(float(v) + 10 * pdfs.MM) for v in by[t]["/Rect"]])
    by["keep"][NameObject("/F")] = NumberObject(4)
    w.pages[0][NameObject("/Annots")] = ArrayObject([a for a in rows if str(a.get_object()["/Contents"]) != "gone"])
    from pypdf.annotations import Rectangle

    w.add_annotation(0, Rectangle(rect=(100, 100, 200, 200)))
    w.pages[0]["/Annots"][-1].get_object()[NameObject("/Contents")] = TextStringObject("theirs")
    w.write(str(src))
    doc.patch("/review/marks/%s" % ids["both"], {"text": "mine"})
    assert doc.get("/review")["sets"][0]["stale"]
    got = doc.post("/review/sets/%s/sync" % sid)["result"]
    assert got == {"added": 1, "changed": 1, "removed": 1, "conflicts": 1}
    now = {m["text"]: m for m in pdfs.marks(doc, sid)}
    assert set(now) == {"keep", "moved", "mine", "theirs", "both"} and now["both"]["pts"][0] == pytest.approx([160, 40], abs=0.02), "what both changed is kept twice"
    assert now["moved"]["pts"][0] == pytest.approx([110, 40], abs=0.02) and now["moved"]["id"] == ids["moved"] and now["mine"]["pts"][0] == pytest.approx([150, 50], abs=0.02)
    save(doc, sid, src)
    assert sorted(str(a["/Contents"]) for a in annots(src) if "/IRT" not in a) == ["both", "keep", "mine", "moved", "theirs"]


def test_the_markup_list_goes_out_as_a_table_and_as_a_report(doc, tmp_path):
    src = tmp_path / "a.pdf"
    src.write_bytes(pdfs.sheets(2))
    sid = pdfs.add_set(doc, src)
    doc.post("/review/sets/%s/pages/2/calibrate" % sid, {"scale": 100})
    one = pdfs.mark(doc, sid, "cloud", [[50, 50], [90, 80]], text="=1+1", subject="Wall")
    pdfs.mark(doc, sid, "dimension", [[50, 50], [150, 50]], 2)
    doc.patch("/review/marks/%s" % one["id"], {"reply": "why"})
    out = tmp_path / "list.csv"
    assert doc.post("/review/marks/export", {"path": str(out)})["markups"] == 2
    rows = list(csv.DictReader(out.open(encoding="utf-8-sig")))
    assert [(r["Kind"], r["Text"], r["Page"], r["Value"], r["Unit"]) for r in rows] == [("cloud", "'=1+1", "1", "", ""), ("dimension", "10000 mm", "2", "10000.0", "mm")]
    assert rows[0]["Subject"] == "Wall" and rows[0]["Replies"].endswith("why") and rows[0]["Sheet"] == "A-001"
    doc.post("/review/marks/export", {"path": str(tmp_path / "list.xlsx"), "filter": {"kind": "cloud"}})
    assert (tmp_path / "list.xlsx").stat().st_size > 1000
    got = doc.post("/review/marks/export", {"path": str(tmp_path / "list.pdf"), "title": "Review 3"})
    assert got["pictures"] == 2
    said = " ".join(p.extract_text() for p in PdfReader(str(tmp_path / "list.pdf")).pages)
    assert "Review 3" in said and "10000 mm" in said and "why" in said
