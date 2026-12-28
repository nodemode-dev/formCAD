"""What is taken out of a PDF is really gone: from the text, the lines, the pictures and the bytes of the file."""

import re
import zlib

import numpy as np
import pypdfium2
import pytest
from pypdf import PdfReader

from tests.review import pdfs
from tests.support.engine import Refused

MM = pdfs.MM
GRAY = bytes((x * 7 + y * 3) % 200 + 40 for y in range(60) for x in range(80))


def source(tmp_path, body: bytes, more=(), res=b"", rotate=0, page=b"", catalog=b""):
    objs = [b"<< /Type /Catalog /Pages 2 0 R %s >>" % catalog, b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 400] /Rotate %d /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> /XObject << /Im 6 0 R /Fm 7 0 R >> %s >> %s >>" % (rotate, res, page),
            pdfs.stream(body), b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
            pdfs.stream(zlib.compress(GRAY), b"/Type /XObject /Subtype /Image /Width 80 /Height 60 /ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode"),
            pdfs.stream(b"BT /F1 10 Tf 0 0 Td (Inside secret form) Tj ET", b"/Type /XObject /Subtype /Form /BBox [0 -5 200 20] /Resources << /Font << /F1 5 0 R >> >>")]
    path = tmp_path / "a.pdf"
    path.write_bytes(pdfs.build([*objs, *more]))
    return path


@pytest.mark.parametrize("way", ["Td", "Tm", "Tj", "Tf"])
def test_a_name_set_letter_by_letter_leaves_no_widths(doc, tmp_path, way):
    wide = {"P": 667, "a": 556, "u": 556, "l": 222, "M": 833, "H": 722}
    x, rows, at = 100.0, [], []
    for c in "MPaulHM":
        at.append((c, x))
        if way == "Tm":
            rows.append(b"1 0 0 1 %.3f 200 Tm (%s) Tj" % (x, c.encode()))
        elif way == "Tj":
            rows.append(b"(%s) Tj" % c.encode())
        else:
            rows.append((b"/F1 20 Tf " if way == "Tf" else b"") + b"%s (%s) Tj" % (b"100 200 Td" if len(at) == 1 else b"%.3f 0 Td" % (at[-1][1] - at[-2][1]), c.encode()))
        x += wide[c] * 20 / 1000.0
    start = b"BT /F1 20 Tf 100 200 Td " if way == "Tj" else b"BT /F1 20 Tf "
    path = source(tmp_path, start + b"\n".join(rows) + b" ET")
    sid = doc.post("/review/sets", {"path": str(path)})["result"]["id"]
    cut(doc, sid, tmp_path / "out.pdf", [box(at[1][1] + 1, 190, at[5][1] - 1, 225)])
    text = everything(tmp_path / "out.pdf")
    for w in (667, 556, 222):
        assert not re.search(rb"-%d[ \]]|(?<![\d.])%.2f 0 Td" % (w, w * 0.02), text), (way, w)
    page = pypdfium2.PdfDocument(str(tmp_path / "out.pdf"))[0].get_textpage()
    left = {page.get_text_range(i, 1): page.get_charbox(i, loose=True)[0] for i in range(page.count_chars()) if page.get_text_range(i, 1).strip()}
    assert set(left) == {"M", "H"} and left["H"] == pytest.approx(at[5][1], abs=0.3) and left["M"] == pytest.approx(at[6][1], abs=0.3)


def box(x0, y0, x1, y1, high=400):
    """A box in points from the lower left corner as sheet millimetres."""
    return [x0 / MM, (high - y1) / MM, x1 / MM, (high - y0) / MM]


def cut(doc, sid, target, places, **kw):
    return doc.post("/review/sets/%s/redact" % sid, {"path": str(target), "places": [{"page": 1, "box": b} for b in places], **kw})


def everything(path) -> bytes:
    """All streams of a file unpacked, with everything around them."""
    data = path.read_bytes()
    out = [data]
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", data, re.S):
        try:
            out.append(zlib.decompress(m.group(1)))
        except zlib.error:
            pass
    return b"\n".join(out)


def words(path) -> str:
    return pypdfium2.PdfDocument(str(path))[0].get_textpage().get_text_range()


def pixels(path):
    return np.asarray(pypdfium2.PdfDocument(str(path))[0].render(scale=2).to_numpy())[:, :, :3].astype(int)


def test_letters_lines_pictures_and_forms_go_and_the_rest_stays_to_the_pixel(doc, tmp_path):
    body = (b"BT /F1 12 Tf 50 350 Td (Owner: John Secret of Town) Tj 0 -30 Td [(Keep ) -200 (this line)] TJ ET 1 w 50 300 m 250 300 l S 60 200 m 120 260 180 140 240 200 c S "
            b"0.8 0.2 0.2 rg 300 280 100 80 re f q 160 0 0 120 420 260 cm /Im Do Q q 1 0 0 1 50 100 cm /Fm Do Q /P << /ActualText (John Secret) >> BDC EMC")
    src = source(tmp_path, body, catalog=b"/PieceInfo << /X << /Private (John Secret) >> >>")
    sid = pdfs.add_set(doc, src)
    name = box(90, 345, 155, 365)
    out = tmp_path / "out.pdf"
    r = cut(doc, sid, out, [name, box(100, 290, 150, 310), box(350, 300, 360, 310), box(460, 290, 500, 320), box(50, 95, 150, 112), box(140, 150, 160, 250)])
    assert r["checked"] and r["as_pictures"] == [] and r["letters"] > 15 and r["pictures"] == 1
    said = words(out)
    assert "Secret" not in said and "Inside" not in said
    assert "Owner:" in said and "of Town" in said and "Keep this line" in said.replace("  ", " ")
    raw = everything(out)
    assert b"Secret" not in raw and b"secret" not in raw
    rows = np.frombuffer(next(zlib.decompress(m) for m in re.findall(rb"/Width 80.*?stream\n(.*?)\nendstream", out.read_bytes(), re.S)), np.uint8).reshape(60, 80)
    want = np.frombuffer(GRAY, np.uint8).reshape(60, 80)
    assert (rows[30:44, 21:39] == 0).all(), "the pixels under the box are gone"
    assert (rows[:, :18] == want[:, :18]).all() and (rows[:, 42:] == want[:, 42:]).all() and (rows[:28] == want[:28]).all()
    a, b = pixels(src), pixels(out)
    mask = np.ones(a.shape[:2], bool)
    for x0, y0, x1, y1 in ((90, 345, 155, 365), (100, 290, 150, 310), (350, 300, 360, 310), (455, 285, 505, 325), (50, 95, 150, 112), (140, 150, 160, 250)):
        assert (b[2 * (400 - y1) + 12:2 * (400 - y0) - 12, 2 * x0 + 12:2 * x1 - 12] == 0).all()
        mask[2 * (400 - y1) - 4:2 * (400 - y0) + 4, 2 * x0 - 4:2 * x1 + 4] = False
    assert (np.abs(a - b).max(axis=2)[mask] > 60).sum() < 12, "outside of the boxes nothing moved"


@pytest.mark.parametrize("turn", [90, 180, 270])
def test_the_box_is_where_it_is_seen_on_a_turned_page(doc, tmp_path, turn):
    src = source(tmp_path, b"BT /F1 12 Tf 50 350 Td (Take) Tj 200 -200 Td (Leave) Tj ET", rotate=turn)
    sid = pdfs.add_set(doc, src)
    x0, y0, x1, y1 = 45, 345, 85, 365
    seen = {90: [y0, x0, y1, x1], 180: [600 - x1, y0, 600 - x0, y1], 270: [400 - y1, 600 - x1, 400 - y0, 600 - x0]}[turn]
    out = tmp_path / "o.pdf"
    cut(doc, sid, out, [[v / MM for v in seen]])
    assert words(out).split() == ["Leave"]


def test_wide_letter_codes_spacing_and_text_that_is_not_understood(doc, tmp_path):
    wide = [b"<< /Type /Font /Subtype /Type0 /BaseFont /Helvetica /Encoding /Identity-H /DescendantFonts [9 0 R] /ToUnicode 10 0 R >>",
            b"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /Helvetica /CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> /DW 500 /W [65 [600 700]] >>",
            pdfs.stream(b"/CIDInit /ProcSet findresource begin 12 dict begin begincmap 1 begincodespacerange <0000> <FFFF> endcodespacerange 1 beginbfrange <0041> <005A> <0041> endbfrange endcmap end end")]
    src = source(tmp_path, b"BT /F1 10 Tf 5 Tc 110 Tz 50 300 Td (ABCDEF) Tj 0 Tc 100 Tz /F2 20 Tf 50 -100 Td <004100420043> Tj ET", more=wide, res=b"")
    src.write_bytes(src.read_bytes().replace(b"/F1 5 0 R >> /XObject", b"/F1 5 0 R/F2 8 0 R>>/XObject"))
    sid = pdfs.add_set(doc, src)
    step = [(w * 0.01 + 5) * 1.1 for w in (667, 667, 722, 722, 667, 611)]
    x = 50 + sum(step[:2])
    r = cut(doc, sid, tmp_path / "o.pdf", [box(x, 295, x + step[2] - 5, 310), box(100 + 12, 195, 100 + 12 + 13, 220)])
    assert r["letters"] == 2 and r["as_pictures"] == []
    got = words(tmp_path / "o.pdf")
    assert sorted(got.replace("\r\n", "").replace(" ", "")) == sorted("ABDEF" + "AC"), got
    a, b = (pypdfium2.PdfDocument(str(p))[0].get_textpage() for p in (src, tmp_path / "o.pdf"))
    assert a.get_charbox(5)[0] == pytest.approx(next(b.get_charbox(i)[0] for i in range(b.count_chars()) if b.get_text_range(i, 1) == "F"), abs=0.05), "the letters after the gap stand still"

    odd = source(tmp_path, b"/G gs BT /F1 12 Tf 50 300 Td (Hidden here) Tj ET", res=b"/ExtGState << /G << /SMask << /S /Alpha /G 7 0 R >> >> >>")
    sid = pdfs.add_set(doc, odd)
    r = cut(doc, sid, tmp_path / "p.pdf", [box(45, 290, 130, 320)])
    assert r["as_pictures"] == [1] and words(tmp_path / "p.pdf") == "" and b"Hidden" not in everything(tmp_path / "p.pdf")


def test_marked_words_go_from_bookmarks_fields_and_facts_and_undo_brings_the_set_back(doc, tmp_path):
    src = tmp_path / "s.pdf"
    src.write_bytes(pdfs.sheets(2, words=lambda i: "House of John Secret, sheet A-%d" % (101 + i), more=[b"null", b"<< /Type /Outlines /First 10 0 R /Last 10 0 R /Count 1 >>", b"<< /Title (Plan of John Secret) /Parent 9 0 R /Dest [3 0 R /Fit] >>",
                    b"<< /Type /Annot /Subtype /Widget /FT /Tx /T (Name) /V (John Secret) /Rect [100 55 300 75] /P 3 0 R /F 4 >>", b"<< /Title (House John Secret) /Author (Ann) >>"],
                    catalog=b"/Outlines 9 0 R /AcroForm << /Fields [11 0 R] >>", pages={0: b"/Annots [11 0 R]"}, extra=b"/Info 12 0 R"))
    sid = pdfs.add_set(doc, src)
    pdfs.mark(doc, sid, "cloud", [[200, 100], [250, 140]], 2, text="stays")
    got = doc.post("/review/sets/%s/redact/mark" % sid, {"words": ["john secret"]})["result"]
    assert got["places"] == 2 and got["pages"] == [1, 2]
    with pytest.raises(Refused, match="Choose another file name"):
        doc.post("/review/sets/%s/redact" % sid, {"path": str(src)})
    out = tmp_path / "clean.pdf"
    r = doc.post("/review/sets/%s/redact" % sid, {"path": str(out), "use": True})
    assert r["places"] == 2 and r["fields"] == 1 and r["bookmarks"] == 1 and r["facts"] == 1 and r["still"] == []
    assert b"Secret" not in everything(out)
    pdf = PdfReader(str(out))
    assert pdf.metadata.author == "Ann" and "Plan of" in pdf.outline[0].title and len(pdf.pages) == 2
    now = doc.get("/review")
    assert now["sets"][0]["path"] == str(out) and [(m["kind"], m["text"], m["page"]) for m in now["marks"]] == [("cloud", "stays", 2)]
    doc.post("/undo")
    now = doc.get("/review")
    assert now["sets"][0]["path"] == str(src) and len(now["marks"]) == 3
    assert doc.engine.status_of("POST", doc.url("/review/sets/%s/redact" % sid), json={"path": str(tmp_path / "x.pdf"), "places": [{"page": 1}]}) == 400


@pytest.mark.parametrize("more", [0.0, 0.7, 1.6])
def test_a_box_that_takes_the_comma_along_still_clears_the_name_from_the_bookmarks(doc, tmp_path, more):
    src, out = tmp_path / "s.pdf", tmp_path / "o.pdf"
    src.write_bytes(pdfs.sheets(1, words=lambda i: "House of John Secret, sheet A-101", more=[b"null", b"<< /Type /Outlines /First 8 0 R /Last 8 0 R /Count 1 >>", b"<< /Title (Plan of John Secret) /Parent 7 0 R /Dest [3 0 R /Fit] >>"],
                    catalog=b"/Outlines 7 0 R"))
    sid = pdfs.add_set(doc, src)
    doc.post("/review/sets/%s/redact/mark" % sid, {"words": ["john secret"]})
    [m] = [m for m in doc.get("/review")["marks"]]
    (x0, y0), (x1, y1) = m["pts"]
    r = cut(doc, sid, out, [[x0 - more / 2, y0, x1 + more, y1]])
    assert r["bookmarks"] == 1 and r["still"] == [] and b"Secret" not in everything(out)


def test_a_sheet_number_beside_a_name_stays_in_the_bookmarks_unless_it_is_marked_alone(doc, tmp_path):
    src = tmp_path / "s.pdf"
    src.write_bytes(pdfs.sheets(2, words=lambda i: ("Client: Jo Ek, B-20", "B-20")[i], more=[b"null", b"<< /Type /Outlines /First 10 0 R /Last 10 0 R /Count 1 >>", b"<< /Title (B-20 Hall of Jo Ek) /Parent 9 0 R /Dest [3 0 R /Fit] >>"],
                    catalog=b"/Outlines 9 0 R"))
    sid = pdfs.add_set(doc, src)
    for page, want in ((1, "B-20 Hall of \u2588\u2588\u2588\u2588\u2588"), (2, "\u2588\u2588\u2588\u2588 Hall of Jo Ek")):
        out = tmp_path / ("%d.pdf" % page)
        r = doc.post("/review/sets/%s/redact" % sid, {"path": str(out), "places": [{"page": page, "box": box(55, 55, 300, 75, 297 * MM)}]})
        assert PdfReader(str(out)).outline[0].title == want and not [x for x in r["still"] if x["where"] == "bookmarks"]


def test_a_name_with_spaced_letters_or_broken_over_two_lines_is_found_and_told(doc, tmp_path):
    lines = b"BT /F1 12 Tf 50 350 Td (S O L V E I G) Tj 0 -60 Td (Drawn for Sol-) Tj 0 -14 Td (veig Holm) Tj 0 -60 Td (Solveig) Tj 0 -40 Td (So live in good houses) Tj ET"
    sid = pdfs.add_set(doc, source(tmp_path, lines))
    got = doc.post("/review/sets/%s/redact/mark" % sid, {"words": ["solveig"], "whole": True})["result"]
    assert got["places"] >= 3
    r = doc.post("/review/sets/%s/redact" % sid, {"path": str(tmp_path / "all.pdf")})
    left = words(tmp_path / "all.pdf")
    assert r["still"] == [] and "veig" not in left and "S O L" not in left and "good houses" in left
    r = cut(doc, sid, tmp_path / "one.pdf", [box(45, 345, 160, 365)])
    assert {(x["where"], x["text"]) for x in r["still"]} == {("page", "SOLVEIG")}


def test_a_picture_that_another_page_only_names_does_not_travel_along(doc, tmp_path):
    res = b"/Resources << /XObject << /Im 7 0 R >> >>"
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R 5 0 R] /Count 2 >>", b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Contents 4 0 R %s >>" % res, pdfs.stream(b"q 160 0 0 120 20 20 cm /Im Do Q"),
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Contents 6 0 R %s >>" % res, pdfs.stream(b"10 10 m 90 90 l S"), pdfs.stream(zlib.compress(GRAY), b"/Type /XObject /Subtype /Image /Width 80 /Height 60 /ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode")]
    src, out = tmp_path / "a.pdf", tmp_path / "o.pdf"
    src.write_bytes(pdfs.build(objs))
    r = cut(doc, pdfs.add_set(doc, src), out, [box(50, 50, 100, 100, 200)])
    assert r["still"] == [] and GRAY[2000:2080] in everything(src) and GRAY[2000:2080] not in everything(out)
