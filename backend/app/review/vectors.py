import ctypes
import math
import threading
from collections import OrderedDict

import numpy as np

from app.review import pages as P

MAX_SEGMENTS = 900_000
BEZIER_STEPS = 8
MAX_DEPTH = 6
_lock = threading.Lock()
_cache: "OrderedDict[tuple, Vectors]" = OrderedDict()


class Vectors:
    def __init__(self, width: float, height: float):
        self.width, self.height = width, height
        self.paths: list = []
        self.closed: list = []
        self.filled: list = []
        self.pen: list = []
        self.group: list = []
        self.truncated = False
        self._segs = None

    def add(self, pts, closed: bool, filled: bool, pen: float, group: int) -> None:
        self.paths.append(np.asarray(pts, float).reshape(-1, 2))
        self.closed.append(closed)
        self.filled.append(filled)
        self.pen.append(pen)
        self.group.append(group)

    def segments(self) -> tuple:
        if self._segs is None:
            a, b, own = [], [], []
            for i, p in enumerate(self.paths):
                if len(p) < 2:
                    continue
                q = np.vstack([p, p[:1]]) if self.closed[i] and np.hypot(*(p[0] - p[-1])) > 1e-6 else p
                a.append(q[:-1])
                b.append(q[1:])
                own.append(np.full(len(q) - 1, i))
            if a:
                A, B, O = np.vstack(a), np.vstack(b), np.concatenate(own)
                keep = np.hypot(*(B - A).T) > 1e-4
                self._segs = (A[keep], B[keep], O[keep])
            else:
                self._segs = (np.zeros((0, 2)), np.zeros((0, 2)), np.zeros(0, int))
        return self._segs

    def lines(self, shortest: float = 3.0) -> tuple:
        A, B, O = self.segments()
        n = np.hypot(*(B - A).T)
        k = n >= shortest
        return A[k], B[k], O[k]


def _bezier(p0, p1, p2, p3) -> list:
    out = []
    for i in range(1, BEZIER_STEPS + 1):
        t = i / BEZIER_STEPS
        u = 1.0 - t
        out.append((u * u * u * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t * t * t * p3[0], u * u * u * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t * t * t * p3[1]))
    return out


def _mul(m, n) -> tuple:
    a, b, c, d, e, f = m
    A, B, C, D, E, F = n
    return (a * A + b * C, a * B + b * D, c * A + d * C, c * B + d * D, e * A + f * C + E, e * B + f * D + F)


def _pdf(path: str, page: int) -> Vectors:
    import pypdfium2.raw as raw

    pdfium = P._pdfium()
    with P._lock:
        pdf = pdfium.PdfDocument(path)
        try:
            if not 1 <= page <= len(pdf):
                raise P.PageError("The set has no page %d." % page)
            pg = pdf[page - 1]
            w, h = pg.get_size()
            out = Vectors(w * P.PT_MM, h * P.PT_MM)
            corner = []
            big = 1_000_000
            for dx, dy in ((0, 0), (big, 0), (0, big)):
                x, y = ctypes.c_double(), ctypes.c_double()
                raw.FPDF_DeviceToPage(pg.raw, 0, 0, big, big, 0, dx, dy, ctypes.byref(x), ctypes.byref(y))
                corner.append((x.value, y.value))
            o, ex, ey = (np.array(c) for c in corner)
            J = np.linalg.inv(np.column_stack([ex - o, ey - o]))
            J = np.diag([out.width, out.height]) @ J
            base = (J[0, 0], J[1, 0], J[0, 1], J[1, 1], *(-J @ o))
            count = [0, 0]
            _walk(raw, pg.raw, raw.FPDFPage_CountObjects(pg.raw), raw.FPDFPage_GetObject, base, out, count, 0)
        finally:
            pdf.close()
    return out


def _walk(raw, holder, n: int, get, base: tuple, out: Vectors, count: list, depth: int) -> None:
    m = raw.FS_MATRIX()
    x, y, pen = ctypes.c_float(), ctypes.c_float(), ctypes.c_float()
    mode, stroke = ctypes.c_int(), ctypes.c_int()
    for i in range(n):
        if count[0] > MAX_SEGMENTS:
            out.truncated = True
            return
        ob = get(holder, i)
        kind = raw.FPDFPageObj_GetType(ob)
        if kind not in (raw.FPDF_PAGEOBJ_PATH, raw.FPDF_PAGEOBJ_FORM):
            continue
        raw.FPDFPageObj_GetMatrix(ob, ctypes.byref(m))
        T = _mul((m.a, m.b, m.c, m.d, m.e, m.f), base)
        if kind == raw.FPDF_PAGEOBJ_FORM:
            if depth < MAX_DEPTH:
                _walk(raw, ob, raw.FPDFFormObj_CountObjects(ob), raw.FPDFFormObj_GetObject, T, out, count, depth + 1)
            continue
        raw.FPDFPath_GetDrawMode(ob, ctypes.byref(mode), ctypes.byref(stroke))
        if not mode.value and not stroke.value:
            continue
        raw.FPDFPageObj_GetStrokeWidth(ob, ctypes.byref(pen))
        width = pen.value * math.sqrt(abs(T[0] * T[3] - T[1] * T[2])) if stroke.value else 0.0
        count[1] += 1
        a, b, c, d, e, f = T
        cur: list = []
        ctl: list = []
        closed = False
        segs = raw.FPDFPath_CountSegments(ob)
        count[0] += segs

        def flush():
            if len(cur) >= 2:
                out.add(cur, closed, bool(mode.value), width, count[1])

        for k in range(segs):
            s = raw.FPDFPath_GetPathSegment(ob, k)
            raw.FPDFPathSegment_GetPoint(s, ctypes.byref(x), ctypes.byref(y))
            p = (x.value * a + y.value * c + e, x.value * b + y.value * d + f)
            t = raw.FPDFPathSegment_GetType(s)
            if t == raw.FPDF_SEGMENT_MOVETO:
                flush()
                cur, ctl, closed = [p], [], False
            elif t == raw.FPDF_SEGMENT_LINETO:
                cur.append(p)
            else:
                ctl.append(p)
                if len(ctl) == 3:
                    if cur:
                        cur += _bezier(cur[-1], *ctl)
                    ctl = []
            if raw.FPDFPathSegment_GetClose(s):
                closed = True
        flush()


def _drawing(path: str) -> Vectors:
    sheet = P.sheet_of(path)
    out = Vectors(sheet.width, sheet.height)
    n = 0
    for op in sheet.ops:
        n += 1
        if op[0] == "S":
            q = np.asarray(op[1], float).reshape(-1, 2)
            out.add(np.column_stack([q[:, 0], sheet.height - q[:, 1]]), bool(op[2]), False, float(getattr(op[3], "width", 0.0) or 0.0), n)
        elif op[0] == "F":
            for r in op[1]:
                q = np.asarray(r, float).reshape(-1, 2)
                out.add(np.column_stack([q[:, 0], sheet.height - q[:, 1]]), True, True, 0.0, n)
        if len(out.paths) > MAX_SEGMENTS:
            out.truncated = True
            break
    return out


def of(path: str, page: int) -> Vectors:
    key = (path, P._mtime(path), page)
    with _lock:
        hit = _cache.get(key)
        if hit is not None:
            _cache.move_to_end(key)
            return hit
    v = _pdf(path, page) if P.kind_of(path) == "pdf" else _drawing(path)
    with _lock:
        _cache[key] = v
        while len(_cache) > 12 or (len(_cache) > 1 and sum(sum(len(p) for p in x.paths) for x in _cache.values()) > 3_000_000):
            _cache.popitem(last=False)
    return v


def has_drawing(path: str, page: int, least: int = 40) -> bool:
    try:
        return len(of(path, page).segments()[0]) >= least
    except (P.PageError, OSError, ValueError):
        return False
