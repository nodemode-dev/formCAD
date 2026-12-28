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
PIXELS_AT_ONCE = 3_000_000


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


def _raster(img, zbuf, frame, body, section, flat: bool, owner=None):
    pos = body["pos"]
    scr = frame.project(pos)
    base = np.array(body["rgb"], dtype=np.float64) if body["rgb"] else BODY
    cut = None
    if section is not None:
        cut = (pos - section[0]) @ section[1]
    idx = body["idx"]
    tri = scr[idx]
    lo = np.maximum(np.floor(tri[:, :, :2].min(axis=1)), 0).astype(np.int64)
    hi = np.minimum(np.ceil(tri[:, :, :2].max(axis=1)), [frame.W - 1, frame.H - 1]).astype(np.int64)
    area = (tri[:, 1, 0] - tri[:, 0, 0]) * (tri[:, 2, 1] - tri[:, 0, 1]) - (tri[:, 2, 0] - tri[:, 0, 0]) * (tri[:, 1, 1] - tri[:, 0, 1])
    span = np.maximum(hi - lo + 1, 0)
    todo = np.flatnonzero((span > 0).all(axis=1) & (np.abs(area) >= 1e-12))
    if not len(todo):
        return
    normal = np.cross(pos[idx[:, 1]] - pos[idx[:, 0]], pos[idx[:, 2]] - pos[idx[:, 0]])
    size = np.linalg.norm(normal, axis=1)
    facing = -(normal @ frame.fwd) / np.maximum(size, 1e-300)
    light = np.where(size < 1e-15, 0.6, (0.3 + 0.7 * np.abs(facing)) * np.where(facing < 0, 0.55, 1.0))
    colour = np.clip((body["tint"] if body.get("tint") is not None else base[None, :]) * light[:, None], 0, 255)
    cells = np.cumsum(span[todo, 0] * span[todo, 1])
    depth = zbuf.ravel()
    paint = img.reshape(-1, 3)
    at = 0
    while at < len(todo):
        done = cells[at - 1] if at else 0
        stop = max(at + 1, int(np.searchsorted(cells, done + PIXELS_AT_ONCE)))
        part, at = todo[at:stop], stop
        wide, count = span[part, 0], span[part, 0] * span[part, 1]
        who = np.repeat(np.arange(len(part)), count)
        nth = np.arange(int(count.sum())) - np.repeat(np.cumsum(count) - count, count)
        px, py = lo[part, 0][who] + nth % wide[who], lo[part, 1][who] + nth // wide[who]
        t = part[who]
        P, gx, gy = tri[t], px + 0.5, py + 0.5
        w0 = ((P[:, 1, 0] - gx) * (P[:, 2, 1] - gy) - (P[:, 2, 0] - gx) * (P[:, 1, 1] - gy)) / area[t]
        w1 = ((P[:, 2, 0] - gx) * (P[:, 0, 1] - gy) - (P[:, 0, 0] - gx) * (P[:, 2, 1] - gy)) / area[t]
        w2 = 1.0 - w0 - w1
        inside = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6)
        if cut is not None:
            inside &= (w0 * cut[idx[t, 0]] + w1 * cut[idx[t, 1]] + w2 * cut[idx[t, 2]]) <= 0.0
        z = w0 * P[:, 0, 2] + w1 * P[:, 1, 2] + w2 * P[:, 2, 2]
        cell = py * frame.W + px
        cell, z, t = cell[inside], z[inside], t[inside]
        np.minimum.at(depth, cell, z)
        won = z == depth[cell]
        if owner is not None:
            owner.reshape(-1, 4)[cell[won]] = np.column_stack([body["part"][t[won]] + 1.0, normal[t[won]] / np.maximum(size[t[won]], 1e-300)[:, None]])
        if not flat:
            paint[cell[won]] = colour[t[won]]


def _creases(out, owner) -> None:
    """Lines where one element meets another or a surface bends, for bodies that come without edges of their own."""
    line = np.zeros(owner.shape[:2], dtype=bool)
    for axis in (0, 1):
        a, b = (owner[:-1], owner[1:]) if axis == 0 else (owner[:, :-1], owner[:, 1:])
        differs = (a[:, :, 0] != b[:, :, 0]) | ((a[:, :, 1:] * b[:, :, 1:]).sum(axis=2) < 0.8) & (a[:, :, 0] > 0)
        if axis == 0:
            line[:-1] |= differs
        else:
            line[:, :-1] |= differs
    out[line] = EDGE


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
    bodies = [b for b in meshes.collect(doc, handles, detail) if len(b["pos"])]
    if not bodies:
        raise OpError("There are no visible solid, mesh or subdivision bodies to render. formcad_render draws 2D linework.")
    return picture_of(bodies, view, direction, size, style, section)


def picture_of(bodies: list, view: str = "iso", direction=None, size: int = 1000, style: str = "shaded_edges", section=None) -> bytes:
    if style not in STYLES:
        raise OpError("The style is one of %s." % ", ".join(STYLES))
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
    owner = np.zeros((frame.H, frame.W, 4)) if any("part" in b for b in bodies) else None
    for b in bodies:
        _raster(img, zbuf, frame, b, cut, style == "wireframe", owner if "part" in b else None)
    out = img.astype(np.uint8)
    if owner is not None and style != "shaded":
        _creases(out, owner)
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
