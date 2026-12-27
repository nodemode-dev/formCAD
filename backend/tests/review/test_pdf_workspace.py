"""Signed files, layers, forms, stamps with fields, links between sheets, comparing whole sets and taking markups over to a new issue."""

import csv
import hashlib

import numpy as np
import pypdfium2
import pytest
from pypdf import PdfReader

from tests.review import pdfs
from tests.support.engine import Refused

MM = pdfs.MM


def shot(doc, sid, n=1, dpi=72):
    import io

    from PIL import Image

    r = doc.get("/review/sets/%s/pages/%d.png" % (sid, n), dpi=dpi)
    return np.asarray(Image.open(io.BytesIO(r.content)).convert("L")).astype(int)


def signed_file(path, level=0) -> bytes:
    """A file with a signature field whose signed part is all but the place of the signature itself."""
    ref = b"/Reference [<< /Type /SigRef /TransformMethod /DocMDP /TransformParams << /Type /TransformParams /P %d /V /1.2 >> >>]" % level if level else b""
    more = [b"<< /Type /Annot /Subtype /Widget /FT /Sig /T (Seal) /V 7 0 R /Rect [0 0 0 0] /P 3 0 R /F 132 >>",
            b"<< /Type /Sig /Filter /Adobe.PPKLite /SubFilter /adbe.pkcs7.detached /Name (Ann Engineer) /M (D:20261201120000Z) /ByteRange [0 1111111111 2222222222 3333333333] /Contents <%s> %s >>" % (b"0" * 64, ref)]
    data = pdfs.sheets(1, page=b"/Annots [6 0 R]", catalog=b"/AcroForm << /Fields [6 0 R] /SigFlags 3 >>", more=more)
    a = data.index(b"/Contents <000") + 10
    b = a + 66
    data = data.replace(b"[0 1111111111 2222222222 3333333333]", b"[0 %10d %10d %10d]" % (a, b, len(data) - b))
    path.write_bytes(data)
    return data


@pytest.mark.parametrize("level,how", [(0, "later"), (3, "later"), (2, "breaks")])
def test_a_signed_pdf_is_not_changed_without_asking_and_a_copy_keeps_the_signed_part(doc, tmp_path, level, how):
    src, copy = tmp_path / "signed.pdf", tmp_path / "copy.pdf"
    data = signed_file(src, level)
    sid = pdfs.add_set(doc, src)
    got = doc.get("/review/sets/%s/signatures" % sid)
    assert [(s["name"], s["when"][:10], s["whole"]) for s in got["signatures"]] == [("Ann Engineer", "2026-12-01", True)] and got["saving"]["markups"] == how
    pdfs.mark(doc, sid, "cloud", [[50, 50], [90, 80]])
    with pytest.raises(Refused, match="signed by Ann Engineer"):
        doc.post("/review/sets/%s/annotated" % sid, {"path": str(src)})
    assert src.read_bytes() == data
    r = doc.post("/review/sets/%s/annotated" % sid, {"path": str(copy)})
    assert (r["signed_part_kept"], r["signature"], r["signed_original"]) == (True, how, str(src))
    v = PdfReader(str(copy)).trailer["/Root"]["/AcroForm"]["/Fields"][0].get_object()["/V"]
    a, n, b, m = v["/ByteRange"]
    new = copy.read_bytes()
    assert hashlib.sha256(new[a:a + n] + new[b:b + m]).digest() == hashlib.sha256(data[a:a + n] + data[b:b + m]).digest() and len(new) > b + m
    assert doc.post("/review/sets/%s/annotated" % sid, {"path": str(src), "signed": True})["signed_part_kept"]
    r = doc.post("/review/sets/%s/arrange" % sid, {"path": str(tmp_path / "turned.pdf"), "pages": [{"page": 1, "turn": 90}]})
    assert r["signatures_lost"] == 1 and "/V" not in PdfReader(str(tmp_path / "turned.pdf")).trailer["/Root"]["/AcroForm"]["/Fields"][0].get_object()


def layered(path):
    more = [b"<< /Type /OCG /Name (Walls) >>", b"<< /Type /OCG /Name (Grid) >>"]
    data = pdfs.sheets(1, page=b"", catalog=b"/OCProperties << /OCGs [6 0 R 7 0 R] /D << /Order [(Plan) [6 0 R 7 0 R]] /OFF [7 0 R] >> >>", more=more)
    data = data.replace(b"/Resources << /Font", b"/Resources << /Properties << /A 6 0 R /B 7 0 R >> /Font")
    old = data[data.index(b"stream\n") + 7:data.index(b"\nendstream")]
    body = old + b" /OC /A BDC 200 300 100 100 re f EMC /OC /B BDC 500 300 100 100 re f EMC"
    objs = data.replace(old, body).replace(b"/Length %d" % len(old), b"/Length %d" % len(body))
    path.write_bytes(objs)


def test_layers_are_switched_for_looking_and_the_file_stays_as_it_is(doc, tmp_path):
    src = tmp_path / "l.pdf"
    layered(src)
    was = src.read_bytes()
    sid = pdfs.add_set(doc, src)
    at = lambda px: (px[842 - 350, 250], px[842 - 350, 550])
    assert [(r["name"], r.get("on")) for r in doc.get("/review/sets/%s/layers" % sid)["layers"]] == [("Plan", None), ("Walls", True), ("Grid", False)]
    first = shot(doc, sid)
    assert first[round(297 * MM) - 350, 250] < 40 and first[round(297 * MM) - 350, 550] > 200, at
    doc.put("/review/sets/%s/layers" % sid, {"layers": {"walls": False, "Grid": True}})
    now = shot(doc, sid)
    assert now[round(297 * MM) - 350, 250] > 200 and now[round(297 * MM) - 350, 550] < 40
    assert src.read_bytes() == was
    doc.post("/undo")
    assert (shot(doc, sid) == first).all()
    with pytest.raises(Refused, match="There is no layer Doors"):
        doc.put("/review/sets/%s/layers" % sid, {"layers": {"Doors": True}})


def test_a_form_is_filled_seen_undone_and_saved_for_every_program(doc, tmp_path):
    w = b"/Type /Annot /Subtype /Widget /P 3 0 R /F 4 "
    more = [b"<< %s /FT /Tx /T (Job) /DA (/Helv 0 Tf 0 g) /MaxLen 12 /Rect [100 500 300 520] >>" % w, b"<< %s /FT /Btn /T (Seen) /Rect [100 460 116 476] >>" % w,
            b"<< %s /FT /Ch /Ff 131072 /T (State) /Opt [(Open) [(d) (Done)]] /DA (/Helv 10 Tf 0 0 1 rg) /Rect [100 420 300 440] >>" % w, b"<< %s /FT /Tx /Ff 1 /T (Fixed) /V (x) /Rect [100 380 300 400] >>" % w,
            b"<< %s /FT /Tx /Ff 4096 /T (Notes) /DA (/Helv 10 Tf 0 g) /Rect [400 380 600 520] >>" % w]
    src, out = tmp_path / "f.pdf", tmp_path / "o.pdf"
    src.write_bytes(pdfs.sheets(1, page=b"/Annots [6 0 R 7 0 R 8 0 R 9 0 R 10 0 R]", catalog=b"/AcroForm << /Fields [6 0 R 7 0 R 8 0 R 9 0 R 10 0 R] /NeedAppearances true >>", more=more))
    sid = pdfs.add_set(doc, src)
    url = "/review/sets/%s/form" % sid
    assert [(f["name"], f["kind"], f.get("fixed", False)) for f in doc.get(url)["fields"]] == [("Job", "text", False), ("Seen", "check", False), ("State", "choice", False), ("Fixed", "text", True), ("Notes", "lines", False)]
    for bad, why in (({"Job": "x" * 13}, "at most 12"), ({"State": "Shut"}, "takes one of: Open, Done"), ({"Fixed": "y"}, "cannot be changed"), ({"Jobb": "1"}, "no field Jobb")):
        with pytest.raises(Refused, match=why):
            doc.put(url, {"values": bad})
    first = shot(doc, sid)
    doc.put(url, {"values": {"Job": "Haus \u9632\u706b", "Seen": True, "State": "Done", "Notes": "one two three\nfour"}})
    now = shot(doc, sid)
    high = round(297 * MM)
    dark = lambda px, x0, y0, x1, y1: int((px[high - y1:high - y0, x0:x1] < 120).sum())
    for spot in ((102, 502, 298, 518), (101, 461, 115, 475), (102, 422, 270, 438), (402, 480, 598, 518)):
        assert dark(first, *spot) == 0 and dark(now, *spot) > 8, spot
    doc.post("/review/sets/%s/annotated" % sid, {"path": str(out)})
    got = PdfReader(str(out)).get_fields()
    assert (got["Job"]["/V"], got["Seen"]["/V"], got["State"]["/V"], got["Notes"]["/V"]) == ("Haus \u9632\u706b", "/Yes", "d", "one two three\nfour")
    page = pypdfium2.PdfDocument(str(out))
    page.init_forms()
    px = np.asarray(page[0].render(scale=1).to_numpy())[:, :, :3].min(axis=2).astype(int)
    assert dark(px, 102, 502, 298, 518) > 8 and dark(px, 101, 461, 115, 475) > 8
    doc.post("/undo")
    assert (shot(doc, sid) == first).all() and doc.get(url)["fields"][0]["value"] == ""


def test_an_outline_that_crosses_itself_counts_every_part_once(doc, tmp_path):
    src = tmp_path / "a.pdf"
    src.write_bytes(pdfs.sheets())
    sid = pdfs.add_set(doc, src)
    bow = pdfs.mark(doc, sid, "area", [[50, 50], [150, 150], [150, 50], [50, 150]])
    assert (bow["value"], bow["crossed"]) == (pytest.approx(50.0), True)
    assert pdfs.mark(doc, sid, "volume", [[50, 50], [150, 150], [150, 50], [50, 150]], depth=200)["value"] == pytest.approx(10.0)
    plain = pdfs.mark(doc, sid, "area", [[50, 50], [150, 50], [150, 150], [50, 150]])
    assert plain["value"] == pytest.approx(100.0) and "crossed" not in plain


def test_a_stamp_fills_in_its_fields_and_asks_for_the_others(doc, tmp_path):
    src = tmp_path / "a.pdf"
    src.write_bytes(pdfs.sheets())
    sid = pdfs.add_set(doc, src)
    m = pdfs.mark(doc, sid, "stamp", [[50, 50]], text="Checked\nSheet {sheet} of {set}, {scale}\n{?Checked by}", custom=True, said={"Checked by": "Kim"})
    assert m["text"] == "Checked\nSheet A-001 of a, 1:100\nKim"
    for words, why in (("{?Name}", "asks for Name"), ("{shet}", "none of them")):
        with pytest.raises(Refused, match=why):
            pdfs.mark(doc, sid, "stamp", [[50, 50]], text=words, custom=True)


def test_sheet_numbers_in_the_text_lead_to_their_sheets_also_in_the_file(doc, tmp_path):
    said = ("GENERAL SEE 3/A-103 AND A-102", "A-102 SECTION", "A-103 DETAILS SEE S-9")
    src, out = tmp_path / "a.pdf", tmp_path / "o.pdf"
    src.write_bytes(pdfs.sheets(3, words=lambda i: said[i], catalog=b"/PageLabels << /Nums [0 << /P (A-) /S /D /St 101 >>] >>"))
    sid = pdfs.add_set(doc, src)
    doc.post("/review/sets/%s/index" % sid)
    links = doc.get("/review/sets/%s/pages/1/found-links" % sid)["links"]
    assert [(r["text"], r["page"]) for r in links] == [("A-103", 3), ("A-102", 2)]
    assert 60 / MM < links[0]["box"][0] < links[0]["box"][2] < links[1]["box"][0]
    assert doc.get("/review/sets/%s/pages/3/found-links" % sid)["links"] == []
    r = doc.post("/review/sets/%s/linked" % sid, {"path": str(out)})
    assert (r["links"], r["bookmarks"]) == (2, 3)
    pdf = PdfReader(str(out))
    jumps = [a.get_object()["/Dest"][0].get_object() for a in pdf.pages[0]["/Annots"]]
    assert [next(i for i, p in enumerate(pdf.pages, 1) if p.get_object() == j) for j in jumps] == [3, 2]
    assert [o.title.split(" ")[0] for o in pdf.outline] == ["A-101", "A-102", "A-103"]


def test_two_issues_are_compared_whole_and_the_markups_go_along(doc, tmp_path):
    a, b = tmp_path / "a.pdf", tmp_path / "b.pdf"
    a.write_bytes(pdfs.sheets(3, words=lambda i: "SHEET A-10%d DOOR 900 WIDE" % (i + 1)))
    order = (4, 1, 2)
    b.write_bytes(pdfs.sheets(3, words=lambda i: "SHEET A-10%d DOOR %d WIDE" % (order[i], 900 if order[i] == 1 else 1000)))
    one, two = pdfs.add_set(doc, a), pdfs.add_set(doc, b)
    ask = {"a_set": one, "b_set": two}
    plan = doc.get("/review/compare-sets", **ask)
    assert [(p["a_page"], p["b_page"]) for p in plan["pairs"]] == [(1, 2), (2, 3)] and [x["number"] for x in plan["only_a"] + plan["only_b"]] == ["A-103", "A-104"]
    assert len(doc.get("/review/compare-sets", **ask, by="order")["pairs"]) == 3
    same, other = (doc.post("/review/compare-sets/sheet", {**ask, **p}) for p in plan["pairs"])
    assert same["what"] == "same" and same["words"]["counts"] == [0, 0, 0, 0]
    assert other["what"] == "changed" and [(w["was"], w["now"]) for w in other["words"]["changed"]] == [("SHEET A-102 DOOR 900 WIDE", "SHEET A-102 DOOR 1000 WIDE")]
    out = tmp_path / "c.csv"
    assert doc.post("/review/compare-sets/export", {**ask, "path": str(out)})["changed"] == 1
    rows = list(csv.reader(out.open(encoding="utf-8")))
    assert [r[3] for r in rows[1:5]] == ["same", "changed", "only in the first set", "only in the second set"] and ["A-102", "changed", "SHEET A-102 DOOR 900 WIDE", "SHEET A-102 DOOR 1000 WIDE"] in rows
    doc.post("/review/compare-sets/export", {**ask, "path": str(tmp_path / "c.pdf")})
    assert "DOOR 1000 WIDE" in PdfReader(str(tmp_path / "c.pdf")).pages[0].extract_text()

    far = pdfs.mark(doc, one, "cloud", [[200, 60], [240, 90]], 2, text="Check")
    near = pdfs.mark(doc, one, "rect", [[20, 270], [60, 280]], 2)
    pdfs.mark(doc, one, "note", [[50, 50]], 3)
    doc.patch("/review/marks/%s" % far["id"], {"reply": "Yes"})
    doc.post("/review/punch", {"title": "Door", "set": one, "page": 1, "at": [100, 100]})
    r = doc.post("/review/carry-marks", ask)["result"]
    assert (len(r["marks"]), r["check"], r["pins"], r["sheets_without_partner"]) == (2, 1, 1, [3])
    got = {m["from"]: m for m in pdfs.marks(doc, two)}
    assert got[far["id"]]["page"] == 3 and got[far["id"]]["pts"] == far["pts"] and got[far["id"]]["replies"][0]["text"] == "Yes" and "check" not in got[far["id"]]
    assert got[near["id"]]["check"] is True and doc.get("/review")["punch"][0]["page"] == 2
    assert doc.post("/review/carry-marks", ask)["result"]["already"] == 2
    doc.post("/undo")
    doc.post("/undo")
    assert pdfs.marks(doc, two) == [] and doc.get("/review")["punch"][0]["set"] == one


def test_a_tool_of_ones_own_keeps_its_look(engine):
    was = engine.get("/api/review/tools")["tools"]
    tool = {"name": "Thick", "kind": "cloud", "colour": "blue", "text": "", "subject": "", "width": 2.0, "opacity": 0.5, "fill": "yellow"}
    try:
        engine.put("/api/review/tools", {"tools": [tool]})
        assert engine.get("/api/review/tools")["tools"] == [tool]
    finally:
        engine.put("/api/review/tools", {"tools": was})


def test_a_sheet_that_only_mentions_another_one_does_not_take_its_number(doc, tmp_path):
    src = tmp_path / "a.pdf"
    src.write_bytes(pdfs.sheets(3, words=lambda i: "SEE DETAIL 3 ON SHEET A-501"))
    pdfs.add_set(doc, src)
    assert [p["label"] for p in doc.get("/review")["sets"][0]["pages"]] == ["Page 1", "Page 2", "Page 3"]
    src.write_bytes(pdfs.sheets(3, words=lambda i: "SEE DETAIL 3 ON SHEET A-501", catalog=b"/PageLabels << /Nums [0 << /P (A-) /S /D /St 101 >>] >>"))
    pdfs.add_set(doc, src)
    assert [p["number"] for p in doc.get("/review")["sets"][1]["pages"]] == ["A-101", "A-102", "A-103"]


@pytest.mark.parametrize("head,at", [("Dwg No.", (40, 60)), ("", (40, 60)), ("Drawing number:", (700, 700))])
def test_a_number_in_a_title_block_at_the_left_or_beside_its_heading_is_found(doc, tmp_path, head, at):
    def page(i):
        x, y = at
        return b"BT /F1 18 Tf %d %d Td (S2.0%d) Tj ET BT /F1 8 Tf %d %d Td (%s) Tj ET BT /F1 8 Tf %d %d Td (LEVEL %d FRAMING) Tj ET BT /F1 10 Tf 500 400 Td (FOR LOADS SEE S1.01) Tj ET BT /F1 10 Tf 500 380 Td (SECTION 5 / S3.02) Tj ET" % (x, y, i, x, y + 25, head.encode(), x, y + 50, i)

    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R 5 0 R] /Count 2 >>"]
    for i in (1, 2):
        objs += [b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 1191 842] /Contents %d 0 R /Resources << /Font << /F1 7 0 R >> >> >>" % (2 + 2 * i), pdfs.stream(page(i))]
    src = tmp_path / "a.pdf"
    src.write_bytes(pdfs.build([*objs, b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>"]))
    sid = pdfs.add_set(doc, src)
    assert [(p["number"], p["title"]) for p in doc.post("/review/sets/%s/index" % sid)["result"]["sheets"]] == [("S2.01", "LEVEL 1 FRAMING"), ("S2.02", "LEVEL 2 FRAMING")]


def test_a_wrapped_note_or_a_list_of_sheets_does_not_beat_the_title_block(doc, tmp_path):
    rows = [(1090, 40, 9, "A-101"), (300, 300, 10, "SEE DETAIL 3 ON"), (300, 286, 10, "SHEET A-501"), (80, 700, 8, "Sheet No."), (80, 686, 8, "A-201"), (80, 672, 8, "A-202")]
    text = b" ".join(b"BT /F1 %d Tf %d %d Td (%s) Tj ET" % (size, x, y, s.encode()) for x, y, size, s in rows)
    src = tmp_path / "a.pdf"
    src.write_bytes(pdfs.build([b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>", b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 1191 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>", pdfs.stream(text), b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>"]))
    sid = pdfs.add_set(doc, src)
    assert [p["number"] for p in doc.post("/review/sets/%s/index" % sid)["result"]["sheets"]] == ["A-101"]


def test_saving_says_that_marked_places_were_not_removed(doc, tmp_path):
    src = tmp_path / "a.pdf"
    src.write_bytes(pdfs.sheets())
    sid = pdfs.add_set(doc, src)
    doc.post("/review/sets/%s/redact/mark" % sid, {"words": ["GROUND FLOOR"]})
    r = doc.post("/review/sets/%s/annotated" % sid, {"path": str(tmp_path / "b.pdf")})
    assert r["warning"].startswith("1 place is only marked for removal")
