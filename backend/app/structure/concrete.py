import math
import re

import numpy as np

CODES = {"EN": "EN 1992-1-1", "US": "ACI 318-19"}
EN_CLASSES = ["C20/25", "C25/30", "C30/37", "C35/45", "C40/50", "C45/55", "C50/60"]
US_FC = [20, 25, 28, 30, 35, 40, 45, 50]
EN_STEEL = {"B500A": 500.0, "B500B": 500.0, "B500C": 500.0}
US_STEEL = {"Grade 40": 280.0, "Grade 60": 420.0}
ES = 200000.0
PSI2 = {"dead": 1.0, "live": 0.3, "snow": 0.0, "wind": 0.0, "other": 0.0}

OPTIONS = [
    {"key": "class", "label": "Concrete class", "unit": "", "kind": "choice", "choices": EN_CLASSES, "default": "C30/37", "family": "EN"},
    {"key": "fc", "label": "Concrete strength f'c", "unit": "MPa", "kind": "choice", "choices": US_FC, "default": 28, "family": "US"},
    {"key": "steel", "label": "Reinforcement grade", "unit": "", "kind": "choice", "choices": list(EN_STEEL), "default": "B500B", "family": "EN"},
    {"key": "steel", "label": "Reinforcement grade", "unit": "", "kind": "choice", "choices": list(US_STEEL), "default": "Grade 60", "family": "US"},
    {"key": "cover", "label": "Cover to the links", "unit": "mm", "kind": "number", "min": 10, "max": 100, "default": 30, "family": "EN"},
    {"key": "cover", "label": "Cover to the ties", "unit": "mm", "kind": "number", "min": 10, "max": 100, "default": 40, "family": "US"},
    {"key": "aggregate", "label": "Largest aggregate size", "unit": "mm", "kind": "number", "min": 5, "max": 40, "default": 20},
    {"key": "bar", "label": "Main bar diameter", "unit": "mm", "kind": "number", "min": 6, "max": 40, "default": 20},
    {"key": "link", "label": "Link diameter", "unit": "mm", "kind": "number", "min": 6, "max": 16, "default": 8, "family": "EN"},
    {"key": "link", "label": "Tie or stirrup diameter", "unit": "mm", "kind": "number", "min": 6, "max": 16, "default": 10, "family": "US"},
    {"key": "legs", "label": "Link legs", "unit": "", "kind": "number", "min": 2, "max": 8, "default": 2},
    {"key": "link_spacing", "label": "Link spacing (0 designs it)", "unit": "mm", "kind": "number", "min": 0, "max": 600, "default": 0},
    {"key": "bars_bottom", "label": "Bottom bars in beams (0 designs them)", "unit": "", "kind": "number", "min": 0, "max": 20, "default": 0},
    {"key": "bars_top", "label": "Top bars in beams (0 designs them)", "unit": "", "kind": "number", "min": 0, "max": 20, "default": 0},
    {"key": "bars", "label": "Bars in columns (0 designs them)", "unit": "", "kind": "number", "min": 0, "max": 60, "default": 0},
    {"key": "ky", "label": "Effective length factor about y", "unit": "", "kind": "number", "min": 0.3, "max": 5, "default": 1.0},
    {"key": "kz", "label": "Effective length factor about z", "unit": "", "kind": "number", "min": 0.3, "max": 5, "default": 1.0},
    {"key": "braced", "label": "Column braced against sway", "unit": "", "kind": "choice", "choices": ["yes", "no"], "choice_ids": ["yes", "no"], "default": "yes"},
    {"key": "creep", "label": "Creep coefficient", "unit": "", "kind": "number", "min": 0, "max": 5, "default": 2.0, "family": "EN"},
    {"key": "sustained", "label": "Sustained share of the load", "unit": "", "kind": "number", "min": 0, "max": 1, "default": 0.6},
    {"key": "w_max", "label": "Crack width limit", "unit": "mm", "kind": "number", "min": 0.1, "max": 0.5, "default": 0.3, "family": "EN"},
    {"key": "ties", "label": "Column confinement", "unit": "", "kind": "choice", "choices": ["tied", "spiral"], "choice_ids": ["tied", "spiral"], "default": "tied", "family": "US"},
]


def options(family: str) -> list:
    return [{k: v for k, v in o.items() if k != "family"} for o in OPTIONS if o.get("family") in (None, family)]


def validate(key: str, value, family: str):
    o = next((o for o in OPTIONS if o["key"] == key and o.get("family") in (None, family)), None)
    if o is None:
        raise ValueError("%s is not a concrete design setting." % key)
    if o["kind"] == "choice":
        for c in o["choices"]:
            if str(c) == str(value):
                return c
        raise ValueError("%s is one of %s." % (o["label"], ", ".join(str(c) for c in o["choices"])))
    v = float(value)
    if not o["min"] <= v <= o["max"]:
        raise ValueError("%s is %g to %g%s." % (o["label"], o["min"], o["max"], (" " + o["unit"]) if o["unit"] else ""))
    return v


def _opt(opts: dict, key: str, family: str):
    o = next(o for o in OPTIONS if o["key"] == key and o.get("family") in (None, family))
    v = opts.get(key)
    if v is None or v == "":
        return o["default"]
    try:
        return validate(key, v, family)
    except (ValueError, TypeError):
        return o["default"]


def material(opts: dict, family: str, e: dict = None) -> dict:
    if family == "US":
        fc = float(_opt(opts, "fc", family))
        sname = _opt(opts, "steel", family)
        fy = US_STEEL[sname]
        b1 = 0.85 if fc <= 28 else max(0.65, 0.85 - 0.05 * (fc - 28) / 7.0)
        return {"family": "US", "fc": fc, "fck": fc, "kc": 0.85 * fc, "lam": b1, "ecu": 0.003, "fy": fy, "fyd": fy, "fyk": fy, "fyt": min(fy, 420.0),
                "Ec": 4700.0 * math.sqrt(fc), "fctm": 0.62 * math.sqrt(fc), "name": "f'c %g MPa" % fc, "steel": sname, "ties": _opt(opts, "ties", family)}
    cls = opts.get("class")
    if not cls:
        e = e or {}
        m = re.search(r"C(\d{2})/(\d{2})", "%s %s %s" % (opts.get("material_name") or "", e.get("grade") or "", e.get("material") or ""), re.I)
        if m and "C%s/%s" % m.groups() in EN_CLASSES:
            cls = "C%s/%s" % m.groups()
    cls = _opt({"class": cls}, "class", family)
    fck = float(cls[1:].split("/")[0])
    sname = _opt(opts, "steel", family)
    fyk = EN_STEEL[sname]
    return {"family": "EN", "fck": fck, "fcd": fck / 1.5, "kc": fck / 1.5, "lam": 0.8, "ecu": 0.0035, "ec2": 0.002, "fyk": fyk, "fyd": fyk / 1.15,
            "fctm": 0.30 * fck ** (2.0 / 3.0), "Ec": 22000.0 * ((fck + 8.0) / 10.0) ** 0.3, "name": cls, "steel": sname}


def _phi(et, mat):
    ety = mat["fy"] / ES
    lo, span = (0.75, 0.15) if mat.get("ties") == "spiral" else (0.65, 0.25)
    return np.clip(lo + span * (et - ety) / 0.003, lo, 0.9)


def _clip(V: np.ndarray, u: np.ndarray, thr: np.ndarray) -> tuple:
    P, Q = V, np.roll(V, -1, axis=0)
    a, b = u @ P.T, u @ Q.T
    T = thr[:, None]
    inA, inB = a >= T, b >= T
    den = b - a
    den = np.where(np.abs(den) < 1e-12, 1e-12, den)
    lam = np.clip((T - a) / den, 0.0, 1.0)
    X = P[None] + lam[..., None] * (Q - P)[None]
    p1 = np.where(inA[..., None], P[None], X)
    p2 = np.where(inB[..., None], Q[None], X)
    cr = (p1[..., 0] * p2[..., 1] - p2[..., 0] * p1[..., 1]) * (inA | inB)
    A = cr.sum(1) / 2.0
    Sy = ((p1[..., 0] + p2[..., 0]) * cr).sum(1) / 6.0
    Sz = ((p1[..., 1] + p2[..., 1]) * cr).sum(1) / 6.0
    ex = (X * (inA & ~inB)[..., None]).sum(1)
    en = (X * (~inA & inB)[..., None]).sum(1)
    c2 = ex[:, 0] * en[:, 1] - en[:, 0] * ex[:, 1]
    return A + c2 / 2.0, Sy + (ex[:, 0] + en[:, 0]) * c2 / 6.0, Sz + (ex[:, 1] + en[:, 1]) * c2 / 6.0


def _ngon(r: float, n: int = 96) -> np.ndarray:
    R = r * math.sqrt(math.pi / (n * math.sin(2 * math.pi / n) / 2.0))
    t = np.linspace(0, 2 * math.pi, n, endpoint=False)
    return np.c_[R * np.cos(t), R * np.sin(t)]


def _box(w: float, d: float) -> np.ndarray:
    return np.array([[-w / 2, -d / 2], [w / 2, -d / 2], [w / 2, d / 2], [-w / 2, d / 2]], float)


def net_area(kind: str, w: float, d: float, t: float = 0.0) -> float:
    if kind == "circle":
        return math.pi * (w * w - (max(w - 2 * t, 0.0) ** 2 if t else 0.0)) / 4.0
    return w * d - ((w - 2 * t) * (d - 2 * t) if t else 0.0)


class Section:
    def __init__(self, kind: str, w: float, d: float, bars, areas, mat: dict, t: float = 0.0):
        self.kind, self.w, self.d, self.mat = kind, float(w), float(d), mat
        self.t = float(t or 0.0)
        self.H = None
        if kind == "circle":
            self.V = _ngon(w / 2.0)
            self.A = net_area(kind, w, w, self.t)
            wi = w - 2 * self.t if self.t else 0.0
            self.Iy = self.Iz = math.pi * (w ** 4 - wi ** 4) / 64.0
            if self.t:
                self.H = _ngon(wi / 2.0)
            self.d = self.w
        else:
            self.V = _box(w, d)
            self.A = net_area(kind, w, d, self.t)
            self.Iy, self.Iz = w * d ** 3 / 12.0, d * w ** 3 / 12.0
            if self.t:
                wi, di = w - 2 * self.t, d - 2 * self.t
                self.Iy -= wi * di ** 3 / 12.0
                self.Iz -= di * wi ** 3 / 12.0
                self.H = _box(wi, di)
        self.B = np.asarray(bars, float).reshape(-1, 2)
        self.Ab = np.asarray(areas, float).reshape(-1)
        self.As = float(self.Ab.sum())
        m = mat
        if m["family"] == "US":
            self.P0 = m["kc"] * (self.A - self.As) + m["fy"] * self.As
            self.Nmax = (0.85 if m.get("ties") == "spiral" else 0.80) * (0.75 if m.get("ties") == "spiral" else 0.65) * self.P0
            self.Nmin = -0.9 * m["fy"] * self.As
        else:
            self.Nmax = float(self.forces(np.array([math.pi / 2]), np.array([1e7 * self.d]))[0][0])
            self.Nmin = -m["fyd"] * self.As

    def forces(self, th: np.ndarray, x: np.ndarray) -> tuple:
        m = self.mat
        u = np.c_[np.cos(th), np.sin(th)]
        s = u @ self.V.T
        smax, smin = s.max(1), s.min(1)
        D = smax - smin
        a = np.minimum(m["lam"] * x, D)
        Ac, Sy, Sz = _clip(self.V, u, smax - a)
        if self.H is not None:
            a2, s2, z2 = _clip(self.H, u, smax - a)
            Ac, Sy, Sz = Ac - a2, Sy - s2, Sz - z2
        kc = m["kc"]
        N, My, Mz = kc * Ac, kc * Sz, kc * Sy
        et = np.zeros(len(th))
        if len(self.Ab):
            t = smax[:, None] - u @ self.B.T
            X = x[:, None]
            if m["family"] == "EN":
                piv = (1.0 - m["ec2"] / m["ecu"]) * D[:, None]
                eps = np.where(X <= D[:, None], m["ecu"] * (X - t) / X, m["ec2"] * (X - t) / np.maximum(X - piv, 1e-9))
            else:
                eps = m["ecu"] * (X - t) / X
            sig = np.clip(ES * eps, -m["fyd"], m["fyd"]) - np.where(t <= a[:, None], kc, 0.0)
            F = sig * self.Ab
            N = N + F.sum(1)
            My = My + (F * self.B[:, 1]).sum(1)
            Mz = Mz + (F * self.B[:, 0]).sum(1)
            et = -eps.min(1)
        return N, My, Mz, et

    def design(self, th, x) -> tuple:
        N, My, Mz, et = self.forces(th, x)
        if self.mat["family"] == "US":
            p = _phi(et, self.mat)
            return N * p, My * p, Mz * p, et, p
        return N, My, Mz, et, np.ones_like(N)

    def solve_x(self, th: np.ndarray, N: float) -> np.ndarray:
        D = self.d if self.kind == "circle" else max(self.w, self.d)
        lo = np.full(len(th), math.log(1e-4 * D))
        hi = np.full(len(th), math.log(1e5 * D))
        for _ in range(48):
            mid = (lo + hi) / 2.0
            n = self.design(th, np.exp(mid))[0]
            up = n < N
            lo = np.where(up, mid, lo)
            hi = np.where(up, hi, mid)
        return np.exp((lo + hi) / 2.0)

    def contour(self, N: float, n: int = 36) -> np.ndarray:
        th = np.linspace(0, 2 * math.pi, n, endpoint=False)
        x = self.solve_x(th, N)
        _, My, Mz, _, _ = self.design(th, x)
        return np.c_[My, Mz]

    def ratio(self, N: float, My: float, Mz: float) -> tuple:
        if N > self.Nmax:
            return N / self.Nmax, 0.0
        if N < self.Nmin:
            return (N / self.Nmin if self.Nmin < 0 else float("inf")), 0.0
        nr = N / self.Nmax if N > 0 else (N / self.Nmin if self.Nmin < 0 else 0.0)
        M = math.hypot(My, Mz)
        if M < 1e-6:
            return nr, 0.0
        P = self.contour(N)
        ang = np.arctan2(P[:, 1], P[:, 0])
        P = P[np.argsort(ang)]
        P2 = np.roll(P, -1, axis=0)
        r = np.array([My, Mz]) / M
        best = None
        for p, q in zip(P, P2):
            e = q - p
            det = r[0] * (-e[1]) - r[1] * (-e[0])
            if abs(det) < 1e-12:
                continue
            lam = (p[0] * (-e[1]) - p[1] * (-e[0])) / det
            t = (r[0] * p[1] - r[1] * p[0]) / det
            if lam > 0 and -1e-9 <= t <= 1 + 1e-9:
                best = lam if best is None else min(best, lam)
        if not best:
            return float("inf"), 0.0
        return max(M / best, nr), best

    def summary(self, axis: str = "y") -> dict:
        th = np.array([math.pi / 2 if axis == "y" else 0.0])
        k = 1 if axis == "y" else 0
        h = self.d if axis == "y" else self.w
        m = self.mat
        if len(self.Ab):
            dt = float(h / 2 - self.B[:, k].min())
        else:
            dt = 0.9 * h
        ey = m["fyd"] / ES
        xb = dt * m["ecu"] / (m["ecu"] + ey)
        Nb, Myb, Mzb, _, _ = self.design(th, np.array([xb]))
        x0 = self.solve_x(th, 0.0)
        _, My0, Mz0, _, _ = self.design(th, x0)
        curve = []
        for xx in np.geomspace(0.02 * h, 20 * h, 14):
            n, my, mz, _, _ = self.design(th, np.array([xx]))
            curve.append([round(float(min(n[0], self.Nmax)) / 1e3, 1), round(float(my[0] if k else mz[0]) / 1e6, 1)])
        return {"N_max_kN": round(self.Nmax / 1e3, 1), "N_min_kN": round(self.Nmin / 1e3, 1), "balanced": {"x_mm": round(xb, 1), "N_kN": round(float(Nb[0]) / 1e3, 1), "M_kNm": round(float(Myb[0] if k else Mzb[0]) / 1e6, 1)},
                "M0_kNm": round(float(My0[0] if k else Mz0[0]) / 1e6, 1), "curve": curve}


def bar_area(d: float) -> float:
    return math.pi * d * d / 4.0


def rect_layout(w: float, d: float, n: int, c: float) -> np.ndarray:
    n = max(4, n + n % 2)
    bx, bz = w - 2 * c, d - 2 * c
    if bx <= 0 or bz <= 0:
        raise ValueError("The cover and bars do not fit in the section.")
    best = None
    for nw in range(2, n // 2 + 1):
        nd = (n + 4) // 2 - nw
        if nd < 2:
            continue
        score = abs(bx / (nw - 1) - bz / (nd - 1))
        if best is None or score < best[0]:
            best = (score, nw, nd)
    _, nw, nd = best
    pts = [(y, z) for z in (-bz / 2, bz / 2) for y in np.linspace(-bx / 2, bx / 2, nw)]
    pts += [(y, z) for y in (-bx / 2, bx / 2) for z in np.linspace(-bz / 2, bz / 2, nd)[1:-1]]
    return np.asarray(pts, float)


def circle_layout(D: float, n: int, c: float) -> np.ndarray:
    R = D / 2.0 - c
    if R <= 0:
        raise ValueError("The cover and bars do not fit in the section.")
    t = 2 * math.pi * np.arange(n) / n
    return np.c_[R * np.cos(t), R * np.sin(t)]


def layer_counts(n: int, clear_w: float, bar: float, smin: float) -> list:
    if n <= 0:
        return []
    nmax = 1 if clear_w < 2 * bar + smin else int(math.floor((clear_w - bar) / (bar + smin) + 1e-9)) + 1
    nl = -(-n // nmax)
    return [nmax] * (nl - 1) + [n - nmax * (nl - 1)]


def layer_offset(counts: list, c: float, pitch: float) -> float:
    n = sum(counts)
    return sum(k * (c + i * pitch) for i, k in enumerate(counts)) / n if n else c


def beam_layout(w: float, h: float, nb: int, nt: int, c: float, lb: list = None, lt: list = None, pitch: float = 0.0) -> np.ndarray:
    pts = []
    for n, lay, z0, sg in ((nb, lb, -h / 2 + c, 1.0), (nt, lt, h / 2 - c, -1.0)):
        lay = lay or ([n] if n > 0 else [])
        k0 = lay[0] if lay else 0
        ys = np.array([0.0]) if k0 == 1 else np.linspace(-(w / 2 - c), w / 2 - c, k0)
        for i, k in enumerate(lay):
            z = z0 + sg * i * pitch
            if k == k0:
                pts += [(y, z) for y in ys]
            elif k == 1:
                pts.append((float(ys[k0 // 2]) if k0 % 2 else 0.0, z))
            else:
                pts += [(float(ys[j]), z) for j in np.round(np.linspace(0, k0 - 1, k)).astype(int)]
    return np.asarray(pts, float).reshape(-1, 2)


def flexure(M: float, b: float, d: float, d2: float, mat: dict, tf: float = 0.0, bw: float = 0.0) -> dict:
    if M <= 0:
        return {"As1": 0.0, "As2": 0.0, "x": 0.0}
    kc, lam = mat["kc"], mat["lam"]
    if mat["family"] == "US":
        Mn, fy, xlim = M / 0.9, mat["fy"], 0.375 * d
    else:
        Mn, fy, xlim = M, mat["fyd"], 0.45 * d
    fl = tf > 0 and 0 < bw < b
    Cf, Mf = (kc * (b - bw) * tf, kc * (b - bw) * tf * (d - tf / 2.0)) if fl else (0.0, 0.0)

    def comp(a):
        if not fl or a <= tf:
            return kc * b * a, kc * b * a * (d - a / 2.0)
        return Cf + kc * bw * a, Mf + kc * bw * a * (d - a / 2.0)

    alim = lam * xlim
    Clim, Mlim = comp(alim)
    if Mn <= Mlim:
        a = d - math.sqrt(max(d * d - 2.0 * Mn / (kc * b), 0.0))
        if fl and a > tf:
            a = d - math.sqrt(max(d * d - 2.0 * (Mn - Mf) / (kc * bw), 0.0))
        return {"As1": comp(a)[0] / fy, "As2": 0.0, "x": a / lam}
    fsc = min(fy, ES * mat["ecu"] * (xlim - d2) / xlim)
    if fsc - kc <= 0 or d <= d2:
        return {"As1": float("inf"), "As2": float("inf"), "x": xlim}
    As2 = (Mn - Mlim) / ((fsc - kc) * (d - d2))
    return {"As1": (Clim + As2 * (fsc - kc)) / fy, "As2": As2, "x": xlim}


def as_min_beam(b: float, d: float, mat: dict, bt: float = 0.0) -> float:
    if mat["family"] == "US":
        return max(0.25 * math.sqrt(mat["fc"]), 1.4) / mat["fy"] * b * d
    return max(0.26 * mat["fctm"] / mat["fyk"], 0.0013) * (bt or b) * d


def _torsion_geom(kind: str, b: float, h: float, cl: float, t: float = 0.0) -> dict:
    if kind == "circle":
        A, u = math.pi * b * b / 4.0, math.pi * b
        tef = min(max(A / u, 2 * cl), b / 2.0, t or b)
        return {"A": A, "u": u, "tef": tef, "Ak": math.pi * (b - tef) ** 2 / 4.0, "uk": math.pi * (b - tef)}
    A, u = b * h, 2 * (b + h)
    tef = min(max(A / u, 2 * cl), min(b, h) / 2.0, t or b)
    return {"A": A, "u": u, "tef": tef, "Ak": (b - tef) * (h - tef), "uk": 2 * (b - tef + h - tef)}


def shear_en(V: float, T: float, b: float, h: float, d: float, Nc: float, Asl: float, mat: dict, kind: str, cl: float, bw: float = 0.0, t: float = 0.0) -> dict:
    fck, fcd, fywd = mat["fck"], mat["fcd"], mat["fyd"]
    A = net_area(kind, b, h, t)
    tg = _torsion_geom(kind, b, h, cl, t)
    b0, b = b, bw or b
    k = min(2.0, 1.0 + math.sqrt(200.0 / d))
    rho = min(0.02, Asl / (b * d))
    scp = min(Nc / A, 0.2 * fcd)
    VRdc = max(0.0, (max(0.12 * k * (100 * rho * fck) ** (1 / 3.0), 0.035 * k ** 1.5 * math.sqrt(fck)) + 0.15 * scp) * b * d)
    z = 0.9 * d
    nu = 0.6 * (1 - fck / 250.0)
    V45 = b * z * nu * fcd / 2.0
    T45 = nu * fcd * tg["Ak"] * tg["tef"]
    TRdc = 2 * tg["Ak"] * tg["tef"] * 0.7 * mat["fctm"] / 1.5
    needT = T > 1e-3 * T45 and (T / TRdc + V / max(VRdc, 1e-9) > 1.0)
    needV = V > VRdc or needT
    r45 = V / V45 + (T / T45 if needT else 0.0)
    cot = 2.5 if r45 <= 0.0 else (min(2.5, max(1.0, 1 / r45 + math.sqrt(max(1 / r45 ** 2 - 1, 0.0)))) if r45 <= 1 else 1.0)
    crush = r45 * (1 + cot * cot) / (2 * cot)
    av = V / (z * fywd * cot) if needV else 0.0
    at = T / (2 * tg["Ak"] * fywd * cot) if needT else 0.0
    asl = T * tg["uk"] * cot / (2 * tg["Ak"] * fywd) if needT else 0.0
    amin = 0.08 * math.sqrt(fck) / mat["fyk"] * b
    req = max(av + 2 * at, amin)
    smax = 0.75 * d
    if needT:
        smax = min(smax, tg["uk"] / 8.0, b0 if kind == "circle" else min(b0, h))
    out = {"VRdc": VRdc, "V45": V45, "cot": cot, "crush": V / V45 * (1 + cot * cot) / (2 * cot), "req": req, "calc": av + 2 * at, "min": amin, "smax": smax, "Asl_T": asl, "needV": needV, "needT": needT,
           "T45": T45, "torsion": crush if needT else 0.0, "at": at, "z": z}
    return out


def shear_us(V: float, T: float, b: float, h: float, d: float, Nc: float, Asl: float, mat: dict, kind: str, cover: float, link: float, prov: float, bw: float = 0.0, t: float = 0.0) -> dict:
    fc, fyt = mat["fc"], mat["fyt"]
    sq = min(math.sqrt(fc), 8.3)
    Ag = net_area(kind, b, h, t)
    b0, b = b, bw or b
    rw = max(Asl / (b * d), 1e-6)
    nt = min(Nc / (6 * Ag), 0.05 * fc)
    Vca = max(0.0, (0.17 * sq + nt) * b * d)
    Vcb = max(0.0, (0.66 * rw ** (1 / 3.0) * sq + nt) * b * d)
    ls = min(1.0, math.sqrt(2.0 / (1 + 0.004 * d)))
    Vcc = max(0.0, (0.66 * ls * rw ** (1 / 3.0) * sq + nt) * b * d)
    cap = 0.42 * sq * b * d
    amin = max(0.062 * sq * b / fyt, 0.35 * b / fyt)
    Vc = min(max(Vca, Vcb), cap) if (prov <= 0 or prov >= amin) else min(Vcc, cap)
    phi = 0.75
    if kind == "circle":
        Acp, pcp = math.pi * b0 * b0 / 4.0, math.pi * b0
        cl = b0 - 2 * (cover + link / 2.0)
        Aoh, ph = math.pi * cl * cl / 4.0, math.pi * cl
    else:
        Acp, pcp = b0 * h, 2 * (b0 + h)
        x1, y1 = b0 - 2 * (cover + link / 2.0), h - 2 * (cover + link / 2.0)
        Aoh, ph = x1 * y1, 2 * (x1 + y1)
    Tth = 0.083 * sq * (Ag if t else Acp) ** 2 / pcp
    needT = T >= phi * Tth and Aoh > 0
    if t:
        lhs = V / (b * d) + ((T / (1.7 * Aoh * t) if t < Aoh / ph else T * ph / (1.7 * Aoh * Aoh)) if needT else 0.0)
    else:
        lhs = math.hypot(V / (b * d), T * ph / (1.7 * Aoh * Aoh) if needT else 0.0)
    crush = lhs / (phi * (min(max(Vca, Vcb), cap) / (b * d) + 0.66 * sq))
    Vs = max(0.0, V / phi - Vc)
    av = Vs / (fyt * d)
    at = T / (phi * 2 * 0.85 * Aoh * fyt) if needT else 0.0
    al = at * ph * fyt / mat["fy"] if needT else 0.0
    if needT:
        al = max(al, 0.42 * sq * Acp / mat["fy"] - max(at, 0.175 * b / fyt) * ph * fyt / mat["fy"])
    needmin = V > phi * 0.083 * sq * b * d or needT
    req = max(av + 2 * at, amin) if needmin else av
    smax = min(d / 2.0, 600.0) if Vs <= 0.33 * sq * b * d else min(d / 4.0, 300.0)
    if needT:
        smax = min(smax, ph / 8.0, 300.0)
    return {"Vc": Vc, "crush": crush, "req": req, "calc": av + 2 * at, "min": amin if needmin else 0.0, "smax": smax, "Asl_T": al, "needV": needmin, "needT": needT, "Tth": Tth,
            "at": at, "Vs_max": 0.66 * sq * b * d, "bw": b}


def _env(a) -> tuple:
    a = np.asarray(a, float)
    return float(max(0.0, a.max())), float(max(0.0, -a.min()))


def _support_kind(My, Vz) -> str:
    My, Vz = np.asarray(My), np.asarray(Vz)
    big = float(np.max(np.abs(My))) or 1.0
    s, e = My[0] < -0.05 * big, My[-1] < -0.05 * big
    if np.max(My) <= 0.02 * big:
        if abs(My[-1]) < 0.02 * big and abs(Vz[-1]) < 0.02 * float(np.max(np.abs(Vz)) or 1.0) and s:
            return "cantilever"
        if abs(My[0]) < 0.02 * big and abs(Vz[0]) < 0.02 * float(np.max(np.abs(Vz)) or 1.0) and e:
            return "cantilever"
    return "interior" if s and e else "end" if s or e else "simple"


def _row(rows: list, rid: str, name: str, ratio: float, clause: str) -> None:
    rows.append({"id": rid, "name": name, "ratio": round(min(float(ratio), 99.0), 3) if math.isfinite(ratio) else 99.0, "clause": clause})


def _bars_text(n: int, dia: float, lay: list = None) -> str:
    s = "%d x %g mm" % (n, dia)
    if lay and len(lay) > 1:
        s += " in %d layers (%s)" % (len(lay), " + ".join(str(k) for k in lay))
    return s


def _crack_en(M: float, b: float, h: float, d: float, As: float, n: int, dia: float, c: float, mat: dict, wmax: float) -> float:
    if M <= 0 or As <= 0:
        return 0.0
    ae = ES / mat["Ec"]
    rho = As / (b * d)
    x = d * (-ae * rho + math.sqrt((ae * rho) ** 2 + 2 * ae * rho))
    ss = M / (As * (d - x / 3.0))
    hc = min(2.5 * (h - d), (h - x) / 3.0, h / 2.0)
    rp = As / (b * hc)
    de = max((ss - 0.4 * mat["fctm"] / rp * (1 + ae * rp)) / ES, 0.6 * ss / ES)
    sp = (b - 2 * c - dia) / (n - 1) if n > 1 else b
    sr = 1.3 * (h - x) if sp > 5 * (c + dia / 2.0) else 3.4 * c + 0.8 * 0.5 * 0.425 * dia / rp
    return sr * de


def _span_depth_en(L: float, d: float, b: float, rq: float, rc: float, prov_ratio: float, kind: str, fck: float) -> float:
    K = {"simple": 1.0, "end": 1.3, "interior": 1.5, "cantilever": 0.4}[kind]
    r0 = math.sqrt(fck) * 1e-3
    rho = max(rq / (b * d), 1e-5)
    rp = rc / (b * d)
    if rho <= r0:
        ld = K * (11 + 1.5 * math.sqrt(fck) * r0 / rho + 3.2 * math.sqrt(fck) * (r0 / rho - 1) ** 1.5)
    else:
        ld = K * (11 + 1.5 * math.sqrt(fck) * r0 / max(rho - rp, 1e-6) + math.sqrt(fck) / 12.0 * math.sqrt(rp / r0))
    ld *= min(1.5, max(1.0, prov_ratio))
    return (L / d) / ld


def _section_props(e: dict) -> tuple:
    p = e.get("profile") or {}
    k = p.get("kind")
    if k not in ("rect", "circle"):
        raise ValueError("Only rectangular and circular concrete sections, solid or hollow, are designed.")
    w = float(p["w"])
    d = w if k == "circle" else float(p.get("d") or w)
    t = float(p.get("t") or 0.0)
    if t and 2 * t >= min(w, d):
        t = 0.0
    return k, w, d, t


def sway_pc(e: dict, L: float, opts: dict, family: str) -> dict:
    kind, w, d, t = _section_props(e)
    mat = material(opts, family, e)
    sec = Section(kind, w, d, [], [], mat, t)
    out = {}
    for ax, I, key in (("y", sec.Iy, "ky"), ("z", sec.Iz, "kz")):
        kl = max(float(_opt(opts, key, family)) * L, 1.0)
        out[ax] = math.pi ** 2 * 0.4 * mat["Ec"] * I / kl ** 2
    return out


def check(m: dict, e: dict, dg: dict, L: float, opts: dict, mat_in: dict, family: str) -> dict:
    family = family if family in CODES else "EN"
    kind, w, d, t = _section_props(e)
    mat = material(opts, family, e)
    if m["kind"] == "beam" and kind == "rect":
        out = _beam(m, w, d, dg, L, opts, mat, family, t)
    else:
        out = _column(m, kind, w, d, dg, L, opts, mat, family, t)
    gov = max(out["checks"], key=lambda r: r["ratio"]) if out["checks"] else {"id": "", "name": "", "ratio": 0.0}
    N = np.asarray(dg["N"])
    Nc, Nt = float(max(0.0, -N.min())), float(max(0.0, N.max()))
    prof = ("D%g" % w) if kind == "circle" else "%g x %g" % (w, d)
    out.update({"member": m["id"], "parent": m["parent"], "material": "concrete", "code": CODES[family], "profile": prof + (" t%g" % t if t else ""),
                "grade": "%s %s" % (mat["name"], mat["steel"]), "class": "RC " + ("hollow " if t else "") + ("beam" if m["kind"] == "beam" and kind == "rect" else "column"),
                "N_kN": round((Nc if Nc >= Nt else -Nt) / 1e3, 2), "My_kNm": round(float(np.max(np.abs(dg["My"]))) / 1e6, 2), "Mz_kNm": round(float(np.max(np.abs(dg["Mz"]))) / 1e6, 2),
                "V_kN": round(float(max(np.max(np.abs(dg["Vz"])), np.max(np.abs(dg["Vy"])))) / 1e3, 2), "T_kNm": round(float(np.max(np.abs(dg["T"]))) / 1e6, 2),
                "governing": gov["name"], "governing_id": gov["id"], "ratio": gov["ratio"], "ok": bool(gov["ratio"] <= 1.0), "assumptions": assumptions(family, short=True)})
    return out


def _links(opts, family, mat, need, smax, legs, link, s_given):
    a1 = legs * bar_area(link)
    if s_given > 0:
        return s_given, a1 / s_given, True
    s = a1 / need if need > 0 else smax
    s = max(50.0, min(smax, math.floor(s / 25.0) * 25.0))
    return s, a1 / s, False


def _beam(m, b, h, dg, L, opts, mat, family, t=0.0) -> dict:
    US = family == "US"
    cover = float(_opt(opts, "cover", family))
    link = float(_opt(opts, "link", family))
    bar = float(_opt(opts, "bar", family))
    legs = int(_opt(opts, "legs", family))
    agg = float(_opt(opts, "aggregate", family))
    nb_given, nt_given = int(_opt(opts, "bars_bottom", family)), int(_opt(opts, "bars_top", family))
    given = nb_given > 0 or nt_given > 0
    cl = cover + link + bar / 2.0
    if h - cl <= cl:
        raise ValueError("The cover and bars do not fit in the section.")
    Msag, Mhog = _env(dg["My"])
    V = float(np.max(np.abs(dg["Vz"])))
    Vy = float(np.max(np.abs(dg["Vy"])))
    T = float(np.max(np.abs(dg["T"])))
    N = np.asarray(dg["N"])
    Nc = float(max(0.0, -N.min()))
    Nt = float(max(0.0, N.max()))
    hollow = t > 0
    bw = 2 * t if hollow else b
    fl = (t, 2 * t) if hollow else (0.0, 0.0)
    ab = bar_area(bar)
    Ac = net_area("rect", b, h, t)
    asmax = 0.04 * Ac
    tiny = 1e-3 * b * h * h
    sclear_min = max(25.0, bar, 4.0 / 3.0 * agg) if US else max(bar, agg + 5.0, 20.0)
    sv = 25.0 if US else sclear_min
    pitch = bar + sv
    clear_w = b - 2 * (cover + link)

    def lay(n):
        return layer_counts(n, clear_w, bar, sclear_min)

    def amin_of(dd):
        return as_min_beam(bw if US else b, dd, mat, Ac / h if hollow else 0.0)

    s_given = float(_opt(opts, "link_spacing", family))
    d_b = h - (layer_offset(lay(nb_given), cl, pitch) if nb_given else cl)
    d_t = h - (layer_offset(lay(nt_given), cl, pitch) if nt_given else cl)
    for _ in range(8):
        sag, hog = flexure(Msag, b, d_b, h - d_t, mat, *fl), flexure(Mhog, b, d_t, h - d_b, mat, *fl)
        amin_b, amin_t = amin_of(d_b), amin_of(d_t)
        bot = max(sag["As1"], hog["As2"])
        top = max(hog["As1"], sag["As2"])
        if Msag > tiny:
            bot = max(bot, amin_b)
        if Mhog > tiny:
            top = max(top, amin_t)
        dv = min(d_b, d_t)
        sh_args = (V, T, b, h, dv, Nc - Nt)
        if US:
            prov = legs * bar_area(link) / s_given if s_given > 0 else 0.0
            sh = shear_us(*sh_args, max(bot, ab * 2), mat, "rect", cover, link, prov, bw, t)
        else:
            sh = shear_en(*sh_args, max(bot, ab * 2), mat, "rect", cl, bw, t)
        if sh["Asl_T"] > 0:
            bot += sh["Asl_T"] / 2.0
            top += sh["Asl_T"] / 2.0
        if given:
            nb, nt = nb_given, nt_given
            break
        nb = max(2, math.ceil(bot / ab - 1e-9)) if bot > 0 else 2
        nt = max(2, math.ceil(top / ab - 1e-9)) if top > 0 else 2
        nd_b, nd_t = h - layer_offset(lay(nb), cl, pitch), h - layer_offset(lay(nt), cl, pitch)
        if abs(nd_b - d_b) < 1e-6 and abs(nd_t - d_t) < 1e-6:
            break
        d_b, d_t = nd_b, nd_t
    lb, lt = lay(nb), lay(nt)
    bars = beam_layout(b, h, nb, nt, cl, lb, lt, pitch)
    rows = []
    clause_b = "9.5.2, 22.2, 21.2.2" if US else "6.1, 9.2.1.1(3)"
    if given:
        sec = Section("rect", b, h, bars, [ab] * len(bars), mat, t)
        for rid, name, M, th in (("bending_sagging", "bending sagging", Msag, math.pi / 2), ("bending_hogging", "bending hogging", Mhog, -math.pi / 2)):
            x = sec.solve_x(np.array([th]), 0.0)
            _, MRd, _, et, _ = sec.design(np.array([th]), x)
            MRd = abs(float(MRd[0]))
            _row(rows, rid, name, M / MRd if MRd > 0 else (0.0 if M <= tiny else float("inf")), clause_b)
            if US and M > tiny:
                _row(rows, "tensile_strain_" + name.split()[1], "net tensile strain " + name.split()[1], 0.004 / max(float(et[0]), 1e-9), "9.3.3.1")
        if Msag > tiny:
            _row(rows, "min_reinforcement_bottom", "minimum reinforcement bottom", amin_b / max(nb * ab, 1e-9), "9.6.1.2" if US else "9.2.1.1(1)")
        if Mhog > tiny:
            _row(rows, "min_reinforcement_top", "minimum reinforcement top", amin_t / max(nt * ab, 1e-9), "9.6.1.2" if US else "9.2.1.1(1)")
        if not US:
            _row(rows, "max_reinforcement", "maximum reinforcement", (nb + nt) * ab / asmax, "9.2.1.1(3)")
    else:
        _row(rows, "bending_reinforcement", "bending reinforcement", (bot + top) / asmax, "9.2.1.1(3)" if not US else "9.3.3.1, 22.2")
    for lay_f, face in ((lb, "bottom"), (lt, "top")):
        k0 = lay_f[0] if lay_f else 0
        if k0 > 1:
            sc = (clear_w - k0 * bar) / (k0 - 1)
            _row(rows, "bar_spacing_" + face, "bar spacing " + face, sclear_min / sc if sc > 0 else float("inf"), "25.2.1" if US else "8.2(2)")
    zone = [cover + link + len(x) * bar + (len(x) - 1) * sv if x else 0.0 for x in (lb, lt)]
    if hollow:
        _row(rows, "wall_thickness", "wall thickness", max(z + cover + link for z in zone) / t, "25.2.2, 20.5.1.3" if US else "8.2(2), 4.4.1")
    elif len(lb) > 1 or len(lt) > 1:
        _row(rows, "bar_layers", "bar layers", (zone[0] + zone[1] + sv) / h, "25.2.2" if US else "8.2(2)")
    a1 = bar_area(link)
    shy = None
    if Vy >= 1000.0:
        dy = b - cl
        side = float(np.sum(bars[:, 0] >= bars[:, 0].max() - 1.0)) * ab if len(bars) else 2 * ab
        bwy = 2 * t if hollow else h
        if US:
            shy = shear_us(Vy, T, h, b, dy, Nc - Nt, max(side, 2 * ab), mat, "rect", cover, link, 2 * a1 / s_given if s_given > 0 else 0.0, bwy, t)
        else:
            shy = shear_en(Vy, T, h, b, dy, Nc - Nt, max(side, 2 * ab), mat, "rect", cl, bwy, t)
    need_y = shy["calc"] if shy and shy["needV"] else 0.0
    s, prov, sgiven = _links(opts, family, mat, sh["req"], sh["smax"], legs, link, s_given)
    if shy and shy["needV"] and not sgiven:
        s = min(s, _links(opts, family, mat, need_y, shy["smax"], 2, link, 0.0)[0])
    bix = None
    if US and shy:
        def phivn(shx, av_prov, dd, s_):
            vs = min(max(av_prov - 2 * shx["at"] * s_, 0.0) / s_ * mat["fyt"] * dd, shx["Vs_max"])
            return 0.75 * (shx["Vc"] + vs)

        while True:
            rz = V / max(phivn(sh, legs * a1, dv, s), 1e-9)
            ry = Vy / max(phivn(shy, 2 * a1, b - cl, s), 1e-9)
            bix = (rz + ry) / 1.5 if rz > 0.5 and ry > 0.5 else None
            if sgiven or bix is None or bix <= 1.0 or s <= 50.0:
                break
            s = max(50.0, s - 25.0)
    prov = legs * a1 / s
    if US:
        _row(rows, "shear_torsion_section" if sh["needT"] else "shear_section", "shear and torsion section" if sh["needT"] else "shear section", sh["crush"], "22.7.7.1" if sh["needT"] else "22.5.1.2")
    else:
        _row(rows, "shear_strut", "shear strut", sh["crush"], "6.2.3(3)")
        if sh["needT"]:
            _row(rows, "torsion_shear", "torsion and shear", sh["torsion"], "6.3.2(4)")
    if shy:
        if US:
            _row(rows, "shear_section_y", "shear section minor axis", shy["crush"], "22.7.7.1" if shy["needT"] else "22.5.1.2")
        else:
            _row(rows, "shear_strut_y", "shear strut minor axis", max(shy["crush"], shy["torsion"]), "6.2.3(3), 6.3.2(4)" if shy["needT"] else "6.2.3(3)")
    if sgiven:
        _row(rows, "shear_links", "shear links", sh["calc"] / prov if sh["needV"] else 0.0, "22.5.10, 22.7.6" if US else "6.2.3(3), 6.3.2(3)")
        _row(rows, "min_links", "minimum links", sh["min"] / prov, "9.6.3.4" if US else "9.2.2(5)")
        _row(rows, "link_spacing", "link spacing", s / min(sh["smax"], shy["smax"] if shy and shy["needV"] else sh["smax"]), "9.7.6.2.2" if US else "9.2.2(6)")
        if shy:
            _row(rows, "shear_links_y", "shear links minor axis", need_y / (2 * a1 / s), "22.5.10" if US else "6.2.3(3)")
    if bix is not None:
        _row(rows, "shear_biaxial", "biaxial shear", bix, "22.5.1.10")
    kindL = _support_kind(dg["My"], dg["Vz"])
    cant = kindL == "cantilever"
    rq_mid = max((hog if cant else sag)["As1"], 1e-6)
    prov_t = (nt if cant else nb) * ab
    d_mid = d_t if cant else d_b
    if US:
        div = {"simple": 16.0, "end": 18.5, "interior": 21.0, "cantilever": 8.0}[kindL]
        _row(rows, "min_depth", "minimum depth", (L / div * (0.4 + mat["fy"] / 700.0)) / h, "9.3.1.1")
        fs = 2.0 / 3.0 * mat["fy"]
        cc = cover + link
        smx = min(380.0 * (280.0 / fs) - 2.5 * cc, 300.0 * 280.0 / fs)
        for lay_f, face, M in ((lb, "bottom", Msag), (lt, "top", Mhog)):
            if M > tiny:
                k0 = lay_f[0] if lay_f else 0
                sp = (b - 2 * cl) / (k0 - 1) if k0 > 1 else b
                _row(rows, "crack_spacing_" + face, "crack control spacing " + face, sp / smx, "24.3.2")
    else:
        sd = _span_depth_en(L, d_mid, b, rq_mid, (hog if cant else sag)["As2"], prov_t / rq_mid, kindL, mat["fck"])
        if hollow and b / bw > 3.0:
            sd /= 0.8
        _row(rows, "span_depth", "span to depth", sd, "7.4.2")
        qp = opts.get("_qp")
        if qp is not None:
            qs, qh = _env(qp["My"])
            wmax = float(_opt(opts, "w_max", family))
            wb = _crack_en(qs, b, h, d_b, nb * ab, lb[0] if lb else 0, bar, cover + link, mat, wmax)
            wt = _crack_en(qh, b, h, d_t, nt * ab, lt[0] if lt else 0, bar, cover + link, mat, wmax)
            if qs > tiny:
                _row(rows, "crack_width_bottom", "crack width bottom", wb / wmax, "7.3.4")
            if qh > tiny:
                _row(rows, "crack_width_top", "crack width top", wt / wmax, "7.3.4")
    Mz = float(np.max(np.abs(dg["Mz"])))
    if Nc > 0.1 * mat["kc"] * Ac or Nt > 0.05 * mat["fyd"] * (nb + nt) * ab or Mz > 0.1 * max(Msag, Mhog, 1.0):
        sec = Section("rect", b, h, bars, [ab] * len(bars), mat, t)
        worst = 0.0
        for i in range(len(dg["x"])):
            r, _ = sec.ratio(-float(dg["N"][i]), float(dg["My"][i]), float(dg["Mz"][i]))
            worst = max(worst, r)
        _row(rows, "axial_biaxial_bending", "axial and biaxial bending", worst, "22.4" if US else "6.1")
    links_txt = "%g mm, %d legs at %g mm" % (link, legs, s)
    bars_txt = {"bottom": _bars_text(nb, bar, lb), "top": _bars_text(nt, bar, lt), "links": links_txt}
    reinf = {"top_mm2": round(top, 0), "bottom_mm2": round(bot, 0), "links_mm2_per_m": round(max(sh["req"], 0.0) * 1000.0, 0), "min_mm2": round(max(amin_b, amin_t), 0),
             "torsion_long_mm2": round(sh["Asl_T"], 0), "effective_depth_mm": round(d_b, 1), "effective_depth_top_mm": round(d_t, 1), "layers": {"bottom": lb, "top": lt},
             "cage": {"bar": bar, "link": link, "legs": legs, "spacing": s, "cover": cover, "pitch": pitch, "bottom": nb, "top": nt},
             "provided": bars_txt if given else None, "suggested": None if given else bars_txt}
    if shy:
        reinf["links_y_mm2_per_m"] = round(need_y * 1000.0, 0)
    return {"checks": rows, "reinforcement": reinf, "support": kindL, "note": "" if given else "Bars are designed; give the bar counts in the member settings to check them."}


def _ends(M) -> tuple:
    M = np.asarray(M, float)
    a, b = float(M[0]), float(M[-1])
    M2, M1 = (a, b) if abs(a) >= abs(b) else (b, a)
    mid = float(np.max(np.abs(M[1:-1]))) if len(M) > 2 else 0.0
    rm = M1 / M2 if abs(M2) > 1e-6 else 1.0
    return abs(M2), rm, mid


def _axis_en(Mdg, N, h, l0, i, sec, mat, phief, braced, second, axis_k, imperfect) -> tuple:
    M2a, rm, mid = _ends(Mdg)
    if not braced:
        rm = 1.0
    if M2a < 1e-3 * max(N * h, 1.0):
        rm = 1.0
    ei = l0 / 400.0 if imperfect else 0.0
    n = N / (sec.A * mat["fcd"])
    om = sec.As * mat["fyd"] / (sec.A * mat["fcd"])
    lam = l0 / i
    lim = 20 * (1 / (1 + 0.2 * phief)) * math.sqrt(1 + 2 * om) * (1.7 - rm) / math.sqrt(n) if n > 0 else float("inf")
    M02 = M2a + N * ei
    M01 = rm * M2a + N * ei
    M0e = max(0.6 * M02 + 0.4 * M01, 0.4 * M02) if braced else M02
    M0e = max(M0e, mid + N * ei)
    slender = lam > lim and not second and N > 0
    M2 = 0.0
    if slender:
        k = axis_k
        isr = math.sqrt(float((sec.Ab * sec.B[:, k] ** 2).sum()) / sec.As) if sec.As > 0 else 0.0
        dd = h / 2.0 + isr
        nu = 1 + om
        Kr = min(1.0, max(0.0, (nu - n) / (nu - 0.4)))
        beta = 0.35 + mat["fck"] / 200.0 - lam / 150.0
        Kp = max(1.0, 1 + beta * phief)
        curv = Kr * Kp * (mat["fyd"] / ES) / (0.45 * dd)
        M2 = N * curv * l0 * l0 / 10.0
        MEd = max(M0e + M2, M02, M01 + 0.5 * M2)
    else:
        MEd = max(M02, mid + N * ei)
    if imperfect:
        MEd = max(MEd, N * max(h / 30.0, 20.0))
    return MEd, {"lambda": round(lam, 1), "lambda_lim": round(lim, 1) if math.isfinite(lim) else None, "slender": bool(slender), "M2_kNm": round(M2 / 1e6, 2), "e_i_mm": round(ei, 1)}


def _axis_us(Mdg, N, h, klu, r, Ig, mat, braced, second, beta, ties, lu=None, storey=None) -> tuple:
    M2a, rm, mid = _ends(Mdg)
    m12 = -rm if M2a > 1e-6 else -1.0
    sl = klu / r
    lim = min(40.0, 34 + 12 * m12) if braced else 22.0
    slender = sl > lim and not second and N > 0
    info = {"slenderness": round(sl, 1), "limit": round(lim, 1), "slender": bool(slender), "delta": 1.0}
    Mc = Mc0 = max(M2a, mid)
    if slender and not braced:
        own = not (storey and storey.get("Pc", 0.0) > 0)
        sPu, sPc = (N, math.pi ** 2 * 0.4 * mat["Ec"] * Ig / klu ** 2) if own else (storey["Pu"], storey["Pc"])
        ds = float("inf") if sPu >= 0.75 * sPc else max(1.0, 1.0 / (1.0 - sPu / (0.75 * sPc)))
        M2s = ds * M2a
        EI = 0.4 * mat["Ec"] * Ig / (1 + beta)
        lu = lu or klu
        Pc = math.pi ** 2 * EI / lu ** 2
        M2min = N * (15.0 + 0.03 * h)
        out = []
        for mn in (M2min, 0.0):
            Cm = 1.0 if (mid > 1.05 * M2s or M2s < mn or M2a < 1e-6) else 0.6 + 0.4 * rm
            M2 = max(M2s, mn) if Cm < 1.0 else max(M2s, mid, mn)
            dlt = float("inf") if (N >= 0.75 * Pc or not math.isfinite(ds)) else max(1.0, Cm / (1 - N / (0.75 * Pc)))
            out.append((dlt * M2 if math.isfinite(dlt) else float("inf"), dlt, Cm))
        (Mc, dlt, Cm), (Mc0, _, _) = out
        info.update({"delta_s": round(ds, 3) if math.isfinite(ds) else None, "sum_Pu_kN": round(sPu / 1e3, 1), "sum_Pc_kN": round(sPc / 1e3, 1),
                     "storey": None if own else storey.get("storey"), "storey_columns": None if own else storey.get("columns"),
                     "delta": round(dlt, 3) if math.isfinite(dlt) else None, "Cm": round(Cm, 3), "Pc_kN": round(Pc / 1e3, 1), "M2min_kNm": round(M2min / 1e6, 2)})
        return Mc, Mc0, info
    if slender:
        EI = 0.4 * mat["Ec"] * Ig / (1 + beta)
        Pc = math.pi ** 2 * EI / klu ** 2
        M2min = N * (15.0 + 0.03 * h)
        out = []
        for mn in (M2min, 0.0):
            if braced:
                Cm = 1.0 if (mid > 1.05 * M2a or M2a < mn or M2a < 1e-6) else 0.6 + 0.4 * rm
            else:
                Cm = 1.0
            M2 = max(M2a, mn) if Cm < 1.0 else max(M2a, mid, mn)
            dlt = float("inf") if N >= 0.75 * Pc else max(1.0, Cm / (1 - N / (0.75 * Pc)))
            out.append((dlt * M2 if math.isfinite(dlt) else float("inf"), dlt, Cm))
        (Mc, dlt, Cm), (Mc0, _, _) = out
        info.update({"delta": round(dlt, 3) if math.isfinite(dlt) else None, "Cm": round(Cm, 3), "Pc_kN": round(Pc / 1e3, 1), "M2min_kNm": round(M2min / 1e6, 2)})
    return Mc, Mc0, info


def _column(m, kind, w, d, dg, L, opts, mat, family, t=0.0) -> dict:
    US = family == "US"
    storey = opts.get("_storey") or {}
    cover = float(_opt(opts, "cover", family))
    link = float(_opt(opts, "link", family))
    bar = float(_opt(opts, "bar", family))
    legs = int(_opt(opts, "legs", family))
    nb_given = int(_opt(opts, "bars", family))
    ky, kz = float(_opt(opts, "ky", family)), float(_opt(opts, "kz", family))
    braced = str(_opt(opts, "braced", family)) == "yes"
    second = bool(opts.get("_second"))
    sust = float(_opt(opts, "sustained", family))
    cl = cover + link + bar / 2.0
    N = np.asarray(dg["N"])
    Nc = float(max(0.0, -N.min()))
    Nt = float(max(0.0, N.max()))
    My, Mz = np.asarray(dg["My"]), np.asarray(dg["Mz"])
    ab = bar_area(bar)
    Ac = net_area(kind, w, d, t)
    nmin_bars = (6 if mat.get("ties") == "spiral" else 4) if US else 4
    if US:
        asmin, asmax = 0.01 * Ac, 0.08 * Ac
    else:
        asmin, asmax = max(0.10 * Nc / mat["fyd"], 0.002 * Ac), 0.04 * Ac

    def layout(n):
        return circle_layout(w, n, cl) if kind == "circle" else rect_layout(w, d, n, cl)

    def evaluate(n):
        pts = layout(n)
        sec = Section(kind, w, d, pts, [ab] * len(pts), mat, t)
        info = {}
        pts_check = []
        if US:
            My_d, My_0, iy = _axis_us(My, Nc, d, ky * L, math.sqrt(sec.Iy / sec.A), sec.Iy, mat, braced, second, sust, mat.get("ties"), L, storey.get("y"))
            Mz_d, Mz_0, iz = _axis_us(Mz, Nc, w, kz * L, math.sqrt(sec.Iz / sec.A), sec.Iz, mat, braced, second, sust, mat.get("ties"), L, storey.get("z"))
            info = {"y": iy, "z": iz}
            pts_check += [(Nc, My_d, Mz_0), (Nc, My_0, Mz_d)]
        else:
            phief = float(_opt(opts, "creep", family)) * sust
            a = [_axis_en(Mx, Nc, hh, k * L, math.sqrt(I / sec.A), sec, mat, phief, braced, second, ax, imp)
                 for Mx, hh, k, I, ax in ((My, d, ky, sec.Iy, 1), (Mz, w, kz, sec.Iz, 0)) for imp in (True, False)]
            info = {"y": a[0][1], "z": a[2][1]}
            pts_check += [(Nc, a[0][0], a[3][0]), (Nc, a[1][0], a[2][0])]
        if Nt > 0:
            pts_check.append((-Nt, float(np.max(np.abs(My))), float(np.max(np.abs(Mz)))))
        worst = 0.0
        for p in pts_check:
            worst = max(worst, sec.ratio(*p)[0])
        return sec, worst, info, pts_check

    if nb_given:
        n = max(nb_given, 1)
        sec, worst, info, pts = evaluate(n)
    else:
        n = nmin_bars
        step = 1 if kind == "circle" else 2
        while True:
            sec, worst, info, pts = evaluate(n)
            if (worst <= 1.0 and sec.As >= asmin) or n * ab + step * ab > asmax:
                break
            n += step
    rows = []
    _row(rows, "axial_biaxial_bending", "axial and biaxial bending", worst, "22.4, 6.6.4, 10.5" if US else "6.1, 5.8.8, 5.8.9")
    if US:
        _row(rows, "min_reinforcement", "minimum reinforcement", asmin / sec.As, "10.6.1.1")
        _row(rows, "max_reinforcement", "maximum reinforcement", sec.As / asmax, "10.6.1.1")
        for ax in ("y", "z"):
            if info[ax]["slender"]:
                _row(rows, "slenderness_limit_" + ax, "slenderness limit " + ax, info[ax]["slenderness"] / 100.0, "6.2.6")
            if "delta_s" in info[ax]:
                ds = info[ax]["delta_s"]
                _row(rows, "storey_stability_" + ax, "storey stability " + ax, ds / 1.4 if ds is not None else float("inf"), "6.6.4.6.2, 6.2.6")
    else:
        _row(rows, "min_reinforcement", "minimum reinforcement", asmin / sec.As, "9.5.2(2)")
        _row(rows, "max_reinforcement", "maximum reinforcement", sec.As / asmax, "9.5.2(3)")
    if len(sec.Ab) < nmin_bars:
        _row(rows, "number_of_bars", "number of bars", nmin_bars / max(len(sec.Ab), 1), "10.7.3.1" if US else "9.5.2(4)")
    if t:
        _row(rows, "wall_thickness", "wall thickness", (2 * (cover + link) + bar) / t, "20.5.1.3" if US else "4.4.1")
    s_given = float(_opt(opts, "link_spacing", family))
    if US:
        tie_min = 10.0 if bar <= 32.0 else 13.0
        s_det = min(16 * bar, 48 * link, min(w, d))
    else:
        tie_min = max(6.0, bar / 4.0)
        s_det = min(20 * bar, min(w, d), 400.0)
    _row(rows, "link_diameter", "link diameter", tie_min / link, "25.7.2.2" if US else "9.5.3(1)")
    T = float(np.max(np.abs(dg["T"])))
    need_s, smax_s, crush = 0.0, s_det, 0.0
    dirs = []
    for V, bw, hh in ((float(np.max(np.abs(dg["Vz"]))), w, d), (float(np.max(np.abs(dg["Vy"]))), d, w)):
        dd = 0.8 * w if kind == "circle" else hh - cl
        Asl = sec.As / 2.0
        if US:
            prov = legs * bar_area(link) / s_given if s_given > 0 else 0.0
            sh = shear_us(V, T, bw, hh, dd, Nc - Nt, Asl, mat, kind, cover, link, prov, 2 * t, t)
        else:
            sh = shear_en(V, T, bw, hh, dd, Nc - Nt, Asl, mat, kind, cl, 2 * t, t)
        if sh["needV"]:
            need_s = max(need_s, sh["calc"])
            smax_s = min(smax_s, sh["smax"])
        crush = max(crush, sh["crush"], sh.get("torsion", 0.0))
        dirs.append((V, sh, dd))
    _row(rows, "shear_section" if US else "shear_strut", "shear section" if US else "shear strut", crush, "22.5.1.2" if US else "6.2.3(3)")
    s, prov, sgiven = _links(opts, family, mat, need_s, smax_s, legs, link, s_given)
    bix = None
    if US:
        a1 = legs * bar_area(link)
        while True:
            r = [V / max(0.75 * (sh["Vc"] + min(max(a1 - 2 * sh["at"] * s, 0.0) / s * mat["fyt"] * dd, sh["Vs_max"])), 1e-9) for V, sh, dd in dirs]
            bix = (r[0] + r[1]) / 1.5 if min(r) > 0.5 else None
            if sgiven or bix is None or bix <= 1.0 or s <= 50.0:
                break
            s = max(50.0, s - 25.0)
        prov = a1 / s
    if sgiven:
        _row(rows, "shear_links", "shear links", need_s / prov, "22.5.10" if US else "6.2.3(3)")
        _row(rows, "link_spacing", "link spacing", s / smax_s, "25.7.2.1" if US else "9.5.3(3)")
    if bix is not None:
        _row(rows, "shear_biaxial", "biaxial shear", bix, "22.5.1.10")
    out = {"checks": rows, "column": {"bars": len(sec.Ab), "bar_mm": bar, "As_mm2": round(sec.As, 0), "required_min_mm2": round(asmin, 0), "max_mm2": round(asmax, 0),
                                      "links": "%g mm at %g mm" % (link, s), "cage": {"bar": bar, "link": link, "legs": legs, "spacing": s, "cover": cover, "count": len(sec.Ab)}, "design_points": [{"N_kN": round(p[0] / 1e3, 1), "My_kNm": round(p[1] / 1e6, 1), "Mz_kNm": round(p[2] / 1e6, 1)} for p in pts],
                                      "slenderness": info, "second_order_analysis": second, "designed": not nb_given},
           "interaction": {"y": sec.summary("y"), "z": sec.summary("z")}, "note": "" if nb_given else "Bars are designed; give the bar count in the member settings to check them."}
    return out


def _wood_armer(mx, my, mxy):
    mx, my, mxy = (np.asarray(v, float) for v in (mx, my, mxy))
    a = np.abs(mxy)
    bx, by = mx + a, my + a
    with np.errstate(divide="ignore", invalid="ignore"):
        c1 = bx < 0
        bx = np.where(c1, 0.0, bx)
        by = np.where(c1, my + np.where(mx != 0, np.abs(mxy * mxy / np.where(mx == 0, 1, mx)), 0.0), by)
        c2 = by < 0
        by = np.where(c2, 0.0, by)
        bx = np.where(c2 & ~c1, mx + np.abs(mxy * mxy / np.where(my == 0, 1, my)), bx)
        bx, by = np.maximum(bx, 0.0), np.maximum(by, 0.0)
        tx, ty = mx - a, my - a
        d1 = tx > 0
        tx = np.where(d1, 0.0, tx)
        ty = np.where(d1, my - np.where(mx != 0, np.abs(mxy * mxy / np.where(mx == 0, 1, mx)), 0.0), ty)
        d2 = ty > 0
        ty = np.where(d2, 0.0, ty)
        tx = np.where(d2 & ~d1, mx - np.abs(mxy * mxy / np.where(my == 0, 1, my)), tx)
        tx, ty = np.minimum(tx, 0.0), np.minimum(ty, 0.0)
    return bx, by, -tx, -ty


def _as_strip(M, d, mat):
    M = np.asarray(M, float) * 1000.0
    kc, lam = mat["kc"], mat["lam"]
    if mat["family"] == "US":
        Mn, fy, xl = M / 0.9, mat["fy"], 0.375 * d
    else:
        Mn, fy, xl = M, mat["fyd"], 0.45 * d
    Mlim = kc * 1000.0 * lam * xl * (d - lam * xl / 2.0)
    a = d - np.sqrt(np.maximum(d * d - 2.0 * np.minimum(Mn, Mlim) / (kc * 1000.0), 0.0))
    As = np.where(Mn > 0, np.minimum(Mn, Mlim) / (fy * np.maximum(d - a / 2.0, 1e-9)), 0.0)
    return As, Mn > Mlim


def slab(mx, my, mxy, h_mm: float, opts: dict = None, family: str = "EN") -> dict:
    opts = opts or {}
    family = family if family in CODES else "EN"
    mat = material(opts, family)
    cover = float(_opt(opts, "cover", family))
    bar = float(_opt(opts, "bar", family)) if opts.get("bar") else 12.0
    dx = h_mm - cover - bar / 2.0
    dy = dx - bar
    if dy <= 0:
        raise ValueError("The cover and bars do not fit in the slab.")
    bx, by, tx, ty = _wood_armer(mx, my, mxy)
    out, over = {}, None
    for key, M, dd in (("x_bot", bx, dx), ("y_bot", by, dy), ("x_top", tx, dx), ("y_top", ty, dy)):
        As, o = _as_strip(M, dd, mat)
        out[key] = As if np.ndim(As) else float(As)
        over = o if over is None else (over | o)
    amin = (max(0.0018 * h_mm * 1000.0, 0.0) if family == "US" else max(0.26 * mat["fctm"] / mat["fyk"], 0.0013) * 1000.0 * dx)
    out["min"] = float(amin)
    out["over"] = over if np.ndim(over) else bool(over)
    out["d_mm"] = {"x": dx, "y": dy}
    return out


def assumptions(family: str, short: bool = False) -> str:
    if family == "US":
        s = ("ACI 318-19 with f'c, Grade 60 or Grade 40 bars and Es 200000 MPa; strength reduction factors 0.9 in tension control, 0.65 tied or 0.75 spiral in compression control, "
             "0.75 for shear and torsion (21.2); rectangular stress block 0.85 f'c over beta1 c, ultimate strain 0.003 (22.2); column capacity on the real section by strain compatibility with "
             "displaced concrete deducted, axial load capped at 0.80 (tied) or 0.85 (spiral) of phi P0; slender columns by moment magnification (6.6.4) with (EI)eff 0.4 Ec Ig/(1 + beta_dns), "
             "sway (unbraced) columns: the whole end moment magnified by delta_s = 1/(1 - sum Pu/(0.75 sum Pc)) over every column of the storey (from the building levels) swaying in the same "
             "plan direction (6.6.4.6.2), with (EI)eff 0.4 Ec Ig (beta_ds 0) and the members' own effective length factors, then magnified along the length as a nonsway member with k 1 (6.6.4.5); "
             "beam shear with Vc from Table 22.5.5.1 and Vs from vertical stirrups, minor-axis shear with the two horizontal stirrup legs, biaxial shear by 22.5.1.10; torsion by the thin-walled tube "
             "with theta 45 degrees (hollow sections with Ag in the threshold and 22.7.7.1(b)); bars that do not fit in one layer in layers 25 mm apart (25.2.2); hollow sections with bw the sum of "
             "the two walls; crack control by bar spacing with fs = 2/3 fy (24.3.2); minimum depth from Table 9.3.1.1.")
        if short:
            return "ACI 318-19; phi factors of 21.2; stress block 0.85 f'c; moment magnification for slender columns, sway columns by the storey sum of critical loads; crack control by bar spacing with fs = 2/3 fy."
        return s
    s = ("EN 1992-1-1 with the recommended values of the nationally determined parameters: gamma_c 1.5, gamma_s 1.15, alpha_cc 1.0, alpha_ct 1.0, CRd,c 0.18/gamma_c, k1 0.15, "
         "nu1 = 0.6(1 - fck/250), cot theta 1 to 2.5, rho_w,min 0.08 sqrt(fck)/fyk, link spacing 0.75 d, column links 20 phi, b and 400 mm, As,max 0.04 Ac, w_max 0.3 mm, psi2 0.3 for imposed load. "
         "Rectangular stress block lambda 0.8, eta 1.0, eps_cu3 0.0035, eps_c2 0.002 when the whole section is compressed (3.1.7, 6.1); beams limited to x/d 0.45 before compression steel; "
         "steel elastic perfectly plastic at fyd; column capacity on the real section by strain compatibility with displaced concrete deducted; imperfections l0/400 and minimum eccentricity "
         "max(h/30, 20 mm) in one direction at a time; slender columns by the nominal curvature method (5.8.8) with phi_ef = creep coefficient times the sustained share and c = 10; "
         "crack width (7.3.4) for the quasi-permanent combination with kt 0.4 and alpha_e = Es/Ecm; span to depth by 7.4.2 with the 310/sigma_s factor taken as As,prov/As,req up to 1.5. "
         "Bars that do not fit in one layer go in layers with the clear spacing of 8.2(2) between them and the effective depth taken to their centroid; minor-axis shear in beams is checked like the "
         "major axis with the two horizontal link legs, each direction on its own; hollow sections take bw as the sum of the two walls, the flange in compression for bending, and the wall as the "
         "upper limit of tef in torsion (6.3.2(1)).")
    if short:
        return "EN 1992-1-1 with recommended parameter values; rectangular stress block; nominal curvature for slender columns; quasi-permanent combination for crack width."
    return s
