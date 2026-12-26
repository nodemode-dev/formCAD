import json
import math
import os

from app.building import detailing as DT
from app.building import joints as J
from app.building import model as M
from app.building import steel as S
from app.building import steelhold

BOLT_FUB = {"4.6": 400.0, "4.8": 400.0, "5.6": 500.0, "5.8": 500.0, "6.8": 600.0, "8.8": 800.0, "10.9": 1000.0}
BOLT_ALPHA_V = {"4.6": 0.6, "5.6": 0.6, "8.8": 0.6}
STRESS_AREA = {12: 84.3, 14: 115.0, 16: 157.0, 18: 192.0, 20: 245.0, 22: 303.0, 24: 353.0, 27: 459.0, 30: 561.0, 33: 694.0, 36: 817.0}
STEEL = {"S235": (235.0, 360.0, 0.80), "S275": (275.0, 430.0, 0.85), "S355": (355.0, 490.0, 0.90), "S420": (420.0, 520.0, 1.00), "S460": (460.0, 540.0, 1.00),
         "A36": (250.0, 400.0, 0.80), "A992": (345.0, 450.0, 0.90), "A572-50": (345.0, 450.0, 0.90), "A500-C": (345.0, 425.0, 0.90)}
THICK = {"S235": (215.0, 360.0), "S275": (255.0, 410.0), "S355": (335.0, 470.0), "S420": (390.0, 520.0), "S460": (430.0, 540.0)}
THICK.update({k: v[:2] for k, v in STEEL.items() if k not in THICK})


def _steel(grade: str, t: float = 0.0) -> tuple:
    name = str(grade).upper().replace(" ", "")
    key = next((k for k in STEEL if name.startswith(k)), "S355")
    return (*THICK[key], STEEL[key][2]) if t > 40.0 else STEEL[key]


def _area(d: float) -> float:
    return STRESS_AREA.get(int(round(d)), 0.78 * math.pi * d * d / 4.0)


CLAUSES = (("bolt bearing on the", "3.6.1, Table 3.4"), ("bolt shear and tension combined", "3.6.1, Table 3.4"), ("bolt shear", "3.6.1, Table 3.4"), ("bolt tension", "3.6.1, Table 3.4"), ("flange bolts in shear", "3.6.1, Table 3.4"),
           ("web bolts in shear", "3.6.1, Table 3.4 and 3.12"), ("block tearing", "3.10.2"), ("beam web torn out", "3.10.2"), ("brace at the bolts (one leg)", "3.10.3"), ("fillet welds", "4.5.3.3"), ("welds of the", "4.5.3.3"),
           ("plate in bending at the bolts", "6.2.4, Table 6.2"), ("angles in bending", "6.2.4, Table 6.2"), ("column flange in bending", "6.2.6.4"), ("moment on the bolt rows", "6.2.7.2"), ("beam flange and web in compression", "6.2.6.7"),
           ("column web panel in shear", "6.2.6.1"), ("column web in compression", "6.2.6.2"), ("beam web in tension", "6.2.6.8"), ("concrete", "6.2.5"), ("base shear", "6.2.2"), ("anchors in shear and tension", "6.2.2"), ("anchors in tension", "6.2.6.12"),
           ("base plate in bending", "6.2.6.11"), ("plate shear", "EN 1993-1-1, 6.2.6"), ("beam web in shear", "EN 1993-1-1, 6.2.6"), ("plate in bending", "EN 1993-1-1, 6.2.5"), ("plate opening at the fold", "EN 1993-1-1, 6.2.5"),
           ("plate in tension", "EN 1993-1-1, 6.2.3"), ("flange plate in tension", "EN 1993-1-1, 6.2.3"), ("member flange at the holes", "EN 1993-1-1, 6.2.3"), ("brace at the bolts (web only)", "EN 1993-1-1, 6.2.3"),
           ("gusset in tension", "EN 1993-1-1, 6.2.3"), ("column section under the plate", "EN 1993-1-1, 6.2.4"), ("flange plate in compression", "EN 1993-1-1, 6.3.1"), ("gusset in compression", "EN 1993-1-1, 6.3.1"))


def clause(check: str) -> str:
    """Where the rule of a check stands; a number alone is one of EN 1993-1-8."""
    at = next((c for name, c in CLAUSES if check.startswith(name)), "")
    return at if at.startswith("EN") or not at else "EN 1993-1-8, " + at


def _row(cid: str, check: str, demand: float, resist: float, unit: str, detail: str = "") -> dict:
    u =abs(demand) / resist if resist > 1e-9 else (0.0 if abs(demand) < 1e-9 else float("inf"))
    return {"connection": cid, "check": check, "check_id": "_".join("".join(c if c.isalnum() else " " for c in check.lower()).split()), "demand": round(abs(demand), 2), "resistance": round(resist, 2), "unit": unit,
            "utilisation": round(u, 3) if math.isfinite(u) else None, "ok": bool(u <= 1.0), "detail": detail, "clause": clause(check)}


FACTORS = {"gM0": 1.0, "gM1": 1.0, "gM2": 1.25, "gC": 1.5, "acc": 1.0, "fck": 30.0, "bj": 2.0 / 3.0, "spread": 1.5, "friction": 0.2}
LIMITS = {"gM0": (0.8, 2.0), "gM1": (0.8, 2.0), "gM2": (0.8, 2.5), "gC": (1.0, 3.0), "acc": (0.5, 1.0), "fck": (8.0, 100.0), "bj": (0.3, 1.0), "spread": (1.0, 3.0), "friction": (0.0, 0.6)}
WORDS = {"gM0": "steel section, gamma M0", "gM1": "buckling, gamma M1", "gM2": "bolts, welds and net sections, gamma M2", "gC": "concrete, gamma C", "acc": "long-term effect on concrete, alpha cc", "fck": "concrete cylinder strength fck (N/mm2)", "bj": "grout, beta j",
         "spread": "spread of load into the foundation, alpha", "friction": "friction under a base plate"}
RECOMMENDED = "Recommended values"
LEFT_OUT = {
    "endplate": ["bending of the column web when the plate is bolted to it", "frame continuity: V, N and M are the forces you give"],
    "moment": ["rotation stiffness", "T-stub lengths near stiffeners use the plain, safe pattern"],
    "fin": ["bending of the column web behind the plate"],
    "clip": ["bending of the column web behind the angles"],
    "bent": ["twist of the plate between the two bolt rows", "bending of the column web behind the plate"],
    "cap": ["the beam that sits on the plate"],
    "splice": ["packs of different thickness"],
    "baseplate": ["anchor length and pull-out from the concrete", "bending about both axes at once"],
    "gusset": ["the column web behind the gusset"],
}


def _sets_path() -> str:
    from app.core import config

    return os.path.join(str(config.data_dir()), "connection-factors.json")


def factor_sets() -> dict:
    out = {RECOMMENDED: dict(FACTORS)}
    try:
        with open(_sets_path(), encoding="utf-8") as fh:
            raw = json.load(fh)
        for k, v in (raw or {}).items():
            if isinstance(v, dict) and k != RECOMMENDED:
                out[str(k)[:60]] = _clean_factors(v)
    except (OSError, ValueError, AttributeError, M.BuildingError):
        pass
    return out


def _clean_factors(raw: dict) -> dict:
    return {k: M.num(raw.get(k, FACTORS[k]), WORDS[k], *LIMITS[k]) for k in FACTORS}


def save_factors(name: str, raw: dict) -> dict:
    name = str(name or "").strip()[:60]
    if not name or name == RECOMMENDED:
        raise M.BuildingError("Give your set of factors its own name, such as the country and year of the annex.")
    values = _clean_factors(raw)
    keep = {k: v for k, v in factor_sets().items() if k != RECOMMENDED}
    keep[name] = values
    _write_sets(keep)
    return {"name": name, "values": values}


def drop_factors(name: str) -> None:
    keep = {k: v for k, v in factor_sets().items() if k != RECOMMENDED}
    if name not in keep:
        raise KeyError("No set of factors %s." % name)
    del keep[name]
    _write_sets(keep)


def _write_sets(keep: dict) -> None:
    tmp = _sets_path() + ".part"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(keep, fh, indent=1)
    os.replace(tmp, _sets_path())


def use_factors(h: dict, name: str, raw: dict | None = None) -> dict:
    if raw is None:
        got = factor_sets().get(name)
        if got is None:
            raise KeyError("No set of factors %s." % name)
        raw = got
    h.setdefault("project", {})["connection_factors"] = {"name": str(name or RECOMMENDED)[:60], "values": _clean_factors(raw)}
    return h["project"]["connection_factors"]


def factors(h: dict) -> dict:
    cur = (h.get("project") or {}).get("connection_factors") or {}
    return {"name": cur.get("name") or RECOMMENDED, "values": {**FACTORS, **(cur.get("values") or {})}}


def _member(h: dict, mid: str) -> dict:
    e = h["elements"][mid]
    p = DT._i(e["profile"])
    fy, fu, _b = _steel(e.get("grade") or "S355")
    prof = {**e["profile"], "r": p["r"]}
    A = S.area(prof)
    hw = p["d"] - 2.0 * p["tf"]
    av = max(A - 2.0 * p["w"] * p["tf"] + (p["tw"] + 2.0 * p["r"]) * p["tf"], hw * p["tw"]) if e["profile"]["kind"] == "i" else p["d"] * 2.0 * e["profile"].get("t", p["tw"])
    return {**p, "fy": fy, "fu": fu, "A": A, "av": av, "kind": e["profile"]["kind"], "profile": e["profile"], "id": mid}


def _turn(cid: str, name: str, load: float, use: float) -> dict:
    return _row(cid, name, load, load / use if use > 1e-9 else float("inf"), "kN") if load > 1e-9 else _row(cid, name, 0.0, 1.0, "kN")


def _group(pts: list, V: float, N: float, m: float) -> list:
    j = sum(x * x + y * y for x, y in pts) or 1.0
    n = len(pts)
    return [(N / n - m * y / j, V / n + m * x / j) for x, y in pts]


def _bolt(cn: dict, g: dict) -> dict:
    b = cn["bolts"]
    fub, A = BOLT_FUB.get(b["grade"], 800.0), _area(b["d"])
    return {"d": b["d"], "d0": DT.d0(b["d"]), "fub": fub, "fv": BOLT_ALPHA_V.get(b["grade"], 0.5) * fub * A / g["gM2"] / 1000.0, "ft": 0.9 * fub * A / g["gM2"] / 1000.0, "A": A}


def _held(cid: str, what: str, loads: list, bo: dict, t: float, fu: float, e1: float, e2: float, p1: float, p2: float, g: dict, share: float = 1.0) -> dict:
    ver = J.bearing(bo["d"], bo["d0"], t, fu, bo["fub"], e1, e2, p1, p2, g["gM2"]) / 1000.0
    hor = J.bearing(bo["d"], bo["d0"], t, fu, bo["fub"], e2, e1, p2, p1, g["gM2"]) / 1000.0
    worst = max(loads, key=lambda f: math.hypot(f[0] / max(hor, 1e-9), f[1] / max(ver, 1e-9)))
    use = share * math.hypot(worst[0] / max(hor, 1e-9), worst[1] / max(ver, 1e-9))
    return _turn(cid, "bolt bearing on the " + what, share * math.hypot(*worst), use)


def _ring(m: dict) -> float:
    if m["kind"] == "i":
        return (2.0 * m["w"] - m["tw"]) * m["d"]
    if m["kind"] == "circle":
        return math.pi * m["w"] ** 2 / 4.0
    return m["d"] * m["w"] + m["d"] ** 2 / 3.0


def _weld_row(cid: str, cn: dict, L: float, hgt: float, V: float, N: float, m: float, fu: float, beta: float, g: dict, z: float = 0.0) -> dict:
    a = cn["weld"] / math.sqrt(2.0)
    fw = fu / (math.sqrt(3.0) * beta * g["gM2"]) * a * L / 1000.0
    z = z or L * hgt / 6.0
    return _row(cid, "fillet welds", math.hypot(V / L, abs(N) / L + (m / z if z else 0.0)) * L, fw, "kN")


def check(h: dict, cn: dict) -> list:
    f = cn.get("forces") or {}
    V, N, Mo = abs(f.get("V", 0.0)), f.get("N", 0.0), abs(f.get("M", 0.0))
    if V == 0 and N == 0 and Mo == 0:
        return []
    g = factors(h)["values"]
    return {"fin": _fin, "clip": _clip, "bent": _bent, "endplate": _endplate, "moment": _moment, "cap": _cap, "splice": _splice, "gusset": _gusset, "baseplate": _base}[cn["type"]](h, cn, V, N, Mo, g)


def _beam_web(cid: str, bm: dict, cn: dict, V: float, N: float, loads: list, bo: dict, g: dict, share: float = 1.0, shift: float = 0.0) -> list:
    b, e = cn["bolts"], cn["edge"]
    rows, cols = b["rows"], b["cols"]
    span = (rows - 1) * b["pitch"]
    cuts = [c for c in _cuts(cn, bm) if c["type"] == "cope"]
    top = bm["d"] / 2.0 - span / 2.0 - sum(c["depth"] for c in cuts if c["flange"] == "top") - shift
    p1 = b["pitch"] if rows > 1 else math.inf
    p2 = b["gauge"] if cols > 1 else math.inf
    tw, d0 = bm["tw"], bo["d0"]
    out = [_held(cid, "beam web", loads, bo, tw, bm["fu"], max(top, 1.0) if cuts else math.inf, e, p1, p2, g, share)]
    left = bm["d"] - sum(c["depth"] for c in cuts)
    av = 0.9 * left * tw if cuts else bm["av"]
    out.append(_row(cid, "beam web in shear", V, min(av * bm["fy"] / (math.sqrt(3.0) * g["gM0"]), max(av - rows * d0 * tw, 0.0) * bm["fu"] / (math.sqrt(3.0) * g["gM2"])) / 1000.0, "kN"))
    wide = (cols - 1) * b["gauge"] + e
    if V > 0:
        out.append(_row(cid, "block tearing of the beam web", V, J.block_shear(tw, wide, max(top, 1.0) + span, cols, rows, d0, bm["fy"], bm["fu"], g["gM0"], g["gM2"]) / 1000.0, "kN"))
    if N > 0:
        out.append(_row(cid, "beam web torn out by the axial force", N, J.block_tension(tw, span, wide, rows, cols, d0, bm["fy"], bm["fu"], g["gM0"], g["gM2"]) / 1000.0, "kN"))
    return out


def _cuts(cn: dict, bm: dict) -> list:
    return [c for c in (bm.get("cuts") or []) if c["end"] == cn.get("end")]


def _sides(h: dict, cn: dict) -> tuple:
    sup, bm = _member(h, cn["members"][0]), _member(h, cn["members"][1])
    bm["cuts"] = h["elements"][cn["members"][1]].get("cuts") or []
    return sup, bm, DT._seat(h, cn)


def _fin(h: dict, cn: dict, V: float, N: float, Mo: float, g: dict) -> list:
    cid, b, e = cn["id"], cn["bolts"], cn["edge"]
    bo = _bolt(cn, g)
    _sup, bm, _s = _sides(h, cn)
    rows, cols, t, d0 = b["rows"], b["cols"], cn["plate"]["t"], bo["d0"]
    fy, fu, beta = _steel(cn["plate"]["grade"])
    first = sum(DT.fin_start(cn, _s, DT.fin_side(_s))) + cn["slot"] / 2.0
    z = first + (cols - 1) * b["gauge"] / 2.0
    pts = [((i - (cols - 1) / 2.0) * b["gauge"], (j - (rows - 1) / 2.0) * b["pitch"]) for i in range(cols) for j in range(rows)]
    m = Mo * 1000.0 + V * z
    loads = _group(pts, V, N, m)
    hgt = cn["plate"]["h"] or (rows - 1) * b["pitch"] + 2.0 * e
    e1 = (hgt - (rows - 1) * b["pitch"]) / 2.0
    p1, p2 = b["pitch"] if rows > 1 else math.inf, b["gauge"] if cols > 1 else math.inf
    out = [_row(cid, "bolt shear (most loaded bolt)", max(math.hypot(*q) for q in loads), bo["fv"], "kN"), _held(cid, "plate", loads, bo, t, fu, e1, e, p1, p2, g)]
    out.append(_row(cid, "plate shear (gross and net)", V, min(J.gross_shear(hgt, t, fy, g["gM0"]), J.net_shear(hgt, t, rows, d0, fu, g["gM2"])) / 1000.0, "kN"))
    out.append(_row(cid, "block tearing of the plate", V, J.block_shear(t, (cols - 1) * b["gauge"] + e, hgt - e1, cols, rows, d0, fy, fu, g["gM0"], g["gM2"]) / 1000.0, "kN"))
    w = t * hgt * hgt / 6.0
    resist = w * fy / g["gM0"]
    if first > t / 0.15:
        fp = J.lateral_strength(2.8 * math.sqrt(first * hgt / (1.5 * t * t)), fy)
        resist = min(resist, w * fp / (0.6 * g["gM1"]))
    out.append(_row(cid, "plate in bending", m / 1000.0, resist / 1e6, "kNm"))
    if N > 0:
        out.append(_row(cid, "plate in tension (gross, net and block)", N, min(J.plate_tension(hgt, t, rows, d0, fy, fu, g["gM0"], g["gM2"]), J.block_tension(t, (rows - 1) * b["pitch"], (cols - 1) * b["gauge"] + e, rows, cols, d0, fy, fu, g["gM0"], g["gM2"])) / 1000.0, "kN"))
    out += _beam_web(cid, bm, cn, V, N, loads, bo, g, shift=DT.plate_shift(_s, cn["end"], hgt, first + e + (cols - 1) * b["gauge"]))
    if cn["weld"] > 0:
        out.append(_weld_row(cid, cn, 2.0 * hgt, hgt, V, N, m, fu, beta, g))
    return out


def _clip(h: dict, cn: dict, V: float, N: float, Mo: float, g: dict) -> list:
    cid, b, e, an = cn["id"], cn["bolts"], cn["edge"], cn["angle"]
    bo = _bolt(cn, g)
    sup, bm, s = _sides(h, cn)
    rows, t, d0 = b["rows"], an["t"], bo["d0"]
    fy, fu, _beta = _steel(cn["plate"]["grade"])
    H = (rows - 1) * b["pitch"] + 2.0 * e
    ya = cn["gap"] + (an["a"] - cn["gap"] + t) / 2.0
    yb = (an["b"] + t) / 2.0
    p1 = b["pitch"] if rows > 1 else math.inf
    ys = [(0.0, (j - (rows - 1) / 2.0) * b["pitch"]) for j in range(rows)]
    web = _group(ys, V, N, Mo * 1000.0 + V * ya)
    out = [_row(cid, "bolt shear (most loaded bolt)", max(math.hypot(*q) for q in web), 2.0 * bo["fv"], "kN"), _held(cid, "angles", web, bo, t, fu, e, an["a"] - ya, p1, math.inf, g, 0.5)]
    out.append(_row(cid, "bolt shear at the support", V / (2.0 * rows), 0.8 * bo["fv"], "kN"))
    out.append(_held(cid, "support", [(0.0, V / (2.0 * rows))], bo, s["drill"], sup["fu"], math.inf, math.inf, p1, math.inf, g))
    out.append(_row(cid, "plate shear (gross and net)", V, 2.0 * min(J.gross_shear(H, t, fy, g["gM0"]), J.net_shear(H, t, rows, d0, fu, g["gM2"])) / 1000.0, "kN"))
    out.append(_row(cid, "block tearing of the angles", V, 2.0 * J.block_shear(t, an["a"] - ya, H - e, 1, rows, d0, fy, fu, g["gM0"], g["gM2"]) / 1000.0, "kN"))
    if N > 0:
        m = max(yb - 0.8 * t - t / 2.0, 5.0)
        ft, mode = J.tstub(H, t, fy, m, an["b"] - yb, 2.0 * rows * bo["ft"] * 1000.0, bo["d"], g["gM0"])
        out.append(_row(cid, "angles in bending", N, ft / 1000.0, "kN", "T-stub mode %d" % mode))
        out.append(_row(cid, "bolt tension at the support", N / (2.0 * rows), bo["ft"], "kN"))
        out.append(_row(cid, "bolt shear and tension combined", V / (2.0 * rows) / bo["fv"] + N / (2.0 * rows) / (1.4 * bo["ft"]), 1.0, "ratio"))
    return out + _beam_web(cid, bm, cn, V, N, web, bo, g)


def _bent(h: dict, cn: dict, V: float, N: float, Mo: float, g: dict) -> list:
    cid, b, e = cn["id"], cn["bolts"], cn["edge"]
    bo = _bolt(cn, g)
    sup, bm, s = _sides(h, cn)
    P = DT.all_parts(h).get(cid) or DT.parts(h, cn)
    pl = P["plates"][0]
    ls, lw = pl["fold"]["legs"]
    rows, t, d0, H = b["rows"], pl["t"], bo["d0"], pl["h"]
    fy, fu, _beta = _steel(cn["plate"]["grade"])
    p1 = b["pitch"] if rows > 1 else math.inf
    xw = [x + lw["w"] / 2.0 for x, _y in lw["holes"]]
    xs = ls["holes"][0][0] + ls["w"] / 2.0
    zw = sum(xw) / len(xw)
    cols = len({round(x, 3) for x in xw})
    web = _group([(x - zw, y) for x, (_x, y) in zip(xw, lw["holes"])], V, N, Mo * 1000.0 + V * zw)
    sups = _group([(0.0, y) for _x, y in ls["holes"]], V, 0.0, V * xs)
    out = [_row(cid, "bolt shear (most loaded bolt)", max(math.hypot(*q) for q in web), bo["fv"], "kN"), _held(cid, "plate", web, bo, t, fu, e, lw["w"] - max(xw), p1, b["gauge"] if cols > 1 else math.inf, g)]
    out.append(_row(cid, "bolt shear at the support", max(math.hypot(*q) for q in sups), 0.8 * bo["fv"], "kN"))
    out.append(_held(cid, "support", sups, bo, s["drill"], sup["fu"], math.inf, math.inf, p1, math.inf, g))
    out.append(_row(cid, "plate shear (gross and net)", V, min(J.gross_shear(H, t, fy, g["gM0"]), J.net_shear(H, t, rows, d0, fu, g["gM2"])) / 1000.0, "kN"))
    out.append(_row(cid, "block tearing of the plate", V, min(J.block_shear(t, lw["w"] - min(xw), H - e, cols, rows, d0, fy, fu, g["gM0"], g["gM2"]), J.block_shear(t, ls["w"] - xs, H - e, 1, rows, d0, fy, fu, g["gM0"], g["gM2"])) / 1000.0, "kN"))
    out.append(_row(cid, "plate in bending", V * max(zw, xs) / 1000.0, t * H * H / 6.0 * fy / g["gM0"] / 1e6, "kNm"))
    if N > 0:
        m = max(xs - t, 5.0)
        out.append(_row(cid, "plate opening at the fold", N, 2.0 * 0.25 * min(H, rows * J.cone_or_yield(m, ls["w"] - xs)) * t * t * fy / g["gM0"] / m / 1000.0, "kN"))
        out.append(_row(cid, "bolt tension at the support", N / rows * (1.0 + xs / max(ls["w"] - xs, 1.0)), bo["ft"], "kN"))
    return out + _beam_web(cid, bm, cn, V, N, web, bo, g)


def _endplate(h: dict, cn: dict, V: float, N: float, Mo: float, g: dict) -> list:
    cid, b = cn["id"], cn["bolts"]
    bo = _bolt(cn, g)
    sup, bm, s = _sides(h, cn)
    rows, cols, t, d0 = b["rows"], max(b["cols"], 1), cn["plate"]["t"], bo["d0"]
    n = rows * cols
    fy, fu, beta = _steel(cn["plate"]["grade"])
    pw = cn["plate"]["w"] or max(bm["w"] + 50.0, b["gauge"] * (cols - 1) + 2.0 * cn["edge"])
    ph = cn["plate"]["h"] or max(bm["d"] + 60.0, b["pitch"] * (rows - 1) + 2.0 * cn["edge"])
    e1, e2 = (ph - (rows - 1) * b["pitch"]) / 2.0, (pw - (cols - 1) * b["gauge"]) / 2.0
    lost, room = DT.over_top(h, s, ph)
    if lost > 0.5:
        rows = len([j for j in range(rows) if (j - (b["rows"] - 1) / 2.0) * b["pitch"] <= room - 1.2 * d0]) or 1
        n, ph = rows * cols, ph - lost
        e1 = min(e1, ph - e1 - (rows - 1) * b["pitch"])
    p1, p2 = b["pitch"] if rows > 1 else math.inf, b["gauge"] if cols > 1 else math.inf
    lever = max((rows - 1) * b["pitch"], b["pitch"])
    tension = max(N, 0.0) / n + Mo * 1000.0 / lever / cols
    out = [_row(cid, "bolt shear", V / n, bo["fv"], "kN"), _row(cid, "bolt tension (most loaded bolt)", tension, bo["ft"], "kN"), _row(cid, "bolt shear and tension combined", V / n / bo["fv"] + tension / (1.4 * bo["ft"]), 1.0, "ratio")]
    each = [(0.0, V / n)]
    out += [_held(cid, "plate", each, bo, t, fu, e1, e2, p1, p2, g), _held(cid, "support", each, bo, s["drill"], sup["fu"], math.inf, (sup["w"] - (cols - 1) * b["gauge"]) / 2.0 if s["face_kind"] == "flange" and s["kind"] == "column" else math.inf, p1, p2, g)]
    out.append(_row(cid, "plate shear (gross and net)", V, 2.0 * min(J.gross_shear(ph, t, fy, g["gM0"]), J.net_shear(ph, t, rows, d0, fu, g["gM2"])) / 1000.0, "kN"))
    out.append(_row(cid, "block tearing of the plate", V, 2.0 * J.block_shear(t, e2, ph - e1, 1, rows, d0, fy, fu, g["gM0"], g["gM2"]) / 1000.0, "kN"))
    out.append(_row(cid, "beam web in shear", V, bm["av"] * bm["fy"] / (math.sqrt(3.0) * g["gM0"]) / 1000.0, "kN"))
    a = cn["weld"] / math.sqrt(2.0)
    if N > 0 and cols >= 2:
        m = (b["gauge"] - bm["tw"]) / 2.0 - 0.8 * a * math.sqrt(2.0)
        ft, mode = J.tstub(min(J.rows_length(rows, b["pitch"], m, e2), ph), t, fy, m, e2, n * bo["ft"] * 1000.0, bo["d"], g["gM0"])
        out.append(_row(cid, "plate in bending at the bolts", N, ft / 1000.0, "kN", "T-stub mode %d" % mode))
        if s["face_kind"] == "flange" and sup["kind"] == "i":
            m = (b["gauge"] - sup["tw"]) / 2.0 - 0.8 * sup["r"]
            ec = (sup["w"] - b["gauge"]) / 2.0
            ft, mode = J.tstub(J.rows_length(rows, b["pitch"], m, ec), sup["tf"], sup["fy"], m, min(ec, e2), n * bo["ft"] * 1000.0, bo["d"], g["gM0"])
            out.append(_row(cid, "column flange in bending", N, ft / 1000.0, "kN", "T-stub mode %d" % mode))
        out.append(_row(cid, "beam web in tension", N, min(ph, bm["d"] - 2.0 * bm["tf"]) * bm["tw"] * bm["fy"] / g["gM0"] / 1000.0, "kN"))
    if cn["weld"] > 0:
        hw = bm["d"] - 2.0 * bm["tf"]
        out.append(_weld_row(cid, cn, 2.0 * hw, hw, V, N, Mo * 1000.0, min(fu, bm["fu"]), beta, g))
    return out


def _moment(h: dict, cn: dict, V: float, N: float, Mo: float, g: dict) -> list:
    cid, b, e = cn["id"], cn["bolts"], cn["edge"]
    bo = _bolt(cn, g)
    sup, bm, s = _sides(h, cn)
    t = cn["plate"]["t"]
    fy, fu, beta = _steel(cn["plate"]["grade"])
    ext = max(2.0 * e + 10.0, 80.0)
    ph = cn["plate"]["h"] or bm["d"] + 2.0 * ext
    gx = max(b["gauge"], bm["tw"] + 2.0 * (bo["d0"] + 20.0))
    pw = cn["plate"]["w"] or max(bm["w"] + 50.0, gx + 2.0 * e)
    yo, yi = bm["d"] / 2.0 + ext / 2.0, bm["d"] / 2.0 - bm["tf"] - e
    rows = [yo, yi] + [yi - (k + 1) * 2.0 * yi / (max(0, b["rows"] - 4) + 1) for k in range(max(0, b["rows"] - 4))]
    lost, room = DT.over_top(h, s, ph)
    if lost > 0.5:
        rows = [y for y in rows if y <= room - 1.2 * bo["d0"]]
        if not rows:
            raise DT.DetailError("The column ends too low for this end plate.")
    a = cn["weld"] / math.sqrt(2.0)
    pair = 2.0 * bo["ft"] * 1000.0
    e2 = (pw - gx) / 2.0
    m = (gx - bm["tw"]) / 2.0 - 0.8 * a * math.sqrt(2.0)
    mx = yo - bm["d"] / 2.0 - 0.8 * a * math.sqrt(2.0)
    ex = ph / 2.0 - yo
    column = s["face_kind"] == "flange" and sup["kind"] == "i"
    centre = -(bm["d"] - bm["tf"]) / 2.0
    comp = (bm["w"] * bm["tf"] * (bm["d"] - bm["tf"]) + bm["tw"] * (bm["d"] - 2.0 * bm["tf"]) ** 2 / 4.0) / (bm["d"] - bm["tf"]) * bm["fy"] / g["gM0"]
    limits = [("beam flange and web in compression", comp)]
    if column:
        shear = 0.9 * sup["fy"] * sup["av"] / (math.sqrt(3.0) * g["gM0"])
        limits.append(("column web panel in shear", shear))
        if not cn["stiffeners"]:
            limits.append(("column web in compression", J.web_compression(bm["tf"], a, t, sup["tf"], sup["r"], sup["tw"], sup["d"] - 2.0 * (sup["tf"] + sup["r"]), sup["av"], sup["fy"], g["gM0"], g["gM1"])))
    cap = min(v for _n, v in limits)
    forces, used, why = [], 0.0, "bolts in tension"
    for i, y in enumerate(sorted(rows, reverse=True)):
        arm = y - centre
        if arm < 0.1 * bm["d"]:
            continue
        if y > bm["d"] / 2.0:
            plate = J.tstub(J.outer_row(mx, ex, e2, gx, pw), t, fy, mx, ex, pair, bo["d"], g["gM0"])[0]
        else:
            plate = J.tstub(J.cone_or_yield(m, e2), t, fy, m, e2, pair, bo["d"], g["gM0"])[0]
        found = [("bolts in tension", pair), ("plate in bending", plate)]
        if column:
            mc, ec = (gx - sup["tw"]) / 2.0 - 0.8 * sup["r"], (sup["w"] - gx) / 2.0
            near = min((abs(y - o) for o in rows if o != y), default=math.inf)
            leff = min(J.cone_or_yield(mc, ec), J.cone_or_yield(mc, ec) / 2.0 + min(near / 2.0, room - y))
            found.append(("column flange in bending", J.tstub(leff, sup["tf"], sup["fy"], mc, min(ec, e2), pair, bo["d"], g["gM0"])[0]))
            found.append(("column web in tension", leff * sup["tw"] * sup["fy"] / g["gM0"] * 1.0 / math.sqrt(1.0 + 1.3 * (leff * sup["tw"] / sup["av"]) ** 2)))
        name, best = min(found, key=lambda q: q[1])
        if forces and forces[0][0] > 1.9 * pair / 2.0:
            best = min(best, forces[0][0] * arm / forces[0][1])
        if used + best > cap:
            best = max(cap - used, 0.0)
            name = min(limits, key=lambda q: q[1])[0]
        if not forces:
            why = name
        forces.append((best, arm))
        used += best
    resist = sum(q * arm for q, arm in forces) / 1e6
    arm = (bm["d"] - bm["tf"]) / 1000.0
    need = Mo + max(N, 0.0) * arm / 2.0
    out = [_row(cid, "moment on the bolt rows", need, resist, "kNm", why)]
    fc = Mo / arm + max(-N, 0.0) / 2.0
    for name, v in limits:
        out.append(_row(cid, name, fc, v / 1000.0, "kN"))
    n = min(2 * b["rows"], 6) if lost > 0.5 else 2 * b["rows"]
    low = [y for y in rows if y - centre >= 0.1 * bm["d"]]
    carry = (n - 2 * len(low)) * bo["fv"] + 2 * len(low) * bo["fv"] * 0.4 / 1.4
    out.append(_row(cid, "bolt shear", V, carry if Mo else n * bo["fv"], "kN"))
    each = [(0.0, V / n)]
    out.append(_held(cid, "plate", each, bo, t, fu, ex, e2, 2.0 * yi if yi > 0 else math.inf, gx, g))
    out.append(_row(cid, "beam web in shear", V, bm["av"] * bm["fy"] / (math.sqrt(3.0) * g["gM0"]) / 1000.0, "kN"))
    if cn["weld"] > 0:
        fw = min(fu, bm["fu"]) / (math.sqrt(3.0) * beta * g["gM2"]) * a / 1000.0
        out.append(_row(cid, "welds of the tension flange", Mo / arm + max(N, 0.0) / 2.0, fw * (2.0 * bm["w"] - bm["tw"] - 2.0 * bm["r"]), "kN"))
        out.append(_row(cid, "welds of the web", V, fw * 2.0 * (bm["d"] - 2.0 * bm["tf"] - 2.0 * bm["r"]), "kN"))
    return out


def _cap(h: dict, cn: dict, V: float, N: float, Mo: float, g: dict) -> list:
    cid = cn["id"]
    bo = _bolt(cn, g)
    P = DT.all_parts(h).get(cid) or DT.parts(h, cn)
    pl = P["plates"][0]
    col = _member(h, cn["members"][0])
    xs, ys = sorted({round(q["x"], 3) for q in pl["holes"]}), sorted({round(q["y"], 3) for q in pl["holes"]})
    n = len(pl["holes"])
    fy, fu, beta = _steel(cn["plate"]["grade"])
    lever = max(ys[-1] - ys[0], 1.0)
    tension = max(N, 0.0) / n + Mo * 1000.0 / lever / max(len(xs), 1)
    out = [_row(cid, "bolt tension (most loaded bolt)", tension, bo["ft"], "kN"), _row(cid, "bolt shear", V / n, bo["fv"], "kN"), _row(cid, "bolt shear and tension combined", V / n / bo["fv"] + tension / (1.4 * bo["ft"]), 1.0, "ratio")]
    e1, e2 = pl["h"] / 2.0 - ys[-1], pl["w"] / 2.0 - xs[-1]
    out.append(_held(cid, "plate", [(0.0, V / n)], bo, pl["t"], fu, e1, e2, ys[1] - ys[0] if len(ys) > 1 else math.inf, xs[1] - xs[0] if len(xs) > 1 else math.inf, g))
    a = cn["weld"] / math.sqrt(2.0)
    if tension > 0:
        m = max(xs[-1] - (col["tw"] / 2.0 if col["kind"] == "i" else col["w"] / 2.0) - 0.8 * a * math.sqrt(2.0), 5.0)
        ft, mode = J.tstub(J.cone_or_yield(m, e2), pl["t"], fy, m, e2, 2.0 * bo["ft"] * 1000.0, bo["d"], g["gM0"])
        out.append(_row(cid, "plate in bending at the bolts", 2.0 * tension, ft / 1000.0, "kN", "T-stub mode %d" % mode))
    if N < 0:
        out.append(_row(cid, "column section under the plate", -N, col["A"] * col["fy"] / g["gM0"] / 1000.0, "kN"))
    if cn["weld"] > 0:
        out.append(_weld_row(cid, cn, _around(col), col["d"], V, max(N, 0.0), Mo * 1000.0, min(fu, col["fu"]), beta, g, _ring(col)))
    return out


def _around(m: dict) -> float:
    if m["kind"] == "i":
        return 2.0 * m["d"] + 4.0 * m["w"] - 2.0 * m["tw"]
    if m["kind"] == "circle":
        return math.pi * m["w"]
    return 2.0 * (m["d"] + m["w"])


def _splice(h: dict, cn: dict, V: float, N: float, Mo: float, g: dict) -> list:
    cid, b, e = cn["id"], cn["bolts"], cn["edge"]
    bo = _bolt(cn, g)
    ms = [_member(h, m) for m in cn["members"]]
    p = min(ms, key=lambda q: q["A"])
    fy, fu, _beta = _steel(cn["plate"]["grade"])
    t, rows, cols, d0 = cn["plate"]["t"], b["rows"], max(b["cols"], 2), bo["d0"]
    share = p["w"] * p["tf"] / p["A"]
    ff = abs(N) * share + Mo * 1000.0 / (p["d"] - p["tf"])
    fw = abs(N) * (1.0 - 2.0 * share)
    gx = min(b["gauge"], p["w"] - 2.0 * e)
    n = rows * cols
    out = [_row(cid, "flange bolts in shear", ff / n, bo["fv"], "kN")]
    each = [(0.0, ff / n)]
    step = gx / max(cols - 1, 1)
    out.append(_held(cid, "flange plate", each, bo, t, fu, e, (p["w"] - gx) / 2.0, b["pitch"] if rows > 1 else math.inf, step, g))
    out.append(_held(cid, "member flange", each, bo, p["tf"], p["fu"], e, (p["w"] - gx) / 2.0, b["pitch"] if rows > 1 else math.inf, step, g))
    if N > 0 or Mo > 0:
        out.append(_row(cid, "flange plate in tension (gross and net)", ff, J.plate_tension(p["w"], t, cols, d0, fy, fu, g["gM0"], g["gM2"]) / 1000.0, "kN"))
        out.append(_row(cid, "member flange at the holes", ff, J.plate_tension(p["w"], p["tf"], cols, d0, p["fy"], p["fu"], g["gM0"], g["gM2"]) / 1000.0, "kN"))
    if N < 0 or Mo > 0:
        slender = (cn["gap"] + 2.0 * e) * 0.5 / (t / math.sqrt(12.0)) / (93.9 * math.sqrt(235.0 / fy))
        out.append(_row(cid, "flange plate in compression", ff, J.buckling_curve_c(slender) * p["w"] * t * fy / g["gM1"] / 1000.0, "kN"))
    hw = p["d"] - 2.0 * p["tf"] - 2.0 * p["r"] - 10.0
    wr = max(1, int((hw - 2.0 * e) // b["pitch"]) + 1)
    pts = [((i - (rows - 1) / 2.0) * b["pitch"], (j - (wr - 1) / 2.0) * b["pitch"]) for i in range(rows) for j in range(wr)]
    z = cn["gap"] / 2.0 + e + (rows - 1) * b["pitch"] / 2.0
    loads = _group(pts, V, fw, V * z)
    p2 = b["pitch"] if rows > 1 else math.inf
    p1 = b["pitch"] if wr > 1 else math.inf
    out.append(_row(cid, "web bolts in shear (most loaded bolt)", max(math.hypot(*q) for q in loads), 2.0 * bo["fv"], "kN"))
    out.append(_held(cid, "web plates", loads, bo, t, fu, (hw - (wr - 1) * b["pitch"]) / 2.0, e, p1, p2, g, 0.5))
    out.append(_held(cid, "member web", loads, bo, p["tw"], p["fu"], math.inf, e, p1, p2, g))
    if V > 0:
        out.append(_row(cid, "plate shear (gross and net)", V, 2.0 * min(J.gross_shear(hw, t, fy, g["gM0"]), J.net_shear(hw, t, wr, d0, fu, g["gM2"])) / 1000.0, "kN"))
    return out


def _gusset(h: dict, cn: dict, V: float, N: float, Mo: float, g: dict) -> list:
    cid, b, e = cn["id"], cn["bolts"], cn["edge"]
    bo = _bolt(cn, g)
    br = _member(h, cn["members"][1])
    one_leg = br["kind"] == "angle"
    rows, cols, t, d0 = b["rows"], 1 if one_leg else min(max(b["cols"], 1), 2), cn["plate"]["t"], bo["d0"]
    fy, fu, beta = _steel(cn["plate"]["grade"])
    gx = b["gauge"] if cols == 2 else 0.0
    toe = br["d"] - DT.back_mark(br["d"]) if one_leg else math.inf
    pts = [((k - (cols - 1) / 2.0) * gx, (r - (rows - 1) / 2.0) * b["pitch"]) for r in range(rows) for k in range(cols)]
    loads = _group(pts, N, V, Mo * 1000.0)
    p1, p2 = b["pitch"] if rows > 1 else math.inf, gx if cols > 1 else math.inf
    out = [_row(cid, "bolt shear (most loaded bolt)", max(math.hypot(*q) for q in loads), bo["fv"], "kN"), _held(cid, "plate", loads, bo, t, fu, e, e, p1, p2, g), _held(cid, "brace web", loads, bo, br["tw"], br["fu"], e, toe, p1, p2, g)]
    wide = J.whitmore(rows, cols, b["pitch"], gx)
    span = (rows - 1) * b["pitch"] + e
    P = DT.all_parts(h).get(cid) or DT.parts(h, cn)
    pl = P["plates"][0]
    wide = min(max(wide, 2.0 * e if rows == 1 else wide), max(pl["w"], pl["h"]))
    if N > 0:
        out.append(_row(cid, "gusset in tension on its effective width", N, min(wide * t * fy / g["gM0"], 0.9 * max(wide - cols * d0, 0.0) * t * fu / g["gM2"]) / 1000.0, "kN"))
        if cols > 1:
            out.append(_row(cid, "block tearing of the gusset", N, J.block_tension(t, gx, span, cols, rows, d0, fy, fu, g["gM0"], g["gM2"]) / 1000.0, "kN"))
            out.append(_row(cid, "block tearing of the brace web", N, J.block_tension(br["tw"], gx, span, cols, rows, d0, br["fy"], br["fu"], g["gM0"], g["gM2"]) / 1000.0, "kN"))
        if one_leg:
            out.append(_row(cid, "brace at the bolts (one leg)", N, min(J.one_leg(rows, b["pitch"], d0, toe, br["A"], br["tw"], br["fu"], g["gM2"]), br["A"] * br["fy"] / g["gM0"]) / 1000.0, "kN"))
        else:
            lag = max(br["A"] - 2.0 * br["w"] * br["tf"] - cols * d0 * br["tw"], 0.0)
            out.append(_row(cid, "brace at the bolts (web only)", N, 0.9 * lag * br["fu"] / g["gM2"] / 1000.0, "kN"))
    if N < 0:
        s = DT._seat(h, cn)
        far = max(0.0, min(q["x"] for q in pl["holes"]) + pl["w"] / 2.0) / max(abs(float((s["along"] * s["n"]).sum())), 0.2)
        slender = 0.65 * far / (t / math.sqrt(12.0)) / (93.9 * math.sqrt(235.0 / fy))
        out.append(_row(cid, "gusset in compression on its effective width", -N, J.buckling_curve_c(slender) * wide * t * fy / g["gM1"] / 1000.0, "kN"))
    if cn["weld"] > 0:
        out.append(_weld_row(cid, cn, 2.0 * pl["h"], pl["h"], V, N, Mo * 1000.0, fu, beta, g))
    return out


def _base(h: dict, cn: dict, V: float, N: float, Mo: float, g: dict) -> list:
    cid = cn["id"]
    bo = _bolt(cn, g)
    P = DT.all_parts(h).get(cid) or DT.parts(h, cn)
    pl = P["plates"][0]
    col = _member(h, cn["members"][0])
    t, w, hb = pl["t"], pl["w"], pl["h"]
    fy, fu, beta = _steel(cn["plate"]["grade"], t)
    fjd = g["bj"] * g["spread"] * g["acc"] * g["fck"] / g["gC"]
    c = J.spread(t, fy, fjd, g["gM0"])
    ys = sorted({round(q["y"], 3) for q in pl["holes"]})
    xs = sorted({round(q["x"], 3) for q in pl["holes"]})
    n = len(pl["holes"])
    row = n // max(len(ys), 1)
    shape = {**col["profile"], "tw": col["tw"], "tf": col["tf"]}
    out = []
    a = cn["weld"] / math.sqrt(2.0)
    pull = 0.0
    zc = (col["d"] - col["tf"]) / 2.0
    zt = ys[-1]
    if Mo * 1000.0 > 1e-9 and Mo * 1000.0 > max(-N, 0.0) * zc:
        pull = (Mo * 1000.0 + N * zc) / (zt + zc)
        press = pull - N
        area = min(col["w"] + 2.0 * c, w) * min(col["tf"] + 2.0 * c, 2.0 * (hb / 2.0 - zc))
        out.append(_row(cid, "concrete under the compressed flange", press, fjd * area / 1000.0, "kN"))
        pull, each = max(pull, 0.0), max(pull, 0.0) / max(row, 1)
    else:
        each = max(N, 0.0) / n
        if N < 0 or Mo > 0:
            lost = 1.0 - min(2.0 * (Mo * 1000.0 / max(-N, 1e-9)) / col["d"], 0.95) if N < 0 else 0.0
            out.append(_row(cid, "concrete bearing under the plate", max(-N, 0.0), fjd * J.footprint(shape, col["A"], c, w, hb) * max(lost, 0.0) / 1000.0, "kN"))
        pull = max(N, 0.0)
    if each > 0:
        out.append(_row(cid, "anchors in tension", each, bo["ft"], "kN"))
        m = max(zt - col["d"] / 2.0 - 0.8 * a * math.sqrt(2.0), 5.0)
        ex, e2 = hb / 2.0 - zt, w / 2.0 - xs[-1]
        gauge = xs[-1] - xs[0]
        if zt > col["d"] / 2.0:
            leff = J.outer_row(m, ex, e2, gauge, w)
        else:
            m = max(xs[-1] - col["tw"] / 2.0 - 0.8 * a * math.sqrt(2.0), 5.0)
            leff = J.cone_or_yield(m, e2)
        bend = 2.0 * 0.25 * leff * t * t * fy / g["gM0"] / m
        out.append(_row(cid, "base plate in bending at the anchors", each * max(row, 1), min(bend, row * bo["ft"] * 1000.0) / 1000.0, "kN"))
    if V > 0:
        fyb = {"4.6": 240.0, "5.6": 300.0, "8.8": 640.0, "10.9": 900.0}.get(cn["bolts"]["grade"], 640.0)
        one = min((0.44 - 0.0003 * min(fyb, 640.0)) * bo["fub"] * bo["A"] / g["gM2"] / 1000.0, bo["fv"])
        out.append(_row(cid, "base shear (friction and anchors)", V, g["friction"] * max(-N, 0.0) + n * one, "kN"))
        out.append(_row(cid, "anchors in shear and tension", (max(V - g["friction"] * max(-N, 0.0), 0.0) / n) / one + each / (1.4 * bo["ft"]), 1.0, "ratio"))
    if cn["weld"] > 0:
        out.append(_weld_row(cid, cn, _around(col), col["d"], V, max(N, 0.0), Mo * 1000.0, min(fu, col["fu"]), beta, g, _ring(col)))
    return out


@steelhold.steady
def all_rows(h: dict) -> list:
    out = []
    for e in sorted(h["elements"].values(), key=lambda x: x["id"]):
        if e["kind"] == "connection":
            try:
                out += check(h, e)
            except (KeyError, IndexError, DT.DetailError):
                out.append({**_row(e["id"], "the connection does not fit its members", 1.0, 0.0, "ratio"), "ok": False})
    return out


def left_out(h: dict) -> list:
    kinds = sorted({e["type"] for e in h["elements"].values() if e["kind"] == "connection" and any((e.get("forces") or {}).values())})
    return [{"type": k, "label": DT.LABELS[k], "not_checked": LEFT_OUT[k]} for k in kinds if k in LEFT_OUT]


def worst(h: dict, cn: dict) -> dict | None:
    rows = [r for r in check(h, cn) if r["utilisation"] is not None] if cn["type"] in LEFT_OUT else []
    return max(rows, key=lambda r: r["utilisation"]) if rows else None
