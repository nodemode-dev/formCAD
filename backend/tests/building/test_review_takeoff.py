import io
import math
import struct
import zlib

import pytest
from pypdf import PdfReader, PdfWriter

MM = 72.0 / 25.4
W, H = 420.0, 297.0


def sheet(path, lines, circles=(), shift=(0.0, 0.0)):
    dx, dy = shift
    out = ["0.3 w"]
    for x0, y0, x1, y1 in lines:
        out.append("%.4f %.4f m %.4f %.4f l S" % ((x0 + dx) * MM, (H - y0 - dy) * MM, (x1 + dx) * MM, (H - y1 - dy) * MM))
    for x, y, r in circles:
        k = 0.5522847498 * r
        pts = [(r, 0), (r, k), (k, r), (0, r), (-k, r), (-r, k), (-r, 0), (-r, -k), (-k, -r), (0, -r), (k, -r), (r, -k), (r, 0)]
        p = ["%.4f %.4f" % ((x + dx + a) * MM, (H - y - dy + b) * MM) for a, b in pts]
        out.append("%s m " % p[0] + " ".join("%s %s %s c" % tuple(p[i:i + 3]) for i in range(1, 13, 3)) + " S")
    body = "\n".join(out).encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.3f %.3f] /Contents 4 0 R /Resources << >> >>" % (W * MM, H * MM),
            b"<< /Length %d >>\nstream\n%s\nendstream" % (len(body), body)]
    data, at = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        at.append(len(data))
        data += b"%d 0 obj\n%s\nendobj\n" % (i, o)
    start = len(data)
    data += b"xref\n0 5\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % a for a in at) + b"trailer << /Size 5 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % start
    path.write_bytes(data)
    return str(path)


def box(x0, y0, x1, y1):
    return [(x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)]


def add_set(doc, path):
    sid = doc.post("/review/sets", {"path": path})["result"]["id"]
    doc.post("/review/sets/%s/pages/1/calibrate" % sid, {"scale": 100, "all_pages": True})
    return sid


def test_lettering_drawn_as_lines_is_read_from_a_plotted_sheet(engine, doc, tmp_path):
    drawn = engine.new_doc(template="drawing-mm-a3")
    said = {(311, 48): ("1.8", "SHEET NO."), (310, 40): ("7", "A-101"), (310, 25): ("3.5", "GROUND FLOOR PLAN"), (100, 100): ("2.5", "Shower 12.5 m2"), (60, 200): ("3", "Office 27")}
    for (x, y), (size, words) in said.items():
        drawn.type("TEXT", "%d,%d" % (x, y), size, "0", words, "")
    path = tmp_path / "plan.pdf"
    plot = {"layouts": ["Model"], "area": "window", "window": [0, 0, W, H], "scale": "1:1", "width": W, "height": H, "landscape": True, "margins": [0, 0, 0, 0], "text_mode": "geometry", "path": str(path)}
    assert drawn.post("/plot", {"kind": "pdf", "wait": True, "request": plot})["state"] == "done"
    assert not PdfReader(str(path)).pages[0].extract_text().strip()

    drawn.post("/close", {"force": True})
    sid = add_set(doc, str(path))
    lines = [r["text"] for r in doc.get("/review/sets/%s/pages/1/text" % sid)["lines"]]
    for _size, words in said.values():
        assert words in lines
    named = doc.post("/review/sets/%s/index" % sid)["result"]["sheets"][0]
    assert (named["number"], named["title"]) == ("A-101", "GROUND FLOOR PLAN")


def test_a_measured_room_follows_its_wall_onto_a_moved_new_issue(doc, tmp_path):
    shell = box(60, 60, 340, 220) + box(300, 235, 410, 287) + [(200 + 6 * i, 70 + 9 * j, 204 + 6 * i, 72 + 9 * j) for i in range(20) for j in range(3)]
    first = add_set(doc, sheet(tmp_path / "a.pdf", shell + [(160, 60, 160, 220)]))
    second = add_set(doc, sheet(tmp_path / "b.pdf", shell + [(170, 60, 170, 220)], shift=(12.0, -7.0)))
    doc.post("/review/takeoff/items", {"kind": "area", "name": "Floor", "set": first, "page": 1, "pts": [[60, 60], [160, 60], [160, 220], [60, 220]], "unit_cost": 10.0})
    got = doc.post("/review/takeoff/revision", {"a_set": first, "a_page": 1, "b_set": second, "b_page": 1})
    row = got["rows"][0]
    was, now = 10.0 * 16.0, 11.0 * 16.0
    assert row["a"] == pytest.approx(was, abs=0.2)
    assert row["b"] == pytest.approx(now, abs=0.4)
    assert row["cost_change"] == pytest.approx((now - was) * 10.0, abs=5.0)


def test_turned_copies_of_a_symbol_are_counted_and_lookalikes_are_not(doc, tmp_path):
    lines, circles, real = [], [], []
    for i in range(12):
        x, y, a = 40.0 + 30.0 * (i % 6), 60.0 + 60.0 * (i // 6), math.radians(35.0 * i)

        def turn(u, v):
            return x + u * math.cos(a) - v * math.sin(a), y + u * math.sin(a) + v * math.cos(a)

        for p, q in (((-3, 0), (3, 0)), ((-3, 0), (-3, 3)), ((-3, 3), (3, 0))):
            lines.append((*turn(*p), *turn(*q)))
        if i % 4 != 3:
            circles.append((*turn(1.0, 2.5), 0.8))
            real.append((x, y))
    sid = add_set(doc, sheet(tmp_path / "s.pdf", lines, circles))
    got = doc.post("/review/takeoff/find", {"set": sid, "page": 1, "box": [36.5, 59.0, 43.5, 63.8], "any_rotation": True})
    sure = [f["at"] for f in got["finds"] if f["sure"]]
    assert len(sure) == len(real)
    for x, y in real:
        assert min(math.dist((x, y), p) for p in sure) < 4.0


def test_a_see_through_picture_reaches_the_annotated_pdf_with_its_own_pixels(doc, tmp_path):
    w, h = 24, 16
    rows = [[(x * 10, y * 15, 90, 255 if x < 12 else 0) for x in range(w)] for y in range(h)]

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    raw = b"".join(b"\0" + b"".join(bytes(p) for p in r) for r in rows)
    photo = tmp_path / "p.png"
    photo.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
    blank = PdfWriter()
    blank.add_blank_page(width=W * MM, height=H * MM)
    blank.write(str(tmp_path / "blank.pdf"))
    sid = add_set(doc, str(tmp_path / "blank.pdf"))
    doc.post("/review/marks", {"set": sid, "page": 1, "kind": "image", "pts": [[50, 50], [98, 82]], "image": str(photo)})
    out = tmp_path / "out.pdf"
    doc.post("/review/sets/%s/annotated" % sid, {"path": str(out)})

    note = PdfReader(io.BytesIO(out.read_bytes())).pages[0]["/Annots"][0].get_object()
    found = [x.get_object() for x in note["/AP"]["/N"].get_object()["/Resources"]["/XObject"].values()]
    picture = next(x for x in found if x["/Subtype"] == "/Image")
    assert (picture["/Width"], picture["/Height"]) == (w, h)
    assert picture.get_data() == b"".join(bytes(p[:3]) for r in rows for p in r)
    assert picture["/SMask"].get_object().get_data() == bytes(p[3] for r in rows for p in r)
