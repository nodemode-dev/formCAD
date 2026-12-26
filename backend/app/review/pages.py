import hashlib
import io
import math
import os
import re
import threading
from collections import OrderedDict

import numpy as np

from app.core import pdfwork

PT_MM = 25.4 / 72.0
MAX_PAGES = 2000
CACHE_BYTES = 400_000_000
REGION_SIDE = 4096
SET_EXT = (".pdf", ".dxf", ".dwg")
SHEET_SIDE = 1200.0
SHEET_RATIOS = (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 1250, 2000, 2500, 5000, 10000, 25000, 50000, 100000)
_lock = threading.Lock()
_cache: "OrderedDict[str, tuple]" = OrderedDict()
_sheets: dict = {}
_read: "OrderedDict[tuple, object]" = OrderedDict()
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


def apart(task: str, path: str, *args, **kw):
    """Runs a PDF function in a helper process with a time limit, never inside a lock of the engine."""
    return apart_many(task, pdfwork.source(path), *args, **kw)


def apart_many(task: str, *args, **kw):
    _pdfium()
    try:
        return pdfwork.call(task, *args, **kw)
    except pdfwork.PdfLocked:
        raise
    except pdfwork.PdfError as err:
        raise PageError(str(err))


def kind_of(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    if ext not in SET_EXT:
        raise PageError("A set is a PDF, DXF or DWG file.")
    return ext[1:]


def _drawing(path: str):
    """The drawing of a DXF or DWG set, read for the review alone: it is not one of the open documents."""
    from app.doc import xref
    from app.doc.document import Document
    from app.interchange import files
    from app.interchange.errors import InterchangeError

    key = (path, _mtime(path))
    with _lock:
        if key in _read:
            _read.move_to_end(key)
            return _read[key]
    try:
        drawing, _report, _kind = files.read_any(path, False, None, "", None, None)
    except InterchangeError as err:
        raise PageError(str(err))
    doc = Document(drawing, os.path.splitext(os.path.basename(path))[0], path, "drawing", drawing.metric)
    xref.resolve_all(drawing, path)
    with _lock:
        _read[key] = doc
        while len(_read) > 4:
            _read.popitem(last=False)
    return doc


def _dxf_window(doc) -> list:
    d = doc.drawing
    box = d.extents()
    if not box or not all(math.isfinite(v) for v in box) or box[2] - box[0] <= 0 or box[3] - box[1] <= 0:
        raise PageError("The drawing is empty.")
    pad = 0.02 * max(box[2] - box[0], box[3] - box[1])
    return [box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad]


def _placed(doc) -> tuple:
    from app.param import units

    win = _dxf_window(doc)
    real = units.mm_per_unit(doc.drawing)
    side = max(win[2] - win[0], win[3] - win[1]) * real
    n = next((k for k in SHEET_RATIOS if side / k <= SHEET_SIDE), side / SHEET_SIDE)
    return win, real, float(n)


def describe(path: str) -> dict:
    kind = kind_of(path)
    if kind == "pdf":
        rows = apart("app.review.pdfread:info", path, MAX_PAGES, limit=60.0)
        return {"kind": "pdf", "pages": [{"n": i, "w": w * PT_MM, "h": h * PT_MM, "label": _label(text, i), "scale_hint": _scale_hint(text)} for i, (w, h, text) in enumerate(rows, 1)]}
    doc = _drawing(path)
    win, real, n = _placed(doc)
    unit = real / n
    return {"kind": kind, "pages": [{"n": 1, "w": (win[2] - win[0]) * unit, "h": (win[3] - win[1]) * unit, "label": os.path.splitext(os.path.basename(path))[0][:40], "scale_hint": None, "window": win, "unit": unit, "ratio": n}]}


def _label(text: str, n: int) -> str:
    found = NUMBER_RE.findall(text or "")
    whole = [f for f in found if "-" in f or "." in f]
    return (whole or found)[-1] if found else "Page %d" % n


def _scale_hint(text: str):
    m = SCALE_RE.findall(text or "")
    return int(m[0]) if m else None


def _mtime(path: str) -> float:
    try:
        return os.path.getmtime(path)
    except OSError:
        return -1.0


def sheet_of(path: str):
    from app.output import build, request as R
    from app.output.sheet import Sheet

    key = (path, _mtime(path))
    with _lock:
        if key in _sheets:
            return _sheets[key]
    doc = _drawing(path)
    win, real, n = _placed(doc)
    k = real / n
    w, h = (win[2] - win[0]) * k, (win[3] - win[1]) * k
    req = R.clean({"layouts": ["Model"]})
    spec = {"name": "Model", "model": True, "ps": None, "width": w, "height": h, "paper": "", "landscape": True, "margins": [0.0] * 4, "printable": [0.0, 0.0, w, h], "unit": k, "area": "extents", "window": None,
            "fit": False, "scale": 1.0, "explicit_scale": True, "center": False, "offset": [0.0, 0.0], "lineweights": True, "transparency": True, "display_styles": True, "style_table": ""}
    with doc.lock:
        sb = build.SheetBuilder(doc, req, spec, R.style_table(doc.drawing, spec), build.Cache(doc, False, False), "png")
        sb.sheet = Sheet("Model", w, h, spec["printable"])
        sb.draw_items("model", (k, -win[0] * k, -win[1] * k))
    with _lock:
        _sheets[key] = sb.sheet
        while len(_sheets) > 4:
            _sheets.pop(next(iter(_sheets)))
    return sb.sheet


def render(path: str, page: int, dpi: float = 100.0, marks: bool = False) -> np.ndarray:
    """The sheet as pixels. Markups that are stored in a PDF are left out unless marks is set."""
    key = hashlib.sha1(("%s|%s|%d|%.1f|%d" % (path, _mtime(path), page, dpi, marks)).encode()).hexdigest()
    with _lock:
        hit = _cache.get(key)
        if hit is not None:
            _cache.move_to_end(key)
            return hit[0]
    kind = kind_of(path)
    if kind == "pdf":
        arr = apart("app.review.pdfread:picture", path, page, dpi, marks, doing="Drawing the page")
    else:
        from app.output import raster

        img, _used = raster.render(sheet_of(path), dpi)
        arr = np.asarray(img)[:, :, :3].copy()
    with _lock:
        _cache[key] = (arr,)
        while len(_cache) > 24 or len(_cache) > 1 and sum(v[0].nbytes for v in _cache.values()) > CACHE_BYTES:
            _cache.popitem(last=False)
    return arr


def region(path: str, page: int, box: list, dpi: float, marks: bool = False) -> np.ndarray:
    """A part of the sheet, box in sheet millimetres, for a sharp picture when zoomed in."""
    side = max(box[2] - box[0], box[3] - box[1]) / 25.4 * dpi
    dpi = min(dpi, dpi * REGION_SIDE / max(side, 1.0))
    if kind_of(path) == "pdf":
        return apart("app.review.pdfread:picture", path, page, dpi, marks, box, doing="Drawing the page")
    dpi = min(dpi, 300.0)
    arr = render(path, page, dpi)
    k = dpi / 25.4
    h, w = arr.shape[:2]
    x0, y0, x1, y1 = (int(round(v * k)) for v in box)
    out = arr[max(0, y0):min(h, y1), max(0, x0):min(w, x1)]
    if not out.size:
        raise PageError("That box is not on the sheet.")
    return out


def png(arr: np.ndarray) -> bytes:
    import struct
    import zlib

    h, w = arr.shape[:2]
    raw = b"".join(b"\x00" + arr[y].astype(np.uint8).tobytes() for y in range(h))

    def chunk(t: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + t + data + struct.pack(">I", zlib.crc32(t + data) & 0xFFFFFFFF)

    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 2)) + chunk(b"IEND", b"")


def gray(arr: np.ndarray) -> np.ndarray:
    return arr[:, :, :3].astype(np.float32).mean(axis=2) / 255.0


def inks(path_a: str, page_a: int, path_b: str, page_b: int, dpi: float = 110.0, m=None) -> tuple:
    a = gray(render(path_a, page_a, dpi))
    if m is None or max(abs(x - y) for x, y in zip(m, (1.0, 0.0, 0.0, 1.0, 0.0, 0.0))) < 1e-7:
        b = gray(render(path_b, page_b, dpi))
        h, w = max(a.shape[0], b.shape[0]), max(a.shape[1], b.shape[1])
        A = np.ones((h, w), np.float32)
        B = np.ones((h, w), np.float32)
        A[:a.shape[0], :a.shape[1]] = a
        B[:b.shape[0], :b.shape[1]] = b
        return A < 0.7, B < 0.7
    from app.review import registration

    s = registration.scale_of(m)
    fine = min(300.0, max(40.0, dpi * s))
    b = 1.0 - gray(render(path_b, page_b, fine))
    return a < 0.7, registration.laid(b, m, cell(path_a, page_a, a.shape), cell(path_b, page_b, b.shape), a.shape) > 0.3


_sizes: dict = {}


def cell(path: str, page: int, shape: tuple) -> tuple:
    """What one pixel of a drawn sheet is wide and high in millimetres. A picture has whole pixels, so a sheet is stretched a little to fill them."""
    key = (path, _mtime(path), page)
    size = _sizes.get(key)
    if size is None:
        if kind_of(path) == "pdf":
            w, h, _n = apart("app.review.pdfread:size", path, page)
            size = (w * PT_MM, h * PT_MM)
        else:
            sheet = sheet_of(path)
            size = (sheet.width, sheet.height)
        if len(_sizes) > 4000:
            _sizes.clear()
        _sizes[key] = size
    return size[0] / shape[1], size[1] / shape[0]


COMPARE_DPI = 200.0
COMPARE_PIXELS = 36_000_000
LEAST_INK = 0.075
SCAN_SLACK = 0.45
SCAN_INK = 0.4


def _scanned(path: str, page: int) -> bool:
    """A sheet that is a picture. Its lines are a little thicker and a little beside those of the file it was printed from."""
    from app.review import vectors

    return kind_of(path) == "pdf" and not vectors.has_drawing(path, page, 4)


def compare(path_a: str, page_a: int, path_b: str, page_b: int, dpi: float = 0.0, m=None) -> tuple:
    """Where two sheets differ. Fine enough that one other digit in small text is found, coarser only on sheets larger than A1."""
    from scipy import ndimage

    if not dpi:
        w, h = cell(path_a, page_a, (1, 1))
        dpi = max(110.0, min(COMPARE_DPI, 25.4 * math.sqrt(COMPARE_PIXELS / max(w * h, 1.0))))
    ink_a, ink_b = inks(path_a, page_a, path_b, page_b, dpi, m)
    slack = np.ones((3, 3), bool)

    def differ(steps: int, least: float) -> tuple:
        a = ink_a & ~ndimage.binary_dilation(ink_b, slack, iterations=steps)
        b = ink_b & ~ndimage.binary_dilation(ink_a, slack, iterations=steps)
        return a, b, _regions(a, b, dpi, max(4, math.ceil(least * (dpi / 25.4) ** 2)))

    only_a, only_b, regions = differ(1, LEAST_INK)
    if len(regions) > 2 and _scanned(path_a, page_a) != _scanned(path_b, page_b):
        only_a, only_b, regions = differ(max(2, round(SCAN_SLACK * dpi / 25.4)), SCAN_INK)
    n = 2 if dpi > 150.0 else 1
    ink, only_a, only_b = (_pooled(v, n) for v in (ink_a | ink_b, only_a, only_b))
    out = np.full(ink.shape + (3,), 255, np.uint8)
    out[ink] = (110, 110, 110)
    out[only_a] = (220, 40, 40)
    out[only_b] = (20, 120, 230)
    return out, regions


def _pooled(mask: np.ndarray, n: int) -> np.ndarray:
    """A smaller picture in which every spot of the large one still shows."""
    if n == 1:
        return mask
    h, w = mask.shape
    out = np.zeros((-(-h // n), -(-w // n)), bool)
    for i in range(n):
        for j in range(n):
            part = mask[i::n, j::n]
            out[: part.shape[0], : part.shape[1]] |= part
    return out


def _runs(m: np.ndarray, top: int, left: int, mm: float, ink: int) -> list:
    h, w = m.shape
    if min(h, w) * mm < 60.0 or ink > 0.04 * h * w:
        return [(top, left, top + h, left + w, ink)]
    step = max(4, int(30.0 / mm))
    rows, cols = -(-h // step), -(-w // step)
    pad = np.zeros((rows * step, cols * step), bool)
    pad[:h, :w] = m
    count = pad.reshape(rows, step, cols, step).sum(axis=(1, 3))
    left_over = count > 0
    out = []
    while left_over.any() and len(out) < 60:
        best = (0, 0, 0, 0, 0)
        for grid, across in ((left_over, True), (left_over.T, False)):
            for i, line in enumerate(grid):
                j = 0
                while j < len(line):
                    if not line[j]:
                        j += 1
                        continue
                    k = j
                    while k < len(line) and line[k]:
                        k += 1
                    if k - j > best[0]:
                        best = (k - j, i, j, k, across)
                    j = k
        _n, i, j, k, across = best
        r0, r1, c0, c1 = (i, i + 1, j, k) if across else (j, k, i, i + 1)
        left_over[r0:r1, c0:c1] = False
        ys, xs = np.nonzero(pad[r0 * step:r1 * step, c0 * step:c1 * step])
        out.append((top + r0 * step + int(ys.min()), left + c0 * step + int(xs.min()), top + r0 * step + int(ys.max()) + 1, left + c0 * step + int(xs.max()) + 1, len(ys)))
    return out


def _regions(only_a: np.ndarray, only_b: np.ndarray, dpi: float, least: int = 6) -> list:
    from scipy import ndimage

    mm = 25.4 / dpi
    k = 4 if dpi > 150.0 else 1
    out = []
    for mask, what in ((only_a, "removed"), (only_b, "added")):
        grown = ndimage.binary_dilation(_pooled(mask, k), iterations=max(2, int(3.0 / mm / k)))
        lab, n = ndimage.label(grown)
        for i, sl in enumerate(ndimage.find_objects(lab)[:4000], 1):
            if sl is None:
                continue
            own = lab[sl] == i
            if k > 1:
                sl = tuple(slice(s.start * k, min(s.stop * k, size)) for s, size in zip(sl, mask.shape))
                own = np.repeat(np.repeat(own, k, axis=0), k, axis=1)[: sl[0].stop - sl[0].start, : sl[1].stop - sl[1].start]
            own = mask[sl] & own
            px = int(own.sum())
            if px < least:
                continue
            for y0, x0, y1, x1, n_ink in _runs(own, sl[0].start, sl[1].start, mm, px):
                out.append({"what": what, "box": [x0 * mm, y0 * mm, x1 * mm, y1 * mm], "ink": n_ink})
    out.sort(key=lambda r: -r["ink"])
    return out[:200]


def with_words(regions: list, was: list, now: list, m: tuple) -> list:
    """Adds words that read otherwise: one digit of a mark or a dimension has too little ink to be found in the picture alone."""
    a, b, c, d, e, f = m

    def there(box: list) -> list:
        p = [(x * a + y * c + e, x * b + y * d + f) for x in (box[0], box[2]) for y in (box[1], box[3])]
        return [min(q[0] for q in p), min(q[1] for q in p), max(q[0] for q in p), max(q[1] for q in p)]

    def near(p: list, q: list) -> bool:
        return abs(p[0] + p[2] - q[0] - q[2]) < 5.0 + 0.5 * (p[2] - p[0]) and abs(p[1] + p[3] - q[1] - q[3]) < 5.0

    olds = [(r["text"], r["box"]) for r in was if r["source"] in ("text", "drawn")]
    news = [(r["text"], there(r["box"])) for r in now if r["source"] in ("text", "drawn")]
    places: dict = {}
    for i, (said, _box) in enumerate(news):
        places.setdefault(said, []).append(i)
    same: set = set()
    gone = []
    for said, box in olds:
        i = next((i for i in places.get(said, ()) if i not in same and near(box, news[i][1])), None)
        if i is None:
            gone.append((said, box))
        else:
            same.add(i)
    fresh = [n for i, n in enumerate(news) if i not in same]
    out = [dict(r) for r in regions]
    for said, box in gone:
        i = next((i for i, n in enumerate(fresh) if near(box, n[1])), None)
        if i is None:
            continue
        new = fresh.pop(i)
        hits = [r for r in out if min(r["box"][2], new[1][2]) > max(r["box"][0], new[1][0]) and min(r["box"][3], new[1][3]) > max(r["box"][1], new[1][1])]
        if not hits:
            out.append({"what": "added", "box": [round(v, 2) for v in new[1]], "ink": 0, "text": new[0], "was": said})
        for r in hits:
            r.setdefault("text", new[0])
            r.setdefault("was", said)
    return sorted(out, key=lambda r: ("was" not in r, -r["ink"]))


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
    try:
        return "\n".join(r["text"] for r in apart("app.review.pdfread:words", path, [page]).get(page, []))
    except (PageError, pdfwork.PdfLocked):
        return ""
