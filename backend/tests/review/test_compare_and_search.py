import math

import pytest

from tests.review import pdfs
from tests.review.pdfs import MM


def plan(path, walls, words, shift=(0.0, 0.0), turn=0.0, scale=1.0, page=b""):
    a = math.radians(turn)
    m = "%.6f %.6f %.6f %.6f %.4f %.4f" % (scale * math.cos(a), scale * math.sin(a), -scale * math.sin(a), scale * math.cos(a), shift[0] * MM, shift[1] * MM)
    ops = ["%.2f %.2f m %.2f %.2f l S" % tuple(v * MM for v in w) for w in walls] + ["BT /F1 10 Tf %.2f %.2f Td (%s) Tj ET" % (x * MM, y * MM, t) for x, y, t in words]
    path.write_bytes(pdfs.build([b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
                                 b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.3f %.3f] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> %s >>" % (420 * MM, 297 * MM, page),
                                 pdfs.stream(("q %s cm 0.6 w %s Q" % (m, " ".join(ops))).encode()), b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]))
    return path


def house():
    walls = [(x, 40, x, 250) for x in range(40, 380, 42)] + [(40, y, 376, y) for y in (40, 110, 125, 250)]
    walls += [(45 + 37 * i % 310, 45 + 53 * i % 190, 52 + 37 * i % 310 + i % 5, 47 + 53 * i % 190 + i % 7) for i in range(50)]
    words = [(48 + 42 * (i % 7), 60 + 30 * (i // 7), "R%03d" % i) for i in range(28)]
    return walls, words


@pytest.mark.parametrize("moved", [{"shift": (6.3, -4.1), "turn": 2.0}, {"scale": 0.5, "shift": (100, 60), "page": b"/Rotate 90"}])
def test_the_real_changes_are_found_in_their_place_however_the_new_sheet_lies(doc, tmp_path, moved):
    walls, words = house()
    a = plan(tmp_path / "a.pdf", walls, words)
    new = [w for i, w in enumerate(walls) if i != 3] + [(200, 60, 230, 95)]
    b = plan(tmp_path / "b.pdf", new, [(x, y, "R107" if t == "R007" else t) for x, y, t in words], **moved)
    sa, sb = pdfs.add_set(doc, a), pdfs.add_set(doc, b)
    pdfs.mark(doc, sb, "cloud", [[300, 50], [350, 80]])
    doc.post("/review/sets/%s/annotated" % sb, {"path": str(b)})
    got = doc.post("/review/compare", {"a_set": sa, "a_page": 1, "b_set": sb, "b_page": 1})
    by = {(r["what"], r.get("was", "")): r["box"] for r in got["regions"]}
    assert sorted(w for _k, w in by) == ["", "", "R007"]
    assert next(r["text"] for r in got["regions"] if r.get("was")) == "R107"
    assert by["removed", ""] == pytest.approx([166, 47, 166, 257], abs=4.0)
    assert by["added", ""] == pytest.approx([200, 202, 230, 237], abs=4.5)
    word = next(b for k, b in by.items() if k[1])
    assert 47 < word[0] < 58 and word[3] == pytest.approx(207, abs=2.0)


def test_search_goes_over_all_sheets_of_all_sets(doc, tmp_path):
    many, one = tmp_path / "many.pdf", tmp_path / "one.pdf"
    many.write_bytes(pdfs.sheets(40, words=lambda i: "SHEET A-%03d Room %d office with door D%02d" % (i + 1, i, i)))
    one.write_bytes(pdfs.sheets(1, page=b"/Rotate 90", words=lambda i: "SHEET B-001 plant room with door D07"))
    m, o = pdfs.add_set(doc, many), pdfs.add_set(doc, one)
    got = doc.get("/review/search", q="door d07")
    assert [(h["set"], h["page"], h["sheet"]) for h in got["hits"]] == [(m, 8, "A-008"), (o, 1, "B-001")]
    turned = got["hits"][1]["box"]
    assert turned[3] - turned[1] > turned[2] - turned[0] and turned[0] == pytest.approx(60 / MM, abs=1.5)
    assert doc.get("/review/search", q="nothing like this")["hits"] == []
