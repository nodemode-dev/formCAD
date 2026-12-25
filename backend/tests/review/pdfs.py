"""PDF files written by hand, so that what a test expects does not come from the code that is tested."""

MM = 72.0 / 25.4


def build(objs, extra=b"", root=1, stream_xref=False) -> bytes:
    data, at = b"%PDF-1.7\n", []
    for i, o in enumerate(objs, 1):
        at.append(len(data))
        data += b"%d 0 obj\n%s\nendobj\n" % (i, o)
    start = len(data)
    if stream_xref:
        n = len(objs) + 1
        rows = b"\x00\x00\x00\x00\x00\xff" + b"".join(b"\x01" + a.to_bytes(4, "big") + b"\x00" for a in at + [start])
        return data + b"%d 0 obj\n<< /Type /XRef /Size %d /Root %d 0 R /W [1 4 1] /Length %d %s >>\nstream\n%s\nendstream\nendobj\nstartxref\n%d\n%%%%EOF\n" % (n, n + 1, root, len(rows), extra, rows, start)
    return data + b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % a for a in at) + b"trailer << /Size %d /Root %d 0 R %s >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, root, extra, start)


def stream(body: bytes, head: bytes = b"") -> bytes:
    return b"<< %s /Length %d >>\nstream\n%s\nendstream" % (head, len(body), body)


def sheets(n=1, w=420.0, h=297.0, page=b"", catalog=b"", more=(), words=None, pages=None, **kw) -> bytes:
    """n pages of w by h mm, each with a frame, a line across and a line of text. Objects given in more start at number 3 + 2 * n + 1."""
    font = 3 + 2 * n
    objs = [b"<< /Type /Catalog /Pages 2 0 R %s >>" % catalog, b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(b"%d 0 R" % (3 + 2 * i) for i in range(n)), n)]
    for i in range(n):
        said = (words(i) if words else "SHEET A-%03d SCALE 1:100 GROUND FLOOR" % (i + 1)).encode("latin-1")
        body = b"0.5 w 28 28 %.2f %.2f re S 40 40 m 300 200 l S BT /F1 12 Tf 60 60 Td (%s) Tj ET" % (w * MM - 56, h * MM - 56, said)
        objs += [b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.3f %.3f] /Contents %d 0 R /Resources << /Font << /F1 %d 0 R >> >> %s >>" % (w * MM, h * MM, 4 + 2 * i, font, (pages or {}).get(i, page)), stream(body)]
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    return build([*objs, *more], **kw)


def add_set(doc, path, **kw):
    return doc.post("/review/sets", {"path": str(path), **kw})["result"]["id"]


def marks(doc, sid=None):
    return [m for m in doc.get("/review")["marks"] if sid is None or m["set"] == sid]


def mark(doc, sid, kind, pts, page=1, **kw):
    return doc.post("/review/marks", {"set": sid, "page": page, "kind": kind, "pts": pts, **kw})["result"]
