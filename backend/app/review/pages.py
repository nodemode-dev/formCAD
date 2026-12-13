import hashlib
import io
import math
import os
import re
import threading
from collections import OrderedDict

import numpy as np

PT_MM = 25.4 / 72.0
MAX_PAGES = 500
SET_EXT = (".pdf", ".dxf", ".dwg")
_lock = threading.Lock()
_cache: "OrderedDict[str, tuple]" = OrderedDict()
SCALE_RE = re.compile(r"\b1\s*:\s*(\d{1,5})\b")
NUMBER_RE = re.compile(r"\b([A-Z]{1,3}[-.]?\d{2,4}(?:\.\d{1,2})?)\b")


class PageError(ValueError):
    pass


def _pdfium():
    try:
        import pypdfium2 as pdfium
    except ImportError:
        raise PageError("Reading PDF sets needs pypdfium2, which is not installed in this engine.")
    return pdfium


def kind_of(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    if ext not in SET_EXT:
        raise PageError("A set is a PDF, DXF or DWG file.")
    return ext[1:]


def _drawing(path: str):
    from app.doc.service import service

    doc = service.open_foreign(path)
    return doc


def _dxf_window(doc) -> list:
    d = doc.drawing
    box = d.extents()
    if not box or not all(math.isfinite(v) for v in box) or box[2] - box[0] <= 0 or box[3] - box[1] <= 0:
        raise PageError("The drawing is empty.")
    pad = 0.02 * max(box[2] - box[0], box[3] - box[1])
    return [box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad]


def describe(path: str) -> dict:
    kind = kind_of(path)
    if kind == "pdf":
        pdfium = _pdfium()
        with _lock:
            try:
                pdf = pdfium.PdfDocument(path)
            except pdfium.PdfiumError as err:
                raise PageError("The PDF cannot be read: %s" % err)
            try:
                n = len(pdf)
                if n > MAX_PAGES:
                    raise PageError("A set holds at most %d pages." % MAX_PAGES)
                pages = []
                for i in range(n):
                    pg = pdf[i]
                    w, h = pg.get_size()
                    text = ""
                    try:
                        text = pg.get_textpage().get_text_range() or ""
                    except Exception:
                        text = ""
                    pages.append({"n": i + 1, "w": w * PT_MM, "h": h * PT_MM, "label": _label(text, i + 1), "scale_hint": _scale_hint(text)})
            finally:
                pdf.close()
        return {"kind": "pdf", "pages": pages}
    doc = _drawing(path)
    win = _dxf_window(doc)
    unit = 1.0 if doc.drawing.metric else 25.4
    return {"kind": kind, "pages": [{"n": 1, "w": (win[2] - win[0]) * unit, "h": (win[3] - win[1]) * unit, "label": os.path.splitext(os.path.basename(path))[0][:40], "scale_hint": None, "window": win, "unit": unit}]}


def _label(text: str, n: int) -> str:
    found = NUMBER_RE.findall(text or "")
    return found[-1] if found else "Page %d" % n


def _scale_hint(text: str):
    m = SCALE_RE.findall(text or "")
    return int(m[0]) if m else None


def _mtime(path: str) -> float:
    try:
        return os.path.getmtime(path)
    except OSError:
        return -1.0


def render(path: str, page: int, dpi: float = 100.0) -> np.ndarray:
    key = hashlib.sha1(("%s|%s|%d|%.1f" % (path, _mtime(path), page, dpi)).encode()).hexdigest()
    with _lock:
        hit = _cache.get(key)
        if hit is not None:
            _cache.move_to_end(key)
            return hit[0]
    kind = kind_of(path)
    if kind == "pdf":
        pdfium = _pdfium()
        with _lock:
            pdf = pdfium.PdfDocument(path)
            try:
                if not 1 <= page <= len(pdf):
                    raise PageError("The set has no page %d." % page)
                bm = pdf[page - 1].render(scale=dpi / 72.0, rev_byteorder=True, fill_color=(255, 255, 255, 255))
                arr = np.asarray(bm.to_numpy())[:, :, :3].copy()
            finally:
                pdf.close()
    else:
        from app.output import plot, raster

        doc = _drawing(path)
        win = _dxf_window(doc)
        unit = 1.0 if doc.drawing.metric else 25.4
        w, h = (win[2] - win[0]) * unit, (win[3] - win[1]) * unit
        reqs = plot.requests_of({"layouts": ["Model"], "area": "window", "window": [[win[0], win[1]], [win[2], win[3]]], "scale": "1:1", "paper": {"width": w, "height": h}, "margins": [0, 0, 0, 0]})
        with doc.lock:
            sheets, _dev = plot.make_sheets(doc, reqs, "png")
        img, _used = raster.render(sheets[0], dpi)
        arr = np.asarray(img)[:, :, :3].copy()
    with _lock:
        _cache[key] = (arr,)
        while len(_cache) > 24:
            _cache.popitem(last=False)
    return arr


def png(arr: np.ndarray) -> bytes:
    import struct
    import zlib

    h, w = arr.shape[:2]
    raw = b"".join(b"\x00" + arr[y].astype(np.uint8).tobytes() for y in range(h))

    def chunk(t: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + t + data + struct.pack(">I", zlib.crc32(t + data) & 0xFFFFFFFF)

    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")


def gray(arr: np.ndarray) -> np.ndarray:
    return arr[:, :, :3].astype(np.float32).mean(axis=2) / 255.0


def compare(path_a: str, page_a: int, path_b: str, page_b: int, dpi: float = 80.0) -> tuple:
    a = gray(render(path_a, page_a, dpi))
    b = gray(render(path_b, page_b, dpi))
    h, w = max(a.shape[0], b.shape[0]), max(a.shape[1], b.shape[1])
    A = np.ones((h, w), np.float32)
    B = np.ones((h, w), np.float32)
    A[:a.shape[0], :a.shape[1]] = a
    B[:b.shape[0], :b.shape[1]] = b
    ink_a, ink_b = A < 0.6, B < 0.6
    out = np.full((h, w, 3), 255, np.uint8)
    both = ink_a & ink_b
    only_a = ink_a & ~ink_b
    only_b = ink_b & ~ink_a
    out[both] = (110, 110, 110)
    out[only_a] = (220, 40, 40)
    out[only_b] = (20, 120, 230)
    return out, _regions(only_a, only_b, dpi)


def _regions(only_a: np.ndarray, only_b: np.ndarray, dpi: float) -> list:
    from scipy import ndimage

    mm = 25.4 / dpi
    out = []
    for mask, what in ((only_a, "removed"), (only_b, "added")):
        grown = ndimage.binary_dilation(mask, iterations=max(2, int(3.0 / mm)))
        lab, n = ndimage.label(grown)
        for sl in ndimage.find_objects(lab)[:400]:
            if sl is None:
                continue
            px = int(mask[sl].sum())
            if px < 6:
                continue
            y0, x0, y1, x1 = sl[0].start, sl[1].start, sl[0].stop, sl[1].stop
            out.append({"what": what, "box": [x0 * mm, y0 * mm, x1 * mm, y1 * mm], "ink": px})
    out.sort(key=lambda r: -r["ink"])
    return out[:200]


def describe_changes(regions: list, text_a: str, text_b: str, w: float, h: float) -> list:
    words_a = set(re.findall(r"[A-Za-z0-9][A-Za-z0-9.\-/]{1,}", text_a or ""))
    words_b = set(re.findall(r"[A-Za-z0-9][A-Za-z0-9.\-/]{1,}", text_b or ""))
    out = []
    added_t = sorted(words_b - words_a)[:12]
    gone_t = sorted(words_a - words_b)[:12]
    if added_t:
        out.append("Text added: %s." % ", ".join(added_t))
    if gone_t:
        out.append("Text removed: %s." % ", ".join(gone_t))

    def where(b):
        cx, cy = (b[0] + b[2]) / 2.0 / max(w, 1e-6), (b[1] + b[3]) / 2.0 / max(h, 1e-6)
        v = "top" if cy < 1 / 3 else "middle" if cy < 2 / 3 else "bottom"
        hz = "left" if cx < 1 / 3 else "centre" if cx < 2 / 3 else "right"
        return "the centre" if v == "middle" and hz == "centre" else "the %s %s" % (v, hz)

    for what in ("added", "removed"):
        rs = [r for r in regions if r["what"] == what]
        if not rs:
            continue
        spots: dict = {}
        for r in rs:
            spots.setdefault(where(r["box"]), []).append(r)
        parts = ["%d near %s" % (len(v), k) for k, v in sorted(spots.items(), key=lambda kv: -sum(x["ink"] for x in kv[1]))[:4]]
        big = max(rs, key=lambda r: r["ink"])["box"]
        out.append("Linework %s in %d places: %s; the largest is about %.0f by %.0f mm on the sheet." % (what, len(rs), ", ".join(parts), big[2] - big[0], big[3] - big[1]))
    if not out:
        out.append("No visible change.")
    return out


def page_text(path: str, page: int) -> str:
    if kind_of(path) != "pdf":
        return ""
    pdfium = _pdfium()
    with _lock:
        pdf = pdfium.PdfDocument(path)
        try:
            return pdf[page - 1].get_textpage().get_text_range() or ""
        except Exception:
            return ""
        finally:
            pdf.close()


def count_symbol(path: str, pages: list, page: int, box: list, threshold: float = 0.82, dpi: float = 100.0) -> list:
    mm = 25.4 / dpi
    src = gray(render(path, page, dpi))
    x0, y0, x1, y1 = [int(round(v / mm)) for v in (min(box[0], box[2]), min(box[1], box[3]), max(box[0], box[2]), max(box[1], box[3]))]
    tpl = src[max(y0, 0):y1, max(x0, 0):x1]
    if tpl.shape[0] < 4 or tpl.shape[1] < 4:
        raise PageError("Draw a box around one symbol, at least 1 mm across.")
    if tpl.size > 250 * 250:
        raise PageError("The symbol box is too large; draw it close around one symbol.")
    t = tpl - tpl.mean()
    tn = float(np.sqrt((t * t).sum()))
    if tn < 1e-6:
        raise PageError("The box holds no drawing.")
    hits = []
    for pn in pages:
        img = gray(render(path, pn, dpi))
        hits += [{"page": pn, "at": [x * mm, y * mm]} for x, y in _match(img, t, tn, threshold)]
    return hits


def _match(img: np.ndarray, t: np.ndarray, tn: float, threshold: float) -> list:
    from scipy import ndimage
    from scipy.signal import fftconvolve

    th, tw = t.shape
    if img.shape[0] < th or img.shape[1] < tw:
        return []
    num = fftconvolve(img, t[::-1, ::-1], mode="valid")
    ones = np.ones_like(t)
    s1 = fftconvolve(img, ones, mode="valid")
    s2 = fftconvolve(img * img, ones, mode="valid")
    n = t.size
    var = np.maximum(s2 - s1 * s1 / n, 1e-9)
    ncc = num / (np.sqrt(var) * tn)
    ncc[var < 1e-4] = 0.0
    peaks = (ncc >= threshold) & (ncc == ndimage.maximum_filter(ncc, size=(max(3, th // 2), max(3, tw // 2))))
    ys, xs = np.nonzero(peaks)
    return [(float(x + tw / 2.0), float(y + th / 2.0)) for x, y in zip(xs, ys)]
