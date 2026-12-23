import math

import numpy as np

from app.concept import sketch

EVEN = 160
CORNER = math.radians(32)
STRAIGHT = math.radians(7)
ROUND = 0.85 * 2 * math.pi


def even(p: np.ndarray, n: int) -> np.ndarray:
    keep = np.concatenate([[True], np.linalg.norm(np.diff(p, axis=0), axis=1) > 1e-12])
    p = p[keep]
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))])
    if len(p) < 2 or s[-1] <= 0:
        raise ValueError("A stroke needs some length.")
    t = np.linspace(0.0, s[-1], n)
    return np.column_stack([np.interp(t, s, p[:, 0]), np.interp(t, s, p[:, 1])])


def angle(a, b) -> float:
    return abs(math.atan2(a[0] * b[1] - a[1] * b[0], a[0] * b[0] + a[1] * b[1]))


def corners(p: np.ndarray, closed: bool) -> list:
    n = len(p)
    w = max(3, n // 22)
    at = np.zeros(n)
    for i in range(n):
        if closed:
            a, b = p[(i - w) % (n - 1)], p[(i + w) % (n - 1)]
        elif w <= i < n - w:
            a, b = p[i - w], p[i + w]
        else:
            continue
        at[i] = angle(p[i] - a, b - p[i])
    out = []
    for i in np.argsort(-at):
        if at[i] < CORNER:
            break
        gap = min((abs(i - j) if not closed else min(abs(i - j), n - 1 - abs(i - j)) for j in out), default=n)
        if gap > w * 1.5:
            out.append(int(i))
    return sorted(set(out))


def arc_of(p: np.ndarray, tol: float):
    got = sketch.fit(p.tolist(), tol)
    if got["type"] != "arc":
        return None
    a, b = p[0], p[-1]
    mid, c = np.asarray(got["through"], float), np.asarray(got["center"], float)
    turn = angle(a - c, mid - c) + angle(mid - c, b - c)
    return {"type": "arc", "a": a, "m": mid, "b": b} if turn < ROUND else None


def bend_lines(p: np.ndarray, rows: list, tol: float) -> list:
    out, i = [], 0
    while i < len(rows):
        best = None
        for j in range(len(rows), i + 2, -1):
            lens = [float(np.linalg.norm(r["b"] - r["a"])) for r in rows[i:j]]
            if max(lens) > 0.6 * sum(lens):
                continue
            arc = arc_of(p[rows[i]["i"]: rows[j - 1]["j"] + 1], tol)
            if arc:
                best = ({**arc, "i": rows[i]["i"], "j": rows[j - 1]["j"]}, j)
                break
        out.append(best[0] if best else rows[i])
        i = best[1] if best else i + 1
    return out


def drop_stubs(rows: list, span: float, closed: bool) -> list:
    out = list(rows)
    i = 0
    while len(out) > 3 and i < len(out):
        r, n = out[i], len(out)
        inner = closed or 0 < i < n - 1
        x, y = out[i - 1], out[(i + 1) % n]
        if inner and r["type"] == x["type"] == y["type"] == "line" and np.linalg.norm(r["b"] - r["a"]) < 0.13 * span and angle(x["b"] - x["a"], y["b"] - y["a"]) > CORNER:
            out.pop(i)
        else:
            i += 1
    return out


def pieces(p: np.ndarray, tol: float, at: int = 0, depth: int = 0) -> list:
    here = {"i": at, "j": at + len(p) - 1}
    a, b = p[0], p[-1]
    ab = b - a
    L = float(np.linalg.norm(ab))
    off = np.abs(ab[0] * (p[:, 1] - a[1]) - ab[1] * (p[:, 0] - a[0])) / L if L > 1e-12 else np.linalg.norm(p - a, axis=1)
    k = int(np.argmax(off))
    if off[k] <= tol or len(p) < 5:
        return [{"type": "line", "a": a, "b": b, **here}]
    arc = arc_of(p, tol * 1.2)
    if arc:
        return [{**arc, **here}]
    if depth > 6 or k < 2 or k > len(p) - 3:
        return [{"type": "line", "a": a, "b": b, **here}]
    return pieces(p[: k + 1], tol, at, depth + 1) + pieces(p[k:], tol, at + k, depth + 1)


def join_lines(rows: list) -> list:
    out = []
    for r in rows:
        if out and r["type"] == out[-1]["type"] == "line" and angle(out[-1]["b"] - out[-1]["a"], r["b"] - r["a"]) < STRAIGHT:
            out[-1] = {"type": "line", "a": out[-1]["a"], "b": r["b"]}
        else:
            out.append(r)
    return out


def straighten(rows: list) -> list:
    known = [np.array([1.0, 0.0]), np.array([0.0, 1.0])]
    out = []
    for r in rows:
        if r["type"] == "arc":
            out.append(r)
            continue
        d = r["b"] - r["a"]
        d = d / (np.linalg.norm(d) or 1.0)
        near = min(known, key=lambda k: min(angle(d, k), angle(d, -k)))
        if min(angle(d, near), angle(d, -near)) < STRAIGHT:
            d = near if float(d @ near) > 0 else -near
        else:
            known += [d, np.array([-d[1], d[0]])]
        out.append({"type": "line", "a": r["a"], "b": r["b"], "c": (r["a"] + r["b"]) / 2.0, "d": d})
    return out


def meet(x, y):
    p = x["b"]
    if x["type"] == "line" and y["type"] == "line":
        cr = x["d"][0] * y["d"][1] - x["d"][1] * y["d"][0]
        if abs(cr) > 0.17:
            w = y["c"] - x["c"]
            return x["c"] + x["d"] * ((w[0] * y["d"][1] - w[1] * y["d"][0]) / cr)
        return (x["b"] + y["a"]) / 2.0
    for r in (x, y):
        if r["type"] == "line":
            return r["c"] + r["d"] * float((p - r["c"]) @ r["d"])
    return p


def tidy(points: list, tolerance: float = 0.0) -> dict:
    raw = np.asarray([[float(v) for v in q[:2]] for q in points], float)
    if len(raw) < 2:
        raise ValueError("A stroke has two points or more.")
    if len(raw) > 20000:
        raise ValueError("A stroke has at most 20,000 points.")
    if not np.isfinite(raw).all():
        raise ValueError("A stroke has points that are not numbers.")
    p = even(raw, EVEN)
    span = float(np.linalg.norm(p.max(axis=0) - p.min(axis=0)))
    tol = tolerance if tolerance > 0 else 0.03 * span
    closed = math.dist(p[0], p[-1]) < 0.16 * span
    whole = sketch.fit(p.tolist(), 0.055 * span)
    if closed and whole["type"] == "circle":
        c = [float(v) for v in whole["center"]]
        return {"closed": True, "shapes": [{"type": "circle", "c": c, "r": float(whole["radius"])}], "at": c}
    if closed:
        p[-1] = p[0] = (p[0] + p[-1]) / 2.0
    cut = corners(p, closed)
    if closed and cut:
        first = cut[0]
        p = np.vstack([p[first:-1], p[: first + 1]])
        cut = [c - first for c in cut[1:]]
    marks = [0] + [c for c in cut if 2 < c < len(p) - 3] + [len(p) - 1]
    rows = []
    for i, j in zip(marks, marks[1:]):
        rows += bend_lines(p, pieces(p[i: j + 1], tol, i), tol * 1.3)
    rows = drop_stubs(join_lines(rows), span, closed)
    if closed and len(rows) > 3 and rows[0]["type"] == rows[-1]["type"] == "line" and angle(rows[-1]["b"] - rows[-1]["a"], rows[0]["b"] - rows[0]["a"]) < STRAIGHT:
        rows[0] = {"type": "line", "a": rows.pop()["a"], "b": rows[0]["b"]}
    rows = straighten(rows)
    n = len(rows)
    for i in range(n - 1 + (1 if closed and n > 1 else 0)):
        x, y = rows[i], rows[(i + 1) % n]
        x["b"] = y["a"] = meet(x, y)
    if not closed:
        for r, k in ((rows[0], "a"), (rows[-1], "b")):
            if r["type"] == "line":
                r[k] = r["c"] + r["d"] * float((r[k] - r["c"]) @ r["d"])
    keys = ("a", "m", "b")
    shapes = [{"type": r["type"], **{k: [round(float(v), 6) for v in r[k]] for k in keys if k in r}} for r in rows]
    return {"closed": closed and n > 1, "shapes": shapes, "at": [round(float(v), 6) for v in p[:-1].mean(axis=0)]}
