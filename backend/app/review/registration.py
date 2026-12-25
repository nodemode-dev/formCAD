import math
import threading
from collections import OrderedDict

import numpy as np
from scipy import fft as sfft
from scipy import ndimage
from scipy.spatial import cKDTree

from app.review import pages as P

COARSE_DPI = 40.0
FINE_DPI = 110.0
INK = 0.75
RATIOS = (1.0, 0.5, 2.0, 0.7071, 1.4142, 0.25, 4.0, 0.8, 1.25)
NEAR = 0.45
IDENTITY = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
_lock = threading.Lock()
_cache: "OrderedDict[tuple, dict]" = OrderedDict()


def matrix(scale: float, angle: float, tx: float, ty: float) -> tuple:
    c, s = math.cos(angle) * scale, math.sin(angle) * scale
    return (c, s, -s, c, tx, ty)


def apply(m, pts) -> np.ndarray:
    p = np.asarray(pts, float).reshape(-1, 2)
    a, b, c, d, e, f = m
    return np.column_stack([p[:, 0] * a + p[:, 1] * c + e, p[:, 0] * b + p[:, 1] * d + f])


def invert(m) -> tuple:
    a, b, c, d, e, f = m
    det = a * d - b * c
    return (d / det, -b / det, -c / det, a / det, (c * f - d * e) / det, (b * e - a * f) / det)


def scale_of(m) -> float:
    return math.sqrt(abs(m[0] * m[3] - m[1] * m[2]))


def angle_of(m) -> float:
    return math.degrees(math.atan2(m[1], m[0]))


def from_pairs(a: list, b: list) -> tuple:
    A, B = np.asarray(a, float).reshape(-1, 2), np.asarray(b, float).reshape(-1, 2)
    if len(A) < 2 or len(A) != len(B) or np.ptp(A, axis=0).max() < 5.0 or np.ptp(B, axis=0).max() < 5.0:
        raise P.PageError("Pick the same two places on both sheets, at least 5 mm apart.")
    m = _fit(B, A)
    if not 0.05 <= scale_of(m) <= 20.0:
        raise P.PageError("Those points give a scale of %.3g between the sheets; pick the same two places on both." % scale_of(m))
    return m


def _fit(src: np.ndarray, dst: np.ndarray) -> tuple:
    cs, cd = src.mean(axis=0), dst.mean(axis=0)
    u, v = src - cs, dst - cd
    n = float((u * u).sum()) or 1.0
    a = float((u * v).sum()) / n
    b = float((u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]).sum()) / n
    return (a, b, -b, a, float(cd[0] - a * cs[0] + b * cs[1]), float(cd[1] - b * cs[0] - a * cs[1]))


def _ink(path: str, page: int, dpi: float) -> np.ndarray:
    return P.gray(P.render(path, page, dpi)) < INK


def _inner(mask: np.ndarray, share: float = 0.045) -> np.ndarray:
    h, w = mask.shape
    out = np.zeros_like(mask)
    y, x = int(h * share), int(w * share)
    out[y:h - y, x:w - x] = mask[y:h - y, x:w - x]
    return out if out.sum() > 0.15 * mask.sum() else mask


def _square(mask: np.ndarray, n: int) -> np.ndarray:
    out = np.zeros((n, n), np.float32)
    h, w = min(mask.shape[0], n), min(mask.shape[1], n)
    out[:h, :w] = mask[:h, :w]
    return ndimage.gaussian_filter(out, 1.6)


def _polar(F: np.ndarray, n_ang: int = 720, n_rad: int = 256) -> np.ndarray:
    n = F.shape[0]
    mag = np.log1p(np.abs(np.fft.fftshift(F)))
    rad = np.exp(np.linspace(math.log(6.0), math.log(n / 2.2), n_rad))
    ang = np.arange(n_ang) * math.pi / n_ang
    yy = n / 2 + rad[None, :] * np.sin(ang)[:, None]
    xx = n / 2 + rad[None, :] * np.cos(ang)[:, None]
    out = ndimage.map_coordinates(mag, [yy, xx], order=1)
    out = out - ndimage.uniform_filter(out, (31, 31))
    return out


def _turns(a: np.ndarray, b: np.ndarray, n: int) -> list:
    pa, pb = _polar(sfft.fft2(a)), _polar(sfft.fft2(b))
    c = sfft.ifft2(sfft.fft2(pa) * np.conj(sfft.fft2(pb)))
    c = np.real(c)
    step = (math.log(n / 2.2) - math.log(6.0)) / (pa.shape[1] - 1)
    out = []
    work = c.copy()
    for _ in range(5):
        i, j = np.unravel_index(int(np.argmax(work)), work.shape)
        di = i if i <= pa.shape[0] // 2 else i - pa.shape[0]
        dj = j if j <= pa.shape[1] // 2 else j - pa.shape[1]
        out.append((math.exp(-dj * step), di * math.pi / pa.shape[0]))
        ii = (np.arange(-6, 7) + i) % pa.shape[0]
        jj = (np.arange(-4, 5) + j) % pa.shape[1]
        work[np.ix_(ii, jj)] = -1e18
    return out


def _warp(mask: np.ndarray, m: tuple, shape: tuple, order: int = 1) -> np.ndarray:
    a, b, c, d, e, f = invert(m)
    return ndimage.affine_transform(mask, np.array([[d, b], [c, a]]), offset=(f, e), output_shape=shape, order=order, mode="constant", cval=0.0)


def _shift(FA: np.ndarray, b: np.ndarray) -> list:
    n = FA.shape[0]
    c = np.real(sfft.ifft2(FA * np.conj(sfft.fft2(b))))
    out = []
    for _ in range(2):
        i, j = np.unravel_index(int(np.argmax(c)), c.shape)
        v = float(c[i, j])
        out.append((v, j if j <= n // 2 else j - n, i if i <= n // 2 else i - n))
        ii = (np.arange(-4, 5) + i) % n
        jj = (np.arange(-4, 5) + j) % n
        c[np.ix_(ii, jj)] = -1e18
    return out


def _points(mask: np.ndarray, cell: tuple, most: int, seed: int = 7) -> np.ndarray:
    ys, xs = np.nonzero(mask)
    if len(xs) > most:
        pick = np.random.default_rng(seed).choice(len(xs), most, replace=False)
        ys, xs = ys[pick], xs[pick]
    return np.column_stack([(xs + 0.5) * cell[0], (ys + 0.5) * cell[1]])


def _settle(tree: cKDTree, A: np.ndarray, B: np.ndarray, m: tuple) -> tuple:
    for reach, turns in ((4.0, 6), (2.0, 6), (1.0, 8), (0.5, 10)):
        for _ in range(turns):
            q = apply(m, B)
            d, i = tree.query(q, distance_upper_bound=reach)
            ok = np.isfinite(d)
            if ok.sum() < 30:
                break
            new = _fit(B[ok], A[i[ok]])
            if not 0.5 < scale_of(new) / scale_of(m) < 2.0:
                break
            done = max(abs(x - y) for x, y in zip(new, m)) < 1e-6
            m = new
            if done:
                break
    return m


def _snap(tree: cKDTree, B: np.ndarray, m: tuple) -> tuple | None:
    s, a = scale_of(m), angle_of(m)
    k = next((r for r in RATIOS + (2 ** 0.5, 0.5 ** 0.5) if abs(s / r - 1.0) < 0.0012), None)
    q = round(a / 90.0) * 90.0
    turn = q if abs(a - q) < 0.035 else None
    if k is None and turn is None:
        return None
    if k is not None and abs(k - 0.7071) < 1e-3:
        k = 0.5 ** 0.5
    elif k is not None and abs(k - 1.4142) < 1e-3:
        k = 2 ** 0.5
    base = matrix(k if k is not None else s, math.radians(turn if turn is not None else a), 0.0, 0.0)
    middle = B.mean(axis=0)
    t = apply(m, [middle])[0] - apply(base, [middle])[0]
    out = (*base[:4], float(t[0]), float(t[1]))
    A = tree.data
    for _ in range(12):
        p = apply(out, B)
        d, i = tree.query(p, distance_upper_bound=0.5)
        ok = np.isfinite(d)
        if ok.sum() < 30:
            return None
        step = (A[i[ok]] - p[ok]).mean(axis=0)
        out = (*out[:4], out[4] + float(step[0]), out[5] + float(step[1]))
        if np.abs(step).max() < 1e-4:
            break
    return out


def laid(b: np.ndarray, m: tuple, cell_a: tuple, cell_b: tuple, shape: tuple) -> np.ndarray:
    """The second picture as it lies on the first, pixel middle on pixel middle."""
    (ax, ay), (bx, by) = cell_a, cell_b
    k = (m[0] * bx / ax, m[1] * bx / ay, m[2] * by / ax, m[3] * by / ay)
    return _warp(b, (*k, m[4] / ax + (k[0] + k[2] - 1.0) / 2.0, m[5] / ay + (k[1] + k[3] - 1.0) / 2.0), shape)


def _nudge(a: np.ndarray, b: np.ndarray, cell_a: tuple, cell_b: tuple, m: tuple) -> tuple:
    """The last hundredths of a millimetre, from the grey edges of the lines: whole pixels cannot tell them."""
    start = m
    soft = ndimage.gaussian_filter(a, 1.0)
    for _ in range(6):
        on = ndimage.gaussian_filter(laid(b, m, cell_a, cell_b, a.shape), 1.0)
        gy, gx = np.gradient(on)
        off = np.clip(soft - on, -0.25, 0.25)
        xx, yy, xy = float((gx * gx).sum()), float((gy * gy).sum()), float((gx * gy).sum())
        det = xx * yy - xy * xy
        if det < 1e-6 * max(xx * yy, 1e-9) or xx * yy == 0.0:
            return start
        u, v = float((gx * off).sum()), float((gy * off).sum())
        dx, dy = -(yy * u - xy * v) / det, -(xx * v - xy * u) / det
        m = (*m[:4], m[4] + dx * cell_a[0], m[5] + dy * cell_a[1])
        if max(abs(dx), abs(dy)) < 0.003:
            break
    if max(abs(m[4] - start[4]), abs(m[5] - start[5])) > 0.5:
        return start
    still = max(abs(x - y) for x, y in zip(m[:4], IDENTITY)) < 1e-9 and max(abs(m[4]), abs(m[5])) < 0.03
    return IDENTITY if still else m


def _overlap(ta: cKDTree, A: np.ndarray, B: np.ndarray, m: tuple) -> float:
    q = apply(m, B)
    fwd = float((ta.query(q, distance_upper_bound=NEAR)[0] < NEAR).mean())
    back = float((cKDTree(q).query(A, distance_upper_bound=NEAR)[0] < NEAR).mean())
    return 2.0 * fwd * back / max(fwd + back, 1e-9)


def align(path_a: str, page_a: int, path_b: str, page_b: int) -> dict:
    key = (path_a, P._mtime(path_a), page_a, path_b, P._mtime(path_b), page_b)
    with _lock:
        if key in _cache:
            return dict(_cache[key])
    ma, mb = _ink(path_a, page_a, COARSE_DPI), _ink(path_b, page_b, COARSE_DPI)
    mm = 25.4 / COARSE_DPI
    fa, fb = _ink(path_a, page_a, FINE_DPI), _ink(path_b, page_b, FINE_DPI)
    if fa.sum() < 60 or fb.sum() < 60:
        out = {"matrix": list(IDENTITY), "scale": 1.0, "angle": 0.0, "shift": [0.0, 0.0], "overlap": 0.0, "before": 0.0, "ok": False, "how": "as drawn"}
        return out
    same = 2.0 * float((fa & fb).sum()) / float(fa.sum() + fb.sum()) if fa.shape == fb.shape else 0.0
    if same > 0.9:
        out = {"matrix": list(IDENTITY), "scale": 1.0, "angle": 0.0, "shift": [0.0, 0.0], "overlap": round(same, 3), "before": round(same, 3), "ok": True, "how": "as drawn"}
        with _lock:
            _cache[key] = dict(out)
        return out
    A, B = _points(_inner(fa), P.cell(path_a, page_a, fa.shape), 22000), _points(_inner(fb), P.cell(path_b, page_b, fb.shape), 9000)
    probe = A[:9000] if len(A) <= 9000 else A[np.random.default_rng(3).choice(len(A), 9000, replace=False)]
    tree = cKDTree(A)
    before = _overlap(tree, probe, B, IDENTITY)
    best = (before, IDENTITY)
    side = max(ma.shape + mb.shape)
    n = sfft.next_fast_len(int(side * 1.5))
    sa, sb = _square(_inner(ma), n), _square(_inner(mb), n)
    seeds = [(r, 0.0) for r in RATIOS]
    w_ratio = ma.shape[1] / max(mb.shape[1], 1)
    if min(abs(w_ratio - r) for r in RATIOS) > 0.01 and 0.1 < w_ratio < 10:
        seeds.insert(1, (w_ratio, 0.0))
    for s, a in _turns(sa, sb, n):
        if 0.1 <= s <= 10.0:
            a = (a + math.pi / 4) % (math.pi / 2) - math.pi / 4
            seeds += [(s, a + q * math.pi / 2) for q in range(4)]
    FA = sfft.fft2(sa)
    norm_a = math.sqrt(float((sa * sa).sum())) or 1.0
    inner_b = _inner(mb).astype(np.float32)
    found = []
    for s, a in seeds:
        base = matrix(s, a, 0.0, 0.0)
        corners = apply(base, [[0, 0], [mb.shape[1], 0], [0, mb.shape[0]], [mb.shape[1], mb.shape[0]]])
        lo = corners.min(axis=0)
        size = corners.max(axis=0) - lo
        if size.max() > 4 * n or size.max() < 20:
            continue
        put = (*base[:4], float(-lo[0]), float(-lo[1]))
        room = sfft.next_fast_len(int(max(n, math.ceil(size.max()) + 2)))
        if room > n:
            continue_a = np.zeros((room, room), np.float32)
            continue_a[:n, :n] = sa
            Fa, k = sfft.fft2(continue_a), room
        else:
            Fa, k = FA, n
        wb = ndimage.gaussian_filter(_warp(inner_b, put, (k, k)), 1.6)
        norm_b = math.sqrt(float((wb * wb).sum())) or 1.0
        for v, dx, dy in _shift(Fa, wb):
            found.append((v / (norm_a * norm_b), (*base[:4], (put[4] + dx) * mm, (put[5] + dy) * mm)))
    found.sort(key=lambda r: -r[0])
    tried = []
    for v, m in found:
        if len(tried) >= 5:
            break
        spot = apply(m, [[0.0, 0.0], [300.0, 200.0]])
        if any(np.abs(spot - t).max() < 1.5 for t in tried):
            continue
        tried.append(spot)
        got = _settle(tree, A, B, m)
        score = _overlap(tree, probe, B, got)
        if score > best[0] + 0.01:
            best = (score, got)
        if best[0] > 0.93:
            break
    score, m = best
    if m != IDENTITY and score - before < 0.02:
        score, m = before, IDENTITY
    if m != IDENTITY:
        clean = _snap(tree, B, m)
        if clean is not None and _overlap(tree, probe, B, clean) >= score - 0.012:
            m = clean
        m = _nudge(1.0 - P.gray(P.render(path_a, page_a, FINE_DPI)), 1.0 - P.gray(P.render(path_b, page_b, FINE_DPI)), P.cell(path_a, page_a, fa.shape), P.cell(path_b, page_b, fb.shape), m)
    centre =[B[:, 0].mean(), B[:, 1].mean()]
    moved = apply(m, [centre])[0] - centre
    out = {"matrix": [round(v, 8) for v in m], "scale": round(scale_of(m), 5), "angle": round(angle_of(m), 3), "shift": [round(float(moved[0]), 2), round(float(moved[1]), 2)],
           "overlap": round(score, 3), "before": round(before, 3), "ok": bool(score >= 0.3), "how": "lined up" if m != IDENTITY else "as drawn"}
    with _lock:
        _cache[key] = dict(out)
        while len(_cache) > 200:
            _cache.popitem(last=False)
    return out
