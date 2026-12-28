import math

import numpy as np

GRADES = {"S235": (235.0, 215.0), "S275": (275.0, 255.0), "S355": (355.0, 335.0), "S420": (420.0, 390.0), "S450": (440.0, 410.0), "S460": (460.0, 430.0)}
ALPHA = {"a0": 0.13, "a": 0.21, "b": 0.34, "c": 0.49, "d": 0.76}
GAMMA_M0 = 1.0
GAMMA_M1 = 1.0
OPEN = ("i", "channel", "tee", "angle")


def _round(ring: list, radii: list, n: int = 16) -> list:
    out = []
    for i, (c, r) in enumerate(zip(ring, radii)):
        c = np.asarray(c, float)
        if r <= 0:
            out.append(tuple(c))
            continue
        u, v = np.asarray(ring[i - 1], float) - c, np.asarray(ring[(i + 1) % len(ring)], float) - c
        u, v = u / np.linalg.norm(u), v / np.linalg.norm(v)
        half = math.acos(max(-1.0, min(1.0, float(u @ v)))) / 2.0
        mid = c + (u + v) / np.linalg.norm(u + v) * (r / math.sin(half))
        a, b = c + u * (r / math.tan(half)) - mid, c + v * (r / math.tan(half)) - mid
        turn = math.pi - 2.0 * half
        for k in range(n + 1):
            out.append(tuple(mid + (a * math.sin(turn * (1.0 - k / n)) + b * math.sin(turn * k / n)) / math.sin(turn)))
    return out


def _shape(p: dict):
    import manifold3d as mf

    from app.building import geometry as G

    k, w, d = p["kind"], float(p["w"]), float(p["d"])
    r, r2 = float(p.get("r") or 0.0), float(p.get("r2") or 0.0)
    if k == "channel" and (r or p.get("slope")):
        tw, tf, s = float(p["tw"]), float(p["tf"]), float(p.get("slope") or 0.0)
        at = (w + tw) / 2.0 if p.get("mean") else w / 2.0
        tip, foot = tf - s * (w - at), tf + s * (at - tw)
        ring = [(-w / 2, -d / 2), (w / 2, -d / 2), (w / 2, -d / 2 + tip), (-w / 2 + tw, -d / 2 + foot), (-w / 2 + tw, d / 2 - foot), (w / 2, d / 2 - tip), (w / 2, d / 2), (-w / 2, d / 2)]
        return mf.CrossSection([_round(ring, [0, 0, r2, r, r, r2, 0, 0])])
    if k == "i" and p.get("slope"):
        tw, tf = float(p["tw"]), float(p["tf"])
        out = (w - tw) / 2.0
        tip, foot = tf - float(p["slope"]) * out / 2.0, tf + float(p["slope"]) * out / 2.0
        half = [(w / 2, d / 2), (-w / 2, d / 2), (-w / 2, d / 2 - tip), (-tw / 2, d / 2 - foot)]
        return mf.CrossSection([half + [(x, -y) for x, y in half[::-1]] + [(-x, -y) for x, y in half[2:]] + [(-x, y) for x, y in half[:1:-1]]])
    if k == "tee" and r:
        tw, tf = float(p["tw"]), float(p["tf"])
        ring = [(-tw / 2, -d / 2), (tw / 2, -d / 2), (tw / 2, d / 2 - tf), (w / 2, d / 2 - tf), (w / 2, d / 2), (-w / 2, d / 2), (-w / 2, d / 2 - tf), (-tw / 2, d / 2 - tf)]
        return mf.CrossSection([_round(ring, [0, 0, r, 0, 0, 0, 0, r])])
    if k == "angle" and r:
        t =float(p["t"])
        ring = [(-w / 2, -d / 2), (w / 2, -d / 2), (w / 2, -d / 2 + t), (-w / 2 + t, -d / 2 + t), (-w / 2 + t, d / 2), (-w / 2, d / 2)]
        return mf.CrossSection([_round(ring, [0, 0, r2, r, r2, 0])])
    if k == "rect" and p.get("t") and p.get("ro"):
        t, ro = float(p["t"]), float(p["ro"])
        box = lambda a, b, q: mf.CrossSection([_round([(-a / 2, -b / 2), (a / 2, -b / 2), (a / 2, b / 2), (-a / 2, b / 2)], [q] * 4)])
        return box(w, d, ro) - box(w - 2 * t, d - 2 * t, float(p.get("ri") or 0.0))
    return G._profile_section(p)


def _rings(p: dict) -> list:
    return [np.asarray(r, float) for r in _shape(p).to_polygons()]


def _integrals(rings: list) -> tuple:
    A = Sx = Sy = Ixx = Iyy = 0.0
    for r in rings:
        x, y = r[:, 0], r[:, 1]
        x1, y1 = np.roll(x, -1), np.roll(y, -1)
        c = x * y1 - x1 * y
        A += c.sum() / 2.0
        Sx += ((x + x1) * c).sum() / 6.0
        Sy += ((y + y1) * c).sum() / 6.0
        Ixx += ((y * y + y * y1 + y1 * y1) * c).sum() / 12.0
        Iyy += ((x * x + x * x1 + x1 * x1) * c).sum() / 12.0
    s = 1.0 if A >= 0 else -1.0
    return A * s, Sx * s, Sy * s, Ixx * s, Iyy * s


def _plastic(p: dict, axis: int, A: float) -> float:
    import manifold3d as mf

    cs = _shape(p)
    big = 4.0 * (p["w"] + p["d"])
    lo, hi = -p["d"] if axis else -p["w"], p["d"] if axis else p["w"]

    def below(c):
        box = mf.CrossSection.square([big, big]).translate([-big / 2, c - big] if axis else [c - big, -big / 2])
        return cs ^ box

    for _ in range(60):
        mid = (lo + hi) / 2.0
        if below(mid).area() < A / 2.0:
            lo = mid
        else:
            hi = mid
    c = (lo + hi) / 2.0
    out = 0.0
    for part in (below(c), cs - below(c)):
        a, sx, sy, _, _ = _integrals([np.asarray(r, float) for r in part.to_polygons()])
        if a > 0:
            cen = (sy if axis else sx) / a
            out += a * abs(cen - c)
    return out


def props(p: dict) -> dict:
    from app.building import steel as ST

    p = ST.full(p)
    if p.get("td"):
        p = {**p, "t": p["td"], "ro": 2.0 * p["td"], "ri": p["td"]}
    k = p["kind"]
    w, d = float(p["w"]), float(p["d"])
    t = p.get("t")
    tw, tf = float(p.get("tw", 8.0)), float(p.get("tf", 12.0))
    r = float(p.get("r") or 0.0) if k in ("i", "channel") else 0.0
    if k == "rect" and not t:
        A, Iy, Iz = w * d, w * d ** 3 / 12.0, d * w ** 3 / 12.0
        cx = cy = 0.0
        Wply, Wplz = w * d * d / 4.0, d * w * w / 4.0
    elif k == "circle" and not t:
        A = math.pi * w * w / 4.0
        Iy = Iz = math.pi * w ** 4 / 64.0
        cx = cy = 0.0
        Wply = Wplz = w ** 3 / 6.0
    elif k == "circle":
        q = w - 2.0 * float(t)
        A = math.pi * (w * w - q * q) / 4.0
        Iy = Iz = math.pi * (w ** 4 - q ** 4) / 64.0
        cx = cy = 0.0
        Wply = Wplz = (w ** 3 - q ** 3) / 6.0
    else:
        A, Sx, Sy, Ixx, Iyy = _integrals(_rings(p))
        cx, cy = Sx / A, Sy / A
        Iy, Iz = Ixx - A * cy * cy, Iyy - A * cx * cx
        Wply, Wplz = _plastic(p, 1, A), _plastic(p, 0, A)
    ey = max(abs(d / 2.0 - cy), abs(-d / 2.0 - cy))
    ez = max(abs(w / 2.0 - cx), abs(-w / 2.0 - cx))
    if k in ("i", "channel"):
        hw = d - 2 * tf
        J = (2 * w * tf ** 3 + hw * tw ** 3) / 3.0
        if k == "i" and r > 0:
            D = ((tf + r) ** 2 + tw * (r + tw / 4.0)) / (2 * r + tf)
            J = 2.0 / 3.0 * (w - 0.63 * tf) * tf ** 3 + hw * tw ** 3 / 3.0 + 2 * (tw / tf) * (0.145 + 0.1 * r / tf) * D ** 4
        Iw = Iz * (d - tf) ** 2 / 4.0 if k == "i" else tf * w ** 3 * (d - tf) ** 2 / 12.0 * (3 * w * tf + 2 * hw * tw) / (6 * w * tf + hw * tw)
    elif k == "tee":
        J, Iw = (w * tf ** 3 + (d - tf) * tw ** 3) / 3.0, 0.0
    elif k == "angle":
        J, Iw = (w + d - t) * t ** 3 / 3.0, 0.0
    elif k == "circle":
        J = 2.0 * Iy
        Iw = 0.0
    elif t:
        ro = float(p.get("ro") or 0.0)
        rc = (ro + float(p.get("ri") or 0.0)) / 2.0
        run, held = 2.0 * (w - t + d - t) - 2.0 * rc * (4.0 - math.pi), (w - t) * (d - t) - rc * rc * (4.0 - math.pi)
        J = 4.0 * held ** 2 * t / run + (t ** 3 * run / 3.0 if ro else 0.0)
        Iw = 0.0
    else:
        a, c = max(w, d), min(w, d)
        J = a * c ** 3 * (1 / 3.0 - 0.21 * (c / a) * (1 - c ** 4 / (12 * a ** 4)))
        Iw = 0.0
    if k == "i":
        af = (4.0 - math.pi) * r * r
        ay, az = d / 2.0 - tf - 0.2234 * r, tw / 2.0 + 0.2234 * r
        A += af
        Iy += af * ay * ay
        Iz += af * az * az
        Wply += af * ay
        Wplz += af * az
        Avz = max(A - 2 * w * tf + (tw + 2 * r) * tf, (d - 2 * tf) * tw)
        Avy = 2 * w * tf
    elif k == "channel":
        Avz = max(A - 2 * w * tf + (tw + r) * tf, (d - 2 * tf) * tw)
        Avy = 2 * w * tf
    elif k == "circle":
        Avz = Avy = 2 * A / math.pi if t else A
    elif k == "rect" and t:
        Avz, Avy = A * d / (w + d), A * w / (w + d)
    elif k == "tee":
        Avz, Avy = (d - tf) * tw, w * tf
    elif k == "angle":
        Avz, Avy = d * t, w * t
    else:
        Avz = Avy = A
    tmax = max(tf if k in ("i", "channel", "tee") else 0.0, tw if k in ("i", "channel", "tee") else 0.0, float(t or 0.0)) or min(w, d)
    return {"kind": k, "A": A, "Iy": Iy, "Iz": Iz, "J": J, "Iw": Iw, "Wely": Iy / ey, "Welz": Iz / ez, "Wply": Wply, "Wplz": Wplz, "Avz": Avz, "Avy": Avy,
            "iy": math.sqrt(Iy / A), "iz": math.sqrt(Iz / A), "w": w, "d": d, "t": t, "tw": tw, "tf": tf, "r": r, "tmax": tmax}


def fy_of(e: dict, P: dict, fallback: float) -> tuple:
    g = str(e.get("grade") or e.get("material") or "").upper().replace(" ", "")
    for key, (f40, f80) in GRADES.items():
        if g.startswith(key):
            return (f40 if P["tmax"] <= 40.0 else f80), key
    return fallback, "S%d" % round(fallback)


def classify(P: dict, fy: float, n_ratio: float) -> int:
    eps = math.sqrt(235.0 / fy)
    k = P["kind"]
    if k == "circle" and P["t"]:
        r = P["w"] / P["t"]
        return 1 if r <= 50 * eps * eps else 2 if r <= 70 * eps * eps else 3 if r <= 90 * eps * eps else 4
    if k == "rect" and P["t"]:
        c = max(P["w"], P["d"]) - 3 * P["t"]
        r = c / P["t"]
        lim = (33, 38, 42) if n_ratio > 0.5 else (72, 83, 124)
        return next((i + 1 for i, v in enumerate(lim) if r <= v * eps), 4)
    if k in ("i", "channel"):
        cf = (P["w"] - P["tw"] - 2 * P["r"]) / 2.0 if k == "i" else P["w"] - P["tw"] - P["r"]
        rf = cf / P["tf"]
        fcls = 1 if rf <= 9 * eps else 2 if rf <= 10 * eps else 3 if rf <= 14 * eps else 4
        rw = (P["d"] - 2 * P["tf"] - 2 * P["r"]) / P["tw"]
        lim = (33, 38, 42) if n_ratio > 0.5 else (72, 83, 124)
        wcls = next((i + 1 for i, v in enumerate(lim) if rw <= v * eps), 4)
        return max(fcls, wcls)
    if k in ("tee", "angle"):
        t = P["t"] or P["tf"]
        r = max(P["w"], P["d"]) / t
        return 3 if r <= 15 * eps else 4
    return 1


def curves(P: dict) -> tuple:
    k = P["kind"]
    if k == "i":
        if P["d"] / P["w"] > 1.2:
            return ("a", "b") if P["tf"] <= 40 else ("b", "c")
        return ("b", "c") if P["tf"] <= 100 else ("d", "d")
    if k in ("rect", "circle") and P["t"]:
        return ("a", "a")
    return ("c", "c")


def chi(lam: float, curve: str) -> float:
    if lam <= 0.2:
        return 1.0
    a = ALPHA[curve]
    ph = 0.5 * (1 + a * (lam - 0.2) + lam * lam)
    return min(1.0, 1.0 / (ph + math.sqrt(max(ph * ph - lam * lam, 0.0))))


def chi_lt(lam: float, P: dict) -> float:
    if lam <= 0.4:
        return 1.0
    a = ALPHA["b" if P["d"] / P["w"] <= 2.0 else "c"]
    ph = 0.5 * (1 + a * (lam - 0.4) + 0.75 * lam * lam)
    return min(1.0, 1.0 / (lam * lam), 1.0 / (ph + math.sqrt(max(ph * ph - 0.75 * lam * lam, 0.0))))


def cm(M: np.ndarray) -> float:
    a, b = float(M[0]), float(M[-1])
    big = max(abs(a), abs(b))
    peak = float(np.max(np.abs(M)))
    if big < 1e-9 or peak > 1.05 * big:
        return 0.95
    psi = (a if abs(a) < abs(b) else b) / (b if abs(a) < abs(b) else a)
    return max(0.4, 0.6 + 0.4 * psi)


def check(m: dict, e: dict, dg: dict, L: float, opts: dict, E: float, G: float, fallback: float) -> dict:
    P = props(e["profile"])
    fy, grade = fy_of(e, P, fallback)
    N = np.asarray(dg["N"])
    My, Mz = np.asarray(dg["My"]), np.asarray(dg["Mz"])
    Vz, Vy = np.asarray(dg["Vz"]), np.asarray(dg["Vy"])
    Nc = float(max(0.0, -np.min(N)))
    Nt = float(max(0.0, np.max(N)))
    MyE, MzE = float(np.max(np.abs(My))), float(np.max(np.abs(Mz)))
    VzE, VyE = float(np.max(np.abs(Vz))), float(np.max(np.abs(Vy)))
    NRk = P["A"] * fy
    cls = classify(P, fy, Nc / NRk if NRk else 0.0)
    plastic = cls <= 2
    Wy, Wz = (P["Wply"], P["Wplz"]) if plastic else (P["Wely"], P["Welz"])
    MyRk, MzRk = Wy * fy, Wz * fy
    VzRd, VyRd = P["Avz"] * fy / math.sqrt(3) / GAMMA_M0, P["Avy"] * fy / math.sqrt(3) / GAMMA_M0
    rho = max(0.0, (2 * VzE / VzRd - 1)) ** 2 if VzRd and VzE > 0.5 * VzRd else 0.0
    MyRd = MyRk * (1 - rho) / GAMMA_M0
    MzRd = MzRk / GAMMA_M0
    ky, kz = float(opts.get("ky", 1.0)), float(opts.get("kz", 1.0))
    klt = float(opts.get("klt", 1.0))
    c1 = float(opts.get("c1", 1.0))
    Ly, Lz = max(ky * L, 1.0), max(kz * L, 1.0)
    Ncr_y = math.pi ** 2 * E * P["Iy"] / Ly ** 2
    Ncr_z = math.pi ** 2 * E * P["Iz"] / Lz ** 2
    lam_y, lam_z = math.sqrt(NRk / Ncr_y), math.sqrt(NRk / Ncr_z)
    cy_, cz_ = curves(P)
    chi_y, chi_z = chi(lam_y, cy_), chi(lam_z, cz_)
    lt_prone = P["kind"] in ("i", "channel") and klt > 0 and P["Iz"] < P["Iy"]
    if lt_prone:
        Llt = klt * L
        Mcr = c1 * math.pi ** 2 * E * P["Iz"] / Llt ** 2 * math.sqrt(P["Iw"] / P["Iz"] + Llt ** 2 * G * P["J"] / (math.pi ** 2 * E * P["Iz"]))
        lam_lt = math.sqrt(MyRk / Mcr)
        chiLT = chi_lt(lam_lt, P)
    else:
        Mcr, lam_lt, chiLT = None, 0.0, 1.0
    cmy, cmz = cm(My), cm(Mz)
    rows = {}
    rows["tension"] = Nt / (NRk / GAMMA_M0)
    rows["compression"] = Nc / (NRk / GAMMA_M0)
    rows["bending_y"] = MyE / MyRd if MyRd > 0 else float("inf")
    rows["bending_z"] = MzE / MzRd
    rows["shear_z"] = VzE / VzRd
    rows["shear_y"] = VyE / VyRd
    rows["section"] = max(Nt, Nc) / (NRk / GAMMA_M0) + rows["bending_y"] + rows["bending_z"]
    rows["buckling_y"] = Nc / (chi_y * NRk / GAMMA_M1)
    rows["buckling_z"] = Nc / (chi_z * NRk / GAMMA_M1)
    rows["lateral_torsional"] = MyE / (chiLT * MyRk * (1 - rho) / GAMMA_M1) if MyRk > 0 else 0.0
    ny = Nc / (chi_y * NRk / GAMMA_M1)
    nz = Nc / (chi_z * NRk / GAMMA_M1)
    if plastic:
        kyy = cmy * min(1 + (lam_y - 0.2) * ny, 1 + 0.8 * ny)
        kzz = cmz * (min(1 + (2 * lam_z - 0.6) * nz, 1 + 1.4 * nz) if P["kind"] in ("i", "channel") else min(1 + (lam_z - 0.2) * nz, 1 + 0.8 * nz))
        kyz = 0.6 * kzz
    else:
        kyy = cmy * min(1 + 0.6 * lam_y * ny, 1 + 0.6 * ny)
        kzz = cmz * min(1 + 0.6 * lam_z * nz, 1 + 0.6 * nz)
        kyz = kzz
    if lt_prone:
        cmlt = cmy
        kzy = max(1 - 0.1 * lam_z * nz / (cmlt - 0.25), 1 - 0.1 * nz / (cmlt - 0.25)) if lam_z >= 0.4 else min(0.6 + lam_z, 1 - 0.1 * lam_z * nz / (cmlt - 0.25))
        if not plastic:
            kzy = max(1 - 0.05 * lam_z * nz / (cmlt - 0.25), 1 - 0.05 * nz / (cmlt - 0.25))
    else:
        kzy = 0.6 * kyy if plastic else 0.8 * kyy
    myt = MyE / (chiLT * MyRk / GAMMA_M1) if MyRk > 0 else 0.0
    mzt = MzE / (MzRk / GAMMA_M1) if MzRk > 0 else 0.0
    rows["interaction_y"] = ny + kyy * myt + kyz * mzt
    rows["interaction_z"] = nz + kzy * myt + kzz * mzt
    rows = {k: float(v) for k, v in rows.items()}
    chi_y, chi_z, chiLT = float(chi_y), float(chi_z), float(chiLT)
    Mcr = float(Mcr) if Mcr else None
    gov = max(rows, key=lambda k: rows[k])
    return {"member": m["id"], "parent": m["parent"], "profile": e["profile"].get("name") or e["profile"]["kind"], "grade": grade, "fy": fy, "class": cls,
            "N_kN": round((Nc if Nc >= Nt else -Nt) / 1000.0, 2), "My_kNm": round(MyE / 1e6, 2), "Mz_kNm": round(MzE / 1e6, 2), "V_kN": round(max(VzE, VyE) / 1000.0, 2),
            "chi_y": round(chi_y, 3), "chi_z": round(chi_z, 3), "chi_lt": round(chiLT, 3), "Mcr_kNm": round(Mcr / 1e6, 1) if Mcr else None,
            "checks": {k: round(v, 3) for k, v in rows.items()}, "governing": gov, "ratio": round(rows[gov], 3), "ok": bool(rows[gov] <= 1.0),
            "note": "class 4: elastic properties used, local buckling not checked" if cls == 4 else ""}


STEEL_CODE = "EN 1993-1-1"
STEEL_ASSUMPTIONS = "Partial factors 1.0; buckling lengths are the analysed member lengths times ky, kz and klt; C1 1.0 unless set; equivalent moment factors from the end moments (0.95 with span load); Annex B interaction factors; hollow sections taken as hot finished."
STEEL_OPTIONS = [{"key": "ky", "label": "Buckling length factor about y", "unit": "", "kind": "number", "min": 0, "max": 10, "default": 1.0},
                 {"key": "kz", "label": "Buckling length factor about z", "unit": "", "kind": "number", "min": 0, "max": 10, "default": 1.0},
                 {"key": "klt", "label": "Lateral torsional buckling length factor (0 when held)", "unit": "", "kind": "number", "min": 0, "max": 10, "default": 1.0},
                 {"key": "c1", "label": "Moment factor C1", "unit": "", "kind": "number", "min": 0.5, "max": 3, "default": 1.0}]
FAMILIES = ("EN", "US")
STEEL_CHECKS = {"tension": ("tension", "6.2.3"), "compression": ("compression", "6.2.4"), "bending_y": ("bending about y", "6.2.5"), "bending_z": ("bending about z", "6.2.5"),
                "shear_z": ("shear along z", "6.2.6"), "shear_y": ("shear along y", "6.2.6"), "section": ("cross-section interaction", "6.2.1(7)"),
                "buckling_y": ("flexural buckling about y", "6.3.1"), "buckling_z": ("flexural buckling about z", "6.3.1"), "lateral_torsional": ("lateral torsional buckling", "6.3.2"),
                "interaction_y": ("member interaction y", "6.3.3 (6.61)"), "interaction_z": ("member interaction z", "6.3.3 (6.62)")}


def _steel_rows(row: dict) -> None:
    row["check_rows"] = [{"id": k, "name": STEEL_CHECKS.get(k, (k.replace("_", " "), ""))[0], "ratio": v, "clause": STEEL_CHECKS.get(k, ("", ""))[1]} for k, v in row["checks"].items()]
    row["governing_id"] = row["governing"]


def _storeys(h: dict, S: dict, model: dict, K: dict, raw: dict, mats: dict, opts_all: dict, family: str) -> dict:
    from app.structure import concrete
    from app.structure import frame as F

    nodes = model["nodes"]
    groups: dict = {}
    for k, m in enumerate(model["members"]):
        e = h["elements"].get(m["parent"])
        if m["kind"] != "column" or not e or not e.get("profile"):
            continue
        L = K["elems"][k]["L"]
        N = np.asarray(F.diagram(m, raw["members"][k], L)["N"])
        Pu = float(max(0.0, -N.min()))
        o = {**(mats.get(m["mat_name"]) or {}), **(opts_all.get(m["parent"]) or {})}
        try:
            if m["mat_name"] == "concrete":
                o["material_name"] = (S.get("materials") or {}).get(m["parent"])
                pc = concrete.sway_pc(e, L, o, family)
            else:
                E = float(m["mat"]["E"])
                pc = {ax: math.pi ** 2 * E * float(m["sec"]["I" + ax]) / max(float(o.get("k" + ax) or 1.0) * L, 1.0) ** 2 for ax in ("y", "z")}
        except (ValueError, KeyError, TypeError, ZeroDivisionError):
            pc = {"y": 0.0, "z": 0.0}
        r = float(m.get("roll") or 0.0)
        way = {"y": "X" if abs(math.sin(r)) > abs(math.cos(r)) else "Y", "z": "X" if abs(math.cos(r)) >= abs(math.sin(r)) else "Y"}
        sid = e.get("storey") or "z%d" % round(min(nodes[m["a"]][2], nodes[m["b"]][2]))
        for ax in ("y", "z"):
            g = groups.setdefault((sid, way[ax]), {})
            p0, c0 = g.get(m["parent"], (0.0, float("inf")))
            g[m["parent"]] = (max(p0, Pu), min(c0, pc[ax]))
        groups.setdefault(("_of", None), {})[m["id"]] = (sid, way)
    out = {}
    for mid, (sid, way) in groups.pop(("_of", None), {}).items():
        d = {}
        for ax in ("y", "z"):
            g = groups[(sid, way[ax])]
            d[ax] = {"Pu": sum(p for p, _ in g.values()), "Pc": sum(c for _, c in g.values() if math.isfinite(c)), "storey": sid, "direction": way[ax], "columns": len(g)}
        out[mid] = d
    return out


def family_of(S: dict) -> str:
    f = (S.get("design") or {}).get("family")
    return f if f in FAMILIES else "EN"


def designers() -> dict:
    from app.structure import concrete

    out = {"concrete": concrete}
    try:
        from app.structure import timber

        if hasattr(timber, "check"):
            out["timber"] = timber
    except ImportError:
        pass
    return out


def codes(family: str) -> dict:
    out = {"steel": STEEL_CODE}
    for name, mod in designers().items():
        out[name] = (getattr(mod, "CODES", {}) or {}).get(family, "")
    return out


def _texts(family: str) -> dict:
    out = {"steel": STEEL_ASSUMPTIONS + (" The US family keeps steel members to EN 1993-1-1." if family == "US" else "")}
    for name, mod in designers().items():
        fn = getattr(mod, "assumptions", None)
        if callable(fn):
            try:
                out[name] = fn(family)
            except TypeError:
                out[name] = fn()
        elif isinstance(fn, (str, dict)):
            out[name] = fn.get(family, "") if isinstance(fn, dict) else fn
    return out


def _second(res: dict, rid: str) -> bool:
    a = res.get("analysis")
    if isinstance(a, dict):
        a = a.get("analysis") or a.get("kind") or a.get("mode")
    if not str(a or "").lower().startswith("second"):
        return False
    info = (res.get("second") or {}).get(rid)
    return bool(info.get("converged")) if isinstance(info, dict) else False


def _quasi(S: dict, raw_all: dict) -> dict | None:
    import re

    for cb in S.get("combos") or []:
        if re.search(r"quasi|\bqp\b", str(cb.get("name") or ""), re.I) and cb["id"] in raw_all:
            return {"source": cb["id"], "parts": [(cb["id"], 1.0)]}
    from app.structure import concrete

    parts = [(c["id"], concrete.PSI2.get(c.get("kind"), 0.0)) for c in S.get("cases") or [] if c["id"] in raw_all]
    if not any(c.get("kind") == "dead" for c in S.get("cases") or []):
        return None
    parts = [(cid, f) for cid, f in parts if f]
    return {"source": " + ".join("%g %s" % (f, cid) for cid, f in parts) + " (dead 1.0, imposed 0.3, snow and wind 0)", "parts": parts}


def run(h: dict, S: dict, rid: str) -> dict:
    from app.structure import frame as F

    res = S.get("results") or {}
    raw_all = res.get("raw") or {}
    raw = raw_all.get(rid)
    if raw is None:
        raise KeyError("No results for %s; solve first." % rid)
    model = F.build(h, S)
    K = F.assemble(h, S, model)
    if len(model["members"]) != len(raw["members"]):
        raise F.StructureError("The model changed since the last solve; solve again.")
    D = S.get("design") or {}
    family = family_of(S)
    opts_all = D.get("members") or {}
    mats = D.get("materials") or {}
    mods = designers()
    second = _second(res, rid)
    storeys = _storeys(h, S, model, K, raw, mats, opts_all, family) if family == "US" and "concrete" in mods else {}
    qp = None
    out, skipped = [], []
    for k, m in enumerate(model["members"]):
        e = h["elements"].get(m["parent"])
        mat = m["mat_name"]
        if not e or not e.get("profile"):
            skipped.append({"member": m["id"], "material": mat, "reason": "The member has no profile."})
            continue
        if mat != "steel" and mat not in mods:
            skipped.append({"member": m["id"], "material": mat, "reason": "No design code is set up for %s members." % mat})
            continue
        L = K["elems"][k]["L"]
        dg = F.diagram(m, raw["members"][k], L)
        o = {**(mats.get(mat) or {}), **(opts_all.get(m["parent"]) or {})}
        if mat != "steel":
            o["material_name"] = (S.get("materials") or {}).get(m["parent"])
        try:
            if mat == "steel":
                row = check(m, e, dg, L, o, m["mat"]["E"], m["mat"]["G"], m["mat"]["fy"])
                row["material"], row["code"] = "steel", STEEL_CODE
                _steel_rows(row)
            else:
                if m["id"] in storeys:
                    o["_storey"] = storeys[m["id"]]
                if qp is None:
                    qp = _quasi(S, raw_all) or {}
                if qp.get("parts"):
                    f = sum(np.asarray(raw_all[c]["members"][k]["f"]) * fac for c, fac in qp["parts"])
                    w = sum(np.asarray(raw_all[c]["members"][k]["w"]) * fac for c, fac in qp["parts"])
                    u = sum(np.asarray(raw_all[c]["members"][k]["u"]) * fac for c, fac in qp["parts"])
                    o["_qp"] = F.diagram(m, {"f": f, "w": w, "u": u}, L)
                    o["_qp_source"] = qp["source"]
                o["_second"] = second
                row = mods[mat].check(m, e, dg, L, o, m["mat"], family)
                if "governing_id" not in row:
                    gid = next((c.get("id") for c in row.get("checks") or [] if isinstance(c, dict) and c.get("name") == row.get("governing")), None)
                    row["governing_id"] = gid or str(row.get("governing") or "").strip().lower().replace(" ", "_")
            out.append(row)
        except (ValueError, ZeroDivisionError, KeyError) as err:
            skipped.append({"member": m["id"], "material": mat, "reason": str(err)})
    out.sort(key=lambda r: -r["ratio"])
    texts = _texts(family)
    if qp and qp.get("source") and "concrete" in texts and family == "EN":
        texts["concrete"] += " Quasi-permanent forces from %s." % qp["source"]
    if second and "concrete" in texts:
        texts["concrete"] += " The analysis was second order: column second-order moments (nominal curvature or moment magnification) are taken from it, not added again; imperfections and minimum eccentricity still apply."
    return {"case": rid, "code": STEEL_CODE, "family": family, "families": codes(family), "members": out, "failing": sum(1 for r in out if not r["ok"]), "skipped": skipped,
            "assumptions": texts, "analysis": "second" if second else "first"}
