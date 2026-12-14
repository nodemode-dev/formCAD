import hashlib
import json
import math

import numpy as np

from app.display import shapes
from app.doc import scene_objs as S

GLYPHS = ("LIGHT", "CAMERA")
RING = 16


def is_scene(e):
    return getattr(e, "kind", "") == "unknown" and getattr(e, "type_name", "") in S.TYPES


def is_glyph(e):
    return getattr(e, "kind", "") == "unknown" and getattr(e, "type_name", "") in GLYPHS


def _v(p):
    return np.array([float(p[0]), float(p[1]), float(p[2]) if len(p) > 2 else 0.0])


def _unit(v):
    n = float(np.linalg.norm(v))
    return (v / n, n) if n > 1e-12 else (np.array([0.0, 0.0, -1.0]), 0.0)


def _frame(u):
    a = np.array([1.0, 0.0, 0.0]) if abs(u[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    x = np.cross(u, a)
    x /= np.linalg.norm(x)
    return x, np.cross(u, x)


def _ring(c, a, b, r, n=RING):
    return [c + r * (math.cos(2 * math.pi * k / n) * a + math.sin(2 * math.pi * k / n) * b) for k in range(n + 1)]


def _size(d):
    return min(max(0.1 * d, 1e-3), 1e6) if d > 1e-9 else 1.0


def _light_lines(raw):
    li = S.light_of(raw)
    p = _v(li["position"])
    u, d = _unit(_v(li["target"]) - p)
    kind = li["type"]
    s = _size(d) * (0.3 if kind == 1 else 1.0)
    ex, ey, ez = np.eye(3)
    lines = []
    if kind == 1:
        a, b = _frame(u)
        for off in (np.zeros(3), 0.35 * s * a, -0.35 * s * a):
            q0 = p + off
            q1 = q0 + 2.0 * s * u
            lines.append([q0, q1])
            lines.append([q1, q1 - 0.35 * s * u + 0.18 * s * b])
            lines.append([q1, q1 - 0.35 * s * u - 0.18 * s * b])
        lines.append(_ring(p, a, b, 0.5 * s))
    elif kind == 3:
        a, b = _frame(u)
        half = math.radians(max(1.0, min(170.0, li["falloff"])) / 2.0)
        length = 2.0 * s
        rad = length * math.tan(half)
        base = p + length * u
        circ = _ring(base, a, b, rad)
        lines.append(circ)
        for k in range(0, RING, RING // 4):
            lines.append([p, circ[k]])
        lines.append(_ring(p, a, b, 0.25 * s))
        if d > 1e-9:
            lines.append([base, p + d * u])
    else:
        r = 0.5 * s
        lines += [_ring(p, ex, ey, r), _ring(p, ex, ez, r), _ring(p, ey, ez, r)]
        for ax in (ex, ey, ez):
            lines.append([p + 0.7 * s * ax, p + 1.1 * s * ax])
            lines.append([p - 0.7 * s * ax, p - 1.1 * s * ax])
        if kind != 2:
            lines.append(_ring(p, ex, ey, 0.25 * s))
    return lines, p, s


def _camera_lines(raw):
    c = S.camera_of(raw)
    t = _v(c["target"])
    p = t + _v(c["direction"])
    u, d = _unit(t - p)
    s = _size(d)
    a, b = _frame(u)
    if abs(u[2]) < 0.99:
        a = np.cross(u, np.array([0.0, 0.0, 1.0]))
        a /= np.linalg.norm(a)
        b = np.cross(a, u)
    length = 1.5 * s
    hw = length * 18.0 / max(c["lens"], 1.0)
    aspect = c["height"] / c["width"] if c["width"] > 1e-12 else 0.75
    hh = hw * min(max(aspect, 0.2), 5.0)
    base = p + length * u
    corners = [base + hw * a + hh * b, base - hw * a + hh * b, base - hw * a - hh * b, base + hw * a - hh * b]
    lines = [corners + [corners[0]]]
    lines += [[p, q] for q in corners]
    lines.append([base + 1.3 * hh * b - 0.3 * hw * a, base + 1.6 * hh * b, base + 1.3 * hh * b + 0.3 * hw * a])
    if d > 1e-9:
        lines.append([p, t])
    return lines, p, s


def lines_of(e):
    if e.type_name == "LIGHT":
        return _light_lines(e.raw)
    if e.type_name == "CAMERA":
        return _camera_lines(e.raw)
    return [], None, 0.0


def _poly(pts, closed=False):
    return {"type": "poly", "verts": [[float(q[0]), float(q[1]), 0.0, 0.0, 0.0] for q in pts], "closed": closed, "elev": 0.0}


def _box(pts):
    xs = [float(q[0]) for q in pts]
    ys = [float(q[1]) for q in pts]
    return [min(xs), min(ys), max(xs), max(ys)]


def _ole(e, ctx):
    o = S.ole_of(e.raw)
    cs = o["corners"]
    if not cs:
        return None
    pts = [(float(q[0]), float(q[1])) for q in cs]
    parts = [_poly(pts, True)]
    prims = []
    xs = [q[0] for q in pts]
    ys = [q[1] for q in pts]
    w, h = max(xs) - min(xs), max(ys) - min(ys)
    name = o["name"] or "OLE"
    if w > 1e-12 and h > 1e-12 and ctx is not None:
        try:
            from app.text import single

            rec, fs = shapes.fontset(ctx, "Standard")
            th = min(0.2 * h, 1.4 * w / max(len(name), 1))
            laid = single.layout(fs, name, th, 1.0, 0.0, False, False, 0, 3, (min(xs) + 0.5 * th, max(ys) - 0.5 * th), None, 0.0, bool(ctx.textfill))
            prims = list(laid.prims)
        except Exception:
            prims = []
    return {"type": "compound", "parts": parts}, prims, shapes.grip_list([(pts[0], "ins")]), _box(pts)


def build(e, ctx):
    if e.type_name in ("OLE2FRAME", "OLEFRAME"):
        return _ole(e, ctx)
    lines, p, _s = lines_of(e)
    if not lines:
        return None
    parts = [_poly(pl) for pl in lines]
    allp = [q for pl in lines for q in pl]
    return {"type": "compound", "parts": parts}, [], shapes.grip_list([((float(p[0]), float(p[1])), "ins")]), _box(allp)


def bounds_of(e):
    if not is_scene(e):
        return None
    if e.type_name in ("OLE2FRAME", "OLEFRAME"):
        cs = S.ole_of(e.raw)["corners"]
        return _box(cs) if cs else None
    lines, _p, _s = lines_of(e)
    pts = [q for pl in lines for q in pl]
    return _box(pts) if pts else None


_inner = shapes.BUILDERS.get("unknown")


@shapes.builder("unknown")
def unknown(e, ctx):
    if is_scene(e):
        return build(e, ctx)
    return _inner(e, ctx) if _inner is not None else None


class _Res:
    closed = False

    def __init__(self, lines, p, s):
        r = 0.2 * s
        octa = np.array([p + r * np.array(v, dtype=float) for v in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))], dtype=float)
        self.vertices = octa
        self.triangles = np.array([(0, 2, 4), (2, 1, 4), (1, 3, 4), (3, 0, 4), (2, 0, 5), (1, 2, 5), (3, 1, 5), (0, 3, 5)], dtype=np.int64)
        self.tri_face = np.zeros(len(self.triangles), dtype=np.int64)
        self.edges = [np.array(pl, dtype=float) for pl in lines if len(pl) >= 2]
        self.snap_p = np.array([p], dtype=float)
        self.snap_k = np.zeros(1, dtype=np.int64)


class GlyphBody:
    kind = "acisbody"

    def __init__(self, e):
        self.handle = e.handle
        self.layer = e.layer
        self.color = e.color
        self.visible = e.visible
        self.owner = getattr(e, "owner", None)
        self.rgb = []
        self.name = e.type_name
        self.source = {"op": e.type_name.lower()}
        self.offset = [0.0, 0.0, 0.0]
        self.face_ids = []
        self.edge_ids = []
        key = json.dumps([e.type_name, e.raw], sort_keys=True, default=str).encode("utf-8")
        self.version = int.from_bytes(hashlib.sha1(key).digest()[:4], "little") & 0x7FFFFFFF
        lines, p, s = lines_of(e)
        self.res = _Res(lines, p if p is not None else np.zeros(3), s or 1.0)
        self.summary = {"closed": False, "triangles": int(len(self.res.triangles))}


def as_body(e):
    return GlyphBody(e) if is_glyph(e) else e
