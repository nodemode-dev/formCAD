import math

import numpy as np

from app.site.tin import SiteError

_GX, _GW = np.polynomial.legendre.leggauss(20)


def _curvs(e: dict) -> tuple:
    if e["type"] == "line":
        return 0.0, 0.0
    s = 1.0 if e.get("turn") == "left" else -1.0
    if e["type"] == "arc":
        return s / e["radius"], s / e["radius"]
    return s * (0.0 if e["r_start"] is None else 1.0 / e["r_start"]), s * (0.0 if e["r_end"] is None else 1.0 / e["r_end"])


def _along(k0: float, k1: float, L: float, th: float, s) -> tuple:
    s = np.asarray(s, float)
    a = (k1 - k0) / L
    if abs(k0) < 1e-15 and abs(a) < 1e-24:
        return s * math.cos(th), s * math.sin(th), np.full(s.shape, th)
    if abs(a) < 1e-24:
        t = th + k0 * s
        return (np.sin(t) - math.sin(th)) / k0, (math.cos(th) - np.cos(t)) / k0, t
    u = 0.5 * s[..., None] * (_GX + 1.0)
    t = th + k0 * u + 0.5 * a * u * u
    return 0.5 * s * (np.cos(t) @ _GW), 0.5 * s * (np.sin(t) @ _GW), th + k0 * s + 0.5 * a * s * s


def poses(al: dict) -> list:
    x, y = al["start"]
    th = math.radians(90.0 - al["bearing"])
    sta = al["station"]
    out = []
    for e in al["elements"]:
        k0, k1 = _curvs(e)
        out.append((sta, x, y, th, k0, k1, e["length"]))
        dx, dy, t = _along(k0, k1, e["length"], th, np.array([e["length"]]))
        x, y, th, sta = x + float(dx[0]), y + float(dy[0]), float(t[0]), sta + e["length"]
    return out


def locate(al: dict, stas) -> dict:
    s = np.atleast_1d(np.asarray(stas, float))
    P = poses(al)
    starts = np.array([p[0] for p in P])
    idx = np.clip(np.searchsorted(starts, s, side="right") - 1, 0, len(P) - 1)
    x, y, th, k = (np.zeros(len(s)) for _ in range(4))
    for i in np.unique(idx):
        sel = idx == i
        s0, x0, y0, t0, k0, k1, L = P[i]
        d = s[sel] - s0
        inside = np.clip(d, 0.0, L)
        dx, dy, t = _along(k0, k1, L, t0, inside)
        over = d - inside
        x[sel], y[sel], th[sel] = x0 + dx + over * np.cos(t), y0 + dy + over * np.sin(t), t
        k[sel] = np.where(over == 0.0, k0 + (k1 - k0) * inside / L, 0.0)
    return {"sta": s, "x": x, "y": y, "th": th, "k": k}


def span(al: dict) -> tuple:
    return al["station"], al["station"] + sum(e["length"] for e in al["elements"])


def offset_points(al: dict, stas, off) -> np.ndarray:
    p = locate(al, stas)
    o = np.broadcast_to(np.asarray(off, float), p["x"].shape)
    return np.c_[p["x"] - np.sin(p["th"]) * o, p["y"] + np.cos(p["th"]) * o]


def key_stations(al: dict, step: float, extra=()) -> np.ndarray:
    from app.site import align as A

    lo, hi = span(al)
    keys = list(np.arange(math.ceil(lo / step) * step, hi, step)) + A.stations(al) + [p[0] for p in al.get("profile") or []] + list(extra)
    for c in A.curves(al):
        keys += [c["from"], c["to"]]
    k = np.unique(np.clip(np.asarray(keys, float), lo, hi))
    keep = np.ones(len(k), bool)
    hard = np.isin(k, np.asarray(list(extra) + [lo, hi], float))
    for i in range(1, len(k)):
        j = i - 1
        while j > 0 and not keep[j]:
            j -= 1
        if k[i] - k[j] < 1.0:
            keep[j if hard[i] and not hard[j] else i] = False
    return k[keep]


def project(al: dict, pts, limit: float | None = None) -> tuple:
    from scipy.spatial import cKDTree

    q = np.asarray(pts, float).reshape(-1, np.asarray(pts, float).shape[-1])[:, :2]
    lo, hi = span(al)
    n = int(min(max((hi - lo) / 1000.0, 8), 60000))
    s = np.linspace(lo, hi, n + 1)
    p = locate(al, s)
    d, i = cKDTree(np.c_[p["x"], p["y"]]).query(q)
    sta = s[i].copy()
    for _ in range(6):
        c = locate(al, sta)
        tx, ty = np.cos(c["th"]), np.sin(c["th"])
        wx, wy = q[:, 0] - c["x"], q[:, 1] - c["y"]
        along = wx * tx + wy * ty
        off = -wx * ty + wy * tx
        sta = np.clip(sta + along / np.maximum(1.0 - c["k"] * off, 0.2), lo, hi)
    c = locate(al, sta)
    wx, wy = q[:, 0] - c["x"], q[:, 1] - c["y"]
    along = wx * np.cos(c["th"]) + wy * np.sin(c["th"])
    off = -wx * np.sin(c["th"]) + wy * np.cos(c["th"])
    off = np.where(np.abs(along) > 1.0, np.nan, off)
    if limit is not None:
        off = np.where(np.abs(off) > limit, np.nan, off)
    return sta, off


def _spiral_end(R: float, Ls: float) -> tuple:
    dx, dy, t = _along(0.0, 1.0 / R, Ls, 0.0, np.array([Ls]))
    return float(dx[0]), float(dy[0]), float(t[0])


def from_corners(raw: list) -> dict:
    C = []
    for c in raw:
        if isinstance(c, dict):
            C.append({"x": float(c["x"]), "y": float(c["y"]), "radius": float(c.get("radius") or 0.0), "spiral": float(c.get("spiral") or 0.0)})
        else:
            C.append({"x": float(c[0]), "y": float(c[1]), "radius": float(c[2]) if len(c) > 2 else 0.0, "spiral": float(c[3]) if len(c) > 3 else 0.0})
    if len(C) < 2:
        raise SiteError("An alignment has two corners or more.")
    P = np.array([[c["x"], c["y"]] for c in C])
    D = np.diff(P, axis=0)
    L = np.hypot(D[:, 0], D[:, 1])
    if L.min() < 1.0:
        raise SiteError("Two corners of the alignment lie on the same place.")
    th = np.arctan2(D[:, 1], D[:, 0])
    used = np.zeros(len(L))
    curves = []
    for i in range(1, len(C) - 1):
        turn = math.remainder(th[i] - th[i - 1], 2 * math.pi)
        R, Ls = C[i]["radius"], C[i]["spiral"]
        if R <= 0 or abs(turn) < 1e-9:
            curves.append(None)
            continue
        a = abs(turn)
        if a > math.radians(179.0):
            raise SiteError("Corner %d turns straight back; move it." % (i + 1))
        qs = Ls / (2.0 * R)
        if 2 * qs > a + 1e-12:
            raise SiteError("The spirals at corner %d are too long for its turn of %.1f degrees; use at most %.1f m." % (i + 1, math.degrees(a), a * R / 1000.0))
        xs, ys, _ = _spiral_end(R, Ls) if Ls > 0 else (0.0, 0.0, 0.0)
        p, k = ys - R * (1 - math.cos(qs)), xs - R * math.sin(qs)
        T = (R + p) * math.tan(a / 2.0) + k
        used[i - 1] += T
        used[i] += T
        curves.append({"R": R, "Ls": Ls, "arc": R * (a - 2 * qs), "turn": "left" if turn > 0 else "right", "T": T})
    for i in range(len(L)):
        if used[i] > L[i] + 0.5:
            j = i + 1 if i + 1 < len(C) - 1 and curves[i] else i
            raise SiteError("The curve at corner %d does not fit: it needs %.1f m of the %.1f m to the next corner. Use a smaller radius." % (j + 1, used[i] / 1000.0, L[i] / 1000.0))
    els = []
    for i in range(len(L)):
        run = float(L[i] - used[i])
        if run >= 1.0:
            els.append({"type": "line", "length": run})
        c = curves[i] if i < len(curves) else None
        if c:
            if c["Ls"] > 0:
                els.append({"type": "spiral", "length": c["Ls"], "turn": c["turn"], "r_start": None, "r_end": c["R"]})
            if c["arc"] >= 1.0:
                els.append({"type": "arc", "length": c["arc"], "turn": c["turn"], "radius": c["R"]})
            if c["Ls"] > 0:
                els.append({"type": "spiral", "length": c["Ls"], "turn": c["turn"], "r_start": c["R"], "r_end": None})
        elif i < len(L) - 1 and abs(math.remainder(th[i + 1] - th[i], 2 * math.pi)) > 1e-6:
            raise SiteError("Corner %d needs a curve radius; an alignment has no sharp corners." % (i + 2))
    return {"corners": C, "start": P[0].tolist(), "bearing": (90.0 - math.degrees(th[0])) % 360.0, "elements": els}


def to_corners(al: dict) -> list | None:
    if al.get("corners"):
        return [dict(c) for c in al["corners"]]
    E, S = al["elements"], poses(al)
    if E[0]["type"] != "line" or E[-1]["type"] != "line":
        return None
    out = [{"x": S[0][1], "y": S[0][2], "radius": 0.0, "spiral": 0.0}]
    i = 1
    while i < len(E):
        j = i
        while j < len(E) and E[j]["type"] != "line":
            j += 1
        g = E[i:j]
        kinds = [e["type"] for e in g]
        if kinds == ["arc"]:
            R, Ls = g[0]["radius"], 0.0
        elif kinds == ["spiral", "arc", "spiral"] and g[0]["r_start"] is None and g[2]["r_end"] is None and abs(g[0]["length"] - g[2]["length"]) < 1.0:
            R, Ls = g[1]["radius"], g[0]["length"]
        else:
            return None
        if j >= len(E) or len({e["turn"] for e in g}) != 1:
            return None
        _, x0, y0, t0, *_ = S[i]
        _, x1, y1, t1, *_ = S[j]
        d = math.cos(t0) * math.sin(t1) - math.sin(t0) * math.cos(t1)
        if abs(d) < 1e-9:
            return None
        u = ((x1 - x0) * math.sin(t1) - (y1 - y0) * math.cos(t1)) / d
        if u <= 0:
            return None
        out.append({"x": x0 + u * math.cos(t0), "y": y0 + u * math.sin(t0), "radius": R, "spiral": Ls})
        i = j + 1
    e = locate(al, [span(al)[1]])
    out.append({"x": float(e["x"][0]), "y": float(e["y"][0]), "radius": 0.0, "spiral": 0.0})
    return out


def bearing_text(dx: float, dy: float, style: str = "quadrant") -> str:
    az = math.degrees(math.atan2(dx, dy)) % 360.0

    def dms(a):
        s = round(a * 3600.0) % 1296000
        return "%d°%02d'%02d\"" % (s // 3600, s // 60 % 60, s % 60)

    if style == "azimuth":
        return dms(az)
    ns = "N" if az <= 90 or az >= 270 else "S"
    ew = "E" if az <= 180 else "W"
    return "%s %s %s" % (ns, dms(az if az <= 90 else abs(180 - az) if az <= 270 else 360 - az), ew)
