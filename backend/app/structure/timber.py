import math
import re

import numpy as np

CODES = {"EN": "EN 1995-1-1", "US": "NDS 2018"}
PSI = 0.006894757


def _table(names, cols):
    keys = ("fm", "ft0", "ft90", "fc0", "fc90", "fv", "E0", "E05", "G", "rho")
    out = {}
    for i, n in enumerate(names):
        out[n] = {k: float(c[i] if isinstance(c, (list, tuple)) else c) for k, c in zip(keys, cols)}
    return out


EN_CLASSES = {}
EN_CLASSES.update(_table(["C14", "C16", "C18", "C20", "C22", "C24", "C27", "C30", "C35", "C40", "C45", "C50"], (
    [14, 16, 18, 20, 22, 24, 27, 30, 35, 40, 45, 50],
    [7.2, 8.5, 10, 11.5, 13, 14.5, 16.5, 19, 22.5, 26, 30, 33],
    0.4,
    [16, 17, 18, 19, 20, 21, 22, 24, 25, 27, 29, 30],
    [2.0, 2.2, 2.2, 2.3, 2.4, 2.5, 2.5, 2.7, 2.7, 2.8, 2.9, 3.0],
    [3.0, 3.2, 3.4, 3.6, 3.8, 4.0, 4.0, 4.0, 4.0, 4.0, 4.0, 4.0],
    [7000, 8000, 9000, 9500, 10000, 11000, 11500, 12000, 13000, 14000, 15000, 16000],
    [4700, 5400, 6000, 6400, 6700, 7400, 7700, 8000, 8700, 9400, 10100, 10700],
    [440, 500, 560, 590, 630, 690, 720, 750, 810, 880, 940, 1000],
    [290, 310, 320, 330, 340, 350, 360, 380, 390, 400, 410, 430])))
EN_CLASSES.update(_table(["D18", "D24", "D27", "D30", "D35", "D40", "D45", "D50", "D55", "D60", "D65", "D70"], (
    [18, 24, 27, 30, 35, 40, 45, 50, 55, 60, 65, 70],
    [11, 14, 16, 18, 21, 24, 27, 30, 33, 36, 39, 42],
    0.6,
    [18, 21, 22, 24, 25, 27, 29, 30, 32, 33, 35, 36],
    [4.8, 4.9, 5.1, 5.3, 5.4, 5.5, 5.8, 6.2, 6.6, 10.5, 11.3, 12.0],
    [3.5, 3.7, 3.8, 3.9, 4.1, 4.2, 4.4, 4.5, 4.7, 4.8, 5.0, 5.0],
    [9500, 10000, 10500, 11000, 12000, 13000, 13500, 14000, 15500, 17000, 18500, 20000],
    [8000, 8400, 8800, 9200, 10100, 10900, 11300, 11800, 13000, 14300, 15500, 16800],
    [590, 620, 660, 690, 750, 810, 840, 880, 970, 1060, 1160, 1250],
    [475, 485, 510, 530, 540, 550, 580, 620, 660, 700, 750, 800])))
EN_CLASSES.update(_table(["GL20h", "GL22h", "GL24h", "GL26h", "GL28h", "GL30h", "GL32h"], (
    [20, 22, 24, 26, 28, 30, 32],
    [16, 17.6, 19.2, 20.8, 22.3, 24, 25.6],
    0.5,
    [20, 22, 24, 26, 28, 30, 32],
    2.5, 3.5,
    [8400, 10500, 11500, 12100, 12600, 13600, 14200],
    [7000, 8800, 9600, 10100, 10500, 11300, 11800],
    650,
    [340, 370, 385, 405, 425, 430, 440])))
EN_CLASSES.update(_table(["GL20c", "GL22c", "GL24c", "GL26c", "GL28c", "GL30c", "GL32c"], (
    [20, 22, 24, 26, 28, 30, 32],
    [15, 16, 17, 19, 19.5, 19.5, 19.5],
    0.5,
    [18.5, 20, 21.5, 23.5, 24, 24.5, 24.5],
    2.5, 3.5,
    [10400, 10400, 11000, 12000, 12500, 13000, 13500],
    [8600, 8600, 9100, 10000, 10400, 10800, 11200],
    650,
    [355, 355, 365, 385, 390, 390, 400])))

KMOD = {"permanent": (0.6, 0.6, 0.5), "long": (0.7, 0.7, 0.55), "medium": (0.8, 0.8, 0.65), "short": (0.9, 0.9, 0.7), "instantaneous": (1.1, 1.1, 0.9)}
KDEF = {1: 0.6, 2: 0.8, 3: 2.0}
GAMMA_M = {"solid": 1.3, "glulam": 1.25}

SAWN_KEYS = ("Fb", "Ft", "Fv", "Fcp", "Fc", "E", "Emin")
SAWN = {
    ("DFL", "dim"): {"SS": (1500, 1000, 180, 625, 1700, 1.9e6, 690e3), "No.1": (1000, 675, 180, 625, 1500, 1.7e6, 620e3), "No.2": (900, 575, 180, 625, 1350, 1.6e6, 580e3)},
    ("SPF", "dim"): {"SS": (1250, 700, 135, 425, 1400, 1.5e6, 550e3), "No.1": (875, 450, 135, 425, 1150, 1.4e6, 510e3), "No.2": (875, 450, 135, 425, 1150, 1.4e6, 510e3)},
    ("DFL", "bs"): {"SS": (1600, 950, 170, 625, 1100, 1.6e6, 580e3), "No.1": (1350, 675, 170, 625, 925, 1.6e6, 580e3), "No.2": (875, 425, 170, 625, 600, 1.3e6, 470e3)},
    ("DFL", "pt"): {"SS": (1500, 1000, 170, 625, 1150, 1.6e6, 580e3), "No.1": (1200, 825, 170, 625, 1000, 1.6e6, 580e3), "No.2": (750, 475, 170, 625, 700, 1.3e6, 470e3)},
    ("SP", "tim"): {"SS": (1500, 1000, 165, 375, 950, 1.5e6, 550e3), "No.1": (1350, 900, 165, 375, 825, 1.5e6, 550e3), "No.2": (850, 550, 165, 375, 525, 1.2e6, 440e3)},
}
SP_DIM = {
    "SS": {4: (2350, 1650, 1900), 6: (2100, 1450, 1800), 8: (1950, 1350, 1700), 10: (1700, 1150, 1650), 12: (1600, 1100, 1650)},
    "No.1": {4: (1500, 1000, 1650), 6: (1350, 875, 1550), 8: (1250, 800, 1500), 10: (1050, 700, 1450), 12: (1000, 650, 1400)},
    "No.2": {4: (1100, 675, 1450), 6: (1000, 600, 1400), 8: (925, 550, 1350), 10: (800, 475, 1300), 12: (750, 450, 1250)},
}
SP_E = {"SS": (1.8e6, 660e3), "No.1": (1.6e6, 580e3), "No.2": (1.4e6, 510e3)}
GLULAM_KEYS = ("Fbp", "Fbn", "Fcpx", "Fvx", "Ex", "Exmin", "Fby", "Fcpy", "Fvy", "Ey", "Eymin", "Ft", "Fc", "Ea", "Eamin")
GLULAM = {
    "16F-1.3E": (1600, 925, 315, 195, 1.3e6, 0.69e6, 800, 315, 170, 1.1e6, 0.58e6, 675, 925, 1.2e6, 0.63e6),
    "20F-1.5E": (2000, 1100, 425, 210, 1.5e6, 0.79e6, 800, 315, 185, 1.2e6, 0.63e6, 725, 925, 1.3e6, 0.69e6),
    "24F-1.7E": (2400, 1450, 500, 210, 1.7e6, 0.90e6, 1050, 315, 185, 1.3e6, 0.69e6, 775, 1000, 1.4e6, 0.74e6),
    "24F-1.8E": (2400, 1450, 650, 265, 1.8e6, 0.95e6, 1450, 560, 230, 1.6e6, 0.85e6, 1100, 1600, 1.7e6, 0.90e6),
    "26F-1.9E": (2600, 1950, 650, 265, 1.9e6, 1.00e6, 1600, 560, 230, 1.6e6, 0.85e6, 1150, 1600, 1.7e6, 0.90e6),
    "28F-2.1E SP": (2800, 2300, 805, 300, 2.1e6, 1.11e6, 1600, 650, 260, 1.7e6, 0.90e6, 1250, 1750, 1.7e6, 0.90e6),
    "30F-2.1E SP": (3000, 2400, 805, 300, 2.1e6, 1.11e6, 1750, 650, 260, 1.7e6, 0.90e6, 1250, 1750, 1.7e6, 0.90e6),
}
US_GRADES = ["%s %s" % (s, g) for s in ("DFL", "SP", "SPF") for g in ("SS", "No.1", "No.2")] + list(GLULAM)
NDS_TIME = {"permanent": (0.9, 0.6), "storage": (1.0, 0.7), "occupancy": (1.0, 0.8), "snow": (1.15, 0.8), "construction": (1.25, 0.8), "wind": (1.6, 1.0), "impact": (2.0, 1.25)}
NDS_KF = {"Fb": (2.54, 0.85), "Ft": (2.70, 0.80), "Fv": (2.88, 0.75), "Fc": (2.40, 0.90), "Emin": (1.76, 0.85)}
NDS_CT = {"T<=100F": (1.0, 1.0, 1.0, 1.0), "100F<T<=125F": (0.9, 0.8, 0.9, 0.7), "125F<T<=150F": (0.9, 0.7, 0.9, 0.5)}

OPTIONS = [
    {"key": "class", "label": "Strength class", "unit": "", "kind": "choice", "choices": list(EN_CLASSES), "default": "C24", "family": "EN"},
    {"key": "service", "label": "Service class", "unit": "", "kind": "choice", "choices": ["1", "2", "3"], "default": "1", "family": "EN"},
    {"key": "duration", "label": "Load-duration class", "unit": "", "kind": "choice", "choices": list(KMOD), "choice_ids": list(KMOD), "default": "medium", "family": "EN"},
    {"key": "top_load", "label": "Load on the compression edge", "unit": "", "kind": "bool", "default": True, "family": "EN"},
    {"key": "limit_inst", "label": "Instantaneous deflection limit, span over", "unit": "", "kind": "number", "default": 300, "family": "EN"},
    {"key": "limit_fin", "label": "Final deflection limit, span over", "unit": "", "kind": "number", "default": 250, "family": "EN"},
    {"key": "grade", "label": "Species and grade", "unit": "", "kind": "choice", "choices": US_GRADES, "default": "DFL No.2", "family": "US"},
    {"key": "method", "label": "Design method", "unit": "", "kind": "choice", "choices": ["LRFD", "ASD"], "default": "LRFD", "family": "US"},
    {"key": "load_time", "label": "Load duration (CD for ASD, time effect factor for LRFD)", "unit": "", "kind": "choice", "choices": list(NDS_TIME), "choice_ids": list(NDS_TIME), "default": "occupancy", "family": "US"},
    {"key": "wet", "label": "Wet service", "unit": "", "kind": "bool", "default": False, "family": "US"},
    {"key": "temperature", "label": "Sustained temperature", "unit": "", "kind": "choice", "choices": list(NDS_CT), "default": "T<=100F", "family": "US"},
    {"key": "repetitive", "label": "Repetitive member", "unit": "", "kind": "bool", "default": False, "family": "US"},
    {"key": "incised", "label": "Incised for preservative treatment", "unit": "", "kind": "bool", "default": False, "family": "US"},
    {"key": "limit_live", "label": "Short-term deflection limit, span over", "unit": "", "kind": "number", "default": 360, "family": "US"},
    {"key": "limit_total", "label": "Total deflection limit with creep, span over", "unit": "", "kind": "number", "default": 240, "family": "US"},
    {"key": "type", "label": "Member type", "unit": "", "kind": "choice", "choices": ["auto", "solid", "glulam"], "choice_ids": ["auto", "solid", "glulam"], "default": "auto", "family": "both"},
    {"key": "ky", "label": "Buckling length factor, strong axis", "unit": "", "kind": "number", "default": 1.0, "family": "both"},
    {"key": "kz", "label": "Buckling length factor, weak axis", "unit": "", "kind": "number", "default": 1.0, "family": "both"},
    {"key": "klt", "label": "Lateral torsional buckling length factor", "unit": "", "kind": "number", "default": 1.0, "family": "both"},
    {"key": "long_term", "label": "Share of the load acting long term", "unit": "", "kind": "number", "default": 1.0, "family": "both"},
]
DEFAULTS = {o["key"]: o["default"] for o in OPTIONS}


def _num(v, d):
    try:
        return float(v)
    except (TypeError, ValueError):
        return d


def _flag(v):
    return v if isinstance(v, bool) else str(v).strip().lower() in ("1", "true", "yes", "on")


def _texts(e, opts):
    return [str(opts.get(k) or "") for k in ("material_name",)] + [str(e.get(k) or "") for k in ("grade", "material")]


def en_class(e, opts):
    c = str(opts.get("class") or "").strip()
    for k in EN_CLASSES:
        if k.lower() == c.lower():
            return k
    for t in _texts(e, opts):
        for k in sorted(EN_CLASSES, key=len, reverse=True):
            if re.search(r"(?<![a-z0-9])%s(?![0-9])" % k.lower(), t.lower()):
                return k
    if any("glulam" in t.lower() for t in _texts(e, opts)) or opts.get("type") == "glulam":
        return "GL24h"
    return DEFAULTS["class"]


def us_grade(e, opts):
    g = str(opts.get("grade") or "").strip()
    if g in US_GRADES:
        return g
    for t in [g] + _texts(e, opts):
        u = t.upper().replace(" ", "")
        for k in GLULAM:
            if u.startswith(k.split()[0].replace(" ", "")) or k.split()[0] in u:
                return k
        sp = next((s for s, keys in (("SPF", ("SPF", "SPRUCE")), ("DFL", ("DFL", "DOUGLAS", "DF-L")), ("SP", ("SP", "SOUTHERNPINE", "SYP"))) if any(x in u for x in keys)), None)
        gr = "SS" if ("SS" in u.replace("SPF", "").replace("SP", "") or "SELECT" in u) else "No.1" if re.search(r"NO\.?1", u) else "No.2" if re.search(r"NO\.?2", u) else None
        if sp and gr:
            return "%s %s" % (sp, gr)
    if any("GLULAM" in t.upper() or t.upper().startswith("GL") for t in _texts(e, opts)) or opts.get("type") == "glulam":
        return "24F-1.8E"
    return DEFAULTS["grade"]


def section(e):
    p = e.get("profile") or {}
    k = p.get("kind")
    if p.get("t") or k not in ("rect", "circle"):
        raise ValueError("Timber design covers solid rectangular and round sections only.")
    if k == "circle":
        D = float(p.get("d") or p.get("w"))
        I = math.pi * D ** 4 / 64.0
        return {"kind": "circle", "b": D, "h": D, "A": math.pi * D * D / 4.0, "Iy": I, "Iz": I, "Wy": I / (D / 2), "Wz": I / (D / 2), "J": 2 * I, "Wt": math.pi * D ** 3 / 16.0,
                "label": "D%g" % D}
    b, h = float(p.get("w") or p["d"]), float(p["d"])
    a, c = max(b, h), min(b, h)
    J = a * c ** 3 * (1 / 3.0 - 0.21 * (c / a) * (1 - c ** 4 / (12 * a ** 4)))
    return {"kind": "rect", "b": b, "h": h, "A": b * h, "Iy": b * h ** 3 / 12.0, "Iz": h * b ** 3 / 12.0, "Wy": b * h * h / 6.0, "Wz": h * b * b / 6.0, "J": J,
            "Wt": a * c * c / (3.0 * (1 + 0.6095 * c / a + 0.8865 * (c / a) ** 2 - 1.8023 * (c / a) ** 3 + 0.91 * (c / a) ** 4)), "label": "%gx%g" % (b, h)}


def _forces(dg):
    out = {k: np.asarray(dg[k], float) for k in ("N", "Vy", "Vz", "T", "My", "Mz")}
    return out


def _deflection(m, dg, E):
    loc = dg.get("local")
    if not loc or m.get("kind") != "beam":
        return None
    vy, vz = np.asarray(loc[1], float), np.asarray(loc[2], float)
    n = len(vy)
    ry = vy - np.linspace(vy[0], vy[-1], n)
    rz = vz - np.linspace(vz[0], vz[-1], n)
    return float(np.max(np.hypot(ry, rz))) * float(m["mat"]["E"]) / E


def _long_term(m, w, o, E):
    qp = o.get("_qp")
    if isinstance(qp, dict) and qp.get("local"):
        lt = _deflection(m, qp, E)
        if lt is not None:
            return lt, "the quasi-permanent deflection (%s)" % (o.get("_qp_source") or "quasi-permanent combination")
    share = min(max(_num(o["long_term"], 1.0), 0.0), 1.0)
    return w * share, "a long-term share %.2f of the case deflection" % share


def _kc(lam_rel, beta):
    k = 0.5 * (1 + beta * (lam_rel - 0.3) + lam_rel ** 2)
    return min(1.0, 1.0 / (k + math.sqrt(max(k * k - lam_rel ** 2, 0.0))))


def _row(name, ratio, clause):
    r = float(ratio)
    return {"id": name, "name": name, "ratio": round(r, 3) if math.isfinite(r) else 99.0, "clause": clause}


def _summary(m, F):
    N = F["N"]
    Nc, Nt = float(max(0.0, -N.min())), float(max(0.0, N.max()))
    return {"N_kN": round((-Nc if Nc >= Nt else Nt) / 1000.0, 2), "My_kNm": round(float(np.abs(F["My"]).max()) / 1e6, 2), "Mz_kNm": round(float(np.abs(F["Mz"]).max()) / 1e6, 2),
            "V_kN": round(float(max(np.abs(F["Vy"]).max(), np.abs(F["Vz"]).max())) / 1000.0, 2), "T_kNm": round(float(np.abs(F["T"]).max()) / 1e6, 3)}


def _finish(m, code, rows, extra, assumptions):
    gov = max(rows, key=lambda r: r["ratio"]) if rows else {"name": "none", "ratio": 0.0}
    out = {"member": m["id"], "parent": m["parent"], "material": "timber", "code": code, "ratio": gov["ratio"], "ok": bool(gov["ratio"] <= 1.0), "governing": gov["name"], "governing_id": gov.get("id", gov["name"]),
           "checks": rows, "assumptions": assumptions}
    out.update(extra)
    return out


def check_en(m, e, dg, L, o):
    cls = en_class(e, o)
    V = EN_CLASSES[cls]
    typ = o["type"] if o["type"] in ("solid", "glulam") else ("glulam" if cls.startswith("GL") else "solid")
    S = section(e)
    F = _forces(dg)
    sc = int(_num(o["service"], 1)) if str(o["service"]) in ("1", "2", "3") else 1
    dur = o["duration"] if o["duration"] in KMOD else "medium"
    kmod = KMOD[dur][sc - 1]
    gM = GAMMA_M[typ]

    def kh(hh):
        if typ == "glulam":
            return min((600.0 / hh) ** 0.1, 1.1) if hh < 600 else 1.0
        return min((150.0 / hh) ** 0.2, 1.3) if hh < 150 and V["rho"] <= 700 else 1.0

    fd = lambda fk: kmod * fk / gM
    fmy, fmz = fd(V["fm"]) * kh(S["h"]), fd(V["fm"]) * kh(S["b"])
    ft = fd(V["ft0"]) * kh(max(S["b"], S["h"]))
    fc, fv = fd(V["fc0"]), fd(V["fv"])
    km = 0.7 if S["kind"] == "rect" else 1.0
    kcr = 0.67
    A = S["A"]
    sN = F["N"] / A
    smy, smz = np.abs(F["My"]) / S["Wy"], np.abs(F["Mz"]) / S["Wz"]
    st, scmp = np.maximum(sN, 0.0), np.maximum(-sN, 0.0)
    bend = np.maximum(smy / fmy + km * smz / fmz, km * smy / fmy + smz / fmz)
    shear_fac = 1.5 if S["kind"] == "rect" else 4.0 / 3.0
    tau_z = shear_fac * np.abs(F["Vz"]) / (kcr * A)
    tau_y = shear_fac * np.abs(F["Vy"]) / (kcr * A)
    kshape = 1.2 if S["kind"] == "circle" else min(1 + 0.15 * max(S["b"], S["h"]) / min(S["b"], S["h"]), 2.0)
    tau_t = np.abs(F["T"]) / S["Wt"]
    beta = 0.1 if typ == "glulam" else 0.2
    ky, kz, klt = _num(o["ky"], 1.0), _num(o["kz"], 1.0), _num(o["klt"], 1.0)
    lam_rel = {}
    kc = {}
    for ax, k_, I in (("y", ky, S["Iy"]), ("z", kz, S["Iz"])):
        lam = k_ * L / math.sqrt(I / A)
        lam_rel[ax] = lam / math.pi * math.sqrt(V["fc0"] / V["E05"])
        kc[ax] = _kc(lam_rel[ax], beta) if lam_rel[ax] > 0.3 else 1.0
    kcrit, lam_m, scrit = 1.0, 0.0, None
    if S["kind"] == "rect" and S["h"] > S["b"] and klt > 0:
        lef = klt * L + (2 * S["h"] if _flag(o["top_load"]) else 0.0)
        G05 = V["G"] * V["E05"] / V["E0"]
        scrit = math.pi * math.sqrt(V["E05"] * S["Iz"] * G05 * S["J"]) / (lef * S["Wy"])
        lam_m = math.sqrt(V["fm"] / scrit)
        kcrit = 1.0 if lam_m <= 0.75 else 1.56 - 0.75 * lam_m if lam_m <= 1.4 else 1.0 / lam_m ** 2
    rows = [_row("tension", st.max() / ft, "6.1.2"), _row("compression", scmp.max() / fc, "6.1.4"), _row("bending", bend.max(), "6.1.6"),
            _row("shear_z", tau_z.max() / fv, "6.1.7"), _row("shear_y", tau_y.max() / fv, "6.1.7"), _row("torsion", tau_t.max() / (kshape * fv), "6.1.8")]
    if st.max() > 0:
        rows.append(_row("bending_tension", np.max(np.where(sN > 0, st / ft + bend, 0.0)), "6.2.3"))
    if scmp.max() > 0:
        rows.append(_row("bending_compression", np.max(np.where(sN < 0, (scmp / fc) ** 2 + bend, 0.0)), "6.2.4"))
        if lam_rel["y"] > 0.3:
            rows.append(_row("buckling_y", np.max(scmp / (kc["y"] * fc) + smy / fmy + km * smz / fmz), "6.3.2 (6.23)"))
        if lam_rel["z"] > 0.3:
            rows.append(_row("buckling_z", np.max(scmp / (kc["z"] * fc) + km * smy / fmy + smz / fmz), "6.3.2 (6.24)"))
    if scrit is not None and smy.max() > 0:
        rows.append(_row("lateral_torsional", smy.max() / (kcrit * fmy), "6.3.3 (6.33)"))
        if scmp.max() > 0:
            rows.append(_row("lateral_torsional_compression", np.max((smy / (kcrit * fmy)) ** 2 + scmp / (kc["z"] * fc)), "6.3.3 (6.35)"))
    w = _deflection(m, dg, V["E0"])
    extra = {}
    creep = "a long-term share %.2f of the case deflection" % min(max(_num(o["long_term"], 1.0), 0.0), 1.0)
    if w is not None:
        wlt, creep = _long_term(m, w, o, V["E0"])
        wfin = w + KDEF[sc] * wlt
        li, lf = max(_num(o["limit_inst"], 300), 1.0), max(_num(o["limit_fin"], 250), 1.0)
        rows += [_row("deflection_inst", w / (L / li), "7.2 (w_inst <= L/%g)" % li), _row("deflection_fin", wfin / (L / lf), "7.2, 2.3.2.2 (w_fin <= L/%g)" % lf)]
        extra.update({"w_inst_mm": round(w, 2), "w_fin_mm": round(wfin, 2)})
    extra.update(_summary(m, F))
    extra.update({"grade": cls, "type": typ, "profile": S["label"], "service_class": sc, "duration": dur, "kmod": kmod, "gamma_M": gM, "kdef": KDEF[sc],
                  "kh_y": round(kh(S["h"]), 3), "kh_z": round(kh(S["b"]), 3), "kc_y": round(kc["y"], 3), "kc_z": round(kc["z"], 3), "lambda_rel_y": round(lam_rel["y"], 3),
                  "lambda_rel_z": round(lam_rel["z"], 3), "kcrit": round(kcrit, 3), "lambda_rel_m": round(lam_m, 3),
                  "sigma_m_crit": round(scrit, 2) if scrit else None, "fm_d": round(fmy, 2), "fc_d": round(fc, 2), "fv_d": round(fv, 2)})
    text = ("EN 1995-1-1 with recommended values: %s (%s) %s, characteristic values from EN 338 and EN 14080; service class %d, load-duration class %s, kmod %.2f, gamma_M %.2f; "
            "kh for size, kcr 0.67 for shear, km %.1f for biaxial bending, beta_c %.1f for buckling; buckling lengths are the member length times ky %.2f and kz %.2f; "
            "lateral torsional buckling over klt %.2f times the length%s with G0,05 = Gmean E0,05/E0,mean; "
            "deflections rescaled to E0,mean %g MPa from the analysis, bending only, measured from the member chord, with the selected case taken as the characteristic "
            "combination and creep as kdef %.1f times %s; member buckling factors kc and kcrit are applied whatever the analysis order; "
            "bearing perpendicular to grain, notches and connections are not checked.") % (
        cls, typ, S["label"], sc, dur, kmod, gM, km, beta, ky, kz, klt, " plus 2h for load on the compression edge" if _flag(o["top_load"]) else "", V["E0"],
        KDEF[sc], creep)
    return _finish(m, CODES["EN"], rows, extra, text)


def _nominal(x):
    for n in (2, 3, 4, 5, 6, 8, 10, 12, 14, 16):
        if x <= (n - 0.5 if n <= 6 else n - 0.75) + 0.12:
            return n
    return int(math.ceil(x + 0.5))


def _cf_dim(width_n, thick_n):
    i = 0 if width_n <= 4 else 1 if width_n == 5 else 2 if width_n <= 6 else 3 if width_n <= 8 else 4 if width_n <= 10 else 5 if width_n <= 12 else 6
    fb = ((1.5, 1.4, 1.3, 1.2, 1.1, 1.0, 0.9) if thick_n <= 3 else (1.5, 1.4, 1.3, 1.3, 1.2, 1.1, 1.0))[i]
    ft = (1.5, 1.4, 1.3, 1.2, 1.1, 1.0, 0.9)[i]
    fc = (1.15, 1.1, 1.1, 1.05, 1.0, 1.0, 0.9)[i]
    return fb, ft, fc


def _cfu_dim(width_n, thick_n):
    if thick_n <= 3:
        return 1.0 if width_n <= 3 else 1.1 if width_n <= 5 else 1.15 if width_n <= 8 else 1.2
    return 1.0 if width_n <= 4 else 1.05 if width_n <= 8 else 1.1


def us_values(grade, S, wet):
    din, bin_ = S["h"] / 25.4, S["b"] / 25.4
    if S["kind"] == "circle":
        din = bin_ = S["h"] / 25.4 * math.sqrt(math.pi) / 2.0
    if grade in GLULAM:
        g = dict(zip(GLULAM_KEYS, GLULAM[grade]))
        cm = {"Fb": 0.8, "Ft": 0.8, "Fv": 0.875, "Fc": 0.73, "E": 0.833} if wet else {k: 1.0 for k in ("Fb", "Ft", "Fv", "Fc", "E")}
        cfu = (12.0 / bin_) ** (1 / 9.0) if bin_ < 12 else 1.0
        return {"kind": "glulam", "Fbp": g["Fbp"], "Fbn": g["Fbn"], "Fby": g["Fby"], "Fvx": g["Fvx"], "Fvy": g["Fvy"], "Ft": g["Ft"], "Fc": g["Fc"], "Ex": g["Ex"], "Ey": g["Ey"],
                "Exmin": g["Exmin"], "Eymin": g["Eymin"], "Ea": g["Ea"], "Eamin": g["Eamin"], "CF_b": 1.0, "CF_t": 1.0, "CF_c": 1.0, "Cfu": cfu, "CM": cm, "table": "Table 5A",
                "x": 20.0 if grade.endswith("SP") else 10.0, "c": 0.9, "Kcr": 2.0 if wet else 1.5}
    sp, gr = grade.split()
    thick, width = min(din, bin_), max(din, bin_)
    tn, wn = _nominal(thick), _nominal(width)
    if tn <= 4:
        if sp == "SP":
            key = 4 if wn <= 4 else 6 if wn <= 6 else 8 if wn <= 8 else 10 if wn <= 10 else 12
            fb, ft, fc = SP_DIM[gr][key]
            red = 0.9 if wn > 12 else 1.0
            v = dict(zip(SAWN_KEYS, (fb, ft, 175, 565, fc) + SP_E[gr]))
            cfb = cft = cfc = red
            table = "Table 4B"
        else:
            v = dict(zip(SAWN_KEYS, SAWN[(sp, "dim")][gr]))
            cfb, cft, cfc = _cf_dim(wn, tn)
            table = "Table 4A"
        cfu = _cfu_dim(wn, tn)
        cm = {"Fb": 0.85 if v["Fb"] * cfb > 1150 else 1.0, "Ft": 1.0, "Fv": 0.97, "Fc": 0.8 if v["Fc"] * cfc > 750 else 1.0, "E": 0.9} if wet else {k: 1.0 for k in ("Fb", "Ft", "Fv", "Fc", "E")}
        dim = True
    else:
        if sp == "SPF":
            raise ValueError("Spruce-pine-fir is tabulated here for dimension lumber up to 4 in nominal thickness; choose another species or a glulam class for this section.")
        key = (sp, "tim") if sp == "SP" else (sp, "bs" if wn - tn > 2 else "pt")
        v = dict(zip(SAWN_KEYS, SAWN[key][gr]))
        cfb = (12.0 / din) ** (1 / 9.0) if din > 12 else 1.0
        cft = cfc = 1.0
        cfu = 1.0
        cm = {"Fb": 1.0, "Ft": 1.0, "Fv": 1.0, "Fc": 0.91, "E": 1.0} if wet else {k: 1.0 for k in ("Fb", "Ft", "Fv", "Fc", "E")}
        table = "Table 4D"
        dim = False
    return {"kind": "sawn", "Fbp": v["Fb"], "Fbn": v["Fb"], "Fby": v["Fb"], "Fvx": v["Fv"], "Fvy": v["Fv"], "Ft": v["Ft"], "Fc": v["Fc"], "Ex": v["E"], "Ey": v["E"],
            "Exmin": v["Emin"], "Eymin": v["Emin"], "Ea": v["E"], "Eamin": v["Emin"], "CF_b": cfb, "CF_t": cft, "CF_c": cfc, "Cfu": cfu, "CM": cm, "table": table,
            "dim": dim, "nominal": "%dx%d" % (tn, wn), "c": 0.85 if S["kind"] == "circle" else 0.8, "Kcr": 2.0 if wet else 1.5}


def _cl(FbE, Fbs):
    if FbE <= 0 or Fbs <= 0:
        return 1.0
    r = FbE / Fbs
    a = (1 + r) / 1.9
    return a - math.sqrt(max(a * a - r / 0.95, 0.0))


def _cp(FcE, Fcs, c):
    if FcE <= 0 or Fcs <= 0:
        return 1.0
    r = FcE / Fcs
    a = (1 + r) / (2 * c)
    return a - math.sqrt(max(a * a - r / c, 0.0))


def check_us(m, e, dg, L, o):
    grade = us_grade(e, o)
    S = section(e)
    F = _forces(dg)
    wet = _flag(o["wet"])
    V = us_values(grade, S, wet)
    typ = "glulam" if V["kind"] == "glulam" else "solid"
    lrfd = str(o["method"]).upper() != "ASD"
    lt = o["load_time"] if o["load_time"] in NDS_TIME else "occupancy"
    CD, lam = NDS_TIME[lt]
    temp = o["temperature"] if o["temperature"] in NDS_CT else "T<=100F"
    ctE, ctF, ctT, ctW = NDS_CT[temp]
    Ct = {"Ft": ctE, "E": ctE, "other": ctW if wet else ctF}
    sawn_dim = V["kind"] == "sawn" and V.get("dim")
    Ci = {"F": 0.8, "E": 0.95} if _flag(o["incised"]) and V["kind"] == "sawn" else {"F": 1.0, "E": 1.0}
    Cr = 1.15 if _flag(o["repetitive"]) and sawn_dim else 1.0

    def fmt(prop, base):
        if lrfd:
            KF, phi = NDS_KF[prop]
            return base * KF * phi * lam
        return base * CD

    b_in, d_in = S["b"] / 25.4, S["h"] / 25.4
    if S["kind"] == "circle":
        b_in = d_in = S["h"] / 25.4 * math.sqrt(math.pi) / 2.0
    ctO = Ct["other"]
    Eminx = V["Exmin"] * V["CM"]["E"] * Ct["E"] * Ci["E"]
    Eminy = V["Eymin"] * V["CM"]["E"] * Ct["E"] * Ci["E"]
    if lrfd:
        Eminx, Eminy = (x * NDS_KF["Emin"][0] * NDS_KF["Emin"][1] for x in (Eminx, Eminy))
    Eminb = Eminx if V["kind"] == "sawn" else Eminy
    base_b = lambda Fb: fmt("Fb", Fb * V["CM"]["Fb"] * ctO * V["CF_b"] * Ci["F"] * Cr)
    Fbx_star = {"+": base_b(V["Fbp"]), "-": base_b(V["Fbn"])}
    Fby_p = base_b(V["Fby"]) * V["Cfu"]
    klt = _num(o["klt"], 1.0)
    lu = klt * L / 25.4
    CL, FbE, RB = 1.0, float("inf"), 0.0
    if S["kind"] == "rect" and d_in > b_in and lu > 0:
        r = lu / d_in
        le = 2.06 * lu if r < 7 else 1.63 * lu + 3 * d_in if r <= 14.3 else 1.84 * lu
        RB = math.sqrt(le * d_in / b_in ** 2)
        FbE = 1.20 * Eminb / RB ** 2
    if V["kind"] == "glulam":
        Lft = max(L / 304.8, 1.0)
        CV = min(1.0, ((21.0 / Lft) * (12.0 / d_in) * (5.125 / b_in)) ** (1.0 / V["x"]))
    else:
        CV = 1.0
    CLs = {s: _cl(FbE, Fbx_star[s]) if math.isfinite(FbE) else 1.0 for s in "+-"}
    CL = min(CLs.values())
    Fbx_p = {s: Fbx_star[s] * min(CLs[s], CV) for s in "+-"}
    Fbx_ss = {s: Fbx_star[s] * CLs[s] for s in "+-"}
    Ft_p = fmt("Ft", V["Ft"] * V["CM"]["Ft"] * Ct["Ft"] * V["CF_t"] * Ci["F"])
    Fvx_p = fmt("Fv", V["Fvx"] * V["CM"]["Fv"] * ctO * Ci["F"])
    Fvy_p = fmt("Fv", V["Fvy"] * V["CM"]["Fv"] * ctO * Ci["F"])
    Fc_star = fmt("Fc", V["Fc"] * V["CM"]["Fc"] * ctO * V["CF_c"] * Ci["F"])
    ky, kz = _num(o["ky"], 1.0), _num(o["kz"], 1.0)
    le1, le2 = ky * L / 25.4, kz * L / 25.4
    sl1, sl2 = le1 / d_in, le2 / b_in
    Ecol = min(Eminx, Eminy)
    FcE1 = 0.822 * Eminx / sl1 ** 2 if sl1 > 0 else float("inf")
    FcE2 = 0.822 * Eminy / sl2 ** 2 if sl2 > 0 else float("inf")
    CP = min(_cp(FcE1, Fc_star, V["c"]) if math.isfinite(FcE1) else 1.0, _cp(FcE2, Fc_star, V["c"]) if math.isfinite(FcE2) else 1.0)
    Fc_p = Fc_star * CP
    to_mpa = PSI
    A = S["A"]
    fN = F["N"] / A / to_mpa
    ft_, fc_ = np.maximum(fN, 0.0), np.maximum(-fN, 0.0)
    My, Mz = F["My"], F["Mz"]
    fb1 = np.abs(My) / S["Wy"] / to_mpa
    fb2 = np.abs(Mz) / S["Wz"] / to_mpa
    col = m.get("kind") == "column"
    pos = My >= 0
    Fb1 = np.where(pos, Fbx_p["+"], Fbx_p["-"]) if not col else np.full(len(My), min(Fbx_p.values()))
    Fb1s = np.where(pos, Fbx_star["+"], Fbx_star["-"]) if not col else np.full(len(My), min(Fbx_star.values()))
    Fb1ss = np.where(pos, Fbx_ss["+"], Fbx_ss["-"]) if not col else np.full(len(My), min(Fbx_ss.values()))
    shear_fac = 1.5 if S["kind"] == "rect" else 4.0 / 3.0
    fvz = shear_fac * np.abs(F["Vz"]) / A / to_mpa
    fvy = shear_fac * np.abs(F["Vy"]) / A / to_mpa
    ftor = np.abs(F["T"]) / S["Wt"] / to_mpa
    rows = [_row("tension", ft_.max() / Ft_p, "3.8.1"), _row("compression", fc_.max() / Fc_p, "3.6.3, 3.7.1"),
            _row("bending_strong", np.max(fb1 / Fb1), "3.3.1, 3.3.3"), _row("bending_weak", fb2.max() / Fby_p, "3.3.1"),
            _row("shear_z", fvz.max() / Fvx_p, "3.4.2"), _row("shear_y", fvy.max() / Fvy_p, "3.4.2"),
            _row("torsion", ftor.max() / Fvx_p, "3.4 (torsion stress against Fv', no NDS rule)")]
    if fc_.max() > 0:
        rows.append(_row("slenderness", max(sl1, sl2) / 50.0, "3.7.1.4 (le/d <= 50)"))
    if ft_.max() > 0:
        r1 = ft_ / Ft_p + fb1 / Fb1s + fb2 / Fby_p
        r2 = np.maximum(fb1 - ft_, 0.0) / Fb1ss + fb2 / Fby_p
        rows.append(_row("bending_tension", np.max(np.where(fN > 0, np.maximum(r1, r2), 0.0)), "3.9.1"))
    with np.errstate(divide="ignore", invalid="ignore"):
        d1 = 1 - fc_ / FcE1
        d2 = 1 - fc_ / FcE2 - (fb1 / FbE) ** 2
        r = (fc_ / Fc_p) ** 2 + fb1 / (Fb1 * d1) + np.where(fb2 > 0, fb2 / (Fby_p * d2), 0.0)
        r = np.where((d1 <= 0) | ((d2 <= 0) & (fb2 > 0)), np.inf, r)
    rows.append(_row("bending_compression" if fc_.max() > 0 else "bending_biaxial", np.max(np.where(fN <= 0, r, 0.0)), "3.9.2 (3.9-3)"))
    if fc_.max() > 0 and fb1.max() > 0:
        rows.append(_row("bending_compression_limit", np.max(fc_ / FcE2 + (fb1 / FbE) ** 2), "3.9.2 (3.9-4)"))
    Edef = V["Ex"] * V["CM"]["E"] * Ct["E"] * Ci["E"] * to_mpa
    w = _deflection(m, dg, Edef)
    extra = {}
    creep = "a long-term share %.2f of the case deflection" % min(max(_num(o["long_term"], 1.0), 0.0), 1.0)
    if w is not None:
        wlt, creep = _long_term(m, w, o, Edef)
        wt = w + (V["Kcr"] - 1) * wlt
        li, lf = max(_num(o["limit_live"], 360), 1.0), max(_num(o["limit_total"], 240), 1.0)
        rows += [_row("deflection_inst", w / (L / li), "3.5.1 (L/%g)" % li), _row("deflection_fin", wt / (L / lf), "3.5.2 (Kcr %.1f, L/%g)" % (V["Kcr"], lf))]
        extra.update({"w_inst_mm": round(w, 2), "w_fin_mm": round(wt, 2)})
    extra.update(_summary(m, F))
    extra.update({"grade": grade, "type": typ, "profile": S["label"], "method": "LRFD" if lrfd else "ASD", "load_time": lt, "CD": None if lrfd else CD, "lambda": lam if lrfd else None,
                  "CM": V["CM"], "Ct": Ct, "CF": round(V["CF_b"], 3), "Cfu": round(V["Cfu"], 3), "Ci": Ci["F"], "Cr": Cr, "CL": round(CL, 3), "CV": round(CV, 3), "CP": round(CP, 3),
                  "RB": round(RB, 2), "Fb_prime_MPa": round(min(Fbx_p.values()) * to_mpa, 2), "Fc_prime_MPa": round(Fc_p * to_mpa, 2), "Fv_prime_MPa": round(Fvx_p * to_mpa, 2),
                  "Ft_prime_MPa": round(Ft_p * to_mpa, 2), "Emin_prime_MPa": round(Ecol * to_mpa, 0), "table": V["table"]})
    if V.get("nominal"):
        extra["nominal"] = V["nominal"]
    text = ("NDS 2018 %s: %s (%s) %s, reference values from the NDS Supplement %s%s; %s; wet service %s, temperature %s; size factor CF %.2f, flat use Cfu %.2f on weak-axis bending, "
            "incising %s, repetitive member %s; beam stability CL from the unbraced length klt %.2f times the length with the any-loading effective lengths of Table 3.3.3%s; "
            "column stability CP about both axes with ky %.2f and kz %.2f (c = %.2f)%s; shear checked on the full member length; torsion has no NDS rule and is compared with Fv'; "
            "deflections rescaled to E' from the analysis, bending only, measured from the member chord, with Kcr %.1f on %s; CL and CP are applied whatever the analysis order; "
            "bearing perpendicular to grain, notches and connections are not checked.") % (
        "LRFD" if lrfd else "ASD", grade, typ, S["label"], V["table"], " (nominal %s)" % V["nominal"] if V.get("nominal") else "",
        "time effect factor %.2f with KF and resistance factors of Table 4.3.1 or 5.3.1" % lam if lrfd else "load duration factor CD %.2f" % CD,
        "yes" if wet else "no", temp, V["CF_b"], V["Cfu"], "yes" if Ci["F"] < 1 else "no", "yes" if Cr > 1 else "no", klt,
        ", glulam volume factor CV not combined with CL" if V["kind"] == "glulam" else "", ky, kz, V["c"],
        ", round members as the square of equal area" if S["kind"] == "circle" else "", V["Kcr"], creep)
    return _finish(m, CODES["US"], rows, extra, text)


def assumptions(family="EN"):
    if str(family).upper() == "US":
        return ("NDS 2018, LRFD unless ASD is chosen: reference values from the NDS Supplement Tables 4A, 4B, 4D and 5A with CD or the time effect factor, CM, Ct, CF, Cfu, Ci, Cr, "
                "CL, CV and CP; solid rectangular and round sections only; deflection limits L/360 short term and L/240 total with Kcr unless set; bearing, notches and "
                "connections are not checked. Each member row lists its own factors.")
    return ("EN 1995-1-1 with the recommended values: EN 338 and EN 14080 characteristic values, kmod and kdef by service class and load-duration class (medium and "
            "service class 1 unless set), gamma_M 1.3 solid and 1.25 glulam, kh, kcr 0.67, km, kc and kcrit; solid rectangular and round sections only; deflection limits "
            "L/300 instantaneous and L/250 final unless set; bearing, notches and connections are not checked. Each member row lists its own factors.")


def check(m, e, dg, L, opts, mat, family):
    o = {k: v for k, v in DEFAULTS.items() if k not in ("class", "grade")}
    o.update({k: v for k, v in (opts or {}).items() if v is not None and v != ""})
    if isinstance(mat, str) and not o.get("material_name"):
        o["material_name"] = mat
    if str(family or "EN").upper() == "US":
        return check_us(m, e, dg, float(L), o)
    return check_en(m, e, dg, float(L), o)
