import struct
import zlib

import numpy as np

MAX_SIDE = 65535
MAX_PIXELS = 500_000_000
TYPE_SIZE = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8, 13: 4, 16: 8, 17: 8, 18: 8}
COMPRESSION = {1: "none", 2: "ccitt", 3: "ccitt", 4: "ccitt", 5: "lzw", 7: "jpeg", 8: "deflate", 32773: "packbits", 32946: "deflate"}
NAMES = {6: "old style JPEG", 34712: "JPEG 2000", 50000: "Zstandard", 50001: "WebP", 34925: "LZMA", 34887: "LERC", 34661: "JBIG"}


class RasterError(ValueError):
    pass


def is_tiff(head: bytes) -> bool:
    return head[:4] in (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+")


def is_bmp(head: bytes) -> bool:
    return head[:2] == b"BM"


class Tiff:
    def __init__(self, data: bytes):
        self.data = data
        self.end = "<" if data[:2] == b"II" else ">"
        self.big = struct.unpack(self.end + "H", data[2:4])[0] == 43
        self.pages = []
        at = self.num("Q", 8) if self.big else self.num("I", 4)
        seen = set()
        while at and at not in seen and len(self.pages) < 4096:
            seen.add(at)
            tags, at = self.ifd(at)
            if 256 in tags and 257 in tags and not int(self.first(tags, 254, 0)) & 1:
                self.pages.append(tags)
        if not self.pages:
            raise RasterError("The TIFF file holds no picture.")

    def num(self, code, at):
        n = struct.calcsize(code)
        if at < 0 or at + n > len(self.data):
            raise RasterError("The TIFF file ends too early.")
        return struct.unpack(self.end + code, self.data[at:at + n])[0]

    def ifd(self, at):
        if self.big:
            count, at, step, inline = self.num("Q", at), at + 8, 20, 8
        else:
            count, at, step, inline = self.num("H", at), at + 2, 12, 4
        if count > 4096:
            raise RasterError("The TIFF directory is damaged.")
        tags = {}
        for i in range(count):
            p = at + i * step
            tag, kind = self.num("H", p), self.num("H", p + 2)
            n = self.num("Q", p + 4) if self.big else self.num("I", p + 4)
            size = TYPE_SIZE.get(kind, 0) * n
            v = p + (12 if self.big else 8)
            if size > inline:
                v = self.num("Q", v) if self.big else self.num("I", v)
            if size and v + size <= len(self.data):
                tags[tag] = (kind, n, v)
        after = at + count * step
        try:
            return tags, self.num("Q", after) if self.big else self.num("I", after)
        except RasterError:
            return tags, 0

    def values(self, tags, tag, default=()):
        if tag not in tags:
            return list(default)
        kind, n, at = tags[tag]
        raw = self.data[at:at + TYPE_SIZE[kind] * n]
        if kind in (1, 2, 6, 7):
            return raw if kind in (2, 7) else list(raw)
        if kind in (5, 10):
            v = struct.unpack(self.end + ("I" if kind == 5 else "i") * (2 * n), raw)
            return [v[2 * i] / v[2 * i + 1] if v[2 * i + 1] else 0.0 for i in range(n)]
        code = {3: "H", 4: "I", 8: "h", 9: "i", 11: "f", 12: "d", 13: "I", 16: "Q", 17: "q", 18: "Q"}[kind]
        return list(struct.unpack(self.end + code * n, raw))

    def first(self, tags, tag, default=0):
        v = self.values(tags, tag)
        return v[0] if len(v) else default

    def page(self, number: int):
        if not 1 <= number <= len(self.pages):
            raise RasterError("The TIFF file has %d page(s); page %d does not exist." % (len(self.pages), number))
        return self.pages[number - 1]

    def info(self, number: int = 1) -> dict:
        t = self.page(number)
        w, h = int(self.first(t, 256)), int(self.first(t, 257))
        turned = int(self.first(t, 274, 1)) >= 5
        rx, ry = float(self.first(t, 282, 0.0)), float(self.first(t, 283, 0.0))
        unit = int(self.first(t, 296, 2))
        k = {2: 1.0, 3: 2.54}.get(unit, 0.0)
        if turned:
            w, h, rx, ry = h, w, ry, rx
        if not (0 < w <= MAX_SIDE and 0 < h <= MAX_SIDE) or w * h > MAX_PIXELS:
            raise RasterError("The TIFF picture has a size that cannot be read.")
        return {"w": w, "h": h, "pages": len(self.pages), "dpi": (rx * k, (ry or rx) * k)}

    def shape(self, number: int):
        t = self.page(number)
        s = {"w": int(self.first(t, 256)), "h": int(self.first(t, 257)), "comp": int(self.first(t, 259, 1)), "photo": int(self.first(t, 262, 1)), "spp": int(self.first(t, 277, 1)), "planar": int(self.first(t, 284, 1)), "predictor": int(self.first(t, 317, 1)), "order": int(self.first(t, 266, 1)), "turn": int(self.first(t, 274, 1)), "extra": self.values(t, 338)}
        bits = self.values(t, 258, [1])
        if len(set(bits)) != 1 or bits[0] not in (1, 2, 4, 8, 16):
            raise RasterError("TIFF pictures with %s bits a sample are not read." % "/".join(str(b) for b in bits))
        s["bits"] = int(bits[0])
        if int(self.first(t, 339, 1)) not in (1, 4):
            raise RasterError("TIFF pictures with floating point samples are not read.")
        if s["comp"] not in COMPRESSION:
            raise RasterError("TIFF pictures with %s compression are not read." % NAMES.get(s["comp"], "number %d" % s["comp"]))
        if s["photo"] not in (0, 1, 2, 3, 5, 6):
            raise RasterError("TIFF pictures with colour model %d are not read." % s["photo"])
        s["tiled"] = 322 in t
        s["offs"] = [int(v) for v in self.values(t, 324 if s["tiled"] else 273)]
        s["lens"] = [int(v) for v in self.values(t, 325 if s["tiled"] else 279)]
        s["cw"] = int(self.first(t, 322)) if s["tiled"] else s["w"]
        s["ch"] = int(self.first(t, 323)) if s["tiled"] else min(int(self.first(t, 278, s["h"])) or s["h"], s["h"])
        s["t4"] = int(self.first(t, 292, 0))
        s["tables"] = bytes(self.values(t, 347)) if 347 in t else b""
        if not s["offs"] or s["cw"] <= 0 or s["ch"] <= 0:
            raise RasterError("The TIFF file does not say where its picture is.")
        if not s["lens"]:
            s["lens"] = [len(self.data) - s["offs"][0]] if len(s["offs"]) == 1 else [b - a for a, b in zip(s["offs"], s["offs"][1:] + [len(self.data)])]
        return s

    def chunk(self, s, i):
        raw = self.data[s["offs"][i]:s["offs"][i] + s["lens"][i]]
        return FLIP[np.frombuffer(raw, np.uint8)].tobytes() if s["order"] == 2 and s["comp"] in (1, 2, 3, 4) and s["bits"] == 1 else raw


FLIP = np.array([int("{:08b}".format(i)[::-1], 2) for i in range(256)], dtype=np.uint8)


def through_pdfium(w: int, h: int, bits: int, comps: int, spec: str, data: bytes) -> np.ndarray:
    import pypdfium2 as pdfium

    from app.doc.underlays import _bitmap_rgba, _pdfium_lock
    from app.output.pdfwrite import Pdf

    pdf = Pdf(False)
    root, pages, page, info = pdf.reserve(), pdf.reserve(), pdf.reserve(), pdf.reserve()
    space = {1: "/DeviceGray", 3: "/DeviceRGB", 4: "/DeviceCMYK"}[comps]
    img = pdf.stream("/Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace %s /BitsPerComponent %d %s" % (w, h, space, bits, spec), data, compress=False)
    body = pdf.stream("", b"q 1 0 0 1 0 0 cm /I Do Q", compress=False)
    pdf.put(info, "<< >>")
    pdf.put(root, "<< /Type /Catalog /Pages %d 0 R >>" % pages)
    pdf.put(pages, "<< /Type /Pages /Kids [%d 0 R] /Count 1 >>" % page)
    pdf.put(page, "<< /Type /Page /Parent %d 0 R /MediaBox [0 0 1 1] /Contents %d 0 R /Resources << /XObject << /I %d 0 R >> >> >>" % (pages, body, img))
    raw = pdf.finish(root, info, "00")
    with _pdfium_lock:
        doc = pdfium.PdfDocument(raw)
        try:
            for obj in doc[0].get_objects():
                if obj.type == 3:
                    return _bitmap_rgba(obj.get_bitmap(render=False))[:, :, :3].copy()
        except pdfium.PdfiumError:
            pass
        finally:
            doc.close()
    raise RasterError("The picture data is damaged.")


def unpack_bits(data: bytes, size: int) -> bytes:
    out = bytearray()
    i, n = 0, len(data)
    while i < n and len(out) < size:
        c = data[i]
        i += 1
        if c < 128:
            out += data[i:i + c + 1]
            i += c + 1
        elif c > 128 and i < n:
            out += data[i:i + 1] * (257 - c)
            i += 1
    return bytes(out)


def unpack_lzw(data: bytes, size: int) -> bytes:
    if len(data) > 1 and data[0] == 0 and data[1] & 1:
        raise RasterError("TIFF pictures with the old form of LZW are not read; save the picture again.")
    base = [bytes([i]) for i in range(256)] + [b"", b""]
    table = list(base)
    out = []
    total = 0
    acc = have = pos = 0
    width = 9
    prev = b""
    n = len(data)
    while total < size:
        while have < width and pos < n:
            acc = (acc << 8) | data[pos]
            pos += 1
            have += 8
        if have < width:
            break
        have -= width
        code = acc >> have
        acc &= (1 << have) - 1
        if code == 256:
            table = list(base)
            width = 9
            prev = b""
            continue
        if code == 257:
            break
        if code < len(table):
            word = table[code]
        elif prev:
            word = prev + prev[:1]
        else:
            raise RasterError("The picture data is damaged.")
        out.append(word)
        total += len(word)
        if prev and len(table) < 4096:
            table.append(prev + word[:1])
        prev = word
        k = len(table) + 1
        width = 9 if k < 512 else 10 if k < 1024 else 11 if k < 2048 else 12
    return b"".join(out)


def _bytes_of(s, raw, stride, rows):
    size = stride * rows
    kind = COMPRESSION[s["comp"]]
    if kind == "none":
        out = raw
    elif kind == "packbits":
        out = unpack_bits(raw, size)
    elif kind == "lzw":
        if size > 4096 and stride <= MAX_SIDE and not (raw[:1] == b"\0" and raw[1] & 1):
            try:
                return through_pdfium(stride, rows, 8, 1, "/Filter /LZWDecode", raw)[:, :, 0]
            except RasterError:
                pass
        out = unpack_lzw(raw, size)
    else:
        z = zlib.decompressobj()
        try:
            out = z.decompress(raw, size)
        except zlib.error:
            raise RasterError("The picture data is damaged.")
    if len(out) < size:
        out = out + bytes(size - len(out))
    return np.frombuffer(out[:size], np.uint8).reshape(rows, stride)


def ccitt_spec(s, w, rows) -> str:
    k = -1 if s["comp"] == 4 else (1 if s["comp"] == 3 and s["t4"] & 1 else 0)
    align = " /EncodedByteAlign true" if s["comp"] == 2 or s["t4"] & 4 else ""
    return "/Filter /CCITTFaxDecode /DecodeParms << /K %d /Columns %d /Rows %d /BlackIs1 %s%s >>" % (k, w, rows, "false" if s["photo"] == 0 else "true", align)


def _cells(tif, s):
    across = -(-s["w"] // s["cw"]) if s["tiled"] else 1
    planes = s["spp"] if s["planar"] == 2 else 1
    down = -(-s["h"] // s["ch"])
    for p in range(planes):
        for j in range(down):
            for i in range(across):
                n = p * across * down + j * across + i
                if n < len(s["offs"]) and s["lens"][n]:
                    yield p, j * s["ch"], i * s["cw"], tif.chunk(s, n)


def bilevel(tif: Tiff, number: int) -> np.ndarray | None:
    s = tif.shape(number)
    if s["bits"] != 1 or s["spp"] != 1 or s["photo"] not in (0, 1):
        return None
    out = np.full((s["h"], (s["w"] + 7) // 8), 255, np.uint8)
    ccitt = COMPRESSION[s["comp"]] == "ccitt"
    if s["tiled"] and s["cw"] % 8:
        return None
    for _p, y, x, raw in _cells(tif, s):
        rows = s["ch"] if s["tiled"] else min(s["ch"], s["h"] - y)
        if ccitt:
            got = through_pdfium(s["cw"], rows, 1, 1, ccitt_spec(s, s["cw"], rows), raw)[:, :, 0]
            bits = np.packbits(got > 127, axis=1)
        else:
            bits = _bytes_of(s, raw, (s["cw"] + 7) // 8, rows)
            if s["photo"] == 0:
                bits = ~bits
        a = bits[: s["h"] - y, : out.shape[1] - x // 8]
        out[y:y + a.shape[0], x // 8:x // 8 + a.shape[1]] = a
    return out


def _turn(a: np.ndarray, how: int) -> np.ndarray:
    if how == 2:
        return a[:, ::-1]
    if how == 3:
        return a[::-1, ::-1]
    if how == 4:
        return a[::-1]
    if how >= 5:
        t = a.swapaxes(0, 1)
        return {5: t, 6: t[:, ::-1], 7: t[::-1, ::-1], 8: t[::-1]}[min(how, 8)]
    return a


def _samples(s, block, rows, chans):
    bits = s["bits"]
    if bits == 8:
        v = block[:, : s["cw"] * chans].reshape(rows, s["cw"], chans)
    elif bits == 16:
        v = block.reshape(rows, s["cw"], chans, 2)
    elif bits == 1:
        v = np.unpackbits(block, axis=1)[:, : s["cw"] * chans].reshape(rows, s["cw"], chans)
    else:
        shift = np.arange(8 // bits - 1, -1, -1, dtype=np.uint8) * bits
        v = ((block[:, :, None] >> shift) & ((1 << bits) - 1)).reshape(rows, -1)[:, : s["cw"] * chans].reshape(rows, s["cw"], chans)
    return v


def shrink(a: np.ndarray, k: int) -> np.ndarray:
    if k <= 1:
        return a
    h, w = a.shape[0] // k, a.shape[1] // k
    b = a[: h * k, : w * k].reshape(h, k, w, k, -1)
    return b.mean(axis=(1, 3)).round().astype(np.uint8)


def reduce_bits(packed: np.ndarray, w: int, k: int) -> np.ndarray:
    h = packed.shape[0]
    rows = []
    step = k * max(1, 2048 // k)
    for y in range(0, h - h % k if h >= k else h, step):
        part = np.unpackbits(packed[y:y + step], axis=1)[:, :w]
        rows.append(shrink(part[:, :, None] * np.uint8(255), k))
    return np.vstack(rows)


def tiff_pixels(data: bytes, number: int = 1, limit: int = 16_000_000) -> np.ndarray:
    tif = Tiff(data)
    info = tif.info(number)
    s = tif.shape(number)
    k = 1
    while (info["w"] // k) * (info["h"] // k) > limit:
        k += 1
    mono = bilevel(tif, number)
    if mono is not None:
        g = reduce_bits(mono, s["w"], k)
        return _finish(np.repeat(g, 3, axis=2), None, s["turn"])
    chans = 1 if s["planar"] == 2 else s["spp"]
    wide = 2 if s["bits"] == 16 else 1
    jpeg = COMPRESSION[s["comp"]] == "jpeg"
    if COMPRESSION[s["comp"]] == "ccitt":
        raise RasterError("The TIFF picture is stored in a way that is not read.")
    if s["w"] * s["h"] * (3 if jpeg else s["spp"] * wide) > 1_200_000_000:
        raise RasterError("The TIFF picture is too large to read.")
    full = np.zeros((s["h"], s["w"], 3 if jpeg else s["spp"]) + ((2,) if wide == 2 else ()), np.uint8)
    for p, y, x, raw in _cells(tif, s):
        rows = s["ch"] if s["tiled"] else min(s["ch"], s["h"] - y)
        if jpeg:
            v = _jpeg(raw, s, s["cw"], rows)
        else:
            block = _bytes_of(s, raw, (s["cw"] * chans * s["bits"] + 7) // 8, rows)
            v = _samples(s, block, rows, chans)
            if COMPRESSION[s["comp"]] not in ("lzw", "deflate"):
                pass
            elif s["predictor"] == 2 and s["bits"] == 8:
                v = np.cumsum(v, axis=1, dtype=np.uint8)
            elif s["predictor"] == 2 and s["bits"] == 16:
                order = tif.end + "u2"
                v = np.cumsum(np.ascontiguousarray(v).view(order)[..., 0], axis=1, dtype=np.uint16).astype(order).view(np.uint8).reshape(rows, s["cw"], chans, 2)
        a = v[: s["h"] - y, : s["w"] - x]
        if s["planar"] == 2 and not jpeg:
            full[y:y + a.shape[0], x:x + a.shape[1], p] = a[:, :, 0]
        else:
            full[y:y + a.shape[0], x:x + a.shape[1]] = a
    if wide == 2:
        full = full[..., 1 if tif.end == "<" else 0]
    return _finish(*_colour(tif, tif.page(number), s, full, jpeg, k), s["turn"])


def _colour(tif, tags, s, v, jpeg, k):
    if jpeg:
        return shrink(v, k), None
    top = (1 << s["bits"]) - 1 if s["bits"] < 8 else 255
    alpha = None
    base = {0: 1, 1: 1, 2: 3, 3: 1, 5: 4, 6: 3}[s["photo"]]
    if s["spp"] < base:
        raise RasterError("The TIFF picture has too few colour channels.")
    if s["spp"] > base and s["extra"] and s["extra"][0] in (1, 2):
        alpha = shrink((v[:, :, base:base + 1].astype(np.uint16) * 255 // top).astype(np.uint8), k)
    v = v[:, :, :base]
    if s["photo"] == 3:
        m = np.array(tif.values(tags, 320), dtype=np.uint32)
        n = len(m) // 3
        if not n:
            raise RasterError("The TIFF picture has no colour table.")
        m = (m >> 8 if m.max() > 255 else m).astype(np.uint8).reshape(3, n).T
        return shrink(m[np.minimum(v[:, :, 0], n - 1)], k), alpha
    if top != 255:
        v = (v.astype(np.uint16) * 255 // top).astype(np.uint8)
    v = shrink(v, k)
    if s["photo"] == 0:
        v = 255 - v
    if s["photo"] == 5:
        c = v.astype(np.uint16)
        v = ((255 - c[:, :, :3]) * (255 - c[:, :, 3:4]) // 255).astype(np.uint8)
    if s["photo"] == 6:
        if [int(x) for x in tif.values(tags, 530, [2, 2])] != [1, 1]:
            raise RasterError("TIFF pictures with thinned colour channels are read only with JPEG compression.")
        f = v.astype(np.float32)
        y, cb, cr = f[:, :, 0], f[:, :, 1] - 128.0, f[:, :, 2] - 128.0
        v = np.clip(np.stack([y + 1.402 * cr, y - 0.344136 * cb - 0.714136 * cr, y + 1.772 * cb], axis=2).round(), 0, 255).astype(np.uint8)
    return np.repeat(v, 3, axis=2) if v.shape[2] == 1 else v, alpha


def _finish(rgb, alpha, turn):
    out = np.full(rgb.shape[:2] + (4,), 255, np.uint8)
    out[:, :, :3] = rgb
    if alpha is not None:
        out[:, :, 3:4] = alpha
    return np.ascontiguousarray(_turn(out, turn))


def _jpeg(raw, s, w, h):
    if s["tables"][:2] == b"\xff\xd8" and raw[:2] == b"\xff\xd8":
        raw = s["tables"][:-2] + raw[2:]
    comps = 1 if s["planar"] == 2 else s["spp"]
    if comps not in (1, 3, 4):
        raise RasterError("The TIFF picture has a colour model that is not read.")
    transform = "" if comps != 3 else " /DecodeParms << /ColorTransform %d >>" % (1 if s["photo"] == 6 else 0)
    got = through_pdfium(w, h, 8, comps, "/Filter /DCTDecode%s" % transform, raw)
    if got.shape[0] < h or got.shape[1] < w:
        got = np.pad(got, ((0, max(0, h - got.shape[0])), (0, max(0, w - got.shape[1])), (0, 0)))
    return got[:h, :w]


def tiff_pdf_image(data: bytes, number: int):
    tif = Tiff(data)
    s = tif.shape(number)
    if s["turn"] != 1 or s["bits"] != 1 or s["spp"] != 1 or s["photo"] not in (0, 1):
        return None
    if s["comp"] == 4 and len(s["offs"]) == 1 and not s["tiled"]:
        return s["w"], s["h"], ccitt_spec(s, s["w"], s["h"]), tif.chunk(s, 0), False
    packed = bilevel(tif, number)
    return None if packed is None else (s["w"], s["h"], "", packed.tobytes(), True)


def bmp_info(data: bytes) -> dict:
    if len(data) < 26:
        raise RasterError("The BMP file ends too early.")
    size = struct.unpack("<I", data[14:18])[0]
    if size == 12:
        w, h, _pl, bits = struct.unpack("<HHHH", data[18:26])
        comp, ppm, used = 0, (0, 0), 0
    elif size >= 40 and len(data) >= 54:
        w, h, _pl, bits, comp, _n, px, py, used = struct.unpack("<iiHHIIiiI", data[18:50])
        ppm = (px, py)
    else:
        raise RasterError("The BMP header is not valid.")
    if w <= 0 or h == 0 or w > MAX_SIDE or abs(h) > MAX_SIDE or bits not in (1, 4, 8, 16, 24, 32):
        raise RasterError("The BMP header is not valid.")
    if comp not in (0, 1, 2, 3, 6):
        raise RasterError("This BMP file holds a JPEG or PNG picture; save it as one.")
    return {"w": w, "h": abs(h), "down": h < 0, "bits": bits, "comp": comp, "head": size, "used": used, "pages": 1, "dpi": (max(0, ppm[0]) * 0.0254, max(0, ppm[1]) * 0.0254)}


def _bmp_runs(raw: bytes, w: int, h: int, bits: int) -> np.ndarray:
    out = np.zeros((h, w), np.uint8)
    x = y = i = 0
    n = len(raw)
    while i + 1 < n and y < h:
        a, b = raw[i], raw[i + 1]
        i += 2
        if a:
            run = np.full(a, b, np.uint8) if bits == 8 else np.resize(np.array([b >> 4, b & 15], np.uint8), a)
        elif b == 0:
            x, y = 0, y + 1
            continue
        elif b == 1:
            break
        elif b == 2:
            if i + 1 >= n:
                break
            x, y = x + raw[i], y + raw[i + 1]
            i += 2
            continue
        else:
            size = b if bits == 8 else (b + 1) // 2
            part = np.frombuffer(raw[i:i + size], np.uint8)
            run = part if bits == 8 else np.stack([part >> 4, part & 15], axis=1).ravel()[:b]
            i += size + (size & 1)
        if x < w and y < h:
            run = run[: w - x]
            out[y, x:x + len(run)] = run
        x += len(run)
    return out


def bmp_pixels(data: bytes, limit: int = 16_000_000) -> np.ndarray:
    q = bmp_info(data)
    w, h, bits = q["w"], q["h"], q["bits"]
    if w * h > MAX_PIXELS // 4:
        raise RasterError("The BMP picture is too large to read.")
    at = struct.unpack("<I", data[10:14])[0]
    head = 14 + q["head"]
    raw = data[at:]
    alpha = None
    if bits <= 8:
        step = 3 if q["head"] == 12 else 4
        start = head + (12 if q["comp"] == 3 and q["head"] == 40 else 0)
        n = min(q["used"] or 1 << bits, 1 << bits, max(0, at - start) // step)
        pal = np.zeros((256, 3), np.uint8)
        if n:
            pal[:n] = np.frombuffer(data[start:start + n * step], np.uint8).reshape(n, step)[:, 2::-1]
        if q["comp"] in (1, 2):
            v = _bmp_runs(raw, w, h, bits)
        else:
            stride = (w * bits + 31) // 32 * 4
            b = np.frombuffer(raw[: stride * h].ljust(stride * h, b"\0"), np.uint8).reshape(h, stride)
            v = _samples({"bits": bits, "cw": w}, b, h, 1)[:, :, 0]
        rgb = pal[v]
    elif bits == 24:
        stride = (w * 3 + 3) // 4 * 4
        rgb = np.frombuffer(raw[: stride * h].ljust(stride * h, b"\0"), np.uint8).reshape(h, stride)[:, : w * 3].reshape(h, w, 3)[:, :, ::-1]
    else:
        stride = (w * bits // 8 + 3) // 4 * 4
        b = np.frombuffer(raw[: stride * h].ljust(stride * h, b"\0"), np.uint8).reshape(h, stride)[:, : w * bits // 8]
        v = np.ascontiguousarray(b).view("<u2" if bits == 16 else "<u4").astype(np.uint32)
        masks = [0x7C00, 0x3E0, 0x1F, 0] if bits == 16 else [0xFF0000, 0xFF00, 0xFF, 0]
        if q["comp"] in (3, 6) and len(data) >= 66:
            masks = list(struct.unpack("<III", data[54:66])) + [struct.unpack("<I", data[66:70])[0] if (q["head"] >= 56 or q["comp"] == 6) and len(data) >= 70 else 0]
        parts = []
        for m in masks:
            if not m:
                parts.append(None)
                continue
            low = (m & -m).bit_length() - 1
            top = m >> low
            parts.append((((v & m) >> low).astype(np.uint64) * 255 // top).astype(np.uint8))
        rgb = np.stack([p if p is not None else np.zeros((h, w), np.uint8) for p in parts[:3]], axis=2)
        alpha = parts[3][:, :, None] if parts[3] is not None and parts[3].any() else None
    k = 1
    while (w // k) * (h // k) > limit:
        k += 1
    return _finish(shrink(rgb, k), None if alpha is None else shrink(alpha, k), 1 if q["down"] else 4)
