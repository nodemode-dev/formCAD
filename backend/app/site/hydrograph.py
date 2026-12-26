"""A storm followed through a drainage network in time: rain, runoff, unit hydrograph, pipes and ponds."""
import math

import numpy as np

from app.site import drainage as Dr
from app.site.roads import _order, full_flow
from app.site.tin import SiteError

DAY = {
    "I": ((0, 0), (2, .035), (4, .076), (6, .125), (7, .156), (8, .194), (8.5, .219), (9, .254), (9.5, .303), (9.75, .362), (10, .515), (10.5, .583), (11, .624), (11.5, .654), (11.75, .669), (12, .682), (12.5, .706), (13, .727), (13.5, .748), (14, .767), (16, .830), (20, .926), (24, 1)),
    "IA": ((0, 0), (2, .050), (4, .116), (6, .206), (7, .268), (8, .425), (8.5, .480), (9, .520), (9.5, .550), (9.75, .564), (10, .577), (10.5, .601), (11, .624), (11.5, .645), (11.75, .655), (12, .664), (12.5, .683), (13, .701), (13.5, .719), (14, .736), (16, .801), (20, .913), (24, 1)),
    "II": ((0, 0), (2, .022), (4, .048), (6, .080), (7, .098), (8, .120), (8.5, .133), (9, .147), (9.5, .163), (9.75, .172), (10, .181), (10.5, .204), (11, .235), (11.5, .283), (11.75, .357), (12, .663), (12.5, .735), (13, .772), (13.5, .799), (14, .820), (16, .880), (20, .952), (24, 1)),
    "III": ((0, 0), (2, .020), (4, .043), (6, .072), (7, .089), (8, .115), (8.5, .130), (9, .148), (9.5, .167), (9.75, .178), (10, .189), (10.5, .216), (11, .250), (11.5, .298), (11.75, .339), (12, .500), (12.5, .702), (13, .751), (13.5, .785), (14, .811), (16, .886), (20, .957), (24, 1)),
}
UNIT = ((0, 0), (.1, .03), (.2, .1), (.3, .19), (.4, .31), (.5, .47), (.6, .66), (.7, .82), (.8, .93), (.9, .99), (1, 1), (1.1, .99), (1.2, .93), (1.3, .86), (1.4, .78), (1.5, .68), (1.6, .56), (1.7, .46), (1.8, .39), (1.9, .33), (2, .28), (2.2, .207), (2.4, .147), (2.6, .107), (2.8, .077), (3, .055), (3.2, .04), (3.4, .029), (3.6, .021), (3.8, .015), (4, .011), (4.5, .005), (5, 0))


def rainfall(raw: dict, St: dict, dt: float) -> tuple:
    """Rain in mm that falls in each step of dt minutes, and its name."""
    kind = str(raw.get("storm") or "blocks")
    if kind in DAY:
        depth = float(raw.get("depth_mm") or 0.0)
        if depth <= 0:
            raise SiteError("Give the depth of rain that falls in 24 hours, in mm.")
        t, p = zip(*DAY[kind])
        c = np.interp(np.arange(0.0, 1440.0 + dt / 2, dt) / 60.0, t, p) * depth
        c[-1] = depth
        return np.diff(c), "24 hour storm of type %s" % kind
    if kind == "table":
        rows = [[float(a), float(b)] for a, b in raw.get("rain") or []]
        if len(rows) < 2 or any(b[0] <= a[0] or b[1] < a[1] for a, b in zip(rows, rows[1:])):
            raise SiteError("A rain table lists minutes, rising, and the depth fallen until then in mm.")
        t, p = zip(*rows)
        n = int(math.ceil((t[-1] - t[0]) / dt - 1e-9))
        return np.diff(np.interp(t[0] + np.arange(n + 1) * dt, t, p)), "rain table"
    if kind not in ("blocks", "even"):
        raise SiteError("A storm is blocks, even, table, or one of the 24 hour types %s." % ", ".join(DAY))
    long = float(raw.get("minutes") or 60.0)
    if not dt <= long <= 10080:
        raise SiteError("A storm lasts from one time step to seven days.")
    n = int(round(long / dt))
    if raw.get("intensity") not in (None, ""):
        i = float(raw["intensity"])
        rate = lambda t: i
    else:
        rate = Dr.curve(St, raw.get("years"))
    if kind == "even":
        return np.full(n, rate(long) * dt / 60.0), "even rain"
    c = np.array([0.0] + [rate(k * dt) * k * dt / 60.0 for k in range(1, n + 1)])
    big = np.sort(np.maximum(np.diff(c), 0.0))[::-1]
    out, mid = np.zeros(n), (n - 1) // 2
    for i, v in enumerate(big):
        out[mid + (1 if i % 2 else -1) * ((i + 1) // 2) if 0 <= mid + (1 if i % 2 else -1) * ((i + 1) // 2) < n else (n - 1 if mid + 1 < n else 0)] += v
    return out, "blocks around the peak"


def runoff_steps(rain: np.ndarray, c: float, cn=None) -> np.ndarray:
    if cn in (None, ""):
        return rain * c
    from app.site.runoff import curve_number

    q = np.array([curve_number(p, float(cn)) for p in np.r_[0.0, np.cumsum(rain)]])
    return np.diff(q)


def unit_hydrograph(tc: float, dt: float) -> np.ndarray:
    """Shares of a unit of runoff that leave in each step, by the dimensionless hydrograph; they add up to one."""
    peak = dt / 2.0 + 0.6 * tc
    t, q = zip(*UNIT)
    n = int(math.ceil(5.0 * peak / dt)) + 1
    f = np.linspace(0.0, n * dt, n * 20 + 1)
    y = np.interp(f / peak, t, q)
    c = np.r_[0.0, np.cumsum((y[1:] + y[:-1]) / 2.0)]
    u = np.diff(c[::20])
    return u / u.sum()


def through_pipe(q: np.ndarray, d: float, slope: float, n: float, length: float, dt: float) -> tuple:
    """Kinematic wave through a round pipe of d mm. What it cannot take waits at its upper end. Returns outflow, held volume and the flow let in."""
    if slope <= 0:
        raise SiteError("A pipe has to fall towards its lower end before a storm can be followed through it.")
    dia = d / 1000.0
    th = np.linspace(0.0, 2.0 * math.acos(1.0 - 2.0 * 0.938), 400)
    full = full_flow(d, slope, n)[0]
    A = dia * dia / 8.0 * (th - np.sin(th))
    with np.errstate(divide="ignore", invalid="ignore"):
        Q = np.where(th > 0, full * (th - np.sin(th)) ** (5.0 / 3.0) / (2.0 * math.pi * np.maximum(th, 1e-12) ** (2.0 / 3.0)), 0.0)
    cap = float(Q[-1])
    parts = max(1, min(20, int(math.ceil(length / 1000.0 / max(cap / A[-1] * dt * 60.0, 0.1)))))
    dx, s = length / 1000.0 / parts, dt * 60.0
    out, held, let = np.zeros_like(q), np.zeros_like(q), np.zeros_like(q)
    a, wait = np.zeros(parts), 0.0
    rhs = A * dx + Q * s
    for k, v in enumerate(q):
        come = v + wait / s
        x = min(come, cap)
        wait = max(come - x, 0.0) * s
        held[k], let[k] = wait, x
        for i in range(parts):
            w = a[i] * dx + x * s
            y = float(np.interp(w, rhs, Q))
            a[i] = (w - y * s) / dx
            x = y
        out[k] = x
    return out, held, let


def through_pond(q: np.ndarray, spec: dict, dt: float) -> dict:
    stages = np.array(Dr.stage_storage(spec))
    outs = spec.get("outlets") or []
    if not outs:
        raise SiteError("Give the pond one outlet or more.")
    top = float(stages[-1, 0])
    h = np.unique(np.r_[np.linspace(0.0, top, 801), [min(max(float(o.get("level_m") or 0.0), 0.0), top) for o in outs]])
    v = np.interp(h, stages[:, 0], stages[:, 1])
    o = np.array([Dr.outflow(outs, float(x)) for x in h])
    s = dt * 60.0
    lhs = v + o * s
    out, deep, vol, over = np.zeros_like(q), np.zeros_like(q), 0.0, 0.0
    for k, x in enumerate(q):
        w = vol + x * s
        out[k] = float(np.interp(w, lhs, o))
        deep[k] = float(np.interp(w, lhs, h))
        vol = w - out[k] * s
        if w > lhs[-1]:
            spill = (w - lhs[-1]) / s
            out[k] += spill
            vol -= spill * s
            over += spill * s
    return {"out": out, "depth": deep, "left": vol, "over": over, "stored": float(np.interp(deep.max(), h, v))}


def route(St: dict, raw: dict) -> dict:
    net = str(raw.get("network") or "")
    pipes = [p for p in _order(St) if not net or p["network"] == net]
    fed = {k: s for k, s in St["structures"].items() if (s.get("catchment") or {}).get("area_ha") and (not net or s["network"] == net)}
    if not fed:
        raise SiteError("Give one structure or more a catchment with an area first.")
    outs = {}
    for p in pipes:
        outs.setdefault(p["from"], []).append(p)
    split = [k for k, v in outs.items() if len(v) > 1]
    if split:
        raise SiteError("Structure %s has two pipes leading out; a storm is followed through networks where each structure has one." % split[0])
    dt = float(raw.get("step_min") or 1.0)
    if not 0.1 <= dt <= 30.0:
        raise SiteError("The time step is from 0.1 to 30 minutes.")
    n = float(raw.get("n") or 0.013)
    rain, name = rainfall(raw, St, dt)
    slow = max(float((s["catchment"].get("tc_min")) or raw.get("inlet_min") or 10.0) for s in fed.values())
    steps = len(rain) + int(math.ceil((3.5 * slow + float(raw.get("after_min") or 120.0)) / dt))
    if steps > 50000:
        raise SiteError("That run takes more than 50,000 steps; use a longer step.")
    ponds = {**{k: s["pond"] for k, s in St["structures"].items() if s.get("pond")}, **(raw.get("ponds") or {})}
    for k in ponds:
        if k not in St["structures"]:
            raise KeyError("No structure %s." % k)
    came = {k: np.zeros(steps) for k in St["structures"]}
    total, rows, notes = 0.0, [], []
    for k, s in fed.items():
        c = s["catchment"]
        e = runoff_steps(rain, float(c.get("c") or 0.0), c.get("cn"))
        u = unit_hydrograph(float(c.get("tc_min") or raw.get("inlet_min") or 10.0), dt)
        area = float(c["area_ha"]) * 1e4
        q = np.convolve(e, u)[:steps] / 1000.0 * area / (dt * 60.0)
        came[k][:len(q)] += q + float(c.get("flow_l_s") or 0.0) / 1000.0
        total += float(q.sum()) * dt * 60.0
    done, ends, basins, stay = set(), {}, [], 0.0
    minute = lambda q: round((int(q.argmax()) + 1) * dt, 2)

    def leave(k):
        """What flows on from a structure, after its pond if it has one."""
        nonlocal stay
        q = came[k]
        if k in ponds:
            r = through_pond(q, ponds[k], dt)
            stay += r["left"]
            basins.append({"structure": k, "peak_in_l_s": round(float(q.max()) * 1000.0, 1), "peak_out_l_s": round(float(r["out"].max()) * 1000.0, 1), "peak_out_min": minute(r["out"]), "depth_m": round(float(r["depth"].max()), 3), "storage_m3": round(r["stored"], 1), "overtops": r["over"] > 1e-6})
            q = r["out"]
        return q

    lines = {}
    for p in pipes:
        a, b = St["structures"][p["from"]], St["structures"][p["to"]]
        q = leave(p["from"])
        done.add(p["from"])
        L = max(math.dist(a["at"], b["at"]), 1.0)
        fall = (p["invert_out"] - p["invert_in"]) / L
        if fall <= 0:
            raise SiteError("Pipe %s does not fall towards its lower end; set its inverts first." % p["id"])
        o, held, let = through_pipe(q, p["diameter"], fall, n, L, dt)
        stay += float((let.sum() - o.sum()) * dt * 60.0 + held[-1])
        came[p["to"]] += o
        cap = full_flow(p["diameter"], fall, n)[0]
        most = float(held.max())
        lines[p["id"]] = o
        rows.append({"pipe": p["id"], "from": p["from"], "to": p["to"], "peak_in_l_s": round(float(q.max()) * 1000.0, 1), "peak_in_min": minute(q), "peak_out_l_s": round(float(o.max()) * 1000.0, 1), "peak_out_min": minute(o), "capacity_l_s": round(cap * 1000.0, 1), "held_m3": round(most, 2), "held_min": round(float((held > 1e-6).sum()) * dt, 1)})
        if most > 0.005:
            notes.append("%s cannot take the flow; %.1f m³ wait at %s." % (p["id"], most, a["name"]))
    for k in St["structures"]:
        if k not in done and float(came[k].max()) > 0:
            q = leave(k)
            ends[k] = {"structure": k, "name": St["structures"][k]["name"], "peak_l_s": round(float(q.max()) * 1000.0, 1), "peak_min": minute(q), "volume_m3": round(float(q.sum()) * dt * 60.0, 2), "_q": q}
    left = sum(e["volume_m3"] for e in ends.values())
    keep = max(1, steps // 400)
    t = [round((k + 1) * dt, 3) for k in range(0, steps, keep)]
    series = {k: [round(float(v) * 1000.0, 2) for v in e.pop("_q")[::keep]] for k, e in ends.items()}
    return {"storm": name, "rain_mm": round(float(rain.sum()), 2), "step_min": dt, "runoff_m3": round(total, 2), "leaves_m3": round(left, 2), "still_inside_m3": round(stay, 2), "pipes": rows, "ponds": basins, "outfalls": sorted(ends.values(), key=lambda e: -e["peak_l_s"]), "minutes": t, "series": series,
            "rain": [round(float(v) * 60.0 / dt, 2) for v in np.r_[rain, np.zeros(steps - len(rain))][::keep]], "notes": notes}
