import numpy as np

from app.review import vectors as V


def _cross(a, b, c, d):
    r, s = b - a, d - c
    den = r[0] * s[1] - r[1] * s[0]
    if abs(den) < 1e-9 * (np.hypot(*r) * np.hypot(*s) + 1e-12):
        return None
    w = c - a
    t, u = (w[0] * s[1] - w[1] * s[0]) / den, (w[0] * r[1] - w[1] * r[0]) / den
    return a + r * t if -1e-3 <= t <= 1.001 and -1e-3 <= u <= 1.001 else None


def nearest(path: str, page: int, x: float, y: float, reach: float) -> dict | None:
    A, B, _own = V.of(path, page).segments()
    if not len(A):
        return None
    p = np.array([x, y], float)
    d = B - A
    t = np.clip(((p - A) * d).sum(axis=1) / np.maximum((d * d).sum(axis=1), 1e-12), 0.0, 1.0)
    foot = A + d * t[:, None]
    gap = np.hypot(*(foot - p).T)
    near = np.nonzero(gap <= reach)[0]
    if not len(near):
        return None
    ends = np.vstack([A[near], B[near]])
    long = np.hypot(*d[near].T) >= min(1.0, reach)
    ends = ends[np.concatenate([long, long])]
    best = None
    if len(ends):
        e = np.hypot(*(ends - p).T)
        k = int(np.argmin(e))
        if e[k] <= reach:
            best = (float(e[k]), "end", ends[k])
    close = near[np.argsort(gap[near])[:24]]
    for i, a in enumerate(close):
        for b in close[i + 1:]:
            c = _cross(A[a], B[a], A[b], B[b])
            if c is not None:
                g = float(np.hypot(*(c - p)))
                if g <= reach and (best is None or g < best[0] - 1e-6):
                    best = (g, "cross", c)
    if best is None:
        k = near[int(np.argmin(gap[near]))]
        best = (float(gap[k]), "on", foot[k])
    return {"at": [round(float(best[2][0]), 3), round(float(best[2][1]), 3)], "kind": best[1], "gap": round(best[0], 3)}
