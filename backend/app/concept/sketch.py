import math

import numpy as np


def fit(points: list, tolerance: float = 0.0) -> dict:
    p = np.asarray([[float(v) for v in q[:2]] for q in points], float)
    if len(p) < 2:
        raise ValueError("A stroke has two points or more.")
    if len(p) > 20000:
        raise ValueError("A stroke has at most 20,000 points.")
    span = float(np.linalg.norm(p.max(axis=0) - p.min(axis=0))) or 1.0
    tol = tolerance if tolerance > 0 else max(0.02 * span, 1e-6)
    c = p.mean(axis=0)
    u, s, vt = np.linalg.svd(p - c)
    d = vt[0]
    line_err = float(np.abs((p - c) @ vt[1]).max())
    t = (p - c) @ d
    lo, hi = (c + d * t.min()).round(3).tolist(), (c + d * t.max()).round(3).tolist()
    line = {"type": "line", "start": lo if t[0] <= t[-1] else hi, "end": hi if t[0] <= t[-1] else lo, "error": round(line_err, 3)}
    if line_err <= tol or len(p) < 3:
        return line
    A = np.column_stack([p[:, 0], p[:, 1], np.ones(len(p))])
    b = -(p[:, 0] ** 2 + p[:, 1] ** 2)
    sol, *_ = np.linalg.lstsq(A, b, rcond=None)
    cx, cy = -sol[0] / 2.0, -sol[1] / 2.0
    r = math.sqrt(max(cx * cx + cy * cy - sol[2], 0.0))
    circ_err = float(np.abs(np.hypot(p[:, 0] - cx, p[:, 1] - cy) - r).max())
    if circ_err <= tol and r < 50 * span:
        ang = np.unwrap(np.arctan2(p[:, 1] - cy, p[:, 0] - cx))
        sweep = float(ang[-1] - ang[0])
        closed = math.dist(p[0], p[-1]) <= max(tol * 2, 0.08 * span) and abs(sweep) > 1.6 * math.pi
        if closed:
            return {"type": "circle", "center": [round(cx, 3), round(cy, 3)], "radius": round(r, 3), "error": round(circ_err, 3)}
        mid = ang[len(ang) // 2]
        return {"type": "arc", "center": [round(cx, 3), round(cy, 3)], "radius": round(r, 3), "start": p[0].round(3).tolist(), "end": p[-1].round(3).tolist(),
                "through": [round(cx + r * math.cos(mid), 3), round(cy + r * math.sin(mid), 3)], "error": round(circ_err, 3)}
    return {"type": "polyline", "points": _simplify(p, tol).round(3).tolist(), "error": round(tol, 3)}


def _simplify(p: np.ndarray, tol: float) -> np.ndarray:
    keep = np.zeros(len(p), bool)
    keep[0] = keep[-1] = True
    stack = [(0, len(p) - 1)]
    while stack:
        i, j = stack.pop()
        if j <= i + 1:
            continue
        a, b = p[i], p[j]
        ab = b - a
        L = np.linalg.norm(ab)
        seg = p[i + 1:j]
        dist = np.abs(ab[0] * (seg[:, 1] - a[1]) - ab[1] * (seg[:, 0] - a[0])) / L if L > 1e-12 else np.linalg.norm(seg - a, axis=1)
        k = int(np.argmax(dist))
        if dist[k] > tol:
            keep[i + 1 + k] = True
            stack += [(i, i + 1 + k), (i + 1 + k, j)]
    return p[keep]


def suggest(shape: dict, recent: list) -> list:
    out = []
    if shape["type"] == "polyline":
        pts = shape["points"]
        if len(pts) >= 4 and math.dist(pts[0], pts[-1]) < 0.05 * max(1.0, max(math.dist(pts[0], q) for q in pts)):
            out.append({"label": "Make a mass from this outline", "action": "mass", "outline": pts[:-1]})
    if shape["type"] == "circle":
        out.append({"label": "Make a round mass", "action": "mass", "outline": [[shape["center"][0] + shape["radius"] * math.cos(a), shape["center"][1] + shape["radius"] * math.sin(a)] for a in np.linspace(0, 2 * math.pi, 24, endpoint=False)]})
    lines = [r for r in recent if r.get("type") == "line"]
    if shape["type"] == "line" and lines:
        a = np.subtract(shape["end"], shape["start"])
        b = np.subtract(lines[-1]["end"], lines[-1]["start"])
        if np.linalg.norm(a) > 0 and np.linalg.norm(b) > 0 and abs(float(np.cross(a, b)) / np.linalg.norm(a) / np.linalg.norm(b)) < 0.05:
            off = np.subtract(shape["start"], lines[-1]["start"])
            out.append({"label": "Repeat at the same spacing", "action": "line", "start": (np.asarray(shape["start"]) + off).round(3).tolist(), "end": (np.asarray(shape["end"]) + off).round(3).tolist()})
    if shape["type"] == "line":
        d = np.subtract(shape["end"], shape["start"])
        n = np.array([-d[1], d[0]])
        out.append({"label": "Close into a square", "action": "mass", "outline": [shape["start"], shape["end"], (np.asarray(shape["end"]) + n).round(3).tolist(), (np.asarray(shape["start"]) + n).round(3).tolist()]})
    return out
