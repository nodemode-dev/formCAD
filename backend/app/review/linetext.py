import math
import os
import threading
from collections import OrderedDict

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree

from app.review import pages as P
from app.review import vectors as V

CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789.,:;-+=/\\()[]#%&*'\"_<>?!@$|\u00b0\u00d8\u00b1\u00b2\u00b3"
FACES = ("arial", "liberationsans-regular", "helvetica", "dejavusans", "segoeui", "calibri", "verdana", "tahoma", "arialn", "arialbd", "dejavusans-bold", "liberationsans-bold")
TALLEST = 14.0
SMALLEST = 0.9
MAX_PARTS = 80_000
STEP = 0.045
SURE = 0.045
LIKELY = 0.105
CELL = 0.04
LOW = np.array([0.0, -0.6])
SCALE = 0.0095
GRID = (50, 60)
TOUCHING = ("fi", "fl", "ff")
SELDOM = {**dict.fromkeys("!$|\\[]<>?*_@&%;\u00d8\u00b1\u00b2\u00b3", 0.012), **dict.fromkeys("()", 0.006)}
ROUND = set("O0oQD")
BARS = set("Il1|/\\")
PAIRS = {"8": "SB", "5": "S", "2": "Z", "6": "G", "0": "OD", "1": "lI", "S": "85", "B": "8", "Z": "2", "G": "6", "O": "0", "I": "1", "i": "1", "l": "1", "!": "1i", "$": "S5"}
_lock = threading.Lock()
_cache: "OrderedDict[tuple, list]" = OrderedDict()
_sets: dict = {}


def _sample(p: np.ndarray, step: float) -> np.ndarray:
    d = np.hypot(*np.diff(p, axis=0).T)
    total = float(d.sum())
    if total < 1e-9:
        return p[:1]
    cum = np.concatenate([[0.0], np.cumsum(d)])
    n = max(2, int(math.ceil(total / step)) + 1)
    s = np.linspace(0.0, total, n)
    return np.column_stack([np.interp(s, cum, p[:, 0]), np.interp(s, cum, p[:, 1])])


def _cells(x: np.ndarray, y: np.ndarray) -> tuple:
    return (np.clip(((x + 0.3) / CELL).astype(int), 0, GRID[1] - 1), np.clip(((y + 0.6) / CELL).astype(int), 0, GRID[0] - 1))


def _field(p: np.ndarray) -> np.ndarray:
    empty = np.ones(GRID, bool)
    ix, iy = _cells(p[:, 0], p[:, 1])
    empty[iy, ix] = False
    return ndimage.distance_transform_edt(empty).astype(np.float32) * CELL


def _of_face(face, stroke: bool):
    """Each letter of a typeface as points along its outline, its start and its advance."""
    for ch in CHARS:
        g = face.glyph(ch) if face.has(ch) else None
        if g is None:
            continue
        arr = g.strokes if stroke else [np.vstack([c, c[:1]]) for c in g.contours if len(c) > 1]
        if arr:
            q = np.vstack([_sample(np.asarray(a, float), STEP) for a in arr])
            x0 = q[:, 0].min()
            yield ch, q - [x0, 0.0], float(x0), float(g.adv)


def _measured() -> list:
    """The letter shapes that come with FormCAD, measured by setup/build_letters.py from openly licensed typefaces."""
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "letters.npz")
    try:
        with np.load(path, allow_pickle=False) as f:
            names, chars, counts, starts, points = (f[k] for k in ("names", "chars", "counts", "starts", "points"))
    except (OSError, KeyError, ValueError):
        return []
    rows: dict = {}
    at = 0
    for (n, i), k, (x0, adv) in zip(chars.tolist(), counts.tolist(), starts.tolist()):
        rows.setdefault(n, []).append(((*CHARS, *TOUCHING)[i], points[at:at + k] * SCALE + LOW, x0, adv))
        at += k
    return [Letters(str(names[n]), row, False) for n, row in rows.items()]


class Letters:
    def __init__(self, name: str, shapes, stroke: bool):
        self.name, self.stroke = name, stroke
        self.chars, self.pts, self.trees, box, self.adv = [], [], [], [], {}
        for ch, q, x0, adv in shapes:
            self.chars.append(ch)
            self.pts.append(q)
            self.trees.append(cKDTree(q))
            box.append((q[:, 0].max(), q[:, 1].min(), q[:, 1].max()))
            self.adv[ch] = (x0, adv)
        self.box = np.array(box) if box else np.zeros((0, 3))
        self.width = {c: float(b[0]) for c, b in zip(self.chars, box)}
        self.field = np.stack([_field(p) for p in self.pts]) if self.pts else np.zeros((0,) + GRID)
        self.pad = np.stack([p[np.linspace(0, len(p) - 1, 64).astype(int)] for p in self.pts]) if self.pts else np.zeros((0, 64, 2))
        self.memo: dict = {}

    def read(self, q: np.ndarray) -> list:
        key = np.round(q * 50).astype(np.int16).tobytes()
        hit = self.memo.get(key)
        if hit is not None:
            return hit
        w, lo, hi = q[:, 0].max(), q[:, 1].min(), q[:, 1].max()
        near = (np.abs(self.box[:, 1] - lo) < 0.17) & (np.abs(self.box[:, 2] - hi) < 0.17) & (np.abs(self.box[:, 0] - w) < 0.30)
        cand = np.nonzero(near)[0]
        if len(cand) > 3:
            rough = np.full(len(cand), 9.0)
            dq = _field(q)
            for stretch in (False, True):
                bw = self.box[cand, 0]
                k = np.where((bw > 0.2) & (w > 0.1), w / np.maximum(bw, 1e-6), 1.0) if stretch else np.ones(len(cand))
                ix, iy = _cells(q[None, :, 0] / k[:, None], np.broadcast_to(q[:, 1], (len(cand), len(q))))
                there = self.field[cand[:, None], iy, ix].mean(axis=1)
                tx, ty = _cells(self.pad[cand, :, 0] * k[:, None], self.pad[cand, :, 1])
                back = dq[ty, tx].mean(axis=1)
                rough = np.minimum(rough, there + back + 0.1 * np.abs(np.log(k)))
            cand = cand[np.argsort(rough)[:4]]
        tree = cKDTree(q)
        out = []
        for i in cand:
            t, bw = self.pts[i], self.box[i, 0]
            best = 9.0
            for k in ((1.0, w / bw) if bw > 0.2 and w > 0.1 and abs(w / bw - 1.0) > 0.03 else (1.0,)):
                if k == 1.0:
                    a, b = tree.query(t)[0], self.trees[i].query(q)[0]
                else:
                    ts = t * [k, 1.0]
                    a, b = tree.query(ts)[0], cKDTree(ts).query(q)[0]
                a.sort()
                b.sort()
                s = 0.35 * (float(a.sum()) / len(a) + float(b.sum()) / len(b)) + 0.15 * float(a[int(0.96 * (len(a) - 1))] + b[int(0.96 * (len(b) - 1))]) + 0.12 * abs(math.log(k))
                best = min(best, s)
                if best < 0.008:
                    break
            out.append((best + (0.0 if self.stroke else SELDOM.get(self.chars[i], 0.0)), self.chars[i]))
        out.sort()
        out = out[:4]
        if len(self.memo) > 20_000:
            self.memo.clear()
        self.memo[key] = out
        return out


def letter_sets(filled: bool) -> list:
    with _lock:
        if filled in _sets:
            return _sets[filled]
    from app.text import stroke
    from app.text.fonts import registry

    if filled:
        out = []
        for name in FACES:
            face = registry.by_stem(name)
            if face is not None and len(out) < 6:
                out.append(Letters(name, _of_face(face, False), False))
        own = {s.name for s in out} & set(FACES[:3])
        out += [s for s in _measured() if not (own and s.name == "sans")]
    else:
        out = [Letters("formcad-stroke", _of_face(stroke.default(), True), True)]
    with _lock:
        _sets[filled] = out
    return out


def _parts(pts: list, reach: float = 0.09) -> list:
    owner = np.concatenate([np.full(len(p), i) for i, p in enumerate(pts)])
    pairs = cKDTree(np.vstack(pts)).query_pairs(reach, output_type="ndarray")
    root = list(range(len(pts)))

    def find(i):
        while root[i] != i:
            root[i] = root[root[i]]
            i = root[i]
        return i

    if len(pairs):
        ij = np.unique(np.sort(owner[pairs], axis=1), axis=0)
        for i, j in ij:
            a, b = find(int(i)), find(int(j))
            if a != b:
                root[a] = b
    groups: dict = {}
    for i in range(len(pts)):
        groups.setdefault(find(i), []).append(i)
    return [np.vstack([pts[i] for i in g]) for g in groups.values()]


def _outlines(rings: list) -> list:
    tri, out = [], []
    for p in rings:
        q = p[:-1] if len(p) > 3 and np.hypot(*(p[0] - p[-1])) < 1e-6 else p
        if len(q) == 4 and np.hypot(*(q[0] - q[-1])) < 1e-3:
            q = q[:3]
        if len(q) == 3:
            tri.append(q)
        else:
            out.append(p)
    if len(tri) < 8:
        return rings
    T = np.round(np.array(tri), 3)
    a = np.vstack([T[:, 0], T[:, 1], T[:, 2]])
    b = np.vstack([T[:, 1], T[:, 2], T[:, 0]])
    swap = (a[:, 0] > b[:, 0]) | ((a[:, 0] == b[:, 0]) & (a[:, 1] > b[:, 1]))
    e = np.where(swap[:, None], np.hstack([b, a]), np.hstack([a, b]))
    uniq, times = np.unique(e, axis=0, return_counts=True)
    rim = uniq[times == 1]
    rim = rim[np.hypot(rim[:, 2] - rim[:, 0], rim[:, 3] - rim[:, 1]) > 1e-4]
    return out + [r.reshape(2, 2) for r in rim]


def _rows(parts: list) -> list:
    box = np.array([[p[:, 0].min(), p[:, 1].min(), p[:, 0].max(), p[:, 1].max()] for p in parts])
    h = box[:, 3] - box[:, 1]
    keep = np.nonzero((h <= TALLEST) & (box[:, 2] - box[:, 0] <= 1.6 * TALLEST))[0]
    order = keep[np.argsort(box[keep, 0])]
    root = {int(i): int(i) for i in order}

    def find(i):
        while root[i] != i:
            root[i] = root[root[i]]
            i = root[i]
        return i

    tall = sorted(int(i) for i in order if h[i] >= SMALLEST)
    if not tall:
        return []
    T = np.array(tall)
    cx = (box[T, 0] + box[T, 2]) / 2.0
    cy = (box[T, 1] + box[T, 3]) / 2.0
    tree = cKDTree(np.column_stack([cx, cy]))
    later = []
    for i in order:
        i = int(i)
        ci = ((box[i, 0] + box[i, 2]) / 2.0, (box[i, 1] + box[i, 3]) / 2.0)
        r = min(4.2 * max(h[i], 1.5), 32.0) + (box[i, 2] - box[i, 0]) / 2.0
        for k in tree.query_ball_point(ci, r):
            j = int(T[k])
            if i == j:
                continue
            big = max(h[i], h[j])
            gap = max(box[i, 0], box[j, 0]) - min(box[i, 2], box[j, 2])
            over = min(box[i, 3], box[j, 3]) - max(box[i, 1], box[j, 1])
            small = min(h[i], h[j])
            if gap > 1.75 * big:
                continue
            if small >= 0.45 * big and over < 0.55 * small:
                continue
            if small < 0.45 * big:
                if -over <= (0.42 if gap <= 0.0 else 0.35) * big:
                    later.append((i, j) if h[i] < h[j] else (j, i))
                continue
            a, b = find(i), find(j)
            if a != b:
                root[a] = b
    runs: dict = {}
    for i in order:
        runs.setdefault(find(int(i)), []).append(int(i))
    words: dict = {}
    for g in runs.values():
        b = box[g]
        high = float(h[g].max())
        if len(g) > 1 and high >= SMALLEST and float(b[:, 2].max() - b[:, 0].min()) >= 1.5 * high:
            words.update(dict.fromkeys(g, high))
    host: dict = {}
    for i, j in later:
        if words.get(i, 0.0) > 0.17 * h[j]:
            continue
        far = math.hypot(*(max(max(box[i, k], box[j, k]) - min(box[i, k + 2], box[j, k + 2]), 0.0) for k in (0, 1)))
        if i not in host or far < host[i][0]:
            host[i] = (far, j)
    for i, (_far, j) in host.items():
        a, b = find(i), find(j)
        if a != b:
            root[a] = b
    groups: dict = {}
    for i in order:
        groups.setdefault(find(int(i)), []).append(int(i))
    return [(g, box) for g in groups.values()]


def _signs(g: list, box: np.ndarray, parts: list) -> list:
    out: list = []
    for i in sorted(g, key=lambda k: box[k, 0]):
        b = box[i]
        if out:
            l, r = out[-1][1], out[-1][2]
            lap = min(r, b[2]) - max(l, b[0])
            narrow = min(r - l, b[2] - b[0])
            if lap >= 0.36 * narrow - 1e-6 and lap > -1e-6:
                out[-1][0].append(i)
                out[-1][1], out[-1][2] = min(l, b[0]), max(r, b[2])
                continue
        out.append([[i], b[0], b[2]])
    return [(np.vstack([parts[i] for i in ids]), l, r) for ids, l, r in out]


def _dotted(u: np.ndarray, hits: list) -> list:
    """Whether a slim sign has a dot above it tells i and j from the bars they are mistaken for."""
    if u[:, 0].max() > 0.6 or not any(c in "ij" for _s, c in hits):
        return hits
    y = np.sort(u[:, 1])
    gap = np.diff(y)
    k = int(np.argmax(gap))
    dot = gap[k] > 0.07 and 0.5 < y[k] < 1.1
    return sorted((s if (c in "ij") == bool(dot) else s + 0.03, c) for s, c in hits)


def _try(signs: list, base: float, H: float, letters: Letters) -> tuple:
    out, total = [], 0.0
    for q, l, r in signs:
        u = (q - [l, base]) / H
        stride = max(1, int(len(u) / 110))
        hits = letters.read(u[::stride])
        if len(hits) > 1 and not letters.stroke:
            hits = _dotted(u, hits)
        s = hits[0][0] if hits else 0.4
        out.append((hits, s))
        total += min(s, 0.4)
    return total / max(len(signs), 1), out


def _spaces(signs: list, seq: list, H: float, letters: Letters) -> list:
    out = [False]
    wide = [(r - l) / H / letters.width[h[0][1]] for (_q, l, r), (h, _s) in zip(signs, seq) if h and letters.width[h[0][1]] > 0.25]
    k_ = min(max(float(np.median(wide)), 0.5), 1.3) if len(wide) > 2 else 1.0
    for k in range(1, len(signs)):
        a, b = seq[k - 1][0], seq[k][0]
        if not a or not b:
            out.append((signs[k][1] - signs[k - 1][2]) / H > 0.62 * k_)
            continue
        xa, adv = letters.adv[a[0][1]]
        pen = signs[k - 1][1] / H + (adv - xa) * k_
        out.append(signs[k][1] / H - letters.adv[b[0][1]][0] * k_ - pen > 0.24 * min(k_, 1.0))
    return out


def _mend(seq: list, text: list, word: list) -> None:
    said = [text[k] for k in word]
    letters, figures = sum(c.isalpha() and c not in "iIl" for c in said), sum(c.isdigit() for c in said)
    if letters and any(c.islower() and c not in "il" for c in said) and all(c == "1" for c in said if c.isdigit()):
        figures = 0
    for k in word:
        if text[k] in ("i", "I", "l", "|", "!") and figures and not letters and seq[k][0][0][0] <= LIKELY:
            text[k] = "1"
            continue
        mates = PAIRS.get(text[k])
        if not mates or letters == figures or text[k].isdigit() == (figures > letters):
            continue
        hits = seq[k][0]
        for s, c in hits[1:]:
            if c in mates and s <= hits[0][0] + 0.03 and c.isdigit() == (figures > letters):
                text[k] = c
                break


def _choose(seq: list, spaces: list) -> list:
    words: list = [[]]
    for k in range(len(seq)):
        if spaces[k]:
            words.append([])
        words[-1].append(k)
    text = ["\ufffd"] * len(seq)
    for word in words:
        twins, clear = {}, []
        for k in word:
            hits = seq[k][0]
            if not hits:
                continue
            text[k] = hits[0][1]
            close = {c for s, c in hits if s <= hits[0][0] + 0.012}
            family = next((f for f in (ROUND, BARS) if text[k] in f and len(close & f) > 1), None)
            if family:
                twins[k] = close & family
            else:
                clear.append(k)
        for k, close in twins.items():
            sides = [text[j] for j in (k - 1, k + 1) if j in clear]
            run = [text[j] for j in clear]
            figures, alpha = sum(c.isdigit() for c in sides), sum(c.isalpha() for c in sides)
            if figures == alpha:
                figures, alpha = sum(c.isdigit() for c in run), sum(c.isalpha() for c in run)
            digit = "0" if close & ROUND else "1"
            if digit in close and (figures > alpha or not alpha):
                text[k] = digit
                continue
            low = sum(c.islower() for c in run) >= sum(c.isupper() for c in run) and any(c.islower() for c in run)
            if any(c.islower() for c in run) and any(c.isupper() for c in run) and k != word[0]:
                low = True
            for want in (("o", "l", "O", "I") if low else ("O", "I", "o", "l")):
                if want in close:
                    text[k] = want
                    break
        _mend(seq, text, word)
    return text


def _line(signs: list, sets: list, known: int = 0) -> dict | None:
    """A row of signs as text. The first `known` sets have fitted other rows of the sheet well: a fair fit there is enough."""
    lows = np.array([q[:, 1].min() for q, _l, _r in signs])
    tops = np.array([q[:, 1].max() for q, _l, _r in signs])
    hts = tops - lows
    big = hts.max()
    if big < SMALLEST:
        return None
    main = hts >= 0.6 * big
    bases = {round(float(np.median(lows[main])), 2), round(float(np.percentile(lows[main], 75)), 2)}
    guesses = []
    for base in bases:
        H = float(np.median((tops - base)[main]))
        top = float((tops - base).max())
        for v in {round(H, 2), round(top, 2), round(H / 0.667, 2), round(top / 1.09, 2)}:
            if v >= SMALLEST and v <= TALLEST:
                guesses.append((base, v))
    probe = signs if len(signs) <= 8 else [signs[int(k)] for k in np.linspace(0, len(signs) - 1, 8)]
    best = None
    for turn, letters in enumerate(sets):
        for base, H in guesses:
            mean, _seq = _try(probe, base, H, letters)
            if best is None or mean * H < best[0] * best[2]:
                best = (mean, base, H, letters)
            if mean < 0.014:
                break
        if best is not None and best[0] < (0.032 if turn < known else 0.02):
            break
    if best is None or best[0] > 0.17:
        return None
    _mean, base, H, letters = best
    mean, seq = _try(signs, base, H, letters)
    good = sum(1 for _h, s in seq if s <= LIKELY)
    if good < 0.8 * len(seq) or mean > 0.095:
        return None
    spaces = _spaces(signs, seq, H, letters)
    text = _choose(seq, spaces)
    if sum(c.isalnum() for c in text) < max(1, 0.4 * len(text)):
        return None
    if len(text) == 1 and (mean > 0.02 or text[0] in "OoIlcxXvVTLUSs01|-"):
        return None
    if len(text) == 2 and mean > 0.05:
        return None
    if set(text) <= set("Il1|-_.,=:oO") and mean > 0.02:
        return None
    said = "".join((" " if spaces[k] else "") + text[k] for k in range(len(signs)))
    return {"text": said, "x0": signs[0][1], "x1": signs[-1][2], "y0": float(lows.min()), "y1": float(tops.max()), "base": base, "h": H, "error": mean, "sure": bool(mean <= SURE), "font": letters.name}


def spell(parts: list, sets: list) -> list:
    found, used, fits = [], set(), {}
    for turn in (0, 90, 270):
        c, s = {0: (1, 0), 90: (0, 1), 270: (0, -1)}[turn]
        Rm = np.array([[c, -s], [-s, -c]], float)
        live = [i for i in range(len(parts)) if i not in used]
        if not live:
            break
        turned = [parts[i] @ Rm.T for i in live]
        for g, box in _rows(turned):
            if len(g) > 400:
                continue
            got = _line(_signs(g, box, turned), sorted(sets, key=lambda s: -fits.get(s.name, 0)), sum(n >= 3 for n in fits.values()))
            if got is None:
                continue
            if got["sure"] and len(got["text"]) > 4:
                fits[got["font"]] = fits.get(got["font"], 0) + 1
            if got["sure"] and len(got["text"]) > 2:
                used.update(live[i] for i in g)
            corner = np.array([[got.pop("x0"), got.pop("y0")], [got.pop("x1"), got.pop("y1")]]) @ Rm
            lo, hi = corner.min(axis=0), corner.max(axis=0)
            got.pop("base")
            got.update(box=[round(float(lo[0]), 2), round(float(lo[1]), 2), round(float(hi[0]), 2), round(float(hi[1]), 2)], angle=turn, h=round(got["h"], 2), error=round(got["error"], 4))
            found.append(got)
    found.sort(key=lambda r: r["error"] - 0.004 * min(len(r["text"]), 12) - (0.01 if r["angle"] == 0 else 0.0))
    out: list = []
    for r in found:
        if not any(_overlap(r["box"], o["box"]) > 0.3 for o in out):
            out.append(r)
    out.sort(key=lambda r: (round(r["box"][1] / 3.0), r["box"][0]))
    return out


def read(path: str, page: int) -> list:
    key = (path, P._mtime(path), page)
    with _lock:
        hit = _cache.get(key)
        if hit is not None:
            _cache.move_to_end(key)
            return hit
    v = V.of(path, page)
    out = []
    for filled in (False, True):
        idx = []
        for i, p in enumerate(v.paths):
            if v.filled[i] != filled or len(p) < 2:
                continue
            span = p.max(axis=0) - p.min(axis=0)
            if span.max() <= 1.6 * TALLEST and span.min() <= TALLEST:
                idx.append(i)
        if not idx or len(idx) > MAX_PARTS:
            continue
        sets = letter_sets(filled)
        if not sets:
            continue
        flat = [np.vstack([v.paths[i], v.paths[i][:1]]) if v.closed[i] else v.paths[i] for i in idx]
        if filled:
            flat = _outlines(flat)
            if not flat or len(flat) > 6 * MAX_PARTS:
                continue
        flat = [_sample(p, 0.08) for p in flat]
        for r in spell(_parts(flat, 0.012 if filled else 0.09), sets):
            if not any(_overlap(r["box"], o["box"]) > 0.3 for o in out):
                out.append(r)
    out.sort(key=lambda r: (round(r["box"][1] / 3.0), r["box"][0]))
    with _lock:
        _cache[key] = out
        while len(_cache) > 1200:
            _cache.popitem(last=False)
    return out


def _overlap(a: list, b: list) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    return w * h / max(min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])), 1e-6)
