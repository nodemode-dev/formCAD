"""A name that was removed is told wherever it can still be read, and leaves the project too."""
import re

from tests.review import pdfs
from tests.review.test_redaction import box, cut, everything, source


def test_a_name_behind_a_label_is_looked_for_alone(doc, tmp_path):
    src = source(tmp_path, b"BT /F1 12 Tf 50 350 Td (Client: Ann Bo) Tj ET", more=[b"<< /Type /Outlines /First 9 0 R /Last 9 0 R /Count 1 >>", b"<< /Title (House of Ann Bo) /Parent 8 0 R /Dest [3 0 R /Fit] >>", b"<< /Type /OCG /Name (Ann Bo notes) >>"],
                 catalog=b"/Outlines 8 0 R /OCProperties << /OCGs [10 0 R] /D << /Order [10 0 R] >> >>")
    sid = pdfs.add_set(doc, src)
    out = tmp_path / "out.pdf"
    r = cut(doc, sid, out, [box(45, 345, 160, 365)], use=True)
    assert r["bookmarks"] == 1 and "words" not in r
    assert "layer names" in {x["where"] for x in r["still"]}
    st = next(s for s in doc.get("/review")["sets"] if s["id"] == sid)
    assert "Ann Bo" not in str([p.get("title") for p in st["pages"]])


def test_a_name_in_a_fill_pattern_goes_when_marked_and_is_told_when_not(doc, tmp_path):
    tile = pdfs.stream(b"BT /F1 12 Tf 5 12 Td (Ann Boson) Tj ET", b"/Type /Pattern /PatternType 1 /PaintType 1 /TilingType 1 /BBox [0 0 200 40] /XStep 200 /YStep 40 /Matrix [1 0 0 1 50 200] /Resources << /Font << /F1 5 0 R >> >>")
    sid = pdfs.add_set(doc, source(tmp_path, b"BT /F1 12 Tf 50 350 Td (Ann Boson) Tj ET /Pattern cs /P1 scn 50 200 200 40 re f", more=[tile], res=b"/Pattern << /P1 8 0 R >>"))
    title, hatch = box(45, 345, 160, 365), box(45, 195, 255, 245)
    r = cut(doc, sid, tmp_path / "one.pdf", [title])
    assert {x["where"] for x in r["still"]} == {"Hatches"} and r["as_pictures"] == []
    r = cut(doc, sid, tmp_path / "both.pdf", [title, hatch])
    assert r["still"] == [] and r["as_pictures"] == [1]
    assert b"Boson" not in everything(tmp_path / "both.pdf")


def test_a_surname_that_stands_alone_is_told(doc, tmp_path):
    sid = pdfs.add_set(doc, source(tmp_path, b"BT /F1 12 Tf 50 350 Td (Ann Boson) Tj 0 -200 Td (Call Boson now) Tj ET"))
    r = cut(doc, sid, tmp_path / "out.pdf", [box(45, 345, 160, 365)])
    assert [(x["where"], x["page"], x["text"]) for x in r["still"]] == [("page", 1, "Boson")]


def test_a_name_is_told_in_a_set_of_many_sheets_with_ordinary_words_in_the_box(tmp_path):
    from app.review import redact

    objs = {1: b"<< /Type /Catalog /Pages 2 0 R /OCProperties << /OCGs [4 0 R] /D << /Order [4 0 R] >> >> >>", 3: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>", 4: b"<< /Type /OCG /Name (House Ann Boson) >>"}
    count = 90
    for i in range(count):
        said = b"BT /F1 12 Tf 50 350 Td (Scale Date Issued%s) Tj ET" % (b": Ann Boson" if i == 0 else b" Boson" if i == 77 else b"")
        objs[5 + 2 * i] = b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 400 400] /Contents %d 0 R /Resources << /Font << /F1 3 0 R >> >> >>" % (6 + 2 * i)
        objs[6 + 2 * i] = pdfs.stream(said, b"")
    objs[2] = b"<< /Type /Pages /Count %d /Kids [%s] >>" % (count, b" ".join(b"%d 0 R" % (5 + 2 * i) for i in range(count)))
    data, at = b"%PDF-1.6\n", {}
    for n in sorted(objs):
        at[n] = len(data)
        data += b"%d 0 obj\n%s\nendobj\n" % (n, objs[n])
    top = max(objs) + 1
    data += b"xref\n0 %d\n0000000000 65535 f \n" % top + b"".join(b"%010d 00000 n \n" % at[n] for n in range(1, top)) + b"trailer << /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (top, len(data))
    (tmp_path / "in.pdf").write_bytes(data)
    r = redact.remove((str(tmp_path / "in.pdf"), ""), str(tmp_path / "out.pdf"), {1: [[17.0, 12.0, 100.0, 20.0]]}, [], {}, "x")
    assert ("layer names", "Ann Boson") in {(x["where"], x["text"]) for x in r["still"]}
    assert [x["page"] for x in r["still"] if x["where"] == "page" and x["text"] == "Boson"] == [78]
    sheets = [x for x in r["still"] if x["where"] == "page" and x["text"] == "Scale Date Issued"]
    assert len(sheets) == redact.TOLD_SHEETS and sheets[0]["pages"] == count - 1


def test_the_gap_does_not_tell_how_wide_each_letter_was(doc, tmp_path):
    sid = pdfs.add_set(doc, source(tmp_path, b"BT /F1 12 Tf 50 350 Td (Owner: Willi here) Tj ET"))
    out = tmp_path / "out.pdf"
    cut(doc, sid, out, [box(91, 345, 113, 365)])
    line = next(x for x in everything(out).splitlines() if x.strip().endswith(b"TJ"))
    gaps = [g.split() for g in re.findall(rb"[)>]([-\d. ]+)[(<]", line)]
    assert len(gaps) == 1 and len(gaps[0]) == 1, line
