import math

import numpy as np

from app.site import align as A
from app.site import corridor as C
from app.site import plan as P
from app.site import roads as R
from app.site.tin import SiteError

EDGE = 2000.0
REACH = 12000.0


def _half(asm: dict, side: str) -> float:
    w = sum(float(c.get("width", 3500.0)) for c in asm[side] if c["type"] == "lane")
    if w <= 0:
        raise SiteError("Each side of a road at a junction needs a lane.")
    return w


def _outer(asm: dict, side: str) -> list:
    i = max(k for k, c in enumerate(asm[side]) if c["type"] == "lane")
    return asm[side][i + 1:]


def _name(sgn: float) -> str:
    return "left" if sgn > 0 else "right"


def _meet(m: dict, s: dict) -> tuple:
    lo, hi = P.span(s)
    sta = np.linspace(lo, hi, max(int((hi - lo) / 500.0), 50) + 1)
    q = P.locate(s, sta)
    ms, off = P.project(m, np.c_[q["x"], q["y"]])
    ok = ~np.isnan(off)
    if not ok.any():
        raise SiteError("The two alignments do not meet.")
    k = np.nonzero(ok[:-1] & ok[1:] & (np.sign(off[:-1]) != np.sign(off[1:])))[0]
    if len(k):
        a, b = sta[k[0]], sta[k[0] + 1]
        sa = np.sign(off[k[0]])
        for _ in range(40):
            c = (a + b) / 2.0
            p = P.locate(s, [c])
            o = P.project(m, np.c_[p["x"], p["y"]])[1][0]
            if np.sign(o) == sa:
                a = c
            else:
                b = c
        p = P.locate(s, [b])
        return float(P.project(m, np.c_[p["x"], p["y"]])[0][0]), float(b), 0.0
    i = int(np.nanargmin(np.where(ok, np.abs(off), np.nan)))
    return float(ms[i]), float(sta[i]), float(abs(off[i]))


def _reach(St: dict, main: str, side: str, most: float = REACH) -> bool:
    m, s = St["alignments"][main], St["alignments"][side]
    sm, ss, gap = _meet(m, s)
    lo, hi = P.span(s)
    end = ss - lo > hi - ss
    stub = hi - ss if end else ss - lo
    c = P.to_corners(s)
    if stub > most or gap > most or (gap < 1.0 and stub < 1.0) or c is None or hi - lo < 3.0 * max(stub, gap):
        return False
    q = P.locate(m, [sm])
    c[-1 if end else 0].update({"x": float(q["x"][0]), "y": float(q["y"][0])})
    new = A.norm({**{k: s[k] for k in ("name", "station") if k in s}, "corners": c})
    d = P.span(new)[1] - hi
    prof = [list(p) for p in s.get("profile") or []]
    if prof and end:
        prof[-1][0] += d
    elif prof:
        prof = [prof[0]] + [[p[0] + d, *p[1:]] for p in prof[1:]]
    if any(b[0] - a[0] < 1.0 for a, b in zip(prof, prof[1:])):
        return False
    new["profile"] = prof
    St["alignments"][side] = new
    return True


def _corner(m: dict, s: dict, om: float, os_: float, s0: float) -> tuple:
    q = P.offset_points(s, [s0], os_)
    m0 = float(P.project(m, q)[0][0])
    x = np.array([m0, s0])
    f = lambda v: (P.offset_points(m, [v[0]], om) - P.offset_points(s, [v[1]], os_))[0]
    for _ in range(60):
        r = f(x)
        if np.hypot(*r) < 1e-4:
            break
        J = np.column_stack([(f(x + [1.0, 0.0]) - r), (f(x + [0.0, 1.0]) - r)])
        if abs(np.linalg.det(J)) < 1e-9:
            break
        d = np.linalg.solve(J, -r)
        x = x + d * min(1.0, 20000.0 / max(float(np.abs(d).max()), 1e-9))
    lm, ls = P.span(m), P.span(s)
    if np.hypot(*f(x)) > 1.0 or not (lm[0] <= x[0] <= lm[1]) or not (ls[0] <= x[1] <= ls[1]):
        raise SiteError("A corner radius of this size does not fit where the roads meet; use a smaller radius or a longer side road.")
    return float(x[0]), float(x[1])


def _level(m: dict, sm: dict, xy: np.ndarray) -> np.ndarray:
    sta, off = P.project(m, xy)
    off = np.nan_to_num(off)
    z = A.profile_zs(m, sta)
    own = [next(c for c in sm["assembly"][k] if c["type"] == "lane").get("slope", "super") for k in ("left", "right")]
    e = sm.get("superelevation")
    fall = np.array([(R.slopes(m, float(s), sm["crossfall"], float(e) if e else None)[k] if own[k] == "super" else float(own[k]) / 100.0) for s, k in zip(sta, np.where(off >= 0, 0, 1))])
    return z + fall * np.abs(off)


def _smooth(t: np.ndarray) -> np.ndarray:
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _strip(base: np.ndarray, d: np.ndarray, z: np.ndarray, a: list, b: list, room: np.ndarray, tin) -> dict:
    n = len(base)
    zero = np.zeros(n)
    f = np.r_[0.0, np.cumsum(np.hypot(*np.diff(base, axis=0).T))]
    f = f / max(f[-1], 1e-9)
    ca, names, day = C._side(a, f, z, zero, [], 1.0)
    if [c["type"] for c in a] == [c["type"] for c in b]:
        cb, _, _ = C._side(b, f, z, zero, [], 1.0)
        ca = [(o0 + (o1 - o0) * f, z0 + (z1 - z0) * f) for (o0, z0), (o1, z1) in zip(ca, cb)]
    ca = [(np.minimum(o, room), zz) for o, zz in ca]
    miss = 0
    o, zz = ca[-1] if ca else (zero, z)
    if day is not None and tin is not None:
        h = C.daylights(tin, base[:, 0] + d[:, 0] * o, base[:, 1] + d[:, 1] * o, d[:, 0], d[:, 1], zz, day["cut"], day["fill"], np.minimum(day["max"], np.maximum(room - o, 0.0)))
        dist = np.where(h["ok"], h["dist"], 0.0)
        miss = int((~h["ok"]).sum())
        ca.append((o + dist, h["z"]))
        names.append("daylight")
    if not ca:
        return {"verts": np.zeros((0, 3)), "tris": np.zeros((0, 3), np.int64), "miss": 0}
    O = np.column_stack([zero] + [c[0] for c in ca])
    Z = np.column_stack([z] + [c[1] for c in ca])
    V = np.stack([base[:, 0, None] + d[:, 0, None] * O, base[:, 1, None] + d[:, 1, None] * O, Z], axis=2)
    m = O.shape[1]
    i = (np.arange(n - 1)[:, None] * m + np.arange(m - 1)).ravel()
    t = np.vstack([np.c_[i, i + m, i + 1], np.c_[i + 1, i + m, i + m + 1]])
    return {"verts": V.reshape(-1, 3), "tris": t, "miss": miss}


def _arm(St: dict, j: dict, m: dict, s: dict, rm: dict, rs: dict, sm: float, ss: float, dirn: float, tin) -> dict:
    lo, hi = P.span(s)
    room = (hi - ss) if dirn > 0 else (ss - lo)
    probe = P.locate(s, [ss + dirn * min(room, 30000.0)])
    sig = 1.0 if P.project(m, np.c_[probe["x"], probe["y"]])[1][0] > 0 else -1.0
    wm = _half(rm["assembly"], _name(sig))
    rad = j["radius"]
    got = {}
    for e in (1.0, -1.0):
        ws = _half(rs["assembly"], _name(dirn * e))
        mt, st = _corner(m, s, sig * (wm + rad), dirn * e * (ws + rad), ss + dirn * (wm + rad))
        got[e] = {"m": mt, "s": st, "w": ws, "c": P.offset_points(s, [st], dirn * e * (ws + rad))[0]}
    far = max(dirn * (got[e]["s"] - ss) for e in got)
    end = far + j["blend"]
    if end > room - 100.0:
        raise SiteError("The side road is too short for this junction: it needs %.1f m and has %.1f m." % (end / 1000.0, room / 1000.0))
    se = ss + dirn * end
    m0, m1 = sorted(got[e]["m"] for e in got)
    em = next(e for e in got if got[e]["m"] == m0)
    n = max(4, int(math.ceil((m1 - m0) / EDGE)))
    ms = np.linspace(m0, m1, n + 1)
    lip = P.offset_points(m, ms, sig * wm)

    def field(xy):
        sta, off = P.project(m, xy)
        dm = np.maximum(np.abs(np.nan_to_num(off)) - wm, 0.0)
        s1, o1 = P.project(s, xy)
        de = np.maximum(end - dirn * (s1 - ss), 0.0)
        w = _smooth(dm / np.maximum(dm + de, 1e-9))
        return _level(m, rm, xy) * (1.0 - w) + _level(s, rs, xy) * w

    def run(e, start):
        g = got[e]
        a = P.offset_points(m, [g["m"]], sig * wm)[0] - g["c"]
        b = P.offset_points(s, [g["s"]], dirn * e * g["w"])[0] - g["c"]
        t0 = math.atan2(a[1], a[0])
        dt = math.remainder(math.atan2(b[1], b[0]) - t0, 2 * math.pi)
        k = max(6, int(math.ceil(abs(dt) * rad / 1000.0)))
        th = t0 + dt * np.linspace(0, 1, k + 1)
        arc = g["c"] + rad * np.c_[np.cos(th), np.sin(th)]
        q = max(1, int(math.ceil(abs(se - g["s"]) / EDGE)))
        st = np.linspace(g["s"], se, q + 1)[1:]
        edge = P.offset_points(s, st, dirn * e * g["w"])
        p = P.locate(s, st)
        out = np.c_[-np.sin(p["th"]), np.cos(p["th"])] * dirn * e
        base = np.vstack([arc, edge])
        d = np.vstack([-np.c_[np.cos(th), np.sin(th)], out])
        lim = np.r_[np.full(len(arc), rad * 0.97), np.full(len(edge), 1e9)]
        return {"base": base, "d": d, "room": lim, "z": field(base), "turn": math.degrees(abs(dt))}

    r0, r1 = run(em, m0), run(-em, m1)
    centre = P.offset_points(s, [se], 0.0)
    ring = np.vstack([lip[::-1], r0["base"][1:], centre, r1["base"][1:][::-1]])
    zr = field(ring)
    cs = np.arange(0.0, end, EDGE)
    mid = P.offset_points(s, ss + dirn * cs, 0.0)
    off = np.abs(np.nan_to_num(P.project(m, mid)[1]))
    mid = mid[off > wm + 200.0]
    lo2, hi2 = ring.min(axis=0), ring.max(axis=0)
    gx, gy = np.meshgrid(np.arange(lo2[0] + EDGE / 2, hi2[0], EDGE), np.arange(lo2[1] + EDGE / 2, hi2[1], EDGE))
    g = np.c_[gx.ravel(), gy.ravel()]
    from scipy.spatial import cKDTree

    from app.site.terrain import _inside, constrained

    dense = np.vstack([np.linspace(a, b, 5)[:-1] for a, b in zip(ring, np.roll(ring, -1, axis=0))])
    g = g[_inside(g, ring)]
    g = g[cKDTree(np.vstack([dense, mid])).query(g)[0] > EDGE * 0.4] if len(g) else g
    pts = np.vstack([np.c_[ring, zr]] + ([np.c_[g, field(g)]] if len(g) else []))
    line = np.c_[np.vstack([mid, centre]), field(np.vstack([mid, centre]))]
    top = constrained(pts, [np.c_[np.vstack([ring, ring[:1]]), np.r_[zr, zr[:1]]].tolist(), line.tolist()], outer=ring.tolist())
    mo = _outer(rm["assembly"], _name(sig))
    meshes, miss = [top], 0
    for e, r in ((em, r0), (-em, r1)):
        k = _strip(r["base"], r["d"], r["z"], mo, _outer(rs["assembly"], _name(dirn * e)), r["room"], tin)
        miss += k["miss"]
        meshes.append(k)
    lz = np.c_[line[:, 2]]
    run_ = np.hypot(*np.diff(line[:, :2], axis=0).T)
    grade = float(np.abs(np.diff(lz[:, 0]) / np.maximum(run_, 1.0)).max() * 100.0) if len(line) > 1 else 0.0
    return {"meshes": meshes, "open": [_name(sig), m0, m1], "gap": sorted([ss, se]), "stations": ms.tolist(), "miss": miss,
            "returns": [round(r0["turn"], 2), round(r1["turn"], 2)], "steepest_percent": round(grade, 2), "tangents": [[round(got[e]["m"], 1), round(got[e]["s"], 1)] for e in (em, -em)]}


def _solve(St: dict, j: dict) -> dict:
    from app.site.store import set_mesh, tin_of

    m, s = St["alignments"].get(j["main"]), St["alignments"].get(j["side"])
    if m is None or s is None or j["main"] == j["side"]:
        raise SiteError("A junction joins two different alignments.")
    if not m.get("profile") or not s.get("profile"):
        raise SiteError("Give both alignments a vertical profile before joining them.")
    rm, rs = St["roads"][j["main"]], St["roads"][j["side"]]
    sid = j.get("surface") or next(iter(St["surfaces"]), "")
    tin = tin_of(St, sid) if sid else None
    sm, ss, gap = _meet(m, s)
    if gap > max(_half(rm["assembly"], "left"), _half(rm["assembly"], "right")) + 100.0:
        raise SiteError("The side road ends %.1f m from the main road; bring its end to the main road's centreline." % (gap / 1000.0))
    lo, hi = P.span(s)
    need = _half(rm["assembly"], "left") + j["radius"] + 1000.0
    arms = [_arm(St, j, m, s, rm, rs, sm, ss, d, tin) for d, room in ((1.0, hi - ss), (-1.0, ss - lo)) if room > need]
    if not arms:
        raise SiteError("The side road is too short for this junction.")
    V, TT, n = [], [], 0
    for a in arms:
        for q in a["meshes"]:
            V.append(q["verts"])
            TT.append(q["tris"] + n)
            n += len(q["verts"])
    set_mesh(j, np.vstack(V), np.vstack(TT))
    j.update({"open": [a["open"] for a in arms], "gaps": [a["gap"] for a in arms], "stations": [x for a in arms for x in a["stations"]], "misses": sum(a["miss"] for a in arms),
              "returns": [x for a in arms for x in a["returns"]], "steepest_percent": max(a["steepest_percent"] for a in arms), "tangents": [x for a in arms for x in a["tangents"]], "at": [sm, ss], "arms": len(arms)})
    return j


def _road(St: dict, aid: str) -> None:
    al, r = St["alignments"][aid], St["roads"][aid]
    lo, hi = P.span(al)
    opens = [(o[0], o[1], o[2]) for j in St["junctions"].values() if j["main"] == aid for o in j["open"]]
    gaps = [g for j in St["junctions"].values() if j["side"] == aid for g in j["gaps"]]
    cuts = sorted({lo, hi, *(x for o in opens for x in o[1:]), *(x for g in gaps for x in g)})
    regs = []
    for a, b in zip(cuts, cuts[1:]):
        mid = (a + b) / 2.0
        if b - a < 1.0 or any(g[0] <= mid <= g[1] for g in gaps):
            continue
        asm = {side: ([c for c in r["assembly"][side] if c["type"] == "lane"] if any(o[0] == side and o[1] <= mid <= o[2] for o in opens) else r["assembly"][side]) for side in ("left", "right")}
        regs.append({"from": a, "to": b, "assembly": asm})
    extra = [x for j in St["junctions"].values() if j["main"] == aid for x in j["stations"]]
    out = C.make(St, {**{k: r.get(k) for k in ("surface", "step", "crossfall", "superelevation", "targets")}, "alignment": aid, "regions": regs, "extra": extra, "junction": True}, r.get("corridor") or "")
    r["corridor"] = out["id"]


def _take_road(St: dict, aid: str, raw: dict) -> dict:
    roads = St.setdefault("roads", {})
    if aid in roads and not raw.get("assembly"):
        return roads[aid]
    old = next((c for c in St["corridors"].values() if c["alignment"] == aid and not c.get("junction") and c.get("regions")), None)
    asm = raw.get("assembly") or (old["regions"][0]["assembly"] if old else None) or C.simple_assembly({})
    src = old or {}
    rec = {"assembly": R.check_assembly(asm), "surface": raw.get("surface") or src.get("surface") or "", "step": float(raw.get("step") or src.get("step") or 5000.0),
           "crossfall": float(raw.get("crossfall") if raw.get("crossfall") is not None else src.get("crossfall") or 2.5), "superelevation": raw.get("superelevation") or src.get("superelevation"), "targets": src.get("targets") or []}
    if old:
        rec["corridor"] = old["id"]
    elif aid in roads:
        rec["corridor"] = roads[aid].get("corridor", "")
    roads[aid] = rec
    return rec


def add(St: dict, raw: dict) -> dict:
    from app.site.store import new_id

    main, side = str(raw.get("main") or ""), str(raw.get("side") or "")
    for a in (main, side):
        if a not in St["alignments"]:
            raise KeyError("No alignment %s." % a)
    rad, blend = float(raw.get("radius") or 8000.0), float(raw.get("blend") if raw.get("blend") is not None else 15000.0)
    if not 500.0 <= rad <= 200000.0:
        raise SiteError("A corner radius is from 0.5 m to 200 m.")
    if blend < 1000.0:
        raise SiteError("The blend length is 1 m or more.")
    moved = main != side and _reach(St, main, side)
    _take_road(St, main, {**raw, "assembly": raw.get("main_assembly")})
    _take_road(St, side, {**raw, "assembly": raw.get("side_assembly")})
    j = {"id": "", "name": str(raw.get("name") or "")[:80], "main": main, "side": side, "radius": rad, "blend": blend, "surface": str(raw.get("surface") or "")}
    _solve(St, j)
    for o in (St.get("junctions") or {}).values():
        if o["main"] == main and any(a[0] == b[0] and a[1] < b[2] and b[1] < a[2] for a in o["open"] for b in j["open"]):
            raise SiteError("This junction would overlap junction %s." % o["id"])
    j["id"] = new_id(St, "J")
    j["name"] = j["name"] or "Junction %s" % j["id"][1:]
    St.setdefault("junctions", {})[j["id"]] = j
    for a in (main, side):
        _road(St, a)
    return {**summary(St, j), "side_moved": moved}


def summary(St: dict, j: dict) -> dict:
    return {**{k: j[k] for k in ("id", "name", "main", "side", "radius", "blend", "returns", "steepest_percent", "misses", "arms", "tangents")}, "corridors": [St["roads"][a].get("corridor") for a in (j["main"], j["side"])]}


def remake(St: dict, aid: str) -> list:
    hit = [j for j in (St.get("junctions") or {}).values() if aid in (j["main"], j["side"])]
    for j in hit:
        if j["arms"] == 1:
            lo, hi = P.span(St["alignments"][j["side"]])
            _reach(St, j["main"], j["side"], max(REACH, (hi - lo) / 3.0))
        _solve(St, j)
    for a in sorted({x for j in hit for x in (j["main"], j["side"])}):
        _road(St, a)
    return [j["id"] for j in hit]


def remove(St: dict, jid: str) -> dict:
    j = (St.get("junctions") or {}).pop(jid, None)
    if j is None:
        raise KeyError("No junction %s." % jid)
    for a in (j["main"], j["side"]):
        if a in St["alignments"] and a in St.get("roads", {}):
            _road(St, a)
            if not any(a in (o["main"], o["side"]) for o in St["junctions"].values()):
                cid = St["roads"].pop(a).get("corridor")
                St["corridors"].get(cid, {}).pop("junction", None)
    return {"removed": jid}


def finished(St: dict, ids: list, name: str = "") -> dict:
    from app.site.grading import finish
    from app.site.store import mesh_of

    meshes, base = [], ""
    ids = ids or list(St["corridors"])
    for cid in ids:
        c = St["corridors"].get(cid)
        if c is None:
            raise KeyError("No corridor %s." % cid)
        base = base or c.get("surface") or next(iter(St["surfaces"]), "")
        meshes.append(mesh_of(c))
        for j in (St.get("junctions") or {}).values():
            if c["alignment"] == j["main"]:
                meshes.append(mesh_of(j))
    if not base:
        raise SiteError("Make the corridor over a surface first.")
    return finish(St, base, meshes, name or "Finished ground", "corridor " + " ".join(ids))


def reground(St: dict, sid: str) -> None:
    if any(s.get("live") == sid for s in St["surfaces"].values()):
        for aid in sorted({c["alignment"] for c in St["corridors"].values() if not c.get("junction")}):
            C.remake(St, aid)
        for j in list((St.get("junctions") or {}).values()):
            remake(St, j["main"])
        follow(St)


def follow(St: dict, start: bool = False) -> str:
    live = next((s for s in St["surfaces"].values() if s.get("live")), None)
    if live is not None and live["live"] not in St["surfaces"]:
        live.pop("live")
        live = None
    if not St["corridors"] or not St["surfaces"] or (live is None and not start):
        if live is not None:
            St["surfaces"].pop(live["id"])
            if live["live"] in St["surfaces"]:
                St["surfaces"][live["live"]]["hidden"] = False
        return ""
    base = {k: s.get("hidden") for k, s in St["surfaces"].items()}
    if live is not None:
        St["surfaces"].pop(live["id"])
    r = finished(St, [], live["name"] if live else "")
    new = St["surfaces"].pop(r["id"])
    new["live"] = r["hidden"]
    if live is not None:
        new["id"] = live["id"]
        St["surfaces"][r["hidden"]]["hidden"] = base.get(r["hidden"])
        if live.get("hidden"):
            new["hidden"] = True
    St["surfaces"][new["id"]] = new
    return new["id"]
