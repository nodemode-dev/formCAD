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


def test_the_real_changes_are_found_in_their_place_on_a_moved_and_turned_sheet_and_markups_are_none(doc, tmp_path):
    walls, words = house()
    a = plan(tmp_path / "a.pdf", walls, words)
    new = [w for i, w in enumerate(walls) if i != 3] + [(200, 60, 230, 95)]
    b = plan(tmp_path / "b.pdf", new, [(x, y, "R107" if t == "R007" else t) for x, y, t in words], shift=(6.3, -4.1), turn=2.0)
    sa, sb = pdfs.add_set(doc, a), pdfs.add_set(doc, b)
    pdfs.mark(doc, sb, "cloud", [[300, 50], [350, 80]])
    doc.post("/review/sets/%s/annotated" % sb, {"path": str(b)})
    got = doc.post("/review/compare", {"a_set": sa, "a_page": 1, "b_set": sb, "b_page": 1})
    by = {r["what"]: r["box"] for r in got["regions"] if not r.get("was")}
    assert len(got["regions"]) == len(by) + sum(1 for r in got["regions"] if r.get("was"))
    assert by["removed"] == pytest.approx([166, 47, 166, 257], abs=4.0)
    assert by["added"] == pytest.approx([200, 202, 230, 237], abs=4.5)
    words = [r for r in got["regions"] if r.get("was")]
    assert {(r["was"], r["text"]) for r in words} == {("R007", "R107")}
    for r in words:
        assert 47 < r["box"][0] < 58 and 202 < r["box"][3] < 210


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


SEVEN = {"0": "abcdef", "1": "bc", "2": "abged", "3": "abgcd", "5": "afgcd", "6": "afgedc", "8": "abcdefg", "9": "abcdfg"}
BAR = {"a": (0, 2, 1, 2), "b": (1, 1, 1, 2), "c": (1, 0, 1, 1), "d": (0, 0, 1, 0), "e": (0, 0, 0, 1), "f": (0, 1, 0, 2), "g": (0, 1, 1, 1)}


def drawn(x, y, said, h=2.5):
    k = h / 2
    return [(x + (i * 1.7 + u0) * k, y + v0 * k, x + (i * 1.7 + u1) * k, y + v1 * k) for i, c in enumerate(said) for u0, v0, u1, v1 in (BAR[s] for s in SEVEN[c])]


def test_one_other_digit_in_small_drawn_lettering_is_found_on_a_busy_sheet_and_nothing_else(doc, tmp_path):
    walls, _words = house()
    spots = [(50 + 41 * (i % 8), 55 + 23 * (i // 8)) for i in range(64)]
    olds = ["8%d5" % (i % 4) for i in range(64)]
    others = {i: "835" if s != "835" else "805" for i, s in enumerate(olds) if i % 8 == 3}
    was = walls + [w for (x, y), s in zip(spots, olds) for w in drawn(x, y, s)]
    now = walls + [w for i, ((x, y), s) in enumerate(zip(spots, olds)) for w in drawn(x, y, others.get(i, s))]
    sa = pdfs.add_set(doc, plan(tmp_path / "a.pdf", was, []))
    sb = pdfs.add_set(doc, plan(tmp_path / "b.pdf", now, [], scale=0.5, shift=(100, 60), page=b"/Rotate 90"))
    got = doc.post("/review/compare", {"a_set": sa, "a_page": 1, "b_set": sb, "b_page": 1})["regions"]
    found = {i for i, (x, y) in enumerate(spots) for r in got if r["box"][0] < x + 7 and r["box"][2] > x - 1 and r["box"][1] < 298 - y and r["box"][3] > 293.5 - y}
    assert found == set(others)
    assert len(got) <= 2 * len(others)


def test_a_scan_against_the_file_it_was_printed_from_shows_only_what_changed(engine, tmp_path, monkeypatch):
    import zlib

    import numpy as np
    from scipy import ndimage

    from app.review import pages as P

    def drawn(path, wall):
        rows = b" ".join(b"%d %d m %d %d l S BT /F1 7 Tf %d %d Td (Room 1.%02d) Tj ET" % (60, y, 1000, y, 80 + y, y + 6, y // 30) for y in range(90, 780, 30))
        path.write_bytes(pdfs.build([b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>", b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 1190 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
                                     pdfs.stream(b"0.5 w %s 2 w %d 200 m %d 500 l S" % (rows, wall, wall)), b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]))
        return str(path)

    def scanned(source, path):
        g = ndimage.gaussian_filter(P.render(source, 1, 150)[:, :, :3].mean(axis=2), 1.1)
        g = np.clip((255 - (255 - g) * 1.7) * 0.94 + np.random.default_rng(1).normal(0, 4, g.shape), 0, 255).astype(np.uint8)
        path.write_bytes(pdfs.build([b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>", b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 1190 842] /Contents 4 0 R /Resources << /XObject << /I 5 0 R >> >> >>",
                                     pdfs.stream(b"q 1190 0 0 842 0 0 cm /I Do Q"), pdfs.stream(zlib.compress(g.tobytes()), b"/Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode" % g.shape[::-1])]))
        return str(path)

    old, new = drawn(tmp_path / "a.pdf", 600), drawn(tmp_path / "b.pdf", 640)
    same, other = scanned(old, tmp_path / "sa.pdf"), scanned(new, tmp_path / "sb.pdf")
    assert P.compare(old, 1, same, 1)[1] == []
    got = P.compare(old, 1, other, 1)[1]
    assert {r["what"] for r in got} == {"added", "removed"} and all(600 / pdfs.MM - 3 < r["box"][0] < 640 / pdfs.MM + 3 for r in got)
    monkeypatch.setattr(P, "_scanned", lambda *_a: False)
    assert len(P.compare(old, 1, same, 1)[1]) > 10, "without it the edges of the scan count as changes"


def test_the_words_of_a_scan_are_read_before_they_are_compared(engine, doc, tmp_path, monkeypatch):
    import zlib

    import numpy as np
    from scipy import ndimage

    from app.review import pages as P
    from app.review import setcompare as C
    from app.review import sheettext as T

    words = ("ROOM 101", "20.0 m2", "ROOM 102", "2400", "SCALE 1:100")

    def drawn(path, door):
        rows = b" ".join(b"BT /F1 11 Tf %d %d Td (%s) Tj ET" % (60 + 170 * (i % 2), 90 + 60 * i, w.encode()) for i, w in enumerate((*words, door)))
        lines = b" ".join(b"%d 60 m %d 440 l S" % (x, x) for x in (40, 45, 210, 400, 560))
        path.write_bytes(pdfs.build([b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>", b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 480] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
                                     pdfs.stream(rows + b" 1 w " + lines), b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]))
        return str(path)

    def scanned(source, path):
        g = ndimage.gaussian_filter(ndimage.rotate(P.render(source, 1, 200)[:, :, :3].mean(axis=2), 0.4, reshape=False, cval=255, order=1), 0.6)
        g = np.clip(g * 0.92 + np.random.default_rng(1).normal(0, 4, g.shape), 0, 255).astype(np.uint8)
        path.write_bytes(pdfs.build([b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>", b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 480] /Contents 4 0 R /Resources << /XObject << /I 5 0 R >> >> >>",
                                     pdfs.stream(b"q 595 0 0 480 0 0 cm /I Do Q"), pdfs.stream(zlib.compress(g.tobytes()), b"/Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode" % g.shape[::-1])]))
        return str(path)

    old = drawn(tmp_path / "a.pdf", "FD30")
    same, other = scanned(old, tmp_path / "sa.pdf"), scanned(drawn(tmp_path / "b.pdf", "FD60"), tmp_path / "sb.pdf")
    got = C.sheet(old, 1, same, 1)
    assert got["words"]["counts"] == [0, 0, 0, 0] and "scan" in got["note"] and got["what"] == "same", got
    got = C.sheet(old, 1, other, 1)
    assert [(w["was"], w["now"]) for w in got["words"]["changed"]] == [("FD30", "FD60")] and got["words"]["counts"][1:3] == [0, 0]
    one, two = pdfs.add_set(doc, old), pdfs.add_set(doc, other)
    r = doc.post("/review/compare", {"a_set": one, "a_page": 1, "b_set": two, "b_page": 1})
    assert r["regions"][0]["was"] == "FD30" and r["description"][0] == "FD60, was FD30." and not any("removed" in x for x in r["description"])

    real = T.lines
    monkeypatch.setattr(T, "lines", lambda path, page, scans=True: [] if path != old else real(path, page, scans))
    told = C.said(old, 1, other, 1, (1.0, 0.0, 0.0, 1.0, 0.0, 0.0))
    assert told["counts"] == [0, 0, 0, 0] and "not compared" in told["note"]
