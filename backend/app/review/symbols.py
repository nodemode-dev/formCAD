import math

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree

from app.review import pages as P
from app.review import vectors as V

TOL = 0.28
SURE = 0.93
LEAST = 0.72
FINE_DPI = 250.0
COARSE_DPI = 100.0
MAX_FINDS = 5000
TINY = 0.6


class Ink:
    def __init__(self, v: V.Vectors):
        self.v = v
        n = len(v.paths)
        self.length = np.zeros(n)
        self.gyr = np.zeros(n)
        self.mid = np.zeros((n, 2))
        self.box = np.zeros((n, 4))
        for i, p in enumerate(v.paths):
            q = np.vstack([p, p[:1]]) if v.closed[i] and len(p) > 2 else p
            d = np.hypot(*(q[1:] - q[:-1]).T)
            L = float(d.sum())
            self.box[i] = (*p.min(axis=0), *p.max(axis=0))
            self.length[i] = L
            if L < 1e-9:
                self.mid[i] = p[0]
                continue
            m = (q[1:] + q[:-1]) / 2.0
            c = (m * d[:, None]).sum(axis=0) / L
            self.mid[i] = c
            self.gyr[i] = math.sqrt(float((((m - c) ** 2).sum(axis=1) * d + d ** 3 / 12.0).sum() / L))
        self._tree = None
        A, B, _o = v.segments()
        self.A, self.B = A, B
        self.seg_len = np.hypot(*(B - A).T) if len(A) else np.zeros(0)
        self.seg_mid = (A + B) / 2.0
        self._mids = None

    @property
    def tree(self) -> cKDTree:
        if self._tree is None:
            self._tree = cKDTree(_dots(self.A, self.B, 0.22))
        return self._tree

    @property
    def mids(self) -> cKDTree:
        if self._mids is None:
            self._mids = cKDTree(self.seg_mid)
        return self._mids


_inks: dict = {}


def ink(path: str, page: int) -> Ink:
    v = V.of(path, page)
    key = id(v)
    hit = _inks.get(key)
    if hit is None or hit.v is not v:
        hit = Ink(v)
        _inks[key] = hit
        while len(_inks) > 12:
            _inks.pop(next(iter(_inks)))
    return hit


def _dots(A: np.ndarray, B: np.ndarray, step: float) -> np.ndarray:
    if not len(A):
        return np.zeros((1, 2)) - 1e6
    L = np.hypot(*(B - A).T)
    n = np.maximum(1, np.ceil(L / step).astype(int))
    total = int(n.sum())
    if total > 3_000_000:
        n = np.maximum(1, (n * (3_000_000 / total)).astype(int))
    own = np.repeat(np.arange(len(A)), n)
    k = np.arange(int(n.sum())) - np.repeat(np.cumsum(n) - n, n)
    t = (k + 0.5) / n[own]
    return A[own] + (B[own] - A[own]) * t[:, None]


def _order(box: list) -> tuple:
    return min(box[0], box[2]), min(box[1], box[3]), max(box[0], box[2]), max(box[1], box[3])


def _template(k: Ink, box: tuple) -> dict | None:
    x0, y0, x1, y1 = box
    e = 0.15
    whole = np.nonzero((k.box[:, 0] >= x0 - e) & (k.box[:, 1] >= y0 - e) & (k.box[:, 2] <= x1 + e) & (k.box[:, 3] <= y1 + e) & (k.length > 0.05))[0]
    if not len(whole) or k.length[whole].sum() < 2.0:
        return None
    a, b = [], []
    for i in whole:
        p = k.v.paths[i]
        q = np.vstack([p, p[:1]]) if k.v.closed[i] and len(p) > 2 else p
        a.append(q[:-1])
        b.append(q[1:])
    A, B = np.vstack(a), np.vstack(b)
    L = np.hypot(*(B - A).T)
    A, B, L = A[L > 1e-4], B[L > 1e-4], L[L > 1e-4]
    dots = _dots(A, B, max(0.2, float(L.sum()) / 90.0))
    lo, hi = np.minimum(A, B).min(axis=0), np.maximum(A, B).max(axis=0)
    return {"paths": whole, "A": A, "B": B, "L": L, "dots": dots, "centre": (lo + hi) / 2.0, "size": hi - lo, "total": float(L.sum()), "lo": lo, "hi": hi}


def _anchor(k: Ink, t: dict) -> int:
    best = None
    for i in t["paths"]:
        L, g = k.length[i], k.gyr[i]
        if L < 0.25 * k.length[t["paths"]].max():
            continue
        same = int(((np.abs(k.length - L) < 0.02 * L + 0.02) & (np.abs(k.gyr - g) < 0.02 * g + 0.02)).sum())
        s = (same, -L)
        if best is None or s < best[0]:
            best = (s, int(i))
    return best[1]


def _pose(dots: np.ndarray, about: np.ndarray, to: np.ndarray, s: float, a: float, mirror: bool) -> np.ndarray:
    u = (dots - about) * s
    if mirror:
        u = u * [-1.0, 1.0]
    c, n = math.cos(a), math.sin(a)
    return np.column_stack([u[:, 0] * c - u[:, 1] * n, u[:, 0] * n + u[:, 1] * c]) + to


def _angles(k: Ink, t: dict, at: np.ndarray, s: float, mirror: bool, free: bool) -> list:
    out = [0.0, math.pi / 2, math.pi, -math.pi / 2] if free else [0.0]
    if not free:
        return out
    j = int(np.argmax(t["L"]))
    want = t["L"][j]
    if want < 0.8:
        return out
    d = t["B"][j] - t["A"][j]
    if mirror:
        d = d * [-1.0, 1.0]
    base = math.atan2(d[1], d[0])
    reach = s * float(np.hypot(*t["size"]))
    near = k.mids.query_ball_point(at, reach)
    if len(near) > 4000:
        return out
    for i in near:
        if abs(k.seg_len[i] - want * s) <= 0.03 * want * s + 0.03:
            e = k.B[i] - k.A[i]
            a = math.atan2(e[1], e[0]) - base
            out += [a, a + math.pi]
    seen, keep = set(), []
    for a in out:
        a = math.atan2(math.sin(a), math.cos(a))
        q = round(math.degrees(a)) % 360
        if q not in seen:
            seen.add(q)
            keep.append(a)
    return keep[:40]


def _lines(path: str, pages: list, page: int, box: tuple, free: bool, scales: tuple, target: str = "") -> list | None:
    src = ink(path, page)
    t = _template(src, box)
    if t is None:
        return None
    a = _anchor(src, t)
    La, Ga, mid = src.length[a], src.gyr[a], src.mid[a]
    lo, hi = min(scales) * 0.97, max(scales) * 1.03
    out = []
    first = t["dots"][:: max(1, len(t["dots"]) // 14)]
    sep = 0.45 * float(max(t["size"]))
    for pn in pages:
        try:
            k = ink(target or path, pn)
        except P.PageError:
            continue
        s_of = k.length / La
        hits = np.nonzero((s_of >= lo) & (s_of <= hi) & (np.abs(k.gyr - Ga * s_of) < 0.03 * Ga * s_of + 0.03))[0]
        found = []
        for i in hits[:20000]:
            s = float(s_of[i]) if len(scales) > 1 else float(scales[0])
            best = None
            for mirror in ((False, True) if free else (False,)):
                for ang in _angles(k, t, k.mid[i], s, mirror, free):
                    q = _pose(first, mid, k.mid[i], s, ang, mirror)
                    if float((k.tree.query(q, distance_upper_bound=TOL)[0] < TOL).mean()) < LEAST - 0.12:
                        continue
                    q = _pose(t["dots"], mid, k.mid[i], s, ang, mirror)
                    d = k.tree.query(q, distance_upper_bound=TOL)[0]
                    score = float((d < TOL).mean())
                    fine = float(np.where(np.isfinite(d), d, TOL).mean())
                    if score >= LEAST and (best is None or (score, -fine) > (best[0] + 1e-9, -best[1])):
                        best = (score, fine, ang, mirror)
                if best and best[0] > 0.995 and best[1] < 0.1:
                    break
            if best is None:
                continue
            score, _fine, ang, mirror = best
            at = _pose(t["centre"][None, :], mid, k.mid[i], s, ang, mirror)[0]
            corner = _pose(np.array([t["lo"], [t["hi"][0], t["lo"][1]], t["hi"], [t["lo"][0], t["hi"][1]]]), mid, k.mid[i], s, ang, mirror)
            more = _others(k, t, corner, s)
            found.append({"page": pn, "at": [round(float(v), 3) for v in at], "score": round(score, 3), "angle": round(math.degrees(ang) % 360, 1), "mirrored": bool(mirror), "scale": round(s, 3), "how": "lines",
                          "box": [round(float(v), 2) for v in (*corner.min(axis=0), *corner.max(axis=0))], "extra": round(more, 2)})
        found.sort(key=lambda f: (-f["score"], f["extra"]))
        keep = []
        for f in found:
            if all(math.dist(f["at"], o["at"]) > sep * min(f["scale"], o["scale"]) for o in keep):
                keep.append(f)
        out += keep
        if len(out) > MAX_FINDS:
            break
    for f in out:
        f["sure"] = bool(f["score"] >= SURE and f["extra"] <= 0.2)
    return out


def _others(k: Ink, t: dict, corner: np.ndarray, s: float) -> float:
    lo, hi = corner.min(axis=0) - 0.2, corner.max(axis=0) + 0.2
    inside = (k.box[:, 0] >= lo[0]) & (k.box[:, 1] >= lo[1]) & (k.box[:, 2] <= hi[0]) & (k.box[:, 3] <= hi[1])
    have = float(k.length[inside].sum())
    return max(0.0, have / max(t["total"] * s, 1e-9) - 1.0)


def _variants(tpl: np.ndarray, free: bool, scales: tuple) -> list:
    out = []
    for f, mirror in ((tpl, False), (tpl[:, ::-1], True)) if free else ((tpl, False),):
        for q in range(4 if free else 1):
            v = np.rot90(f, -q)
            for s in scales:
                out.append((ndimage.zoom(v, s, order=1) if abs(s - 1.0) > 1e-6 else v, q * 90.0, mirror, s))
    return out


def _ncc(img: np.ndarray, t: np.ndarray) -> np.ndarray:
    from scipy.signal import fftconvolve

    u = t - t.mean()
    tn = float(np.sqrt((u * u).sum()))
    if tn < 1e-6 or img.shape[0] < t.shape[0] or img.shape[1] < t.shape[1]:
        return np.zeros((1, 1), np.float32)
    num = fftconvolve(img, u[::-1, ::-1], mode="valid")
    ones = np.ones_like(t)
    s1, s2 = fftconvolve(img, ones, mode="valid"), fftconvolve(img * img, ones, mode="valid")
    var = np.maximum(s2 - s1 * s1 / t.size, 1e-9)
    out = num / (np.sqrt(var) * tn)
    out[var < 1e-4] = 0.0
    return out


def _cut(img: np.ndarray, box: tuple, dpi: float) -> np.ndarray:
    mm = 25.4 / dpi
    x0, y0, x1, y1 = [int(round(v / mm)) for v in box]
    return img[max(y0, 0):max(y1, 0), max(x0, 0):max(x1, 0)]


def _picture(path: str, pages: list, page: int, box: tuple, free: bool, scales: tuple, threshold: float) -> list:
    coarse = _cut(P.gray(P.render(path, page, COARSE_DPI)), box, COARSE_DPI)
    fine = _cut(P.gray(P.render(path, page, FINE_DPI)), box, FINE_DPI)
    if min(coarse.shape) < 4:
        raise P.PageError("Draw a box around one symbol, at least 1 mm across.")
    if coarse.size > 250 * 250:
        raise P.PageError("The symbol box is too large; draw it close around one symbol.")
    if float(fine.std()) < 1e-3:
        raise P.PageError("The box holds no drawing.")
    fine = ndimage.gaussian_filter(fine, 0.8)
    cs, fs = _variants(coarse, free, scales), _variants(fine, free, scales)
    mm, fm = 25.4 / COARSE_DPI, 25.4 / FINE_DPI
    sep = max(box[2] - box[0], box[3] - box[1]) * 0.5
    out = []
    for pn in pages:
        img = P.gray(P.render(path, pn, COARSE_DPI))
        rough = []
        for n, (t, _a, _m, _s) in enumerate(cs):
            if min(t.shape) < 4:
                continue
            c = _ncc(img, t)
            top = ndimage.maximum_filter(c, size=(max(3, t.shape[0] // 2), max(3, t.shape[1] // 2)))
            for y, x in zip(*np.nonzero((c == top) & (c >= max(0.45, threshold - 0.25)))):
                rough.append((float(c[y, x]), n, (x + t.shape[1] / 2.0) * mm, (y + t.shape[0] / 2.0) * mm))
        rough.sort(key=lambda r: -r[0])
        if not rough:
            continue
        big = P.gray(P.render(path, pn, FINE_DPI))
        keep: list = []
        for _v, n, cx, cy in rough[:3000]:
            t, ang, mirror, s = fs[n]
            pad = 5
            y0, x0 = int(round(cy / fm - t.shape[0] / 2.0)) - pad, int(round(cx / fm - t.shape[1] / 2.0)) - pad
            win = big[max(y0, 0):y0 + t.shape[0] + 2 * pad, max(x0, 0):x0 + t.shape[1] + 2 * pad]
            if win.shape[0] < t.shape[0] or win.shape[1] < t.shape[1]:
                continue
            c = _ncc(ndimage.gaussian_filter(win, 0.8), t)
            j, i = np.unravel_index(int(np.argmax(c)), c.shape)
            score = float(c[j, i])
            if score < threshold - 0.14:
                continue
            at = [(max(x0, 0) + i + t.shape[1] / 2.0) * fm, (max(y0, 0) + j + t.shape[0] / 2.0) * fm]
            w, hh = t.shape[1] * fm, t.shape[0] * fm
            f = {"page": pn, "at": [round(v, 3) for v in at], "score": round(score, 3), "angle": ang, "mirrored": mirror, "scale": s, "how": "picture", "extra": 0.0,
                 "box": [round(v, 2) for v in (at[0] - w / 2, at[1] - hh / 2, at[0] + w / 2, at[1] + hh / 2)], "sure": bool(score >= threshold)}
            near = next((o for o in keep if math.dist(o["at"], at) <= sep), None)
            if near is None:
                keep.append(f)
            elif near["score"] < score:
                keep[keep.index(near)] = f
        out += keep
        if len(out) > MAX_FINDS:
            break
    return out


def _words(path: str, page: int, box) -> str:
    from app.review import sheettext

    out = []
    for r in sheettext.live(path, page):
        x, y = (r["box"][0] + r["box"][2]) / 2.0, (r["box"][1] + r["box"][3]) / 2.0
        if box[0] <= x <= box[2] and box[1] <= y <= box[3]:
            out.append(r["text"])
    return " ".join(out)


def again(path: str, page: int, box: list, target: str, target_page: int, ratio: float, any_rotation: bool = False, scales=(1.0,)) -> list | None:
    b = _order(box)
    ks = tuple(sorted({round(ratio * float(s), 5) for s in scales}))
    got = _lines(path, [target_page], page, b, any_rotation, ks, target)
    if got is None or not V.has_drawing(target, target_page):
        return None
    want = _words(path, page, b)
    return [f for f in got if f["sure"] and _words(target, target_page, f["box"]) == want]


def find(path: str, pages: list, page: int, box: list, any_rotation: bool = False, scales=(1.0,), threshold: float = 0.82) -> dict:
    b = _order(box)
    if b[2] - b[0] < 1.0 or b[3] - b[1] < 1.0:
        raise P.PageError("Draw a box around one symbol, at least 1 mm across.")
    if b[2] - b[0] > 90.0 or b[3] - b[1] > 90.0:
        raise P.PageError("The symbol box is too large; draw it close around one symbol.")
    scales = tuple(sorted({round(float(s), 4) for s in scales} | {1.0}))
    got = _lines(path, pages, page, b, any_rotation, scales)
    how = "lines"
    if got is None or not any(f["page"] == page and math.dist(f["at"], [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2]) < max(b[2] - b[0], b[3] - b[1]) for f in got):
        got, how = _picture(path, pages, page, b, any_rotation, scales, threshold), "picture"
    if how == "lines":
        want = _words(path, page, b)
        for f in got:
            says = _words(path, f["page"], f["box"])
            if says != want:
                f["sure"], f["reads"] = False, says
                f["score"] = round(min(f["score"], 0.8), 3)
    got.sort(key=lambda f: (f["page"], round(f["at"][1] / 5.0), f["at"][0]))
    return {"finds": got, "how": how, "sure": sum(1 for f in got if f["sure"]), "check": sum(1 for f in got if not f["sure"])}
