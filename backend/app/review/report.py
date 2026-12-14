import datetime
import hashlib
import os
import struct
import zlib

from app.output.pdfwrite import Pdf, num

W, H = 595.28, 841.89
M = 42.0
WIDTHS = {c: 556 for c in "0123456789"}
WIDTHS.update({" ": 278, ".": 278, ",": 278, ":": 278, ";": 278, "-": 333, "/": 278, "(": 333, ")": 333, "i": 222, "l": 222, "j": 222, "t": 278, "f": 278, "r": 333, "I": 278,
               "m": 833, "w": 722, "M": 833, "W": 944})


def _w(s: str, size: float) -> float:
    return sum(WIDTHS.get(c, 500 if c.islower() else 667) for c in s) * size / 1000.0


def _latin(s: str) -> str:
    return str(s).encode("latin-1", "replace").decode("latin-1")


def _esc(s: str) -> str:
    return _latin(s).replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").replace("\r", " ").replace("\n", " ")


def _wrap(s: str, size: float, width: float) -> list:
    out = []
    for para in str(s).split("\n"):
        line = ""
        for word in para.split(" "):
            cand = (line + " " + word).strip()
            if _w(cand, size) <= width or not line:
                line = cand
            else:
                out.append(line)
                line = word
        out.append(line)
    return out


def _jpeg_size(data: bytes):
    i = 2
    while i < len(data) - 9:
        if data[i] != 0xFF:
            i += 1
            continue
        mk = data[i + 1]
        if mk in (0xC0, 0xC1, 0xC2):
            h, w = struct.unpack(">HH", data[i + 5:i + 9])
            comps = data[i + 9]
            return w, h, comps
        i += 2 + struct.unpack(">H", data[i + 2:i + 4])[0]
    return None


def _png(data: bytes):
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    w, h, depth, ctype, _c, _f, inter = struct.unpack(">IIBBBBB", data[16:29])
    if depth != 8 or inter != 0 or ctype not in (0, 2):
        return None
    idat, i = b"", 8
    while i < len(data):
        n = struct.unpack(">I", data[i:i + 4])[0]
        kind = data[i + 4:i + 8]
        if kind == b"IDAT":
            idat += data[i + 8:i + 8 + n]
        i += 12 + n
    return w, h, (1 if ctype == 0 else 3), idat


class Report:
    def __init__(self, title: str):
        self.pdf = Pdf(compress=True)
        self.pages, self.ops, self.images = [], [], {}
        self.title = title
        self.y = 0.0
        self.font = self.pdf.add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
        self.bold = self.pdf.add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
        self.page()

    def page(self):
        if self.ops:
            self.pages.append((self.ops, dict(self.images_on)))
        self.ops, self.images_on = [], {}
        self.y = H - M
        self.text(self.title, 9, bold=True, grey=True)
        self.y -= 6

    def need(self, h: float):
        if self.y - h < M:
            self.page()

    def text(self, s: str, size: float = 10, bold: bool = False, grey: bool = False, x: float = M):
        self.need(size * 1.4)
        self.ops.append("BT /%s %s Tf %s g %s %s Td (%s) Tj ET" % ("F2" if bold else "F1", num(size), "0.45" if grey else "0", num(x), num(self.y - size), _esc(s)))
        self.y -= size * 1.4

    def para(self, s: str, size: float = 10, x: float = M):
        for line in _wrap(_latin(s), size, W - x - M):
            self.text(line, size, x=x)

    def rule(self):
        self.need(8)
        self.ops.append("0.8 G 0.5 w %s %s m %s %s l S" % (num(M), num(self.y - 3), num(W - M), num(self.y - 3)))
        self.y -= 8

    def row(self, cells: list, widths: list, size: float = 8.5, bold: bool = False):
        lines = [_wrap(_latin(c), size, w - 4) for c, w in zip(cells, widths)]
        hgt = max(len(l) for l in lines) * size * 1.3 + 3
        self.need(hgt)
        x = M
        for l, w in zip(lines, widths):
            yy = self.y
            for t in l:
                self.ops.append("BT /%s %s Tf 0 g %s %s Td (%s) Tj ET" % ("F2" if bold else "F1", num(size), num(x), num(yy - size), _esc(t)))
                yy -= size * 1.3
            x += w
        self.y -= hgt

    def image(self, path: str, max_w: float, max_h: float, x: float = M) -> bool:
        try:
            with open(path, "rb") as fh:
                data = fh.read(30 * 1024 * 1024)
        except OSError:
            return False
        key = hashlib.sha1(data).hexdigest()[:12]
        if key not in self.images:
            if data[:2] == b"\xff\xd8":
                s = _jpeg_size(data)
                if not s or s[2] not in (1, 3):
                    return False
                w, h, comps = s
                n = self.pdf.add(("<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /%s /BitsPerComponent 8 /Filter /DCTDecode /Length %d >>\nstream\n"
                                  % (w, h, "DeviceGray" if comps == 1 else "DeviceRGB", len(data))).encode("latin-1") + data + b"\nendstream")
            else:
                p = _png(data)
                if not p:
                    return False
                w, h, comps, idat = p
                n = self.pdf.add(("<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /%s /BitsPerComponent 8 /Filter /FlateDecode /DecodeParms << /Predictor 15 /Colors %d /Columns %d >> /Length %d >>\nstream\n"
                                  % (w, h, "DeviceGray" if comps == 1 else "DeviceRGB", comps, w, len(idat))).encode("latin-1") + idat + b"\nendstream")
            self.images[key] = (n, w, h)
        n, w, h = self.images[key]
        k = min(max_w / w, max_h / h)
        dw, dh = w * k, h * k
        self.need(dh + 4)
        name = "Im" + key
        self.images_on[name] = n
        self.ops.append("q %s 0 0 %s %s %s cm /%s Do Q" % (num(dw), num(dh), num(x), num(self.y - dh), name))
        self.y -= dh + 4
        return True

    def save(self, path: str) -> int:
        self.pages.append((self.ops, dict(self.images_on)))
        pages_id = self.pdf.reserve()
        kids = []
        for i, (ops, imgs) in enumerate(self.pages, 1):
            ops = ops + ["BT /F1 8 Tf 0.45 g %s %s Td (%s) Tj ET" % (num(W - M - 60), num(M - 20), "Page %d of %d" % (i, len(self.pages)))]
            content = self.pdf.stream("", "\n".join(ops).encode("latin-1"))
            xo = " ".join("/%s %d 0 R" % (k, v) for k, v in imgs.items())
            kids.append(self.pdf.add("<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %s %s] /Resources << /Font << /F1 %d 0 R /F2 %d 0 R >> /XObject << %s >> >> /Contents %d 0 R >>"
                                     % (pages_id, num(W), num(H), self.font, self.bold, xo, content)))
        self.pdf.put(pages_id, "<< /Type /Pages /Kids [%s] /Count %d >>" % (" ".join("%d 0 R" % k for k in kids), len(kids)))
        root = self.pdf.add("<< /Type /Catalog /Pages %d 0 R >>" % pages_id)
        info = self.pdf.add("<< /Title (%s) /Producer (FormCAD) /CreationDate (D:%s) >>" % (_esc(self.title), datetime.datetime.now().strftime("%Y%m%d%H%M%S")))
        data = self.pdf.finish(root, info, hashlib.md5(self.title.encode("utf-8", "replace") + str(len(kids)).encode()).hexdigest())
        tmp = path + ".part"
        with open(tmp, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
        return len(kids)


def punch_pdf(R: dict, items: list, path: str, title: str, filt: dict | None, label) -> dict:
    rep = Report(title)
    rep.text(title, 16, bold=True)
    counts = {}
    for p in items:
        counts[p["status"]] = counts.get(p["status"], 0) + 1
    rep.text("%d items · %s" % (len(items), ", ".join("%s %d" % kv for kv in sorted(counts.items())) or "none"), 10, grey=True)
    if filt:
        rep.text("Filter: " + ", ".join("%s %s" % (k.replace("_", " "), v) for k, v in filt.items()), 9, grey=True)
    rep.text("Printed " + datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), 9, grey=True)
    rep.rule()
    widths = [40, 150, 62, 50, 90, 55, 64]
    rep.row(["Id", "Title", "Status", "Priority", "Assignee", "Due", "Sheet"], widths, bold=True)
    for p in items:
        rep.row([p["id"], p["title"], p["status"], p.get("priority", "Normal"), p.get("assignee", ""), p.get("due", ""), label(p)], widths)
    embedded = skipped = 0
    for p in items:
        rep.page()
        rep.text("%s  %s" % (p["id"], p["title"]), 13, bold=True)
        rep.text("%s · %s priority · %s" % (p["status"], p.get("priority", "Normal"), ("assigned to " + p["assignee"]) if p.get("assignee") else "unassigned"), 10, grey=True)
        facts = [("Due", p.get("due")), ("Trade", p.get("trade")), ("Sheet", label(p)), ("Model element", (p.get("model") or {}).get("guid")), ("Raised by", "%s, %s" % (p.get("author", ""), p.get("when", "")[:16]))]
        for k, v in facts:
            if v:
                rep.text("%s: %s" % (k, v), 10)
        if p.get("note"):
            rep.rule()
            rep.para(p["note"])
        hist = p.get("history") or []
        if len(hist) > 1:
            rep.rule()
            rep.text("History", 10, bold=True)
            for h in hist:
                rep.text("%s  %s  %s" % (h.get("when", "")[:16], h.get("status", ""), h.get("who", "")), 9)
        for ph in p.get("photos") or ([p["photo"]] if p.get("photo") else []):
            rep.rule()
            if rep.image(ph, W - 2 * M, 320):
                embedded += 1
            else:
                skipped += 1
                rep.text("Photo not embedded (only JPEG and plain PNG are): %s" % os.path.basename(ph), 9, grey=True)
    pages = rep.save(path)
    return {"path": path, "items": len(items), "pages": pages, "photos": embedded, "photos_skipped": skipped}
