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


def test_the_gap_does_not_tell_how_wide_each_letter_was(doc, tmp_path):
    sid = pdfs.add_set(doc, source(tmp_path, b"BT /F1 12 Tf 50 350 Td (Owner: Willi here) Tj ET"))
    out = tmp_path / "out.pdf"
    cut(doc, sid, out, [box(91, 345, 113, 365)])
    line = next(x for x in everything(out).splitlines() if x.strip().endswith(b"TJ"))
    gaps = [g.split() for g in re.findall(rb"[)>]([-\d. ]+)[(<]", line)]
    assert len(gaps) == 1 and len(gaps[0]) == 1, line
