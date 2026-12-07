import base64

import numpy as np

from app.automation import ops
from app.automation.ops import OpError
from app.automation.views import meshes
from app.output import pngwrite

VIEWS = {
    "iso": ((1.0, -1.0, 1.0), (0.0, 0.0, 1.0)),
    "iso_back": ((-1.0, 1.0, 1.0), (0.0, 0.0, 1.0)),
    "front": ((0.0, -1.0, 0.0), (0.0, 0.0, 1.0)),
    "back": ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
    "right": ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
    "left": ((-1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
    "top": ((0.0, 0.0, 1.0), (0.0, 1.0, 0.0)),
    "bottom": ((0.0, 0.0, -1.0), (0.0, -1.0, 0.0)),
}
STYLES = ("shaded_edges", "shaded", "wireframe")
BACKGROUND = np.array([246, 247, 249], dtype=np.float64)
BODY = np.array([168, 176, 188], dtype=np.float64)
EDGE = np.array([24, 28, 36], dtype=np.uint8)
MAX_TRIANGLES = 2_000_000


def _unit(v) -> np.ndarray:
    a = np.asarray(v, dtype=np.float64)
    n = np.linalg.norm(a)
    if not np.isfinite(n) or n < 1e-12:
        raise OpError("A direction needs a length; [0,0,0] has none.")
    return a / n


def basis(view: str, direction=None):
    if direction is not None:
        eye = _unit(direction)
        up = np.array([0.0, 0.0, 1.0]) if abs(eye[2]) < 0.99 else np.array([0.0, 1.0, 0.0])
    else:
        if view not in VIEWS:
            raise OpError("The view is one of %s, or give direction [x,y,z] pointing from the model to the eye." % ", ".join(VIEWS))
        eye, up = (_unit(v) for v in VIEWS[view])
    fwd = -eye
    right = np.cross(fwd, up)
    right = _unit(right)
    upv = np.cross(right, fwd)
    return right, upv, fwd


class Frame:
    def __init__(self, bodies, right, up, fwd, size: int):
        pts = np.concatenate([b["pos"] for b in bodies] + [b["epos"] for b in bodies if len(b["epos"])])
        self.right, self.up, self.fwd = right, up, fwd
        x, y = pts @ right, pts @ up
        self.x0, self.y0 = float(x.min()), float(y.min())
        w, h = max(float(x.max()) - self.x0, 1e-9), max(float(y.max()) - self.y0, 1e-9)
        pad = 0.06
        self.W = int(size)
        self.H = int(max(64, min(size * 2, round(size * h / w)))) if w >= h else int(size)
        if w < h:
            self.W = int(max(64, round(size * w / h)))
        self.s = min(self.W * (1 - 2 * pad) / w, self.H * (1 - 2 * pad) / h)
        self.ox = (self.W - w * self.s) / 2.0
        self.oy = (self.H - h * self.s) / 2.0

    def project(self, p: np.ndarray) -> np.ndarray:
        sx = (p @ self.right - self.x0) * self.s + self.ox
        sy = self.H - ((p @ self.up - self.y0) * self.s + self.oy)
        return np.stack([sx, sy, p @ self.fwd], axis=1)


def _shade(n: np.ndarray, fwd: np.ndarray) -> tuple[float, bool]:
    ln = np.linalg.norm(n)
    if ln < 1e-15:
        return 0.6, False
    d = float(np.dot(n / ln, -fwd))
    return 0.3 + 0.7 * abs(d), d < 0


def _raster(img, zbuf, frame, body, section, flat: bool):
    pos = body["pos"]
    scr = frame.project(pos)
    base = np.array(body["rgb"], dtype=np.float64) if body["rgb"] else BODY
    cut = None
    if section is not None:
        cut = (pos - section[0]) @ section[1]
    for a, b, c in body["idx"]:
        P = scr[[a, b, c]]
        x0, x1 = int(max(0, np.floor(P[:, 0].min()))), int(min(frame.W - 1, np.ceil(P[:, 0].max())))
        y0, y1 = int(max(0, np.floor(P[:, 1].min()))), int(min(frame.H - 1, np.ceil(P[:, 1].max())))
        if x1 < x0 or y1 < y0:
            continue
        area = (P[1, 0] - P[0, 0]) * (P[2, 1] - P[0, 1]) - (P[2, 0] - P[0, 0]) * (P[1, 1] - P[0, 1])
        if abs(area) < 1e-12:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
        w0 = ((P[1, 0] - gx) * (P[2, 1] - gy) - (P[2, 0] - gx) * (P[1, 1] - gy)) / area
        w1 = ((P[2, 0] - gx) * (P[0, 1] - gy) - (P[0, 0] - gx) * (P[2, 1] - gy)) / area
        w2 = 1.0 - w0 - w1
        inside = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6)
        if not inside.any():
            continue
        z = w0 * P[0, 2] + w1 * P[1, 2] + w2 * P[2, 2]
        if cut is not None:
            inside &= (w0 * cut[a] + w1 * cut[b] + w2 * cut[c]) <= 0.0
        sub = zbuf[y0:y1 + 1, x0:x1 + 1]
        win = inside & (z < sub)
        if not win.any():
            continue
        sub[win] = z[win]
        if flat:
            continue
        light, back = _shade(np.cross(pos[b] - pos[a], pos[c] - pos[a]), frame.fwd)
        colour = base * light * (0.55 if back else 1.0)
        img[y0:y1 + 1, x0:x1 + 1][win] = np.clip(colour, 0, 255)


def _edges(img, zbuf, frame, body, section, depth_test: bool):
    epos = body["epos"]
    if not len(epos):
        return
    scr = frame.project(epos)
    keep = np.ones(len(epos), dtype=bool) if section is None else ((epos - section[0]) @ section[1]) <= 0.0
    tol = 2.5 / frame.s
    for _, first, count, _kind in body["edges"]:
        for i in range(first, first + count - 1):
            if not (keep[i] and keep[i + 1]):
                continue
            p, q = scr[i], scr[i + 1]
            n = int(max(2, np.ceil(np.hypot(q[0] - p[0], q[1] - p[1]) * 2)))
            t = np.linspace(0.0, 1.0, n)
            xs = (p[0] + (q[0] - p[0]) * t).astype(np.int64)
            ys = (p[1] + (q[1] - p[1]) * t).astype(np.int64)
            zs = p[2] + (q[2] - p[2]) * t
            ok = (xs >= 0) & (xs < frame.W) & (ys >= 0) & (ys < frame.H)
            xs, ys, zs = xs[ok], ys[ok], zs[ok]
            if depth_test:
                vis = zs <= zbuf[ys, xs] + tol
                xs, ys = xs[vis], ys[vis]
            img[ys, xs] = EDGE


def render(doc, view: str = "iso", direction=None, size: int = 1000, style: str = "shaded_edges", handles=None, section=None, detail: float = 1.0) -> bytes:
    if style not in STYLES:
        raise OpError("The style is one of %s." % ", ".join(STYLES))
    bodies = [b for b in meshes.collect(doc, handles, detail) if len(b["pos"])]
    if not bodies:
        raise OpError("There are no visible solid, mesh or subdivision bodies to render. formcad_render draws 2D linework.")
    if sum(len(b["idx"]) for b in bodies) > MAX_TRIANGLES:
        raise OpError("The model has more than %d triangles at this detail; lower detail or pick bodies by handle." % MAX_TRIANGLES)
    cut = None
    if section is not None:
        cut = (np.asarray(section.get("origin") or [0, 0, 0], dtype=np.float64)[:3], _unit(section.get("normal") or [0, 0, 1]))
    right, up, fwd = basis(view, direction)
    frame = Frame(bodies, right, up, fwd, max(200, min(int(size), 3000)))
    img = np.empty((frame.H, frame.W, 3), dtype=np.float64)
    img[:] = BACKGROUND
    zbuf = np.full((frame.H, frame.W), np.inf)
    for b in bodies:
        _raster(img, zbuf, frame, b, cut, style == "wireframe")
    out = img.astype(np.uint8)
    if style != "shaded":
        for b in bodies:
            _edges(out, zbuf, frame, b, cut, style == "shaded_edges")
    return pngwrite.encode(out)


def tools() -> list:
    from app.automation.mcp import DOC, _ann, _obj, _result

    def handler(a):
        doc = ops.document(str(a.get("document") or ""))
        png = render(doc, a.get("view", "iso"), a.get("direction"), a.get("size", 1000), a.get("style", "shaded_edges"), a.get("handles"), a.get("section"), a.get("detail", 1.0))
        info = {"mime": "image/png", "bytes": len(png), "view": a.get("direction") or a.get("view", "iso"), "style": a.get("style", "shaded_edges"), "rev": doc.rev}
        return _result(info, False, [{"type": "image", "data": base64.b64encode(png).decode("ascii"), "mimeType": "image/png"}])

    vec = {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3}
    schema = _obj({
        "view": {"type": "string", "enum": list(VIEWS)},
        "direction": dict(vec, description="From the model toward the eye, in world axes (Z up); overrides view."),
        "style": {"type": "string", "enum": list(STYLES)},
        "size": {"type": "integer", "minimum": 200, "maximum": 3000},
        "handles": {"type": "array", "items": {"type": "integer"}, "description": "Only these bodies; all visible bodies when omitted."},
        "section": {"type": "object", "properties": {"origin": vec, "normal": vec}, "additionalProperties": False, "description": "Cut away the side the normal points to."},
        "detail": {"type": "number", "minimum": 0.1, "maximum": 10},
        "document": DOC,
    })
    desc = (
        "Render the 3D bodies (solids, meshes, subdivision bodies) to a PNG without the window: an orthographic view from a named "
        "direction (iso is front-right-top, Z up) or any direction, shaded with edges, shaded or wireframe, optionally cut by a "
        "section plane. Use it to check 3D work; formcad_render draws only 2D linework and formcad_window_capture shows the window "
        "itself. Example: {view:'iso'} or {view:'front', section:{origin:[0,0,0], normal:[0,1,0]}}."
    )
    return [("formcad_render_3d", desc, schema, _ann("Render the 3D bodies", readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False), handler)]
