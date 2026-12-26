import math

from app.site import align as A
from app.site.store import SiteError

G = 9.81
SIZES = (225, 300, 375, 450, 525, 600, 675, 750, 900, 1050, 1200, 1350, 1500, 1800, 2100, 2400)


def station_text(al: dict, sta: float) -> str:
    m = A.shown_station(al, sta) / 1000.0
    km = int(math.floor(m / 1000.0))
    return "%d+%07.3f" % (km, m - km * 1000.0)


def set_equations(al: dict, eqs: list) -> list:
    out = []
    lo, hi = A.stations(al)[0], A.stations(al)[-1]
    for e in eqs or []:
        back, ahead = float(e["back"]), float(e["ahead"])
        if not lo <= back <= hi:
            raise SiteError("A station equation's back station lies on the alignment.")
        out.append({"back": back, "ahead": ahead})
    al["equations"] = sorted(out, key=lambda e: e["back"])
    return al["equations"]


def design_check(al: dict, speed_kmh: float, e_max: float = 8.0, friction: float = 0.15, jerk: float = 0.3, max_grade: float = 8.0) -> dict:
    v = float(speed_kmh) / 3.6
    if v <= 0:
        raise SiteError("Give a design speed above zero.")
    r_min = v * v / (G * (e_max / 100.0 + friction))
    issues = []
    sta = A.stations(al)
    for i, e in enumerate(al["elements"]):
        if e["type"] == "arc" and e["radius"] / 1000.0 < r_min:
            issues.append({"element": i, "station": round(sta[i], 3), "check": "radius", "detail": "radius %.1f m under the %.1f m minimum for %g km/h" % (e["radius"] / 1000.0, r_min, speed_kmh)})
        if e["type"] == "spiral":
            radii = [r for r in (e["r_start"], e["r_end"]) if r]
            r = min(radii) / 1000.0
            need = v ** 3 / (r * jerk)
            if e["length"] / 1000.0 < need:
                issues.append({"element": i, "station": round(sta[i], 3), "check": "spiral", "detail": "spiral %.1f m under the %.1f m needed at %.1f m radius" % (e["length"] / 1000.0, need, r)})
            if r < r_min:
                issues.append({"element": i, "station": round(sta[i], 3), "check": "radius", "detail": "spiral ends at %.1f m, under the %.1f m minimum" % (r, r_min)})
    for g in A.grades(al):
        if abs(g["grade_percent"]) > max_grade:
            issues.append({"element": None, "station": g["from"], "check": "grade", "detail": "grade %.2f percent over %.2f percent" % (g["grade_percent"], max_grade)})
    see = 0.278 * float(speed_kmh) * 2.5 + 0.039 * float(speed_kmh) ** 2 / 3.4
    pv = sorted(al.get("profile") or [])
    for a, b, c in zip(pv, pv[1:], pv[2:]):
        g1, g2 = (b[1] - a[1]) / (b[0] - a[0]) * 100.0, (c[1] - b[1]) / (c[0] - b[0]) * 100.0
        crest, turn = g1 > g2, abs(g2 - g1)
        if turn < 1e-6:
            continue
        k = 658.0 if crest else 120.0 + 3.5 * see
        need = turn * see ** 2 / k
        need = need if need >= see else max(2.0 * see - k / turn, 0.0)
        have = (b[2] if len(b) > 2 else 0.0) / 1000.0
        if have < need - 0.05:
            issues.append({"element": None, "station": round(b[0], 3), "check": "crest" if crest else "sag", "detail": "%s curve %.1f m under the %.1f m needed to see %.0f m ahead at %g km/h" % ("crest" if crest else "sag", have, need, see, speed_kmh)})
    return {"speed_kmh": speed_kmh, "min_radius_m": round(r_min, 2), "stopping_sight_m": round(see, 1), "min_k_crest": round(see ** 2 / 658.0, 1), "min_k_sag": round(see ** 2 / (120.0 + 3.5 * see), 1), "issues": issues}


def offset_alignment(al: dict, offset: float, widen: dict | None = None, step: float = 1000.0) -> list:
    pts = []
    for p in A.walk(al, step):
        o = float(offset)
        if widen:
            s0, s1 = float(widen["from"]), float(widen["to"])
            o1 = float(widen["offset"])
            if p["sta"] >= s1:
                o = o1
            elif p["sta"] > s0:
                o = offset + (o1 - offset) * (p["sta"] - s0) / max(s1 - s0, 1e-9)
        nx, ny = -math.sin(p["th"]), math.cos(p["th"])
        pts.append([round(p["x"] + nx * o, 3), round(p["y"] + ny * o, 3), round(p["sta"], 3)])
    return pts


def _turn(al: dict, sta: float):
    s = A.stations(al)
    for i, e in enumerate(al["elements"]):
        if s[i] - 1e-6 <= sta <= s[i + 1] + 1e-6:
            return i, e, (sta - s[i]) / max(e["length"], 1e-9)
    return None, None, 0.0


def slopes(al: dict, sta: float, crossfall: float, e_max: float | None, runoff: float = 30000.0) -> tuple:
    normal = (-crossfall / 100.0, -crossfall / 100.0)
    if not e_max:
        return normal
    e = e_max / 100.0
    s = A.stations(al)
    full = None
    for i, el in enumerate(al["elements"]):
        if el["type"] != "arc":
            continue
        sgn = 1.0 if el["turn"] == "left" else -1.0
        a0, a1 = s[i], s[i + 1]
        prev = al["elements"][i - 1] if i > 0 else None
        nxt = al["elements"][i + 1] if i + 1 < len(al["elements"]) else None
        r0 = (s[i - 1], a0) if prev and prev["type"] == "spiral" else (a0 - runoff / 2, a0 + runoff / 2)
        r1 = (a1, s[i + 2]) if nxt and nxt["type"] == "spiral" else (a1 - runoff / 2, a1 + runoff / 2)
        if r0[1] <= sta <= r1[0]:
            t = 1.0
        elif r0[0] <= sta < r0[1]:
            t = (sta - r0[0]) / max(r0[1] - r0[0], 1e-9)
        elif r1[0] < sta <= r1[1]:
            t = (r1[1] - sta) / max(r1[1] - r1[0], 1e-9)
        else:
            continue
        target = (-e * sgn, e * sgn)
        full = (normal[0] + (target[0] - normal[0]) * t, normal[1] + (target[1] - normal[1]) * t)
        break
    return full or normal


PARTS = ("lane", "shoulder", "curb", "sidewalk", "median", "verge", "ditch", "daylight")


def check_assembly(asm: dict) -> dict:
    out = {}
    for side in ("left", "right"):
        comps = asm.get(side) or asm.get("both") or []
        clean = []
        for c in comps:
            k = str(c.get("type") or "")
            if k not in PARTS:
                raise SiteError("A subassembly is a lane, shoulder, curb, sidewalk, median, verge, ditch or daylight.")
            clean.append({**c, "type": k})
        if not clean:
            raise SiteError("Each side of an assembly needs at least one subassembly.")
        out[side] = clean
    return out


def full_flow(d_mm: float, slope: float, n: float) -> tuple:
    d = d_mm / 1000.0
    a = math.pi * d * d / 4.0
    r = d / 4.0
    v = (1.0 / n) * r ** (2.0 / 3.0) * math.sqrt(max(slope, 0.0))
    return v * a, v


def _order(S: dict) -> list:
    pipes = list(S["pipes"].values())
    up = {s: [p for p in pipes if p["to"] == s] for s in S["structures"]}
    done, out = set(), []

    def visit(p):
        if p["id"] in done:
            return
        done.add(p["id"])
        for q in up[p["from"]]:
            visit(q)
        out.append(p)

    for p in pipes:
        visit(p)
    return out


def design_network(S: dict, intensity: float, n: float = 0.013, min_cover: float = 900.0, min_slope: float = 0.5, vmin: float = 0.6, vmax: float = 3.0, network: str = "", rain=None, inlet_min: float = 10.0, keep: bool = False, tail=None) -> dict:
    """Sizes and lays the pipes for their flow, or with keep only works out how the pipes as laid carry it."""
    pipes = [p for p in _order(S) if not network or p["network"] == network]
    if not pipes:
        raise SiteError("The network has no pipes.")
    flows, rows = {}, []
    ca, arrive, steady = {}, {}, {}
    for p in pipes:
        sa, sb = S["structures"][p["from"]], S["structures"][p["to"]]
        c = sa.get("catchment") or {}
        before = [q["id"] for q in S["pipes"].values() if q["to"] == p["from"] and q["id"] in ca]
        ca[p["id"]] = float(c.get("c", 0.0)) * float(c.get("area_ha", 0.0)) + sum(ca[q] for q in before)
        tc = max([float(c.get("tc_min") or inlet_min) if c.get("area_ha") else 0.0] + [arrive[q] for q in before]) or inlet_min
        i_mm = float(rain(tc)) if rain else float(intensity)
        steady[p["id"]] = float(c.get("flow_l_s") or 0.0) / 1000.0 + sum(steady[q] for q in before)
        q = ca[p["id"]] * i_mm / 360.0 + steady[p["id"]]
        flows[p["id"]] = q
        L = max(math.dist(sa["at"], sb["at"]) / 1000.0, 0.001)
        if keep:
            fall = (p["invert_out"] - p["invert_in"]) / (L * 1000.0)
            cap, v = full_flow(p["diameter"], fall, n)
            part, speed = part_full(q, p["diameter"], fall, n)
            arrive[p["id"]] = tc + L / max(speed, 0.05) / 60.0
            notes = ["does not fall towards its lower end"] if fall <= 0 else ["over capacity"] if cap < q else []
            if fall > 0 and v > vmax:
                notes.append("velocity %.2f m/s over %.2f" % (v, vmax))
            rows.append(_row(p, q, p["diameter"], fall * 100.0, cap, v, part, speed, tc, i_mm, ca[p["id"]], notes))
            continue
        incoming = [x for x in S["pipes"].values() if x["to"] == p["from"] and x["id"] in flows and x is not p]
        top = sa["rim"] - min_cover
        ground = (sa["rim"] - sb["rim"]) / (L * 1000.0) * 100.0
        slope = max(min_slope, ground)
        pick = None
        for dmm in SIZES:
            if incoming and dmm < max(x["diameter"] for x in incoming):
                continue
            cap, v = full_flow(dmm, slope / 100.0, n)
            if cap >= q:
                if v < vmin:
                    need = (vmin * n / ((dmm / 4000.0) ** (2.0 / 3.0))) ** 2 * 100.0
                    slope = max(slope, need)
                    cap, v = full_flow(dmm, slope / 100.0, n)
                pick = dmm
                break
        if pick is None:
            pick = SIZES[-1]
            cap, v = full_flow(pick, slope / 100.0, n)
        inv_out = top - pick
        if incoming:
            inv_out = min(inv_out, min(x["invert_in"] + x["diameter"] - pick for x in incoming))
        inv_in = inv_out - slope / 100.0 * L * 1000.0
        p.update({"diameter": float(pick), "invert_out": round(inv_out, 1), "invert_in": round(inv_in, 1)})
        arrive[p["id"]] = tc + L / max(v, 0.05) / 60.0
        notes = []
        if cap < q:
            notes.append("over capacity at the largest size")
        if v > vmax:
            notes.append("velocity %.2f m/s over %.2f" % (v, vmax))
        rows.append(_row(p, q, pick, slope, cap, v, *part_full(q, pick, slope / 100.0, n), tc, i_mm, ca[p["id"]], notes))
    for sid, s in S["structures"].items() if not keep else ():
        lows = [p["invert_out"] for p in pipes if p["from"] == sid] + [p["invert_in"] for p in pipes if p["to"] == sid]
        if lows:
            s["invert"] = round(min(lows), 1)
    hgl(S, pipes, flows, n, rows, tail)
    return {"pipes": rows, "intensity_mm_h": None if rain else intensity, "n": n}


def _row(p, q, size, slope, cap, v, part, speed, tc, i_mm, ca, notes) -> dict:
    return {"pipe": p["id"], "flow_l_s": round(q * 1000.0, 1), "diameter": size, "slope_percent": round(slope, 3), "capacity_l_s": round(cap * 1000.0, 1), "velocity_m_s": round(v, 2), "depth_percent": round(part * 100.0, 1), "flow_velocity_m_s": round(speed, 2),
            "invert_out": p["invert_out"], "invert_in": p["invert_in"], "tc_min": round(tc, 2), "intensity": round(i_mm, 2), "ca_ha": round(ca, 4), "notes": notes}


def part_full(q: float, d_mm: float, slope: float, n: float) -> tuple:
    """Depth over diameter and velocity of a flow in a round pipe, by Manning's formula."""
    cap, v = full_flow(d_mm, slope, n)
    area = math.pi * (d_mm / 1000.0) ** 2 / 4.0
    if q <= 0:
        return 0.0, 0.0
    if q >= cap or cap <= 0:
        return 1.0, q / area
    lo, hi = 1e-6, 2.0 * math.acos(1.0 - 2.0 * 0.938)
    share = lambda t: (t - math.sin(t)) ** (5.0 / 3.0) / (2.0 * math.pi * t ** (2.0 / 3.0))
    for _ in range(60):
        m = (lo + hi) / 2.0
        lo, hi = (m, hi) if share(m) < q / cap else (lo, m)
    return (1.0 - math.cos(hi / 2.0)) / 2.0, q / (area * (hi - math.sin(hi)) / (2.0 * math.pi))


def hgl(S: dict, pipes: list, flows: dict, n: float, rows: list, tail=None) -> None:
    ends = {p["to"] for p in pipes} - {p["from"] for p in pipes}
    by = {r["pipe"]: r for r in rows}
    level = {}
    for p in reversed(pipes):
        d = p["diameter"] / 1000.0
        a, r = math.pi * d * d / 4.0, d / 4.0
        q = flows.get(p["id"], 0.0)
        sf = (q * n / (a * r ** (2.0 / 3.0))) ** 2 if a > 0 else 0.0
        down = max(level.get(p["to"], -1e18), p["invert_in"] + p["diameter"], float(tail) if tail is not None and p["to"] in ends else -1e18)
        L = math.dist(S["structures"][p["from"]]["at"], S["structures"][p["to"]]["at"])
        up = max(down + sf * L, p["invert_out"] + p["diameter"])
        level[p["from"]] = max(level.get(p["from"], -1e18), up)
        by[p["id"]]["hgl_up"] = round(up, 1)
        by[p["id"]]["hgl_down"] = round(down, 1)
        if up > S["structures"][p["from"]]["rim"]:
            by[p["id"]]["notes"].append("hydraulic grade above the rim of %s" % p["from"])
