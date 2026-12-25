import contextvars
import ctypes
import math
import threading
from collections import OrderedDict

from app.doc import underlays as U

MAX_SHAPES = 400000
MAX_DEPTH = 12
CAP_SHARE = 0.716
KAPPA = 4.0 / 3.0
KEEP = 6

_lock = threading.Lock()
_cache: OrderedDict = OrderedDict()


def _mul(m, n):
    return (m[0] * n[0] + m[1] * n[2], m[0] * n[1] + m[1] * n[3], m[2] * n[0] + m[3] * n[2], m[2] * n[1] + m[3] * n[3], m[4] * n[0] + m[5] * n[2] + n[4], m[4] * n[1] + m[5] * n[3] + n[5])


def _wide(call, *args) -> str:
    need = ctypes.c_ulong(0)
    if not call(*args, None, 0, ctypes.byref(need)) or need.value < 2:
        return ""
    buf = (ctypes.c_ushort * (need.value // 2 + 1))()
    call(*args, ctypes.cast(buf, ctypes.POINTER(ctypes.c_ushort)), need.value, ctypes.byref(need))
    return bytes(buf)[: need.value].decode("utf-16-le", "replace").rstrip("\0")


class Reader:
    def __init__(self, page, raw):
        self.raw = raw
        self.page = page
        self.w, self.h = page.get_size()
        x0, y0, x1, y1 = page.get_cropbox(fallback_ok=True)
        a0, b0, a1, b1 = page.get_mediabox(fallback_ok=True)
        x0, y0, x1, y1 = max(x0, a0), max(y0, b0), min(x1, a1), min(y1, b1)
        self.base = {0: (1, 0, 0, 1, -x0, -y0), 90: (0, -1, 1, 0, -y0, x1), 180: (-1, 0, 0, -1, x1, y1), 270: (0, 1, -1, 0, y1, -x0)}[page.get_rotation() % 360]
        self.paths = []
        self.texts = []
        self.images = 0
        self.shadings = 0
        self.skipped = 0
        self.layers = []
        self.count = 0

    def run(self):
        r = self.raw
        for i in range(r.FPDFPage_CountObjects(self.page)):
            self.visit(r.FPDFPage_GetObject(self.page, i), self.base, "", 0, None)
        return {"w": self.w, "h": self.h, "paths": self.paths, "texts": merge_texts(self.texts), "images": self.images, "shadings": self.shadings, "skipped": self.skipped, "layers": self.layers}

    def matrix(self, obj):
        m = self.raw.FS_MATRIX()
        if not self.raw.FPDFPageObj_GetMatrix(obj, ctypes.byref(m)):
            return (1, 0, 0, 1, 0, 0)
        return (m.a, m.b, m.c, m.d, m.e, m.f)

    def layer(self, obj, above):
        r = self.raw
        for i in range(r.FPDFPageObj_CountMarks(obj) - 1, -1, -1):
            mark = r.FPDFPageObj_GetMark(obj, i)
            if _wide(r.FPDFPageObjMark_GetName, mark) != "OC":
                continue
            name = _wide(r.FPDFPageObjMark_GetParamStringValue, mark, ctypes.cast(ctypes.create_string_buffer(b"Name"), ctypes.POINTER(ctypes.c_char)))
            if name:
                if name not in self.layers:
                    self.layers.append(name)
                return name
        return above

    def visit(self, obj, m, layer, depth, clip):
        r = self.raw
        if not obj or self.count >= MAX_SHAPES:
            self.skipped += 1
            return
        kind = r.FPDFPageObj_GetType(obj)
        layer = self.layer(obj, layer)
        if kind == r.FPDF_PAGEOBJ_FORM:
            if depth < MAX_DEPTH:
                m = _mul(self.matrix(obj), m)
                box = meet(clip, self.clip(obj, m))
                for i in range(r.FPDFFormObj_CountObjects(obj)):
                    self.visit(r.FPDFFormObj_GetObject(obj, i), m, layer, depth + 1, box)
        elif kind == r.FPDF_PAGEOBJ_PATH:
            self.path(obj, m, layer, meet(clip, self.clip(obj, m)))
        elif kind == r.FPDF_PAGEOBJ_TEXT:
            self.text(obj, m, layer, meet(clip, self.clip(obj, m)))
        elif kind == r.FPDF_PAGEOBJ_IMAGE:
            self.images += 1
        elif kind == r.FPDF_PAGEOBJ_SHADING:
            self.shadings += 1

    def clip(self, obj, m):
        r = self.raw
        cp = r.FPDFPageObj_GetClipPath(obj)
        if not cp:
            return None
        box = None
        for i in range(max(0, r.FPDFClipPath_CountPaths(cp))):
            pts = []
            for k in range(max(0, min(64, r.FPDFClipPath_CountPathSegments(cp, i)))):
                x, y, _t, _c = self.segment(r.FPDFClipPath_GetPathSegment(cp, i, k))
                pts.append((m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]))
            if pts:
                xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                box = meet(box, (min(xs), min(ys), max(xs), max(ys)))
        return box

    def segment(self, seg):
        r = self.raw
        x, y = ctypes.c_float(), ctypes.c_float()
        r.FPDFPathSegment_GetPoint(seg, x, y)
        return x.value, y.value, r.FPDFPathSegment_GetType(seg), r.FPDFPathSegment_GetClose(seg)

    def color(self, call, obj):
        v = [ctypes.c_uint() for _ in range(4)]
        if not call(obj, *v):
            return (0, 0, 0)
        return tuple(c.value for c in v[:3])

    def path(self, obj, m, layer, clip):
        r = self.raw
        fill, stroke = ctypes.c_int(), ctypes.c_int()
        if not r.FPDFPath_GetDrawMode(obj, fill, stroke) or not (fill.value or stroke.value):
            return
        own = self.matrix(obj)
        m = _mul(own, m)
        a, b, c, d, e, f = m
        subs = []
        cur = None
        ctrl = []
        for i in range(r.FPDFPath_CountSegments(obj)):
            x, y, kind, shut = self.segment(r.FPDFPath_GetPathSegment(obj, i))
            p = (a * x + c * y + e, b * x + d * y + f)
            if kind == r.FPDF_SEGMENT_MOVETO:
                cur = {"at": p, "segs": [], "closed": False}
                subs.append(cur)
                ctrl = []
            elif cur is None:
                continue
            elif kind == r.FPDF_SEGMENT_LINETO:
                cur["segs"].append((p,))
            elif kind == r.FPDF_SEGMENT_BEZIERTO:
                ctrl.append(p)
                if len(ctrl) == 3:
                    cur["segs"].append(tuple(ctrl))
                    ctrl = []
            if shut and cur is not None:
                cur["closed"] = True
        subs = [s for s in (tidy(s) for s in subs) if s is not None]
        if not subs:
            return
        if clip is not None:
            subs = [s for s in subs if touches(s, clip)]
            if not subs:
                return
        self.count += sum(len(s["segs"]) for s in subs)
        width = ctypes.c_float()
        k = math.sqrt(abs(a * d - b * c))
        rec = {"subs": subs, "layer": layer, "stroke": None, "fill": None, "width": 0.0, "dash": None, "clip": clip}
        if stroke.value:
            r.FPDFPageObj_GetStrokeWidth(obj, width)
            rec["stroke"] = self.color(r.FPDFPageObj_GetStrokeColor, obj)
            rec["width"] = width.value * k
            n = r.FPDFPageObj_GetDashCount(obj)
            if n > 0:
                arr = (ctypes.c_float * n)()
                r.FPDFPageObj_GetDashArray(obj, arr, n)
                if sum(arr) > 0:
                    rec["dash"] = [v * k for v in arr] * (2 if n % 2 else 1)
        if fill.value:
            rec["fill"] = self.color(r.FPDFPageObj_GetFillColor, obj)
        self.paths.append(rec)

    def text(self, obj, m, layer, clip):
        r = self.raw
        if r.FPDFTextObj_GetTextRenderMode(obj) == r.FPDF_TEXTRENDERMODE_INVISIBLE:
            return
        need = r.FPDFTextObj_GetText(obj, self.tp, None, 0)
        if need < 4:
            return
        buf = (ctypes.c_ushort * (need // 2 + 1))()
        r.FPDFTextObj_GetText(obj, self.tp, ctypes.cast(buf, ctypes.POINTER(ctypes.c_ushort)), need)
        text = bytes(buf)[:need].decode("utf-16-le", "replace").rstrip("\0").replace("\r", " ").replace("\n", " ")
        if not text.strip():
            return
        size = ctypes.c_float()
        r.FPDFTextObj_GetFontSize(obj, size)
        own = _mul(self.matrix(obj), m)
        a, b, c, d, e, f = own
        up = math.hypot(c, d)
        along = math.hypot(a, b)
        if not (size.value and up and along):
            return
        ux, uy = (a / along, b / along) if size.value > 0 else (-a / along, -b / along)
        quad = r.FS_QUADPOINTSF()
        width = 0.0
        if r.FPDFPageObj_GetRotatedBounds(obj, ctypes.byref(quad)):
            xs = []
            for x, y in ((quad.x1, quad.y1), (quad.x2, quad.y2), (quad.x3, quad.y3), (quad.x4, quad.y4)):
                px, py = m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]
                xs.append((px - e) * ux + (py - f) * uy)
            width = max(xs)
        if clip is not None and not (clip[0] - 1 <= e <= clip[2] + 1 and clip[1] - 1 <= f <= clip[3] + 1):
            return
        font = r.FPDFTextObj_GetFont(obj)
        name = ""
        if font:
            fb = ctypes.create_string_buffer(256)
            r.FPDFFont_GetBaseFontName(font, ctypes.cast(fb, ctypes.POINTER(ctypes.c_char)), 256)
            name = fb.value.decode("latin-1").split("+")[-1]
        self.count += 1
        self.texts.append({"text": text, "p": (e, f), "dir": (ux, uy), "size": abs(size.value) * up, "width": width, "font": name, "rgb": self.color(r.FPDFPageObj_GetFillColor, obj), "layer": layer, "mirror": a * d - b * c < 0})


def meet(a, b):
    if a is None or b is None:
        return a or b
    return (max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3]))


def touches(s, box) -> bool:
    pts = [s["at"]] + [q for g in s["segs"] for q in g]
    return not (max(p[0] for p in pts) < box[0] or max(p[1] for p in pts) < box[1] or min(p[0] for p in pts) > box[2] or min(p[1] for p in pts) > box[3])


def _near(a, b, tol=1e-4):
    return abs(a[0] - b[0]) <= tol and abs(a[1] - b[1]) <= tol


def circle_of(a, b, c):
    ax, ay = b[0] - a[0], b[1] - a[1]
    bx, by = c[0] - a[0], c[1] - a[1]
    d = 2.0 * (ax * by - ay * bx)
    if abs(d) < 1e-9 * max(1e-12, math.hypot(ax, ay) * math.hypot(bx, by)):
        return None
    s, t = ax * ax + ay * ay, bx * bx + by * by
    x, y = (by * s - ay * t) / d, (ax * t - bx * s) / d
    return a[0] + x, a[1] + y, math.hypot(x, y)


def _bez(p0, g, t):
    u = 1.0 - t
    return tuple(u * u * u * p0[i] + 3 * u * u * t * g[0][i] + 3 * u * t * t * g[1][i] + t * t * t * g[2][i] for i in (0, 1))


def bulge_of(p0, g):
    q = [_bez(p0, g, t) for t in (0.25, 0.5, 0.75)]
    chord = math.hypot(g[2][0] - p0[0], g[2][1] - p0[1])
    reach = max(math.hypot(q[1][0] - p0[0], q[1][1] - p0[1]), chord)
    if reach < 1e-6:
        return None
    off = [((v[0] - p0[0]) * (g[2][1] - p0[1]) - (v[1] - p0[1]) * (g[2][0] - p0[0])) / max(chord, 1e-12) for v in q]
    if max(abs(v) for v in off) < 2e-4 * reach:
        return 0.0
    c = circle_of(p0, q[1], g[2])
    if c is None or c[2] > 1e5 * reach:
        return None
    if any(abs(math.hypot(v[0] - c[0], v[1] - c[1]) - c[2]) > max(6e-4 * c[2], 2e-3) for v in (q[0], q[2])):
        return None
    a0 = math.atan2(p0[1] - c[1], p0[0] - c[0])
    a1 = math.atan2(q[1][1] - c[1], q[1][0] - c[0])
    half = math.atan2(math.sin(a1 - a0), math.cos(a1 - a0))
    if abs(half) > math.pi * 0.75:
        return None
    return math.tan(half / 2.0)


def tidy(s):
    out = []
    at = s["at"]
    for g in s["segs"]:
        if len(g) == 1:
            if _near(at, g[0], 1e-5):
                continue
            out.append((at, g[0], 0.0))
        else:
            if _near(at, g[2], 1e-5) and _near(at, g[0], 1e-5):
                continue
            b = bulge_of(at, g)
            out.append((at, g[2], b) if b is not None else (at, g[2], None, g[0], g[1]))
        at = g[-1]
    if not out:
        return None
    closed = s["closed"] or (len(out) > 2 and _near(at, s["at"], 1e-3))
    if closed and not _near(at, s["at"], 1e-3):
        out.append((at, s["at"], 0.0))
    return {"at": s["at"], "segs": [tuple(g[1:2]) if len(g) == 3 else (g[3], g[4], g[1]) for g in out], "closed": closed, "run": weave(out)}


def weave(segs):
    out = []
    i, n = 0, len(segs)
    while i < n:
        if len(segs[i]) != 3 or segs[i][2] != 0.0 or i + 7 >= n:
            out.append(segs[i])
            i += 1
            continue
        got = _curve_run(segs, i)
        if got is None:
            out.append(segs[i])
            i += 1
        else:
            j, pieces = got
            out.extend(pieces)
            i = j
    return out


def _curve_run(segs, i):
    pts = [segs[i][0], segs[i][1]]
    first = math.hypot(pts[1][0] - pts[0][0], pts[1][1] - pts[0][1])
    j = i + 1
    c = None
    turn = 0.0
    while j < len(segs) and len(segs[j]) == 3 and segs[j][2] == 0.0:
        q = segs[j][1]
        a, b = pts[-2], pts[-1]
        step = math.hypot(q[0] - b[0], q[1] - b[1])
        if abs(step - first) > 0.12 * first + 2e-3 and not (j + 1 == len(segs) or step < first):
            break
        ang = math.atan2((b[0] - a[0]) * (q[1] - b[1]) - (b[1] - a[1]) * (q[0] - b[0]), (b[0] - a[0]) * (q[0] - b[0]) + (b[1] - a[1]) * (q[1] - b[1]))
        if abs(ang) > 0.45 or abs(ang) < 1e-4 or (turn and ang * turn < 0):
            break
        if c is not None and abs(math.hypot(q[0] - c[0], q[1] - c[1]) - c[2]) > max(2.5e-3, 5e-4 * c[2]):
            break
        pts.append(q)
        turn += ang
        if len(pts) == 5:
            c = circle_of(pts[0], pts[2], pts[4])
            if c is None or any(abs(math.hypot(p[0] - c[0], p[1] - c[1]) - c[2]) > max(2.5e-3, 5e-4 * c[2]) for p in pts):
                return None
        elif len(pts) > 5 and len(pts) % 8 == 1:
            c = circle_of(pts[0], pts[len(pts) // 2], pts[-1]) if abs(turn) < 5.5 else c
        j += 1
        if step < 0.88 * first - 2e-3:
            break
    if len(pts) < 9 or c is None:
        return None
    k = max(1, int(math.ceil(abs(turn) / 3.0)))
    cuts = [round(len(pts[:-1]) * v / k) for v in range(k + 1)]
    out = []
    for a, b in zip(cuts, cuts[1:]):
        p, m, q = pts[a], pts[(a + b) // 2], pts[b]
        r = circle_of(p, m, q)
        if r is None or any(abs(math.hypot(v[0] - r[0], v[1] - r[1]) - r[2]) > max(4e-3, 1e-3 * r[2]) for v in pts[a:b + 1]):
            return None
        a0, a1 = math.atan2(p[1] - r[1], p[0] - r[0]), math.atan2(q[1] - r[1], q[0] - r[0])
        sweep = (a1 - a0) % math.tau if turn > 0 else -((a0 - a1) % math.tau)
        out.append((p, q, math.tan(sweep / 4.0)))
    return j, out


def merge_texts(texts):
    out = []
    for t in texts:
        if out:
            p = out[-1]
            dx, dy = t["p"][0] - p["p"][0], t["p"][1] - p["p"][1]
            ux, uy = p["dir"]
            gap = dx * ux + dy * uy - p["width"]
            side = abs(-dx * uy + dy * ux)
            same = p["font"] == t["font"] and abs(p["size"] - t["size"]) < 0.02 * p["size"] and p["layer"] == t["layer"] and p["rgb"] == t["rgb"] and p["mirror"] == t["mirror"]
            if same and side < 0.06 * p["size"] and abs(ux * t["dir"][1] - uy * t["dir"][0]) < 1e-3 and ux * t["dir"][0] + uy * t["dir"][1] > 0 and -0.35 * p["size"] < gap < 0.9 * p["size"]:
                spaced = gap > 0.17 * p["size"] and not p["text"].endswith(" ") and not t["text"].startswith(" ")
                p["text"] += (" " if spaced else "") + t["text"]
                p["width"] = dx * ux + dy * uy + t["width"]
                continue
        out.append(dict(t))
    for t in out:
        t["text"] = t["text"].rstrip()
    return out


def read(full: str, page: int = 1) -> dict:
    U.need(full)
    key = (full, U.stamp(full), int(page))
    with _lock:
        hit = _cache.get(key)
        if hit is not None:
            _cache.move_to_end(key)
            return hit
    got = U._apart("app.output.pdfvector:_read", full, page)
    with _lock:
        _cache[key] = got
        while len(_cache) > KEEP:
            _cache.popitem(last=False)
    return got


def _read(src, page: int) -> dict:
    import pypdfium2 as pdfium

    from app.review import pdfread

    with pdfread.opened(src) as pdf:
        if not 1 <= page <= len(pdf):
            raise pdfread.PdfError("The PDF has %d page(s); page %d does not exist." % (len(pdf), page))
        pg = pdf[page - 1]
        tp = pg.get_textpage()
        r = Reader(pg, pdfium.raw)
        r.tp = tp
        got = r.run()
        tp.close()
        return got


def curves(got: dict) -> dict:
    lines, arcs, splines = [], [], []
    seen = set()
    for rec in got["paths"]:
        for s in rec["subs"]:
            for g in s["run"]:
                if len(g) == 5:
                    splines.append([round(v, 4) for p in (g[0], g[3], g[4], g[1]) for v in p])
                    continue
                a, b, bulge = g
                key = (round(a[0], 3), round(a[1], 3), round(b[0], 3), round(b[1], 3), round(bulge, 5))
                if key in seen or (key[2], key[3], key[0], key[1], -key[4]) in seen:
                    continue
                seen.add(key)
                if bulge:
                    arcs.append([round(a[0], 4), round(a[1], 4), round(b[0], 4), round(b[1], 4), round(bulge, 8)])
                else:
                    lines.append([round(a[0], 4), round(a[1], 4), round(b[0], 4), round(b[1], 4)])
    return {"w": got["w"], "h": got["h"], "lines": lines, "arcs": arcs, "splines": splines}


def to_world(e, got):
    w, h = got["w"], got["h"]
    o, u, v = e.corners[0], e.u(), e.v()
    return (u[0] / w, u[1] / w, v[0] / h, v[1] / h, o[0], o[1])


def apply(m, p):
    return [m[0] * p[0] + m[2] * p[1] + m[4], m[1] * p[0] + m[3] * p[1] + m[5], 0.0]


class Grid:
    def __init__(self, cv):
        self.cv = cv
        self.items = [("l", v) for v in cv["lines"]] + [("a", v) for v in cv["arcs"]] + [("s", v) for v in cv["splines"]]
        self.size = max(cv["w"], cv["h"]) / 64.0 or 1.0
        self.cells = {}
        for i, (k, v) in enumerate(self.items):
            xs, ys = v[0:4:2] if k != "s" else v[0::2], v[1:4:2] if k != "s" else v[1::2]
            pad = abs(v[4]) * math.hypot(xs[1] - xs[0], ys[1] - ys[0]) if k == "a" else 0.0
            for cx in range(int((min(xs) - pad) // self.size), int((max(xs) + pad) // self.size) + 1):
                for cy in range(int((min(ys) - pad) // self.size), int((max(ys) + pad) // self.size) + 1):
                    self.cells.setdefault((cx, cy), []).append(i)

    def near(self, p, reach):
        out = set()
        for cx in range(int((p[0] - reach) // self.size), int((p[0] + reach) // self.size) + 1):
            for cy in range(int((p[1] - reach) // self.size), int((p[1] + reach) // self.size) + 1):
                out.update(self.cells.get((cx, cy), ()))
        return [self.items[i] for i in sorted(out)]


_grids: OrderedDict = OrderedDict()
_coming: dict = {}
SNAP_WAIT = 3.0


def _grid(key: tuple):
    """The lines of the page, read beside the drawing: a pick waits a moment for them, never as long as a bad PDF would take."""
    with _lock:
        grid = _grids.get(key)
        if grid is not None:
            return grid
        ready = _coming.get(key)
        if ready is None:
            ready = _coming[key] = threading.Event()
            caller = contextvars.copy_context()
            threading.Thread(target=caller.run, args=(_fetch, key, ready), name="formcad-pdf-lines", daemon=True).start()
    ready.wait(SNAP_WAIT)
    return _grids.get(key)


def _fetch(key: tuple, ready) -> None:
    try:
        grid = Grid(curves(read(key[0], key[2])))
    except (U.UnderlayError, OSError):
        ready.set()
        return
    with _lock:
        _grids[key] = grid
        while len(_grids) > KEEP:
            _grids.popitem(last=False)
        _coming.pop(key, None)
    ready.set()


def near(doc, e, point, reach) -> list:
    from app.doc.entities import Arc, Line, Spline
    from app.doc.geom import bulge_to_arc

    if e.source != "pdf" or not e.show:
        return []
    full = U.resolve(e.path, U.folder_of(doc))
    grid = _grid((full, U.stamp(full), int(e.page)))
    if grid is None:
        return []
    q = e.to_local(point)
    if q is None:
        return []
    w, h = grid.cv["w"], grid.cv["h"]
    k = max(w / max(math.hypot(*e.u()), 1e-12), h / max(math.hypot(*e.v()), 1e-12))
    m = to_world(e, grid.cv)
    turn = 1.0 if m[0] * m[3] - m[1] * m[2] > 0 else -1.0
    out = []
    for kind, v in grid.near((q[0] * w, q[1] * h), reach * k):
        if kind == "l":
            c = Line(start=apply(m, v[0:2]), end=apply(m, v[2:4]))
        elif kind == "a":
            arc = bulge_to_arc(apply(m, v[0:2]), apply(m, v[2:4]), v[4] * turn)
            if not arc:
                continue
            c = Arc(center=[arc[0][0], arc[0][1], 0.0], radius=arc[1], start_angle=arc[2], end_angle=arc[3])
        else:
            c = Spline(degree=3, knots=[0.0] * 4 + [1.0] * 4, control_points=[apply(m, v[i:i + 2]) for i in (0, 2, 4, 6)])
        c.handle = e.handle
        out.append(c)
    return out
