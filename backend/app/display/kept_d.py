"""Draws the stored picture of entities that are kept undecoded."""

from app.display import scene_objs_d  # noqa: F401  registers first, this builder wraps it
from app.display import shapes
from app.interchange import dwgkept


def bounds_of(e):
    pts = [p for pl in dwgkept.lines(e.raw) for p in pl]
    if not pts:
        return None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return [min(xs), min(ys), max(xs), max(ys)]


_inner = shapes.BUILDERS.get("unknown")


@shapes.builder("unknown")
def unknown(e, ctx):
    rows = dwgkept.lines(getattr(e, "raw", None))
    if not rows:
        return _inner(e, ctx) if _inner is not None else None
    parts = [{"type": "poly", "verts": [[p[0], p[1], 0.0, 0.0, 0.0] for p in pl], "closed": False, "elev": 0.0} for pl in rows]
    return {"type": "compound", "parts": parts}, [], [], bounds_of(e)
