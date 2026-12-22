import math

import numpy as np

from app.site.tin import SiteError

G = 9.81
KU = 0.376
SPLASH = {"p50": (2.22, 4.03, -0.65, 0.06), "curved vane": (1.76, 3.12, -0.45, 0.03)}


def kirpich(length_m: float, slope: float) -> float:
    return 0.0195 * max(length_m, 0.0) ** 0.77 * max(slope, 1e-6) ** -0.385


def travel(seg: dict, rain=None) -> float:
    k = str(seg.get("type") or "")
    L, s = float(seg.get("length_m") or 0.0), float(seg.get("slope_percent") or 0.0) / 100.0
    if L <= 0 or s <= 0:
        raise SiteError("Each stretch of a flow path has a length and a slope above zero.")
    if k == "sheet":
        n, p2 = float(seg.get("n") or 0.15), float(seg.get("p2_mm") or 50.0)
        if L > 100.0:
            raise SiteError("Sheet flow turns into shallow flow within 100 m; split the stretch.")
        return 0.091 * (n * L) ** 0.8 / (math.sqrt(p2) * s ** 0.4) * 60.0
    if k == "shallow":
        v = (6.196 if seg.get("paved") else 4.918) * math.sqrt(s)
        return L / v / 60.0
    if k == "channel":
        n, r = float(seg.get("n") or 0.03), float(seg.get("radius_m") or 0.3)
        return L / (r ** (2.0 / 3.0) * math.sqrt(s) / n) / 60.0
    if k == "kirpich":
        return kirpich(L, s)
    if k == "overland":
        c = float(seg.get("c") if seg.get("c") is not None else 0.4)
        return 3.26 * (1.1 - c) * math.sqrt(L) / (s * 100.0) ** (1.0 / 3.0)
    if k == "wave":
        if rain is None:
            raise SiteError("The kinematic wave needs a rainfall curve; enter one first.")
        n, t = float(seg.get("n") or 0.15), 10.0
        for _ in range(100):
            t1 = 6.92 / float(rain(t)) ** 0.4 * (n * L / math.sqrt(s)) ** 0.6
            if abs(t1 - t) < 1e-6:
                break
            t = t1
        return t
    raise SiteError("A stretch of flow is sheet, shallow, channel, kirpich, overland or wave.")


def concentration(segs: list, rain=None, least: float = 5.0) -> dict:
    if not segs:
        raise SiteError("Give the flow path as one stretch or more.")
    t = [travel(s, rain) for s in segs]
    return {"minutes": [round(x, 3) for x in t], "tc_min": round(max(sum(t), least), 3), "sum_min": round(sum(t), 3)}


def _fit(t: np.ndarray, i: np.ndarray) -> dict:
    from scipy.optimize import minimize_scalar

    def solve(b):
        A = np.c_[np.ones(len(t)), -np.log(t + b)]
        x, *_ = np.linalg.lstsq(A, np.log(i), rcond=None)
        return x, float(((A @ x - np.log(i)) ** 2).sum())

    if len(t) < 2:
        raise SiteError("A curve needs two durations or more.")
    b = 0.0
    if len(t) >= 3:
        r = minimize_scalar(lambda v: solve(v)[1], bounds=(0.0, 60.0), method="bounded", options={"xatol": 1e-9})
        b = float(r.x) if r.fun < solve(0.0)[1] else 0.0
    x, _ = solve(b)
    a, c = math.exp(x[0]), float(x[1])
    back = a / (t + b) ** c
    return {"a": round(a, 4), "b": round(b, 4), "c": round(c, 5), "worst_percent": round(float(np.abs(back / i - 1.0).max() * 100.0), 2)}


def set_idf(St: dict, raw: dict) -> dict:
    out = {"name": str(raw.get("name") or "Rainfall")[:60], "curves": {}}
    if raw.get("table"):
        t = [float(x) for x in raw["table"].get("minutes") or []]
        if len(t) < 2 or min(t) <= 0 or sorted(set(t)) != t:
            raise SiteError("The durations of a rainfall table rise from line to line, in minutes above zero.")
        for y, row in (raw["table"].get("years") or {}).items():
            i = [float(x) for x in row]
            if len(i) != len(t) or min(i) <= 0:
                raise SiteError("Return period %s needs one intensity above zero for each duration." % y)
            out["curves"][str(y)] = {"minutes": t, "mm_h": i, **_fit(np.array(t), np.array(i))}
    for y, c in (raw.get("equation") or {}).items():
        a, b, k = float(c.get("a") or 0.0), float(c.get("b") or 0.0), float(c.get("c") or 0.0)
        if a <= 0 or b < 0 or k <= 0:
            raise SiteError("An intensity curve is a / (t + b)^c with a and c above zero.")
        out["curves"][str(y)] = {"a": a, "b": b, "c": k}
    if not out["curves"]:
        raise SiteError("Give a table of durations and intensities, or the numbers a, b and c of the curve.")
    St["idf"] = out
    return out


def curve(St: dict, years=None, fitted: bool = False):
    idf = St.get("idf")
    if not idf:
        raise SiteError("Enter the rainfall curve first.")
    y = str(years or next(iter(idf["curves"])))
    c = idf["curves"].get(y)
    if c is None:
        raise SiteError("The rainfall has no %s year curve; it has %s." % (y, ", ".join(idf["curves"])))
    if c.get("minutes") and not fitted:
        lt, li = np.log(c["minutes"]), np.log(c["mm_h"])
        return lambda t: float(np.exp(np.interp(math.log(max(t, 1e-3)), lt, li)))
    return lambda t: c["a"] / (max(t, 0.0) + c["b"]) ** c["c"]


def spread(q: float, sl: float, sx: float, n: float) -> float:
    return (q * n / (KU * sx ** (5.0 / 3.0) * math.sqrt(sl))) ** 0.375 if q > 0 else 0.0


def inlet(q: float, it: dict) -> dict:
    sx, sl, n = float(it.get("sx_percent") or 2.0) / 100.0, float(it.get("sl_percent") or 1.0) / 100.0, float(it.get("n") or 0.016)
    kind, where = str(it.get("type") or "grate"), str(it.get("place") or "grade")
    L, W = float(it.get("length_m") or 0.9), float(it.get("width_m") or 0.6)
    clog = float(it.get("clog_percent") or 0.0) / 100.0
    if kind not in ("grate", "curb", "combination", "slot") or where not in ("grade", "sag"):
        raise SiteError("An inlet is a grate, a curb opening, a combination or a slot, on grade or in a sag.")
    if min(sx, sl, n, L, W) <= 0 or not 0 <= clog < 1:
        raise SiteError("Inlet sizes and slopes are above zero, and clogging is under 100 percent.")
    out = {"type": kind, "place": where, "flow_l_s": q * 1000.0}
    if where == "sag":
        d = _sag_depth(q, kind, L, W, clog, float(it.get("height_m") or 0.15), float(it.get("open") or 0.5))
        lim = float(it.get("max_depth_m") or 0.15)
        out.update(depth_mm=d * 1000.0, spread_m=d / sx, caught_l_s=q * 1000.0, passed_l_s=0.0, efficiency=1.0, over=d > lim)
        return out
    T = spread(q, sl, sx, n)
    d = T * sx
    v = q / (0.5 * T * d) if q > 0 else 0.0
    out.update(spread_m=T, depth_mm=d * 1000.0, velocity_m_s=v)
    if q <= 0:
        out.update(caught_l_s=0.0, passed_l_s=0.0, efficiency=1.0)
        return out

    def side(q_, sx_, length):
        lt = 0.817 * q_ ** 0.42 * sl ** 0.3 * (1.0 / (n * sx_)) ** 0.6
        return (1.0 if length >= lt else 1.0 - (1.0 - length / lt) ** 1.8), lt

    def grate(q_, length):
        t = spread(q_, sl, sx, n)
        w = W * (1.0 - clog)
        e0 = 1.0 if t <= w else 1.0 - (1.0 - w / t) ** (8.0 / 3.0)
        vv = q_ / (0.5 * t * t * sx)
        a, b, c, e = SPLASH.get(str(it.get("grate") or "curved vane"), SPLASH["curved vane"])
        lf = length / 0.3048
        v0 = (a + b * lf + c * lf ** 2 + e * lf ** 3) * 0.3048
        rf = min(1.0, 1.0 - 0.295 * max(vv - v0, 0.0))
        rs = 1.0 / (1.0 + 0.0828 * vv ** 1.8 / (sx * length ** 2.3))
        return max(rf, 0.0) * e0 + rs * (1.0 - e0), {"frontal": e0, "splash_m_s": v0, "side": rs}

    dep, wd = float(it.get("depression_mm") or 0.0) / 1000.0, W
    if kind in ("curb", "slot"):
        se = sx
        if dep > 0:
            e0 = 1.0 if T <= wd else 1.0 - (1.0 - wd / T) ** (8.0 / 3.0)
            se = sx + dep / wd * e0
        e, lt = side(q, se, L * (1.0 - clog))
        out["full_length_m"] = lt
    elif kind == "grate":
        e, more = grate(q, L)
        out.update(more)
    else:
        up = max(float(it.get("curb_length_m") or L) - L, 0.0)
        e1, lt = side(q, sx, up) if up > 0 else (0.0, 0.0)
        e2, more = grate(q * (1.0 - e1), L) if e1 < 1.0 else (1.0, {})
        e = e1 + (1.0 - e1) * e2
        out.update(more)
    out.update(efficiency=e, caught_l_s=e * q * 1000.0, passed_l_s=(1.0 - e) * q * 1000.0)
    return out


def _sag_depth(q: float, kind: str, L: float, W: float, clog: float, h: float, opening: float) -> float:
    L, A = L * (1.0 - clog), L * W * opening * (1.0 - clog)
    P = L + 2.0 * W * (1.0 - clog)

    def cap(d):
        g = min(1.66 * P * d ** 1.5, 0.67 * A * math.sqrt(2 * G * d))
        c = 1.60 * L * d ** 1.5 if d <= h else min(1.60 * L * d ** 1.5, 0.67 * h * L * math.sqrt(2 * G * max(d - h / 2.0, 0.0)))
        return {"grate": g, "combination": g + c, "curb": c, "slot": min(1.4 * L * d ** 1.5, 0.8 * L * W * math.sqrt(2 * G * d))}[kind]

    lo, hi = 0.0, 0.01
    while cap(hi) < q and hi < 50.0:
        hi *= 2.0
    for _ in range(60):
        m = (lo + hi) / 2.0
        lo, hi = (m, hi) if cap(m) < q else (lo, m)
    return hi if q > 0 else 0.0


def inlets(St: dict, rain, inlet_min: float = 10.0) -> dict:
    todo = {k: s for k, s in St["structures"].items() if s.get("inlet")}
    if not todo:
        raise SiteError("Give one structure or more an inlet first.")
    came, rows, left = {k: 0.0 for k in todo}, [], dict(todo)
    down = {p["from"]: p["to"] for p in St["pipes"].values() if p["to"] in todo}
    goes = {k: s["inlet"].get("bypass_to") or down.get(k) for k, s in todo.items()}
    wait = {k: sum(1 for to in goes.values() if to == k) for k in todo}
    while left:
        k = next((k for k in left if wait[k] <= 0), None)
        if k is None:
            raise SiteError("The bypass flow of these inlets runs in a circle: %s." % ", ".join(left))
        s = left.pop(k)
        c = s.get("catchment") or {}
        i = float(rain(float(c.get("tc_min") or inlet_min)))
        q = float(c.get("c", 0.0)) * i * float(c.get("area_ha", 0.0)) / 360.0 + came[k]
        r = inlet(q, s["inlet"])
        to = goes[k]
        if to in wait:
            came[to] += r["passed_l_s"] / 1000.0
            wait[to] -= 1
        notes = []
        if s["inlet"].get("max_spread_m") and r["spread_m"] > float(s["inlet"]["max_spread_m"]):
            notes.append("spread over the limit")
        if r.get("over"):
            notes.append("ponds deeper than the limit")
        if r["passed_l_s"] > 0.05 and to not in todo:
            notes.append("bypass flow has no next inlet")
        rows.append({"structure": k, "from_bypass_l_s": round(came[k] * 1000.0, 2), **{a: round(b, 3) if isinstance(b, float) else b for a, b in r.items()}, "to": to or "", "notes": notes})
    return {"inlets": rows}


def outflow(outs: list, h: float) -> float:
    q = 0.0
    for o in outs:
        k, e = str(o.get("type") or ""), float(o.get("level_m") or 0.0)
        d = h - e
        if k == "infiltration":
            q += float(o.get("mm_h") or 0.0) * float(o.get("area_m2") or 0.0) / 3.6e6 if h > 0 else 0.0
            continue
        if d <= 0:
            continue
        if k in ("orifice", "pipe"):
            D = float(o.get("diameter_mm") or 0.0) / 1000.0
            A = math.pi * D * D / 4.0
            c = float(o.get("c") or (0.9 if k == "pipe" else 0.6))
            head = d if o.get("head") == "invert" else (d - D / 2.0 if d >= D else d / 2.0)
            part = 1.0
            if d < D and o.get("head") != "invert":
                t = math.acos(1.0 - 2.0 * d / D)
                part = (t - math.sin(t) * math.cos(t)) / math.pi
            q += c * A * part * math.sqrt(2 * G * head)
        elif k == "weir":
            q += float(o.get("c") or 1.70) * float(o.get("length_m") or 0.0) * d ** 1.5
        elif k == "vnotch":
            q += 8.0 / 15.0 * float(o.get("c") or 0.58) * math.sqrt(2 * G) * math.tan(math.radians(float(o.get("angle") or 90.0)) / 2.0) * d ** 2.5
        elif k == "pump":
            q += float(o.get("l_s") or 0.0) / 1000.0
        else:
            raise SiteError("A pond outlet is a pipe, orifice, weir, vnotch, pump or infiltration.")
    return q


def stage_storage(raw: dict) -> list:
    if raw.get("stages"):
        rows = [[float(h), float(v)] for h, v in raw["stages"]]
        if len(rows) < 2 or rows[0][1] != 0 or any(b[0] <= a[0] or b[1] <= a[1] for a, b in zip(rows, rows[1:])):
            raise SiteError("Stages rise from an empty pond: depth in m and storage in m³ on each line, starting at 0 storage.")
        return rows
    h, z = float(raw.get("depth_m") or 0.0), float(raw.get("side_slope") or 0.0)
    if h <= 0:
        raise SiteError("Give the pond a depth above zero.")
    out = [[0.0, 0.0]]
    ring = raw.get("outline")
    if ring:
        import pyclipper

        pts = [(int(round(p[0] * 10)), int(round(p[1] * 10))) for p in ring]
        areas = []
        for i in range(21):
            off = pyclipper.PyclipperOffset(5.0)
            off.AddPath(pts, pyclipper.JT_MITER, pyclipper.ET_CLOSEDPOLYGON)
            got = off.Execute(-z * (h - h * i / 20.0) * 10000.0)
            areas.append(sum(pyclipper.Area(p) for p in got) / 1e8)
        if areas[0] <= 0:
            raise SiteError("The side slopes meet before the pond reaches that depth; make it shallower or steeper.")
        areas = [abs(a) for a in areas]
    else:
        a, b = float(raw.get("length_m") or 0.0), float(raw.get("width_m") or 0.0)
        if a <= 0 or b <= 0:
            raise SiteError("Give the pond an outline, a table of stages, or a bottom length and width.")
        areas = [(a + 2 * z * h * i / 20.0) * (b + 2 * z * h * i / 20.0) for i in range(21)]
    v, d = 0.0, h / 20.0
    for i in range(1, 21):
        A0, A1 = areas[i - 1], areas[i]
        v += d / 3.0 * (A0 + A1 + math.sqrt(A0 * A1))
        out.append([d * i, v])
    return out


def inflow(raw: dict, St: dict | None = None) -> list:
    if raw.get("inflow"):
        rows = [[float(t), float(q)] for t, q in raw["inflow"]]
        if len(rows) < 2 or any(b[0] <= a[0] for a, b in zip(rows, rows[1:])):
            raise SiteError("The inflow is a list of times in minutes, rising, and flows in l/s.")
        return rows
    qp, tc = raw.get("peak_l_s"), float(raw.get("tc_min") or 15.0)
    dur = float(raw.get("minutes") or tc)
    if qp in (None, ""):
        c, a = float(raw.get("c") or 0.0), float(raw.get("area_ha") or 0.0)
        if c <= 0 or a <= 0:
            raise SiteError("Give the inflow as a table, a peak, or a catchment with its area and runoff coefficient.")
        i = float(raw["intensity"]) if raw.get("intensity") else curve(St or {}, raw.get("years"))(max(dur, tc))
        qp = c * i * a / 0.36
    qp = float(qp)
    if dur <= tc:
        return [[0.0, 0.0], [tc, qp], [2.0 * tc, 0.0]]
    return [[0.0, 0.0], [tc, qp], [dur, qp], [dur + tc, 0.0]]


def detention(raw: dict, St: dict | None = None) -> dict:
    stages = stage_storage(raw)
    outs = raw.get("outlets") or []
    if not outs:
        raise SiteError("Give the pond one outlet or more.")
    qin = inflow(raw, St)
    H = np.array([s[0] for s in stages])
    V = np.array([s[1] for s in stages])
    top = float(H[-1])
    hs = np.unique(np.r_[np.linspace(0.0, top, 801), H, [min(max(float(o.get("level_m") or 0.0), 0.0), top) for o in outs]])
    vs = np.interp(hs, H, V)
    if raw.get("stages") is None and len(H) > 3:
        from scipy.interpolate import PchipInterpolator

        vs = PchipInterpolator(H, V)(hs)
    qs = np.array([outflow(outs, float(h)) for h in hs])
    t = np.array([r[0] for r in qin])
    q = np.array([r[1] for r in qin]) / 1000.0
    dt = float(raw.get("step_min") or max(min(float(np.diff(t).min()), 5.0) / 5.0, 0.05))
    if dt <= 0:
        raise SiteError("The time step is above zero minutes.")
    end = float(raw.get("until_min") or t[-1] * 3.0)
    n = min(int(math.ceil(end / dt)), 20000)
    lhs = 2.0 * vs / (dt * 60.0) + qs
    start = float(raw.get("start_m") or 0.0)
    h, o = start, float(np.interp(start, hs, qs))
    v = float(np.interp(start, hs, vs))
    rows = [[0.0, float(q[0]), o, h, v]]
    over = False
    fl = lambda x: float(np.interp(x, t, q, left=0.0, right=0.0))
    for k in range(1, n + 1):
        t1 = k * dt
        want = fl(t1 - dt) + fl(t1) + 2.0 * v / (dt * 60.0) - o
        if want > lhs[-1]:
            over = True
        h = float(np.interp(want, lhs, hs))
        o, v = float(np.interp(want, lhs, qs)), float(np.interp(want, lhs, vs))
        if want > lhs[-1]:
            o = want - 2.0 * v / (dt * 60.0)
        rows.append([t1, fl(t1), o, h, v])
        if t1 > t[-1] and o < 1e-7 * max(float(q.max()), 1e-9):
            break
    a = np.array(rows)
    i = int(a[:, 2].argmax())
    allow = raw.get("allowed_l_s")
    vol = float(np.trapezoid(q, t * 60.0))
    keep = max(1, len(rows) // 240)
    return {"peak_in_l_s": round(float(q.max()) * 1000.0, 2), "peak_out_l_s": round(float(a[i, 2]) * 1000.0, 2), "peak_out_min": round(float(a[i, 0]), 2), "depth_m": round(float(a[:, 3].max()), 4), "storage_m3": round(float(a[:, 4].max()), 2),
            "full_m3": round(float(vs[-1]), 2), "inflow_m3": round(vol, 2), "overtops": over, "allowed_l_s": float(allow) if allow not in (None, "") else None, "meets": None if allow in (None, "") else bool(a[i, 2] * 1000.0 <= float(allow) + 1e-9),
            "step_min": dt, "rows": [[round(r[0], 3), round(r[1] * 1000.0, 3), round(r[2] * 1000.0, 3), round(r[3], 4), round(r[4], 2)] for r in rows[::keep]],
            "stages": [[round(float(x), 4), round(float(np.interp(x, hs, vs)), 3), round(float(np.interp(x, hs, qs)) * 1000.0, 3)] for x in np.linspace(0.0, top, 11)]}
