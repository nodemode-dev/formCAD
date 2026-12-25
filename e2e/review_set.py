"""A drawing set as an office sends it: several sizes, sheets stored turned, a scan, bookmarks. Written without a PDF library."""
import zlib
from pathlib import Path

MM = 72 / 25.4
SIZES = {"A1": (841, 594), "A3": (420, 297), "A4": (210, 297)}
TITLES = ("Ground floor plan", "First floor plan", "Roof plan", "Section A-A", "Section B-B", "North elevation", "Door schedule", "Stair detail")


def kind_of(n: int) -> tuple:
    size = "A4" if n % 10 == 7 else "A3" if n % 3 == 0 else "A1"
    return size, 90 if n % 10 == 4 else 0, n % 10 == 9


def _sheet(n: int, w: float, h: float, dense: int) -> bytes:
    out = ["0.3 w 0 0 0 RG 0 0 0 rg", "%g %g %g %g re S" % (28, 28, w - 56, h - 56)]
    step = (min(w, h) - 120) / dense
    for i in range(dense):
        y = 60 + i * step
        out.append("%g %g m %g %g l S" % (60, y, w - 200, y))
        out.append("%g %g m %g %g l S" % (60 + i * (w - 260) / dense, 60, 60 + i * (w - 260) / dense, h - 60))
    out.append("2 w %g %g %g %g re S" % (100 * MM, 50 * MM, 100 * MM, 50 * MM))
    for i in range(24):
        out.append("BT /F1 7 Tf %g %g Td (Room %d.%02d) Tj ET" % (70 + (i % 6) * (w - 300) / 6, 80 + (i // 6) * (h - 160) / 4, n, i + 1))
    out.append("BT /F1 12 Tf %g 60 Td (%s) Tj ET" % (w - 190, TITLES[n % len(TITLES)]))
    out.append("BT /F1 10 Tf %g 46 Td (SCALE 1:100) Tj ET" % (w - 190))
    out.append("BT /F1 16 Tf %g 34 Td (A-%d) Tj ET" % (w - 90, 100 + n))
    return "\n".join(out).encode("ascii")


def _scan(side: int = 900) -> bytes:
    rows = []
    for y in range(side):
        rows.append(bytes(30 if (x % 90 < 2 or y % 70 < 2) and 40 < x < side - 40 else 236 + (x * 7 + y * 13) % 12 for x in range(side)))
    return b"".join(rows)


def write_set(path: Path, pages: int = 60, dense: int = 60, moved: int = 0) -> Path:
    """`moved` shifts the thick rectangle of sheet `moved` by 20 mm, for a later issue of the same set."""
    objects: list = [b"", b""]

    def add(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    def stream(head: str, data: bytes) -> int:
        packed = zlib.compress(data, 6)
        return add(("<< %s /Filter /FlateDecode /Length %d >>\nstream\n" % (head, len(packed))).encode() + packed + b"\nendstream")

    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    scan = 0
    kids = []
    for n in range(1, pages + 1):
        size, turn, scanned = kind_of(n)
        w, h = (v * MM for v in SIZES[size])
        if turn:
            w, h = h, w
        if scanned:
            scan = scan or stream("/Type /XObject /Subtype /Image /Width 900 /Height 900 /ColorSpace /DeviceGray /BitsPerComponent 8", _scan())
            body = ("q %g 0 0 %g 0 0 cm /Im1 Do Q" % (w, h)).encode()
            res = "/XObject << /Im1 %d 0 R >>" % scan
        else:
            body = _sheet(n, w, h, dense)
            if n == moved:
                body = body.replace(b"2 w %g" % (100 * MM), b"2 w %g" % (120 * MM))
            res = "/Font << /F1 %d 0 R >>" % font
        content = stream("", body)
        kids.append(add(("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %g %g] /Rotate %d /Resources << %s >> /Contents %d 0 R >>" % (w, h, turn, res, content)).encode()))
    marks = [(1, "Plans"), (min(pages, 6), "Elevations"), (min(pages, 8), "Details")]
    root = len(objects) + 1
    ids = [root + 1 + i for i in range(len(marks))]
    add(("<< /Type /Outlines /First %d 0 R /Last %d 0 R /Count %d >>" % (ids[0], ids[-1], len(ids))).encode())
    for i, (page, title) in enumerate(marks):
        near = (" /Prev %d 0 R" % ids[i - 1] if i else "") + (" /Next %d 0 R" % ids[i + 1] if i + 1 < len(ids) else "")
        add(("<< /Title (%s) /Parent %d 0 R /Dest [%d 0 R /Fit]%s >>" % (title, root, kids[page - 1], near)).encode())
    objects[0] = ("<< /Type /Catalog /Pages 2 0 R /Outlines %d 0 R >>" % root).encode()
    objects[1] = ("<< /Type /Pages /Count %d /Kids [%s] >>" % (pages, " ".join("%d 0 R" % k for k in kids))).encode()
    out = bytearray(b"%PDF-1.5\n")
    at = []
    for i, body in enumerate(objects, 1):
        at.append(len(out))
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1) + b"".join(b"%010d 00000 n \n" % a for a in at)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, start)
    path.write_bytes(bytes(out))
    return path
