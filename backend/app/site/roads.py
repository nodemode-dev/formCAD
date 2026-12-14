import math

import numpy as np

from app.site import align as A
from app.site.store import SiteError

G = 9.81
SIZES = (225, 300, 375, 450, 525, 600, 675, 750, 900, 1050, 1200, 1350, 1500, 1800, 2100, 2400)


def station_text(al: dict, sta: float) -> str:
    s = float(sta)
    for eq in sorted(al.get("equations") or [], key=lambda e: e["back"]):
        if sta >= eq["back"]:
            s += eq["ahead"] - eq["back"]
    m = s / 1000.0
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
    return {"speed_kmh": speed_kmh, "min_radius_m": round(r_min, 2), "issues": issues}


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


PARTS = ("lane", "shoulder", "curb", "sidewalk", "ditch", "daylight")


def check_assembly(asm: dict) -> dict:
    out = {}
    for side in ("left", "right"):
        comps = asm.get(side) or asm.get("both") or []
        clean = []
        for c in comps:
            k = str(c.get("type") or "")
            if k not in PARTS:
                raise SiteError("A subassembly is a lane, shoulder, curb, sidewalk, ditch or daylight.")
            clean.append({**c, "type": k})
        if not clean:
            raise SiteError("Each side of an assembly needs at least one subassembly.")
        out[side] = clean
    return out


def section(asm: dict, zc: float, sl: float, sr: float) -> dict:
    out = {}
    for side, lane_slope in (("left", sl), ("right", sr)):
        o, z = 0.0, zc
        pts = [[0.0, zc]]
        day = None
        for c in asm[side]:
            k = c["type"]
            if k == "lane":
                w = float(c.get("width", 3500.0))
                sl_ = lane_slope if c.get("slope", "super") == "super" else float(c["slope"]) / 100.0
                o, z = o + w, z + sl_ * w
                pts.append([o, z])
            elif k in ("shoulder", "sidewalk"):
                w = float(c.get("width", 1500.0))
                sl_ = float(c.get("slope", -4.0 if k == "shoulder" else 2.0)) / 100.0
                o, z = o + w, z + sl_ * w
                pts.append([o, z])
            elif k == "curb":
                hgt, w = float(c.get("height", 150.0)), float(c.get("width", 150.0))
                pts.append([o, z + hgt])
                o, z = o + w, z + hgt
                pts.append([o, z])
            elif k == "ditch":
                fs, d, b, bs = float(c.get("foreslope", 4.0)), float(c.get("depth", 600.0)), float(c.get("bottom", 600.0)), float(c.get("backslope", 3.0))
                o, z = o + fs * d, z - d
                pts.append([o, z])
                o += b
                pts.append([o, z])
                o, z = o + bs * d, z + d
                pts.append([o, z])
            elif k == "daylight":
                day = {"cut": float(c.get("cut", 2.0)), "fill": float(c.get("fill", 3.0)), "max": float(c.get("max", 30000.0))}
        out[side] = {"pts": pts, "daylight": day}
    return out


def _daylight(tin, x0, y0, nx, ny, sgn, o, z, day):
    from app.site import tin as T

    step = 250.0
    g0 = T.sample(tin, np.array([[x0 + nx * sgn * o, y0 + ny * sgn * o]]))[0]
    if np.isnan(g0):
        return None
    cut = g0 > z
    run = day["cut"] if cut else day["fill"]
    d = step
    while d <= day["max"]:
        oo = o + d
        gz = T.sample(tin, np.array([[x0 + nx * sgn * oo, y0 + ny * sgn * oo]]))[0]
        if np.isnan(gz):
            return None
        zz = z + (d / run if cut else -d / run)
        if (cut and zz >= gz) or (not cut and zz <= gz):
            return [oo, float(gz)]
        d += step
    return None


def corridor(al: dict, regions: list, tin=None, step: float = 5000.0, crossfall: float = 2.5, e_max: float | None = None) -> dict:
    regs = []
    lo, hi = A.stations(al)[0], A.stations(al)[-1]
    for r in regions or []:
        regs.append({"from": max(lo, float(r.get("from", lo))), "to": min(hi, float(r.get("to", hi))), "assembly": check_assembly(r.get("assembly") or {})})
    if not regs:
        raise SiteError("A corridor needs at least one region with an assembly.")
    rows, sections = [], []
    for p in A.walk(al, step):
        reg = next((r for r in regs if r["from"] - 1e-6 <= p["sta"] <= r["to"] + 1e-6), None)
        if reg is None:
            continue
        zc = A.profile_z(al, p["sta"])
        if zc is None:
            raise SiteError("Give the alignment a vertical profile before making a corridor.")
        sl, sr = slopes(al, p["sta"], crossfall, e_max)
        sec = section(reg["assembly"], zc, sl, sr)
        nx, ny = -math.sin(p["th"]), math.cos(p["th"])
        offs = []
        for side, sgn in (("left", 1.0), ("right", -1.0)):
            pts = sec[side]["pts"]
            if tin is not None and sec[side]["daylight"]:
                hit = _daylight(tin, p["x"], p["y"], nx, ny, sgn, pts[-1][0], pts[-1][1], sec[side]["daylight"])
                if hit:
                    pts = pts + [hit]
            offs.append([(sgn * o, z) for o, z in (pts[::-1] if side == "left" else pts[1:])])
        line = offs[0] + offs[1]
        rows.append([[p["x"] + nx * o, p["y"] + ny * o, z] for o, z in line])
        sections.append({"sta": round(p["sta"], 3), "label": station_text(al, p["sta"]), "design": [[round(o, 1), round(z, 1)] for o, z in sorted(line)]})
    if len(rows) < 2:
        raise SiteError("The corridor regions cover fewer than two stations; use a smaller step or longer regions.")
    w = min(len(r) for r in rows)
    rows = [r if len(r) == w else A._trim(r, w) for r in rows]
    verts = np.array([q for r in rows for q in r], float)
    tris = []
    for i in range(len(rows) - 1):
        for j in range(w - 1):
            a, b = i * w + j, i * w + j + 1
            c, d = (i + 1) * w + j, (i + 1) * w + j + 1
            tris += [[a, c, b], [b, c, d]]
    vol = volumes(al, sections, tin) if tin is not None else None
    return {"verts": verts, "tris": np.asarray(tris, np.int64), "sections": sections, "volumes": vol}


def volumes(al: dict, sections: list, tin) -> dict:
    from app.site import tin as T

    walk = {round(p["sta"], 3): p for p in A.walk(al, 250.0)}
    areas = []
    for s in sections:
        d = np.array(s["design"], float)
        o = np.linspace(d[0, 0], d[-1, 0], 200)
        zd = np.interp(o, d[:, 0], d[:, 1])
        near = min(walk, key=lambda k: abs(k - s["sta"]))
        p = walk[near]
        nx, ny = -math.sin(p["th"]), math.cos(p["th"])
        zg = T.sample(tin, np.c_[p["x"] + nx * o, p["y"] + ny * o])
        ok = ~np.isnan(zg)
        do = (o[1] - o[0]) if len(o) > 1 else 0.0
        diff = np.where(ok, zd - np.nan_to_num(zg), 0.0)
        fill = float(np.clip(diff, 0, None).sum() * do) / 1e6
        cut = float(np.clip(-diff, 0, None).sum() * do) / 1e6
        s["ground"] = [[round(float(a), 1), round(float(b), 1)] for a, b in zip(o[ok][::10], zg[ok][::10])]
        s["cut_m2"], s["fill_m2"] = round(cut, 3), round(fill, 3)
        areas.append((s["sta"], cut, fill))
    cut_v = fill_v = 0.0
    for (s0, c0, f0), (s1, c1, f1) in zip(areas, areas[1:]):
        L = (s1 - s0) / 1000.0
        cut_v += (c0 + c1) / 2 * L
        fill_v += (f0 + f1) / 2 * L
    return {"cut_m3": round(cut_v, 2), "fill_m3": round(fill_v, 2), "net_m3": round(cut_v - fill_v, 2)}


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
        for q in up[p["from"]]:
            visit(q)
        done.add(p["id"])
        out.append(p)

    for p in pipes:
        visit(p)
    return out


def design_network(S: dict, intensity: float, n: float = 0.013, min_cover: float = 900.0, min_slope: float = 0.5, vmin: float = 0.6, vmax: float = 3.0, network: str = "") -> dict:
    pipes = [p for p in _order(S) if not network or p["network"] == network]
    if not pipes:
        raise SiteError("The network has no pipes.")
    flows, rows = {}, []
    for p in pipes:
        sa, sb = S["structures"][p["from"]], S["structures"][p["to"]]
        c = sa.get("catchment") or {}
        local = float(c.get("c", 0.0)) * float(intensity) * float(c.get("area_ha", 0.0)) / 360.0
        inflow = sum(flows.get(q["id"], 0.0) for q in S["pipes"].values() if q["to"] == p["from"])
        q = local + inflow
        flows[p["id"]] = q
        L = max(math.dist(sa["at"], sb["at"]) / 1000.0, 0.001)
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
        notes = []
        if cap < q:
            notes.append("over capacity at the largest size")
        if v > vmax:
            notes.append("velocity %.2f m/s over %.2f" % (v, vmax))
        rows.append({"pipe": p["id"], "flow_l_s": round(q * 1000.0, 1), "diameter": pick, "slope_percent": round(slope, 3), "capacity_l_s": round(cap * 1000.0, 1),
                     "velocity_m_s": round(v, 2), "invert_out": p["invert_out"], "invert_in": p["invert_in"], "notes": notes})
    for sid, s in S["structures"].items():
        lows = [p["invert_out"] for p in pipes if p["from"] == sid] + [p["invert_in"] for p in pipes if p["to"] == sid]
        if lows:
            s["invert"] = round(min(lows), 1)
    hgl(S, pipes, flows, n, rows)
    return {"pipes": rows, "intensity_mm_h": intensity, "n": n}


def hgl(S: dict, pipes: list, flows: dict, n: float, rows: list) -> None:
    by = {r["pipe"]: r for r in rows}
    level = {}
    for p in reversed(pipes):
        d = p["diameter"] / 1000.0
        a, r = math.pi * d * d / 4.0, d / 4.0
        q = flows.get(p["id"], 0.0)
        sf = (q * n / (a * r ** (2.0 / 3.0))) ** 2 if a > 0 else 0.0
        down = level.get(p["to"], p["invert_in"] + p["diameter"])
        L = math.dist(S["structures"][p["from"]]["at"], S["structures"][p["to"]]["at"])
        up = max(down + sf * L, p["invert_out"] + p["diameter"])
        level[p["from"]] = max(level.get(p["from"], -1e18), up)
        by[p["id"]]["hgl_up"] = round(up, 1)
        by[p["id"]]["hgl_down"] = round(down, 1)
        if up > S["structures"][p["from"]]["rim"]:
            by[p["id"]]["notes"].append("hydraulic grade above the rim of %s" % p["from"])
