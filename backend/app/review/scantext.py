import math
import threading
from collections import OrderedDict

import numpy as np
from scipy import ndimage

from app.review import linetext as L
from app.review import pages as P

DPI = 250.0
MOST_PIXELS = 24e6
_lock = threading.Lock()
_cache: "OrderedDict[tuple, list]" = OrderedDict()


def _level(g: np.ndarray) -> float:
    n = np.bincount(g.ravel().astype(np.uint8), minlength=256).astype(float)
    v = np.arange(256.0)
    below, inked = np.cumsum(n), np.cumsum(n * v)
    above = below[-1] - below
    with np.errstate(divide="ignore", invalid="ignore"):
        gap = below * above * (inked / below - (inked[-1] - inked) / above) ** 2
    return float(np.clip(np.nanargmax(np.nan_to_num(gap)) + 0.5, 80.0, 200.0))


def _outlines(g: np.ndarray, dpi: float) -> list:
    cut = _level(g)
    ink = g < cut
    if not ink.any() or ink.mean() > 0.5:
        return []
    label, _n = ndimage.label(ink, np.ones((3, 3)))
    boxes = ndimage.find_objects(label)
    most = 1.6 * L.TALLEST * dpi / 25.4
    small = np.array([False] + [b is not None and max(s.stop - s.start for s in b) <= most for b in boxes])
    pts, own = [], []
    for ax in (0, 1):
        pick = (lambda m: (m[:-1], m[1:])) if ax == 0 else (lambda m: (m[:, :-1], m[:, 1:]))
        (ia, ib), (ga, gb), (la, lb) = pick(ink), pick(g), pick(label)
        y, x = np.nonzero(ia != ib)
        of = np.maximum(la[y, x], lb[y, x])
        k = small[of]
        y, x, of = y[k], x[k], of[k]
        a, b = ga[y, x], gb[y, x]
        t = (cut - a) / np.where(a == b, 1.0, b - a)
        pts.append(np.column_stack([x + (t if ax else 0.0) + 0.5, y + (0.0 if ax else t) + 0.5]) * 25.4 / dpi)
        own.append(of)
    p, o = np.vstack(pts), np.concatenate(own)
    if not len(o):
        return []
    s = np.argsort(o, kind="stable")
    p, o = p[s], o[s]
    return [q for q in np.split(p, np.nonzero(np.diff(o))[0] + 1) if len(q) > 5]


def cached(path: str, page: int) -> list | None:
    with _lock:
        return _cache.get((path, P._mtime(path), page))


def read(path: str, page: int, w: float, h: float) -> list:
    hit = cached(path, page)
    if hit is not None:
        return hit
    dpi = min(DPI, math.sqrt(MOST_PIXELS * 645.16 / max(w * h, 1.0)))
    img = P.render(path, page, dpi)
    g = (img if img.ndim == 2 else img[:, :, :3].mean(axis=2)).astype(np.float32)
    sets = L.letter_sets(True)
    parts = _outlines(g, dpi) if sets else []
    out = L.spell(parts, sets) if 0 < len(parts) <= L.MAX_PARTS // 4 else []
    out = [r for r in out if len(r["text"]) > 2 or r["error"] < 0.03]
    with _lock:
        _cache[(path, P._mtime(path), page)] = out
        while len(_cache) > 1200:
            _cache.popitem(last=False)
    return out
