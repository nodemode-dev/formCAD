import math

import numpy as np

from app.views import geom2d, model

TWO_PI = geom2d.TWO_PI
MOST = 20000
KEEP = 16
_kept: dict = {}


class Lines:
    def __init__(self, tol: float, centre):
        self.tol, self.c, self.rows = tol, centre, {}

    def frame(self, rec):
        a, b = rec["a"], rec["b"]
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = math.hypot(dx, dy)
        if n <= self.tol:
            return None
        dx, dy = dx / n, dy / n
        turn = math.atan2(dy, dx)
        if turn < -1e-9 or turn >= math.pi - 1e-9:
            dx, dy = -dx, -dy
        off = (a[0] - self.c[0]) * dy - (a[1] - self.c[1]) * dx
        return dx, dy, off, n

    def key(self, fr) -> tuple:
        return round(math.atan2(fr[1], fr[0]) * 1000.0), round(fr[2] / (10.0 * self.tol))

    def add(self, rec) -> None:
        fr = self.frame(rec)
        if fr is not None:
            self.rows.setdefault(self.key(fr), []).append(rec)

    def free(self, rec) -> list:
        fr = self.frame(rec)
        if fr is None:
            return []
        a, b, n = rec["a"], rec["b"], fr[3]
        ux, uy = (b[0] - a[0]) / n, (b[1] - a[1]) / n
        k0, k1 = self.key(fr)
        cuts = []
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                for other in self.rows.get((k0 + i, k1 + j), ()):
                    ends = []
                    for p in (other["a"], other["b"]):
                        x, y = p[0] - a[0], p[1] - a[1]
                        ends.append((x * ux + y * uy, y * ux - x * uy))
                    (s0, d0), (s1, d1) = sorted(ends)
                    lo, hi = max(s0, 0.0), min(s1, n)
                    if hi - lo <= self.tol or s1 - s0 <= self.tol:
                        continue
                    slope = (d1 - d0) / (s1 - s0)
                    if abs(d0 + slope * (lo - s0)) <= self.tol and abs(d0 + slope * (hi - s0)) <= self.tol:
                        cuts.append((lo, hi))
        left = gaps(0.0, n, cuts, 5.0 * self.tol)
        if left == [(0.0, n)]:
            return [rec]
        return [{**rec, "a": [a[0] + ux * p, a[1] + uy * p], "b": [a[0] + ux * q, a[1] + uy * q]} for p, q in left]


class Rounds:
    def __init__(self, tol: float):
        self.tol, self.rows = tol, {}

    def numbers(self, rec) -> tuple:
        c = rec["c"]
        if rec["t"] != "ellipse":
            return c[0], c[1], rec["r"], 0.0, 1.0
        mx, my = rec["major"][0], rec["major"][1]
        if my < -self.tol or (abs(my) <= self.tol and mx < 0):
            mx, my = -mx, -my
        return c[0], c[1], mx, my, float(rec["ratio"])

    def part(self, rec) -> tuple:
        if rec["t"] == "circle":
            return 0.0, TWO_PI
        a0, a1 = float(rec["a0"]), float(rec["a1"])
        wide = geom2d.span(a0, a1)
        if rec["t"] == "ellipse":
            mx, my = rec["major"][0], rec["major"][1]
            if my < -self.tol or (abs(my) <= self.tol and mx < 0):
                a0 += math.pi
        return a0, wide

    def key(self, nums) -> tuple:
        return tuple(round(v / (10.0 * self.tol)) for v in nums[:3])

    def add(self, rec) -> None:
        nums = self.numbers(rec)
        self.rows.setdefault(self.key(nums), []).append((nums, self.part(rec)))

    def free(self, rec) -> list:
        nums, (a0, wide) = self.numbers(rec), self.part(rec)
        big = max(abs(nums[2]), abs(nums[3]), self.tol)
        k = self.key(nums)
        cuts = []
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                for h in (-1, 0, 1):
                    for other, (b0, w) in self.rows.get((k[0] + i, k[1] + j, k[2] + h), ()):
                        if any(abs(p - q) > self.tol for p, q in zip(other[:4], nums[:4])) or abs(other[4] - nums[4]) * big > self.tol:
                            continue
                        s = (b0 - a0) % TWO_PI
                        cuts.extend([(s, s + w), (s - TWO_PI, s + w - TWO_PI)])
        left = gaps(0.0, wide, cuts, 5.0 * self.tol / big)
        if left == [(0.0, wide)]:
            return [rec]
        start = float(rec.get("a0", 0.0)) if rec["t"] != "circle" else 0.0
        kind = "arc" if rec["t"] == "circle" else rec["t"]
        return [{**rec, "t": kind, "a0": start + p, "a1": start + q} for p, q in left]


class Free:
    def __init__(self, tol: float):
        self.tol, self.rows, self.box = tol, [], np.zeros((64, 4))

    def add(self, rec) -> None:
        pts = np.asarray(geom2d.sample(rec), dtype=np.float64).reshape(-1, 2)
        if len(pts) < 2:
            return
        if len(self.rows) == len(self.box):
            self.box = np.concatenate([self.box, np.zeros_like(self.box)])
        self.box[len(self.rows)] = [*(pts.min(axis=0) - self.tol), *(-pts.max(axis=0) - self.tol)]
        self.rows.append(pts)

    def free(self, rec) -> list:
        pts = np.asarray(geom2d.sample(rec), dtype=np.float64).reshape(-1, 2)
        if len(pts) < 2 or not self.rows:
            return [rec]
        reach = np.concatenate([pts.max(axis=0), -pts.min(axis=0)])
        under = np.zeros(len(pts), dtype=bool)
        for i in np.flatnonzero((self.box[:len(self.rows)] <= reach).all(axis=1)):
            other = self.rows[i]
            p, d = other[:-1], np.diff(other, axis=0)
            size = np.maximum((d * d).sum(axis=1), 1e-300)
            for at in range(0, len(pts), 256):
                q = pts[at:at + 256, None, :] - p[None, :, :]
                t = np.clip((q * d[None]).sum(axis=2) / size[None], 0.0, 1.0)
                under[at:at + 256] |= (np.hypot(*np.moveaxis(q - t[..., None] * d[None], 2, 0)).min(axis=1) <= self.tol)
        if not under.any():
            return [rec]
        out, i = [], 0
        while i < len(pts):
            if under[i]:
                i += 1
                continue
            j = i
            while j + 1 < len(pts) and not under[j + 1]:
                j += 1
            run = pts[max(i - 1, 0):min(j + 2, len(pts))]
            if len(run) > 2 or (len(run) == 2 and i == 0 and j == len(pts) - 1):
                out.append({**{k: v for k, v in rec.items() if k in ("s", "pid", "fpid")}, "t": "poly", "pts": run.tolist()})
            i = j + 1
        return out


def straight(rec: dict, tol: float) -> dict:
    if rec["t"] not in ("spline", "poly", "ellipse"):
        return rec
    pts = np.asarray(geom2d.sample(rec), dtype=np.float64).reshape(-1, 2)
    if len(pts) < 2:
        return rec
    away = pts - pts[0]
    far = pts[int(np.hypot(away[:, 0], away[:, 1]).argmax())]
    way = pts[int(np.hypot(*(pts - far).T).argmax())] - far
    n = float(np.hypot(*way))
    if n <= tol:
        return rec
    side = np.abs((pts[:, 0] - far[0]) * way[1] - (pts[:, 1] - far[1]) * way[0]) / n
    if float(side.max()) > tol:
        return rec
    return {**{k: v for k, v in rec.items() if k in ("s", "pid", "fpid")}, "t": "line", "a": far.tolist(), "b": (far + way).tolist()}


def gaps(lo: float, hi: float, cuts: list, least: float) -> list:
    if not cuts:
        return [(lo, hi)]
    out, at = [], lo
    for a, b in sorted(cuts):
        if a - at > least:
            out.append((at, min(a, hi)))
        at = max(at, b)
        if at >= hi:
            break
    if hi - at > least:
        out.append((at, hi))
    return out


def shown(classes: dict, show: dict) -> dict:
    key = (id(classes), tuple(cls for cls in model.CLASSES if model.class_enabled(show, cls)))
    got = _kept.get(key)
    if got is None or got[0] is not classes:
        got = _kept[key] = (classes, thinned(classes, show))
        while len(_kept) > KEEP:
            _kept.pop(next(iter(_kept)))
    return got[1]


def thinned(classes: dict, show: dict) -> dict:
    out ={cls: classes.get(cls) or [] for cls in model.CLASSES if model.class_enabled(show, cls)}
    hidden = [cls for cls in out if cls.endswith("_h") and out[cls]]
    seen = [cls for cls in out if cls.endswith("_v")]
    if not hidden or sum(len(v) for v in out.values()) > MOST:
        return out
    b = geom2d.bounds([r for recs in out.values() for r in recs])
    if not b:
        return out
    size = math.hypot(b[2] - b[0], b[3] - b[1])
    tol = max(1e-6, 2e-5 * size)
    lines, rounds, free = Lines(tol, ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0)), Rounds(tol), Free(25.0 * tol)
    home = {"line": lines, "arc": rounds, "circle": rounds, "ellipse": rounds}
    for cls in seen:
        for rec in out[cls]:
            rec = straight(rec, tol)
            home.get(rec["t"], free).add(rec)
    for cls in hidden:
        kept = []
        for rec in out[cls]:
            rec = straight(rec, tol)
            store = home.get(rec["t"], free)
            for piece in store.free(rec):
                kept.append(piece)
                home.get(piece["t"], free).add(piece)
        out[cls] = kept
    return out
