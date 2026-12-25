import os
import struct
import zlib

import numpy as np

from app.core import reach
from app.doc import underlays as U

MAX_PIXELS = 60_000_000
MAX_BYTES = 80 * 1024 * 1024
ADAM7 = ((0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4), (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2))
TURNS = {1: (1, 0, 0, 1, 0, 0), 2: (-1, 0, 0, 1, 1, 0), 3: (-1, 0, 0, -1, 1, 1), 4: (1, 0, 0, -1, 0, 1), 5: (0, -1, -1, 0, 1, 1), 6: (0, -1, 1, 0, 0, 1), 7: (0, 1, 1, 0, 0, 0), 8: (0, 1, -1, 0, 1, 0)}


class PictureError(ValueError):
    pass


def _samples(packed: bytes, colours: int, bits: int, w: int, h: int) -> np.ndarray:
    import ctypes

    import pypdfium2.raw as raw

    from app.review import pages as P

    stride = (w * colours * bits + 7) // 8
    out = [b"%PDF-1.4\n"]
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 10 10] /Resources << /XObject << /I 5 0 R >> >> /Contents 4 0 R >>", b"<< /Length 28 >>\nstream\nq 10 0 0 10 0 0 cm /I Do Q  \nendstream",
            b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode /DecodeParms << /Predictor 15 /Colors %d /BitsPerComponent %d /Columns %d >> /Length %d >>\nstream\n"
            % (stride, h, colours, bits, w, len(packed)) + packed + b"\nendstream"]
    at = []
    for i, o in enumerate(objs, 1):
        at.append(sum(len(x) for x in out))
        out.append(b"%d 0 obj\n" % i + o + b"\nendobj\n")
    start = sum(len(x) for x in out)
    out.append(b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % a for a in at) + b"trailer << /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % start)
    pdfium = P._pdfium()
    with U._pdfium_lock:
        pdf = pdfium.PdfDocument(b"".join(out))
        try:
            pg = pdf[0]
            ob = raw.FPDFPage_GetObject(pg.raw, 0)
            n = raw.FPDFImageObj_GetImageDataDecoded(ob, None, 0) if ob else 0
            if n < stride * h:
                raise PictureError("The PNG image data is damaged.")
            buf = (ctypes.c_ubyte * n)()
            raw.FPDFImageObj_GetImageDataDecoded(ob, buf, n)
            rows = np.frombuffer(buf, np.uint8)[: stride * h].reshape(h, stride).copy()
        finally:
            pdf.close()
    if bits == 8:
        return rows.reshape(h, w, colours)
    if bits == 16:
        return rows.reshape(h, w, colours, 2)[:, :, :, 0]
    per = 8 // bits
    shifts = np.arange(per - 1, -1, -1, dtype=np.uint8) * bits
    return ((rows[:, :, None] >> shifts) & ((1 << bits) - 1)).reshape(h, -1)[:, :w, None]


def _png(data: bytes) -> tuple:
    p = U.png_parts(data)
    w, h, bits, ct = p["w"], p["h"], p["bits"], p["ctype"]
    if w * h > MAX_PIXELS:
        raise PictureError("The picture is larger than %d million pixels." % (MAX_PIXELS // 1_000_000))
    colours = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[ct]
    if not p["interlace"]:
        s = _samples(p["idat"], colours, bits, w, h)
    else:
        try:
            flat = zlib.decompressobj().decompress(p["idat"], w * h * colours * 2 + h * 16 + 4096)
        except zlib.error as err:
            raise PictureError("The PNG image data is damaged: %s" % err)
        s = np.zeros((h, w, colours), np.uint8)
        pos = 0
        for x0, y0, dx, dy in ADAM7:
            pw, ph = (w - x0 + dx - 1) // dx, (h - y0 + dy - 1) // dy
            if pw <= 0 or ph <= 0:
                continue
            n = ph * ((pw * colours * bits + 7) // 8 + 1)
            s[y0::dy, x0::dx] = _samples(zlib.compress(flat[pos:pos + n], 1), colours, bits, pw, ph)
            pos += n
    top = (1 << bits) - 1 if bits < 8 else 255
    alpha = None
    if ct == 3:
        pal = np.frombuffer(p["plte"], np.uint8).reshape(-1, 3) if p["plte"] else np.zeros((1, 3), np.uint8)
        idx = np.minimum(s[:, :, 0], len(pal) - 1)
        if p["trns"]:
            a = np.full(len(pal), 255, np.uint8)
            t = np.frombuffer(p["trns"], np.uint8)[: len(pal)]
            a[: len(t)] = t
            alpha = a[idx]
        return pal[idx], alpha
    if ct in (4, 6):
        alpha = s[:, :, -1]
        s = s[:, :, :-1]
    elif p["trns"] and bits <= 8:
        key = [struct.unpack(">H", p["trns"][i:i + 2])[0] for i in range(0, 2 * colours, 2)]
        alpha = np.where((s == np.array(key, np.uint8)).all(axis=2), 0, 255).astype(np.uint8)
    if bits < 8:
        s = (s.astype(np.uint16) * 255 // top).astype(np.uint8)
    if alpha is not None and (alpha == 255).all():
        alpha = None
    return s, alpha


def _turn(data: bytes) -> int:
    i = 2
    while i + 4 <= len(data) and data[i] == 0xFF:
        mk, n = data[i + 1], struct.unpack(">H", data[i + 2:i + 4])[0]
        if mk == 0xE1 and data[i + 4:i + 10] == b"Exif\0\0":
            t = data[i + 10:i + 2 + n]
            e = "<" if t[:2] == b"II" else ">"
            try:
                at = struct.unpack(e + "I", t[4:8])[0]
                for k in range(struct.unpack(e + "H", t[at:at + 2])[0]):
                    tag, _ty, _c, v = struct.unpack(e + "HHIH", t[at + 2 + 12 * k:at + 12 + 12 * k])
                    if tag == 0x0112:
                        return v if v in TURNS else 1
            except struct.error:
                return 1
        if mk == 0xDA:
            break
        i += 2 + n
    return 1


def load(path: str) -> dict:
    why = reach.linked(path, reach.HOST.get())
    if why:
        raise PictureError(why)
    try:
        if os.path.getsize(path) > MAX_BYTES:
            raise PictureError("A picture is at most %d MB." % (MAX_BYTES // 1024 // 1024))
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError:
        raise PictureError("The picture %s was not found." % os.path.basename(path))
    kind = U.kind_of(path)
    try:
        if kind == "jpeg":
            info = U.jpeg_info(data[: 1024 * 1024])
            if info["comps"] not in (1, 3, 4):
                raise PictureError("The JPEG has an unknown colour layout.")
            head = {1: "/DeviceGray", 3: "/DeviceRGB", 4: "/DeviceCMYK"}[info["comps"]]
            extra = " /Decode [1 0 1 0 1 0 1 0]" if info["comps"] == 4 and info["adobe"] else ""
            return {"w": info["w"], "h": info["h"], "head": "/ColorSpace %s /BitsPerComponent 8 /Filter /DCTDecode%s" % (head, extra), "data": data, "mask": None, "turn": _turn(data)}
        if kind == "png":
            p = U.png_info(data)
            whole = U.png_parts(data)
            if not p["interlace"] and p["ctype"] in (0, 2, 3) and not whole["trns"] and p["bits"] <= 8:
                colours = {0: 1, 2: 3, 3: 1}[p["ctype"]]
                cs = {0: "/DeviceGray", 2: "/DeviceRGB"}.get(p["ctype"])
                if cs is None:
                    n = max(1, len(whole["plte"]) // 3)
                    cs = "[/Indexed /DeviceRGB %d <%s>]" % (n - 1, whole["plte"][: n * 3].hex())
                return {"w": p["w"], "h": p["h"], "head": "/ColorSpace %s /BitsPerComponent %d /Filter /FlateDecode /DecodeParms << /Predictor 15 /Colors %d /BitsPerComponent %d /Columns %d >>" % (cs, p["bits"], colours, p["bits"], p["w"]),
                        "data": whole["idat"], "mask": None, "turn": 1}
            px, alpha = _png(data)
            cs = "/DeviceGray" if px.shape[2] == 1 else "/DeviceRGB"
            return {"w": p["w"], "h": p["h"], "head": "/ColorSpace %s /BitsPerComponent 8 /Filter /FlateDecode" % cs, "data": zlib.compress(px.tobytes(), 6), "mask": None if alpha is None else zlib.compress(alpha.tobytes(), 6), "turn": 1}
    except U.UnderlayError as err:
        raise PictureError(str(err))
    raise PictureError("A picture is a PNG or JPEG file.")


def size(pic: dict) -> tuple:
    return (pic["h"], pic["w"]) if pic["turn"] >= 5 else (pic["w"], pic["h"])


def placed(pic: dict, x: float, y: float, w: float, h: float) -> tuple:
    a, b, c, d, e, f = TURNS[pic["turn"]]
    return a * w, b * h, c * w, d * h, x + e * w, y + f * h
