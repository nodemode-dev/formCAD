import math

from app.building import detailing as DT

GAMMA_M0 = 1.0
GAMMA_M2 = 1.25
BOLT_FUB = {"4.6": 400.0, "4.8": 400.0, "5.6": 500.0, "5.8": 500.0, "6.8": 600.0, "8.8": 800.0, "10.9": 1000.0}
BOLT_ALPHA_V = {"4.6": 0.6, "5.6": 0.6, "8.8": 0.6}
STRESS_AREA = {12: 84.3, 14: 115.0, 16: 157.0, 18: 192.0, 20: 245.0, 22: 303.0, 24: 353.0, 27: 459.0, 30: 561.0, 33: 694.0, 36: 817.0}
STEEL = {"S235": (235.0, 360.0, 0.80), "S275": (275.0, 430.0, 0.85), "S355": (355.0, 490.0, 0.90), "S420": (420.0, 520.0, 1.00), "S460": (460.0, 540.0, 1.00)}
SHEAR_PLANES = {"clip": 2, "splice": 2}
CONCRETE_FCD = 20.0


def _steel(grade: str) -> tuple:
    return STEEL.get(str(grade).upper()[:4], STEEL["S355"])


def _area(d: float) -> float:
    return STRESS_AREA.get(int(round(d)), 0.78 * math.pi * d * d / 4.0)


def _row(cid: str, check: str, demand: float, resist: float, unit: str) -> dict:
    u = abs(demand) / resist if resist > 1e-9 else (0.0 if abs(demand) < 1e-9 else float("inf"))
    return {"connection": cid, "check": check, "check_id": "_".join("".join(c if c.isalnum() else " " for c in check.lower()).split()), "demand": round(abs(demand), 2), "resistance": round(resist, 2), "unit": unit,
            "utilisation": round(u, 3) if math.isfinite(u) else None, "ok": bool(u <= 1.0)}


def check(h: dict, cn: dict) -> list:
    f = cn.get("forces") or {}
    V, N, Mo = abs(f.get("V", 0.0)), f.get("N", 0.0), abs(f.get("M", 0.0))
    if V == 0 and N == 0 and Mo == 0:
        return []
    cid = cn["id"]
    b = cn["bolts"]
    grade = b["grade"]
    fub = BOLT_FUB.get(grade, 800.0)
    av = BOLT_ALPHA_V.get(grade, 0.5)
    d = b["d"]
    dh = DT.d0(d)
    A = _area(d)
    rows, cols = b["rows"], b["cols"]
    n = rows * cols
    fy, fu, beta = _steel(cn["plate"]["grade"])
    t = cn["angle"]["t"] if cn["type"] == "clip" else cn["plate"]["t"]
    planes = SHEAR_PLANES.get(cn["type"], 1)
    out = []
    fv = av * fub * A / GAMMA_M2 / 1000.0 * planes
    ft = 0.9 * fub * A / GAMMA_M2 / 1000.0
    xs = [(c - (cols - 1) / 2.0) * b["gauge"] for c in range(cols)]
    ys = [(r - (rows - 1) / 2.0) * b["pitch"] for r in range(rows)]
    pts = [(x, y) for x in xs for y in ys]
    if cn["type"] in ("fin", "clip", "splice", "gusset"):
        ecc = cn["gap"] + cn["edge"] if cn["type"] in ("fin", "clip") else 0.0
        m_tot = Mo * 1000.0 + V * ecc
        j = sum(x * x + y * y for x, y in pts) or 1.0
        worst = 0.0
        for x, y in pts:
            fx = N / n + m_tot * (-y) / j
            fy_ = V / n + m_tot * x / j
            worst = max(worst, math.hypot(fx, fy_))
        out.append(_row(cid, "bolt shear (most loaded bolt)", worst, fv, "kN"))
        e1 = e2 = cn["edge"]
        p1 = b["pitch"] if rows > 1 else 3.75 * dh
        ab = min(e1 / (3.0 * dh), p1 / (3.0 * dh) - 0.25, fub / fu, 1.0)
        k1 = min(2.8 * e2 / dh - 1.7, 2.5)
        fb = max(k1, 0.0) * max(ab, 0.0) * fu * d * t / GAMMA_M2 / 1000.0
        out.append(_row(cid, "bolt bearing on the plate", worst / (planes if cn["type"] == "clip" else 1), fb, "kN"))
        hgt = (rows - 1) * b["pitch"] + 2.0 * cn["edge"]
        net = max(hgt - rows * dh, 0.0) * t
        gross = hgt * t
        vr = min(gross * fy / (math.sqrt(3.0) * GAMMA_M0), 0.9 * net * fu / (math.sqrt(3.0) * GAMMA_M2)) / 1000.0
        out.append(_row(cid, "plate shear (gross and net)", V, vr * (2 if cn["type"] == "clip" else 1), "kN"))
    if cn["type"] in ("endplate", "moment", "baseplate", "cap", "splice"):
        lever = max((rows - 1) * b["pitch"], b["pitch"]) if Mo else 1.0
        tension = max(N, 0.0) / n + (Mo * 1000.0 / lever / max(cols, 1) if Mo else 0.0)
        shear = V / n
        out.append(_row(cid, "bolt tension (most loaded bolt)", tension, ft, "kN"))
        if cn["type"] != "splice":
            out.append(_row(cid, "bolt shear", shear, fv, "kN"))
        combined = shear / fv + tension / (1.4 * ft)
        out.append(_row(cid, "bolt shear and tension combined", combined, 1.0, "ratio"))
    if cn["weld"] > 0 and cn["type"] in ("endplate", "moment", "fin", "baseplate", "cap", "gusset"):
        a = cn["weld"] / math.sqrt(2.0)
        hgt = cn["plate"]["h"] or ((rows - 1) * b["pitch"] + 2.0 * cn["edge"])
        L = 2.0 * hgt
        fw = fu / (math.sqrt(3.0) * beta * GAMMA_M2) * a * L / 1000.0
        ecc = cn["gap"] + cn["edge"] if cn["type"] == "fin" else 0.0
        z = L * hgt / 6.0
        stress = math.hypot(V / L, abs(N) / L + (Mo * 1000.0 + V * ecc) / z if z else 0.0) * L
        out.append(_row(cid, "fillet welds", stress, fw, "kN"))
    if cn["type"] == "baseplate" and N < 0:
        w = cn["plate"]["w"] or 400.0
        hb = cn["plate"]["h"] or 400.0
        out.append(_row(cid, "concrete bearing under the plate", -N, CONCRETE_FCD * w * hb / 1000.0 * 2.0 / 3.0 * 1.5, "kN"))
    return out


def all_rows(h: dict) -> list:
    out = []
    for e in sorted(h["elements"].values(), key=lambda x: x["id"]):
        if e["kind"] == "connection":
            out += check(h, e)
    return out
