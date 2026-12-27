import hashlib
import json
import math

import numpy as np

from app.site import align as A
from app.site import plan as P
from app.site import tin as T
from app.site.tin import SiteError

TYPES = ("siteplan", "siteprofile", "sitesections", "sitetable")
TABLES = ("parcels", "alignment", "profile", "parking", "drainage", "earthwork", "points")
LAYERS = {
    "C-ROAD-CNTR": (1, 35, "CENTER"), "C-ROAD-EDGE": (7, 25, "Continuous"), "C-ROAD-DAYL": (3, 13, "DASHED"), "C-TOPO-MAJR": (34, 25, "Continuous"), "C-TOPO-MINR": (8, 9, "Continuous"), "C-PROP-LINE": (5, 35, "PHANTOM2"), "C-PROP-TEXT": (5, 18, "Continuous"),
    "C-PRKG": (7, 18, "Continuous"), "C-PROF-GRND": (3, 25, "DASHED"), "C-PROF-DSGN": (1, 50, "Continuous"), "C-PROF-GRID": (8, 5, "Continuous"), "C-ANNO-TEXT": (7, 18, "Continuous"), "C-ANNO-MTCH": (6, 50, "DASHED"), "C-STRM": (5, 35, "Continuous"),
    "C-SSWR": (30, 35, "Continuous"), "C-WATR": (4, 35, "DASHDOT2"), "C-SURV": (7, 13, "Continuous"), "C-MAPS": (9, 13, "Continuous"), "C-ANNO-TABL": (7, 18, "Continuous"),
}


def signature(St: dict | None) -> str:
    if not St:
        return ""
    keep = {k: v for k, v in St.items() if k not in ("show", "clouds", "rain", "visible")}
    return hashlib.sha256(json.dumps(keep, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]


def norm(St: dict, v: dict, out: dict) -> dict:
    t = out["type"]
    num = lambda k, d=None: float(v[k]) if v.get(k) not in (None, "") else d
    if v.get("set"):
        out["set"] = str(v["set"])[:60]
    if t in ("siteplan", "siteprofile"):
        aid = str(v.get("alignment") or next(iter(St["alignments"]), ""))
        al = St["alignments"].get(aid)
        if al is None:
            raise SiteError("Draw an alignment first." if not aid else "No alignment %s." % aid)
        lo, hi = P.span(al)
        out.update(alignment=aid, start=max(lo, num("start", lo)), end=min(hi, num("end", hi)), before=str(v.get("before") or "")[:20], after=str(v.get("after") or "")[:20])
        if out["end"] - out["start"] < 1000.0:
            raise SiteError("A plan or profile view covers at least 1 m of the alignment.")
        if t == "siteplan":
            out["width"] = max(num("width", 80000.0), 2000.0)
        else:
            out["vexag"] = num("vexag", 10.0)
            if not 0.5 <= out["vexag"] <= 100:
                raise SiteError("A profile is stretched upwards 0.5 to 100 times.")
        out["name"] = out["name"] or "%s %s" % (al["name"], "plan" if t == "siteplan" else "profile")
    elif t == "sitesections":
        cid = str(v.get("corridor") or next(iter(St["corridors"]), ""))
        c = St["corridors"].get(cid)
        if c is None:
            raise SiteError("Make a corridor first." if not cid else "No corridor %s." % cid)
        out.update(corridor=cid, stations=[float(s) for s in v.get("stations") or []][:200], columns=max(1, int(num("columns", 2))), vexag=num("vexag", 1.0), cell=[float(x) for x in v.get("cell") or []], every=num("every", 0.0))
        out["name"] = out["name"] or "Cross sections"
    else:
        k = str(v.get("table") or "parcels")
        if k not in TABLES:
            raise SiteError("A site table lists %s." % ", ".join(TABLES))
        out.update(table=k, of=str(v.get("of") or ""), first=int(num("first", 0)), rows=int(num("rows", 0)))
        out["name"] = out["name"] or {"parcels": "Parcel table", "alignment": "Alignment data", "profile": "Profile data", "parking": "Parking count", "drainage": "Drainage schedule", "earthwork": "Earthwork by station", "points": "Survey points"}[k]
    return out


def prims(St: dict, v: dict) -> list:
    if v["type"] == "siteplan":
        return plan_view(St, v)
    if v["type"] == "siteprofile":
        return profile_view(St, v)
    if v["type"] == "sitesections":
        return section_view(St, v)
    from app.building.sheets import _table_prims

    t = table(St, v)
    if v["rows"]:
        t = {**t, "rows": t["rows"][v["first"]:v["first"] + v["rows"]]}
    return [{**p, "L": "C-ANNO-TABL"} for p in _table_prims(t)]


def _pl(L, pts, closed=False) -> dict:
    return {"k": "pg" if closed else "pl", "L": L, "e": "", "pts": [[float(p[0]), float(p[1])] for p in pts]}


def _tx(L, p, s, h=2.0, al="bl", rot=0.0) -> dict:
    return {"k": "t", "L": L, "e": "", "p": [float(p[0]), float(p[1])], "s": str(s), "h": h, "al": al, "rot": float(rot)}


def _clip(pts: np.ndarray, planes: list) -> list:
    out, cur = [], []
    for a, b in zip(pts[:-1, :2], pts[1:, :2]):
        t0, t1 = 0.0, 1.0
        d = b - a
        for n, c in planes:
            fa, fd = float(n @ a) - c, float(n @ d)
            if abs(fd) < 1e-12:
                if fa < 0:
                    t0, t1 = 1.0, 0.0
                    break
                continue
            t = -fa / fd
            if fd > 0:
                t0 = max(t0, t)
            else:
                t1 = min(t1, t)
        if t0 >= t1:
            if len(cur) > 1:
                out.append(cur)
            cur = []
            continue
        p, q = a + d * t0, a + d * t1
        if t0 > 0 or not cur:
            if len(cur) > 1:
                out.append(cur)
            cur = [p]
        cur.append(q)
        if t1 < 1:
            out.append(cur)
            cur = []
    if len(cur) > 1:
        out.append(cur)
    return out


def _nice(x: float) -> float:
    k = 10 ** math.floor(math.log10(max(x, 1e-9)))
    return next(m * k for m in (1, 2, 5, 10) if m * k >= x * (1 - 1e-9))


def corridor_lines(St: dict, c: dict) -> list:
    from app.site.corridor import sections_of

    al = St["alignments"].get(c["alignment"])
    S = sections_of(c)
    if al is None or not S:
        return []
    out, i = [], 0
    while i < len(S):
        j = i
        m = len(S[i]["design"])
        while j + 1 < len(S) and len(S[j + 1]["design"]) == m and S[j + 1]["sta"] > S[j]["sta"]:
            j += 1
        if j > i:
            sta = np.array([s["sta"] for s in S[i:j + 1]])
            O = np.array([s["design"] for s in S[i:j + 1]], float)
            for k in range(m):
                if k and np.allclose(O[:, k, 0], O[:, k - 1, 0], atol=20.0):
                    continue
                out.append({"pts": np.c_[P.offset_points(al, sta, O[:, k, 0]), O[:, k, 1]], "edge": k in (0, m - 1), "centre": bool(np.allclose(O[:, k, 0], 0.0, atol=0.5))})
        i = j + 1
    return out


def plan_view(St: dict, v: dict) -> list:
    from app.site import parcels as L
    from app.site import survey as V
    from app.site.faces import outline
    from app.site.mapio import chain, map_lines
    from app.site.store import mesh_of

    al = St["alignments"].get(v["alignment"])
    if al is None:
        raise SiteError("The alignment of view %s is gone." % v["name"])
    k = float(v["scale"])
    s0, s1, hw = v["start"], v["end"], v["width"] / 2.0
    e = P.locate(al, [s0, s1])
    a, b = np.array([e["x"][0], e["y"][0]]), np.array([e["x"][1], e["y"][1]])
    th = math.atan2(b[1] - a[1], b[0] - a[0])
    R = np.array([[math.cos(th), math.sin(th)], [-math.sin(th), math.cos(th)]])
    turn = lambda p: (np.asarray(p, float)[:, :2] - a) @ R.T
    s = P.key_stations(al, max(k * 2.0, 500.0))
    s = np.unique(np.r_[s0, s[(s > s0) & (s < s1)], s1])
    q = P.locate(al, s)
    axis = turn(np.c_[q["x"], q["y"]])
    mid = (axis[:, 1].min() + axis[:, 1].max()) / 2.0
    t = [e["th"][0] - th, e["th"][1] - th]
    n0, n1 = np.array([math.cos(t[0]), math.sin(t[0])]), -np.array([math.cos(t[1]), math.sin(t[1])])
    planes = [(n0, float(n0 @ axis[0]) - 1.0), (n1, float(n1 @ axis[-1]) - 1.0), (np.array([0.0, 1.0]), mid - hw), (np.array([0.0, -1.0]), -(mid + hw))]
    x0, x1 = axis[:, 0].min() - 3.0 * k, axis[:, 0].max() + 3.0 * k
    frame = planes[2:] + [(np.array([1.0, 0.0]), x0), (np.array([-1.0, 0.0]), -x1)]
    planes += frame[2:]
    said = set()
    inside = lambda p: all(float(n @ np.asarray(p)[:2]) >= c for n, c in planes)
    out = []

    def draw(layer, pts, closed=False):
        p = turn(pts)
        if closed:
            p = np.vstack([p, p[:1]])
        if (p.max(axis=0) < [axis[:, 0].min() - hw, mid - hw]).any() or (p.min(axis=0) > [axis[:, 0].max() + hw, mid + hw]).any():
            return
        for c in _clip(p, planes):
            out.append(_pl(layer, c))

    def label(layer, p, s_, h=2.0, al_="mc", rot=0.0):
        r = turn(np.asarray([p]))[0]
        if inside(r):
            deg = math.degrees(rot - th)
            deg = (deg + 90.0) % 180.0 - 90.0
            out.append(_tx(layer, r, s_, h, al_, deg))

    for m in (St.get("maps") or {}).values():
        for l in map_lines(m):
            draw("C-MAPS", l)
    step = float(St.get("contour") or 1000.0)
    box = np.vstack([axis.min(axis=0), axis.max(axis=0)])
    corners = np.array([[box[0, 0] - hw, mid - hw], [box[1, 0] + hw, mid - hw], [box[1, 0] + hw, mid + hw], [box[0, 0] - hw, mid + hw]]) @ R + a
    lo, hi = corners.min(axis=0), corners.max(axis=0)
    for srf in St["surfaces"].values():
        if srf.get("hidden"):
            continue
        tin = mesh_of(srf)
        B = tin["verts"][tin["tris"]][:, :, :2]
        near = (B.max(axis=1) >= lo).all(axis=1) & (B.min(axis=1) <= hi).all(axis=1)
        if not near.any():
            continue
        used, inv = np.unique(tin["tris"][near], return_inverse=True)
        part = {"verts": tin["verts"][used], "tris": inv.reshape(-1, 3)}
        while np.ptp(part["verts"][:, 2]) / step > 400:
            step *= 2.0
        for lv in T.contours(part, step, True):
            major = abs(round(lv["z"] / step)) % 5 == 0
            for c in chain(lv["segments"]):
                draw("C-TOPO-MAJR" if major else "C-TOPO-MINR", c)
                if major and len(c) > 8:
                    i = len(c) // 2
                    label("C-TOPO-MAJR", c[i], "%.*f" % (0 if step % 1000 == 0 else 1, lv["z"] / 1000.0), 1.8, "mc", math.atan2(c[i + 1][1] - c[i - 1][1], c[i + 1][0] - c[i - 1][0]))
    for c in St["corridors"].values():
        for l in corridor_lines(St, c):
            if not l["centre"]:
                draw("C-ROAD-DAYL" if l["edge"] else "C-ROAD-EDGE", l["pts"])
    for j in (St.get("junctions") or {}).values():
        jm = mesh_of(j)
        for r in outline(jm["verts"], jm["tris"]):
            draw("C-ROAD-EDGE", r, True)
    for p in (St.get("parcels") or {}).values():
        draw("C-PROP-LINE", p["ring"], True)
        c = L._inner(p["ring"])
        d = L.describe(p)
        lift = np.array([-math.sin(th), math.cos(th)]) * k
        label("C-PROP-TEXT", c + lift * 1.0, p["name"], 2.5, "bc", th)
        label("C-PROP-TEXT", c - lift * 1.0, "%s m²" % format(round(d["area_m2"]), ","), 2.0, "tc", th)
        for x in d["courses"]:
            if x["length_m"] * 1000.0 < 22.0 * k:
                continue
            f, g = np.asarray(x["from"]), np.asarray(x["to"])
            m = np.asarray(x["mid"]) if x["type"] == "curve" else (f + g) / 2.0
            spot = tuple(np.round(m / (2.0 * k)).astype(int).tolist())
            if any((spot[0] + i, spot[1] + j) in said for i in (-1, 0, 1) for j in (-1, 0, 1)):
                continue
            said.add(spot)
            u = (g - f) / max(float(np.hypot(*(g - f))), 1e-9)
            r = math.atan2(u[1], u[0])
            txt = "%s  %.2f" % (x["bearing"], x["length_m"]) if x["type"] == "line" else "R=%.2f L=%.2f" % (x["radius_m"], x["length_m"])
            label("C-PROP-TEXT", m + np.array([-u[1], u[0]]) * 1.8 * k, txt, 1.6, "mc", r)
    for pk in (St.get("parking") or {}).values():
        for r in pk["stalls"] + pk["accessible"] + pk["access_aisles"] + pk["islands"]:
            draw("C-PRKG", r, True)
        for r in pk["accessible"]:
            label("C-PRKG", np.mean(r, axis=0), "A", 2.5, "mc", th)
        label("C-PRKG", np.mean(pk["outline"], axis=0), "%d stalls" % pk["count"], 3.0, "mc", th)
    for l in V.linework(St) if St.get("points") else []:
        draw("C-SURV", l["points"])
    if St.get("points"):
        for p in St["points"].values():
            r = turn(np.array([[p["x"], p["y"]]]))[0]
            if inside(r):
                d = 1.0 * k
                out += [_pl("C-SURV", [r - [d, 0], r + [d, 0]]), _pl("C-SURV", [r - [0, d], r + [0, d]])]
                if len(St["points"]) <= 400:
                    out.append(_tx("C-SURV", r + [1.5 * d, 0.3 * d], "%s %.2f %s" % (p["name"], p["z"] / 1000.0, p["code"]), 1.4))
    for x in St["pipes"].values():
        f, g = St["structures"].get(x["from"]), St["structures"].get(x["to"])
        if f and g:
            lay = "C-SSWR" if x["network"] == "sanitary" else "C-STRM"
            draw(lay, [f["at"], g["at"]])
            m = (np.asarray(f["at"]) + g["at"]) / 2.0
            L_ = math.dist(f["at"], g["at"])
            if L_ > 25.0 * k:
                r = math.atan2(g["at"][1] - f["at"][1], g["at"][0] - f["at"][0])
                label(lay, m + np.array([-math.sin(r), math.cos(r)]) * 2.0 * k, "%d mm at %.2f%%" % (x["diameter"], (x["invert_out"] - x["invert_in"]) / max(L_, 1.0) * 100.0), 1.8, "mc", r)
    for x in St["structures"].values():
        r = turn(np.array([x["at"]]))[0]
        if inside(r):
            out.append({"k": "c", "L": "C-SSWR" if x["network"] == "sanitary" else "C-STRM", "e": "", "c": r.tolist(), "r": max(x["diameter"] / 2.0, 1.2 * k)})
            out.append(_tx("C-STRM", r + [2.0 * k, 2.0 * k], x["name"], 1.8))
    W = St.get("water") or {}
    for x in (W.get("links") or {}).values():
        draw("C-WATR", [W["nodes"][x["from"]]["at"], W["nodes"][x["to"]]["at"]])
    for x in (W.get("nodes") or {}).values():
        r = turn(np.array([x["at"]]))[0]
        if inside(r):
            out += [{"k": "c", "L": "C-WATR", "e": "", "c": r.tolist(), "r": 1.0 * k}, _tx("C-WATR", r + [1.6 * k, -2.6 * k], x["name"], 1.8)]
    out.append(_pl("C-ROAD-CNTR", axis))
    from app.site.roads import station_text

    every = _nice(20.0 * k)
    for x in np.arange(math.ceil(s0 / every) * every, s1 + 1.0, every):
        w = P.locate(al, [x])
        r = float(w["th"][0]) - th
        c = turn(np.c_[w["x"], w["y"]])[0]
        n = np.array([-math.sin(r), math.cos(r)])
        out += [_pl("C-ROAD-CNTR", [c - n * 1.2 * k, c + n * 1.2 * k]), _tx("C-ANNO-TEXT", c + n * 3.0 * k, station_text(al, float(x)), 2.0, "mc", (math.degrees(r) + 90) % 180 - 90)]
    st = al["station"]
    for el in al["elements"]:
        m = st + el["length"] / 2.0
        if el["type"] == "arc" and s0 <= m <= s1:
            w = P.locate(al, [m])
            r = float(w["th"][0]) - th
            c = turn(np.c_[w["x"], w["y"]])[0] - np.array([-math.sin(r), math.cos(r)]) * 4.0 * k
            out.append(_tx("C-ANNO-TEXT", c, "R=%.1f  L=%.1f" % (el["radius"] / 1000.0, el["length"] / 1000.0), 2.0, "mc", (math.degrees(r) + 90) % 180 - 90))
        st += el["length"]
    lo_, hi_ = P.span(al)
    for x, c, r, name, on in ((s0, axis[0], t[0], v.get("before"), s0 > lo_ + 1.0), (s1, axis[-1], t[1], v.get("after"), s1 < hi_ - 1.0)):
        if not on:
            continue
        n = np.array([-math.sin(r), math.cos(r)])
        up, dn = (mid + hw - c[1]) / max(n[1], 0.2), (c[1] - mid + hw) / max(n[1], 0.2)
        cut = _clip(np.array([c - n * dn, c + n * up]), frame)
        out += [_pl("C-ANNO-MTCH", q) for q in cut]
        d = 2.5 * k * (1 if x == s0 else -1)
        tail = " · SEE SHEET %s" % name if name else ""
        end = np.asarray(cut[0][-1]) if cut else c
        out.append(_tx("C-ANNO-MTCH", c + (end - c) * 0.66 + np.array([math.cos(r), math.sin(r)]) * d, "MATCH LINE %s%s" % (station_text(al, x), tail), 2.5, "mc", math.degrees(r) + 90.0 if math.degrees(r) + 90.0 <= 90.0 + 1e-9 else math.degrees(r) - 90.0))
    c = np.array([axis[:, 0].max() - 10.0 * k, mid + hw - 11.0 * k])
    up = R @ np.array([0.0, 1.0])
    sd = np.array([-up[1], up[0]])
    out += [_pl("C-ANNO-TEXT", [c + up * 8 * k, c - up * 5 * k + sd * 3 * k, c - up * 2.5 * k, c - up * 5 * k - sd * 3 * k], True), _tx("C-ANNO-TEXT", c + up * 10.5 * k, "N", 3.5, "mc")]
    out.append(_pl("C-ANNO-TEXT", [[x0, mid - hw], [x1, mid - hw], [x1, mid + hw], [x0, mid + hw]], True))
    return out


def _ground(St: dict, al: dict, s: np.ndarray, sid: str = ""):
    from app.site.store import tin_of

    base = sid or next((k for k, x in St["surfaces"].items() if not str(x.get("source", "")).startswith(("grading", "corridor"))), "") or next(iter(St["surfaces"]), "")
    if not base:
        return None
    q = P.locate(al, s)
    return T.sample(tin_of(St, base), np.c_[q["x"], q["y"]])


def _span_z(St: dict, al: dict, s0: float, s1: float) -> tuple:
    s = np.linspace(s0, s1, 400)
    g, d = _ground(St, al, s), A.profile_zs(al, s)
    z = np.concatenate([x[~np.isnan(x)] for x in (g, d) if x is not None] or [np.zeros(0)])
    if not len(z):
        raise SiteError("Alignment %s has neither a ground surface nor a design profile to draw." % al["name"])
    return float(z.min()), float(z.max())


def profile_view(St: dict, v: dict) -> list:
    from app.site.roads import station_text

    al = St["alignments"].get(v["alignment"])
    if al is None:
        raise SiteError("The alignment of view %s is gone." % v["name"])
    k, vx, s0, s1 = float(v["scale"]), v["vexag"], v["start"], v["end"]
    zlo, zhi = _span_z(St, al, s0, s1)
    dz = _nice(max(8.0 * k / vx, 100.0))
    base = math.floor(zlo / dz) * dz - dz
    top = math.ceil(zhi / dz) * dz + dz
    X, Y = lambda s: s - s0, lambda z: (z - base) * vx
    every = _nice(20.0 * k)
    out = []
    ticks = [float(x) for x in np.arange(math.ceil(s0 / every - 1e-9) * every, s1 + 1.0, every)]
    H = Y(top)
    for i in range(int(round((top - base) / dz)) + 1):
        y = Y(base + i * dz)
        out += [_pl("C-PROF-GRID", [[0, y], [s1 - s0, y]]), _tx("C-ANNO-TEXT", [-2.0 * k, y], "%.2f" % ((base + i * dz) / 1000.0), 2.0, "mr")]
    for x in ticks:
        out.append(_pl("C-PROF-GRID", [[X(x), 0], [X(x), H]]))
    out.append(_pl("C-ANNO-TEXT", [[0, 0], [s1 - s0, 0], [s1 - s0, H], [0, H]], True))
    s = np.unique(np.r_[np.linspace(s0, s1, max(int((s1 - s0) / max(k * 0.5, 250.0)), 60)), [p[0] for p in al.get("profile") or [] if s0 < p[0] < s1]])
    g = _ground(St, al, s)
    if g is not None:
        run = []
        for x, z in zip(s, g):
            if np.isnan(z):
                if len(run) > 1:
                    out.append(_pl("C-PROF-GRND", run))
                run = []
            else:
                run.append([X(x), Y(z)])
        if len(run) > 1:
            out.append(_pl("C-PROF-GRND", run))
    d = A.profile_zs(al, s)
    if d is not None:
        pv = sorted(al["profile"])
        on = (s >= pv[0][0] - 1e-6) & (s <= pv[-1][0] + 1e-6)
        if on.sum() > 1:
            out.append(_pl("C-PROF-DSGN", np.c_[X(s[on]), Y(d[on])]))
        for p, q in zip(pv, pv[1:]):
            a, b = max(p[0], s0), min(q[0], s1)
            if b - a < 14.0 * k:
                continue
            gr = (q[1] - p[1]) / (q[0] - p[0])
            m = (a + b) / 2.0
            z = float(A.profile_zs(al, [m])[0])
            out.append(_tx("C-ANNO-TEXT", [X(m), Y(z) + 2.5 * k], "%+.2f%%" % (gr * 100.0), 2.2, "bc", math.degrees(math.atan(gr * vx))))
        for c in A.curves(al):
            if not s0 <= c["pvi"] <= s1 or c["k_m"] is None:
                continue
            x = X(c["pvi"])
            up = c["kind"] == "crest"
            y = min(Y(max(c["pvi_z"], float(A.profile_zs(al, [c["pvi"]])[0]))) + 7.0 * k, H - 9.0 * k) if up else max(Y(min(c["pvi_z"], float(A.profile_zs(al, [c["pvi"]])[0]))) - 7.0 * k, 9.0 * k)
            a, b = max(X(c["from"]), 0.0), min(X(c["to"]), s1 - s0)
            out += [_pl("C-ANNO-TEXT", [[a, y], [b, y]]), _pl("C-ANNO-TEXT", [[a, y - k], [a, y + k]]), _pl("C-ANNO-TEXT", [[b, y - k], [b, y + k]])]
            r = [("PVI %s  %.3f" % (station_text(al, c["pvi"]), c["pvi_z"] / 1000.0)), "L=%.1f m  K=%.1f" % (c["length"] / 1000.0, c["k_m"])]
            for i, txt in enumerate(r):
                out.append(_tx("C-ANNO-TEXT", [x, y + (3.8 - 2.8 * i) * k if up else y - (1.2 + 2.8 * i) * k], txt, 1.8, "bc" if up else "tc"))
    for pp in St["pipes"].values():
        f, w = St["structures"].get(pp["from"]), St["structures"].get(pp["to"])
        if not f or not w:
            continue
        sta, off = P.project(al, np.array([f["at"], w["at"]]), 15000.0)
        if np.isnan(off).any():
            continue
        lay = "C-SSWR" if pp["network"] == "sanitary" else "C-STRM"
        for up in (0.0, pp["diameter"]):
            c = _clip(np.array([[X(sta[0]), Y(pp["invert_out"] + up)], [X(sta[1]), Y(pp["invert_in"] + up)]]), [(np.array([1.0, 0.0]), 0.0), (np.array([-1.0, 0.0]), -(s1 - s0)), (np.array([0.0, 1.0]), 0.0), (np.array([0.0, -1.0]), -H)])
            out += [_pl(lay, q) for q in c]
        for i, x in enumerate((f, w)):
            if s0 <= sta[i] <= s1:
                r = x["diameter"] / 2.0
                y0, y1 = max(Y(x["invert"]), 0.0), min(Y(x["rim"]), H)
                if y1 > y0:
                    out += [_pl(lay, [[X(sta[i]) - r, y0], [X(sta[i]) + r, y0], [X(sta[i]) + r, y1], [X(sta[i]) - r, y1]], True), _tx(lay, [X(sta[i]), y1 + k], x["name"], 1.6, "bc")]
    rows = [("Station", 16.0), ("Ground", 14.0), ("Design", 14.0), ("Cut or fill", 14.0)]
    y = 0.0
    tg, td = (_ground(St, al, np.array(ticks)) if ticks else None), (A.profile_zs(al, ticks) if ticks else None)
    pv = sorted(al.get("profile") or [])
    for i, (name, hgt) in enumerate(rows):
        y1 = y - hgt * k
        out += [_pl("C-ANNO-TEXT", [[0, y], [s1 - s0, y], [s1 - s0, y1], [0, y1]], True), _tx("C-ANNO-TEXT", [-2.0 * k, (y + y1) / 2.0], name, 2.0, "mr")]
        for j, x in enumerate(ticks):
            if not 2.0 * k <= X(x) <= s1 - s0 - 1.0 * k:
                continue
            gz = None if tg is None or np.isnan(tg[j]) else float(tg[j])
            dz_ = None if td is None or not pv[0][0] - 1 <= x <= pv[-1][0] + 1 else float(td[j])
            txt = station_text(al, x) if i == 0 else "" if gz is None and i in (1, 3) else "%.3f" % (gz / 1000.0) if i == 1 else "" if dz_ is None else "%.3f" % (dz_ / 1000.0) if i == 2 else "%+.3f" % ((dz_ - gz) / 1000.0)
            if txt:
                out.append(_tx("C-ANNO-TEXT", [X(x), (y + y1) / 2.0], txt, 1.8, "mc", 90.0))
        y = y1
    lo_, hi_ = P.span(al)
    for x, name, on in ((s0, v.get("before"), s0 > lo_ + 1.0), (s1, v.get("after"), s1 < hi_ - 1.0)):
        if on:
            out.append(_pl("C-ANNO-MTCH", [[X(x), y], [X(x), H]]))
            out.append(_tx("C-ANNO-MTCH", [X(x) + (2.5 if x == s0 else -2.5) * k, H * 0.72], "MATCH LINE %s%s" % (station_text(al, x), " · SEE SHEET %s" % name if name else ""), 2.2, "mc", 90.0))
    out.append(_tx("C-ANNO-TEXT", [0, H + 2.0 * k], "Horizontal 1:%d   Vertical 1:%g   Datum %.2f" % (v["scale"], round(v["scale"] / vx, 2), base / 1000.0), 2.0))
    return out


def _datum(z) -> float:
    """The whole metre a cross section is measured from."""
    return math.floor(min(z) / 1000.0) * 1000.0


def _cell(rows: list, scale: float, vx: float) -> tuple:
    w = max(max(abs(p[0]) for p in r["design"]) for r in rows) + 2000.0
    h = 0.0
    for r in rows:
        z = [p[1] for p in r["design"]] + [p[1] for p in r.get("ground") or []]
        h = max(h, (max(z) - _datum(z)) * vx)
    return 2 * w + 16.0 * scale, h + 26.0 * scale


def section_view(St: dict, v: dict) -> list:
    from app.site.corridor import sections_of

    c = St["corridors"].get(v["corridor"])
    if c is None:
        raise SiteError("The corridor of view %s is gone." % v["name"])
    S = sections_of(c)
    if v["stations"]:
        at = np.array([s["sta"] for s in S])
        S = [S[int(np.argmin(np.abs(at - x)))] for x in v["stations"]]
    if not S:
        raise SiteError("Corridor %s has no cross sections; make it again." % v["corridor"])
    if len(S) > 60:
        S = S[:: math.ceil(len(S) / 60)]
    k, vx = float(v["scale"]), v["vexag"] or 1.0
    W, H = v["cell"] if len(v["cell"]) == 2 else _cell(S, k, vx)
    out = []
    n = v["columns"]
    nr = math.ceil(len(S) / n)
    for i, s in enumerate(S):
        cx, cy = (i // nr + 0.5) * W, (i % nr) * H
        d = np.array(s["design"], float)
        g = np.array(s.get("ground") or [], float).reshape(-1, 2)
        z = np.r_[d[:, 1], g[:, 1]]
        base = _datum(z)
        fy = lambda q: cy + 14.0 * k + (q - base) * vx
        half = W / 2.0 - 8.0 * k
        out.append(_pl("C-ANNO-TEXT", [[cx - half, cy + 12.0 * k], [cx + half, cy + 12.0 * k]]))
        if len(g) > 1:
            out.append(_pl("C-PROF-GRND", [[cx + o, fy(q)] for o, q in g]))
        out.append(_pl("C-PROF-DSGN", [[cx + o, fy(q)] for o, q in d]))
        zc = float(np.interp(0.0, d[:, 0], d[:, 1]))
        out += [_pl("C-ROAD-CNTR", [[cx, cy + 12.0 * k], [cx, fy(z.max()) + 3.0 * k]]), _tx("C-ANNO-TEXT", [cx, fy(z.max()) + 4.0 * k], "%.3f" % (zc / 1000.0), 1.8, "bc")]
        step = _nice(half / 5.0)
        for m in range(-5, 6):
            if abs(m * step) <= half:
                out += [_pl("C-ANNO-TEXT", [[cx + m * step, cy + 12.0 * k], [cx + m * step, cy + 11.0 * k]]), _tx("C-ANNO-TEXT", [cx + m * step, cy + 10.4 * k], "%g" % (m * step / 1000.0), 1.6, "tc")]
        out.append(_tx("C-ANNO-TEXT", [cx, cy + 6.0 * k], s["label"], 2.8, "tc"))
        if "cut_m2" in s:
            out.append(_tx("C-ANNO-TEXT", [cx, cy + 2.4 * k], "Cut %.2f m²   Fill %.2f m²" % (s["cut_m2"], s["fill_m2"]), 1.8, "tc"))
        out.append(_tx("C-ANNO-TEXT", [cx - half, cy + 13.0 * k], "%.2f" % (base / 1000.0), 1.6, "bl"))
    return out


def _on_grid(St: dict) -> tuple:
    """Sheets and tables give a place in the numbers of the survey, not from the project's own zero."""
    g = St.get("geo")
    if not g:
        return "m", lambda x, y, z=0.0: (x / 1000.0, y / 1000.0, z / 1000.0)
    from app.site import geodesy as Z

    w = g["crs"].get("unit") or 1.0

    def on(x, y, z=0.0):
        p = Z.to_map(g, [[x, y, z]])[0]
        return float(p[0]), float(p[1]), float(p[2]) / w

    return "ft" if abs(w - 0.3048) < 1e-5 else "m", on


def table(St: dict, v: dict) -> dict:
    k = v["table"]
    if k == "parcels":
        from app.site.parcels import table as rows

        t = rows(St)
        return {"columns": ["Lot", "Name", "Area m²", "Area ha", "Frontage m", "Perimeter m"], "widths": [14, 40, 26, 22, 26, 28],
                "rows": [[p["number"], p["name"], "%.2f" % p["area_m2"], "%.4f" % p["area_ha"], "%.2f" % p["frontage_m"], "%.2f" % p["perimeter_m"]] for p in t["parcels"]] + [["", "1 lot" if t["lots"] == 1 else "%d lots" % t["lots"],"%.2f" % t["lot_area_m2"], "%.4f" % (t["lot_area_m2"] / 1e4), "", ""]]}
    if k in ("alignment", "profile"):
        aid = v["of"] or next(iter(St["alignments"]), "")
        al = St["alignments"].get(aid)
        if al is None:
            raise SiteError("Draw an alignment first.")
        from app.site.roads import station_text

        if k == "profile":
            cv = {c["pvi"]: c for c in A.curves(al) if c["k_m"] is not None}
            g = {x["from"]: x["grade_percent"] for x in A.grades(al)}
            return {"columns": ["Station", "Level m", "Grade out %", "Curve m", "K"], "widths": [28, 24, 26, 22, 18], "rows": [[station_text(al, p[0]), "%.3f" % (p[1] / 1000.0), "%+.3f" % g[p[0]] if p[0] in g else "", "%.1f" % (cv[p[0]]["length"] / 1000.0) if p[0] in cv else "", "%.1f" % cv[p[0]]["k_m"] if p[0] in cv else ""] for p in sorted(al["profile"])]}
        rows = []
        u, on = _on_grid(St)
        turn = math.radians((St.get("geo") or {}).get("rotation") or 0.0)
        q = P.poses(al)
        for e, (s, x, y, th, *_r) in zip(al["elements"], q):
            rows.append([e["type"].capitalize(), station_text(al, s), "%.3f" % (e["length"] / 1000.0), "%.2f" % (e["radius"] / 1000.0) if e["type"] == "arc" else "", P.bearing_text(math.cos(th + turn), math.sin(th + turn)), *("%.3f" % c for c in on(x, y)[:2])])
        return {"columns": ["Element", "Station", "Length m", "Radius m", "Bearing", *(["East " + u, "North " + u] if St.get("geo") else ["x m", "y m"])], "widths": [20, 26, 24, 22, 34, 26, 26], "rows": rows}
    if k == "parking":
        return {"columns": ["Area", "Stalls", "Accessible", "Total", "m² per stall"], "widths": [44, 20, 24, 18, 26], "rows": [[p["name"], p["standard"], p["accessible_count"], p["count"], "%.1f" % p["m2_per_stall"]] for p in (St.get("parking") or {}).values()]}
    if k == "drainage":
        rows = []
        for p in St["pipes"].values():
            a, b = St["structures"][p["from"]], St["structures"][p["to"]]
            L = math.dist(a["at"], b["at"])
            rows.append([p["id"], a["name"], b["name"], "%.2f" % (L / 1000.0), "%d" % p["diameter"], "%.2f" % ((p["invert_out"] - p["invert_in"]) / max(L, 1.0) * 100.0), "%.3f" % (p["invert_out"] / 1000.0), "%.3f" % (p["invert_in"] / 1000.0)])
        return {"columns": ["Pipe", "From", "To", "Length m", "Size mm", "Slope %", "Invert out", "Invert in"], "widths": [18, 24, 24, 22, 20, 20, 24, 24], "rows": rows}
    if k == "points":
        u, on = _on_grid(St)
        return {"columns": ["Point", "East " + u, "North " + u, "Level " + u, "Code"], "widths": [20, 30, 30, 24, 40], "rows": [[p["name"], *("%.3f" % c for c in on(p["x"], p["y"], p["z"])), p["code"]] for p in (St.get("points") or {}).values()]}
    from app.site.corridor import sections_of

    cid = v["of"] or next(iter(St["corridors"]), "")
    if cid not in St["corridors"]:
        raise SiteError("Make a corridor first.")
    cut = fill = 0.0
    rows, last = [], None
    S = [s for s in sections_of(St["corridors"][cid]) if "cut_m2" in s]
    for s in S:
        if last:
            L = (s["sta"] - last["sta"]) / 1000.0
            cut += (s["cut_m2"] + last["cut_m2"]) / 2.0 * L
            fill += (s["fill_m2"] + last["fill_m2"]) / 2.0 * L
        last = s
        rows.append([s["label"], "%.2f" % s["cut_m2"], "%.2f" % s["fill_m2"], "%.1f" % cut, "%.1f" % fill, "%+.1f" % (cut - fill)])
    if len(rows) > 2:
        e = _nice(max((S[-1]["sta"] - S[0]["sta"]) / 50.0, 10000.0))
        rows = [r for i, (r, s) in enumerate(zip(rows, S)) if i in (0, len(rows) - 1) or abs(s["sta"] / e - round(s["sta"] / e)) < 1e-6]
    return {"columns": ["Station", "Cut m²", "Fill m²", "Cut m³", "Fill m³", "Balance m³"], "widths": [28, 22, 22, 26, 26, 28], "rows": rows}


def _drop(S: dict, name: str) -> None:
    gone = {k for k, v in S["views"].items() if v.get("set") == name}
    for k in gone:
        del S["views"][k]
    S["sheets"] = [s for s in S["sheets"] if s.get("set") != name]
    for s in S["sheets"]:
        s["views"] = [p for p in s["views"] if p["view"] not in gone]


def _number(S: dict, n: int) -> str:
    while any(s["number"] == "C-%03d" % n for s in S["sheets"]):
        n += 1
    return "C-%03d" % n


def along(h: dict, S: dict, St: dict, raw: dict) -> dict:
    from app.building import sheets as SH

    aid = str(raw.get("alignment") or next(iter(St["alignments"]), ""))
    al = St["alignments"].get(aid)
    if al is None:
        raise SiteError("Draw an alignment first." if not aid else "No alignment %s." % aid)
    paper = SH._paper(raw.get("paper") or "A1")
    scale = int(float(raw.get("scale") or 500))
    _, _, area = SH.sheet_area(paper)
    W, H = area[2] - area[0], area[3] - area[1]
    tag = "along:" + aid
    _drop(S, tag)
    lo, hi = P.span(al)
    usable = (W - 44.0) * scale
    n = max(1, int(math.ceil((hi - lo) / usable - 1e-9)))
    if n > 60:
        raise SiteError("At 1:%d that road needs %d sheets; use a smaller scale." % (scale, n))
    cuts = [lo + min(usable * i, hi - lo) for i in range(n + 1)]
    want = [float(raw["vexag"])] if raw.get("vexag") not in (None, "") else [10.0, 5.0, 4.0, 2.0, 1.0]
    pick = None
    for vx in want:
        tall = 0.0
        for a, b in zip(cuts, cuts[1:]):
            z0, z1 = _span_z(St, al, a, b)
            tall = max(tall, (z1 - z0) / scale * vx + 4 * 8.0 + 58.0 + 8.0)
        pick = vx
        if tall <= H - SH.TITLE_BAND * 2 - SH.GAP - 8.0 - 60.0:
            break
    else:
        raise SiteError("The profile is too tall for %s at 1:%d with the levels stretched %g times; use a larger sheet, a smaller scale or less stretch." % (paper["name"].split(" (")[0], scale, pick))
    plan_h = min(H - tall - 2 * SH.TITLE_BAND - SH.GAP - 16.0, H * 0.62)
    width = float(raw["width"]) if raw.get("width") not in (None, "") else plan_h * scale
    first = int(str(raw.get("first") or 101))
    nums, made = [], []
    for i in range(n):
        s = SH.add_sheet(S, {"paper": paper["name"], "number": _number(S, first + i), "name": "%s plan and profile %d of %d" % (al["name"], i + 1, n)})
        s["set"] = tag
        nums.append(s)
    for i, s in enumerate(nums):
        both = {"alignment": aid, "start": cuts[i], "end": cuts[i + 1], "scale": scale, "set": tag, "before": nums[i - 1]["number"] if i else "", "after": nums[i + 1]["number"] if i + 1 < n else ""}
        a = SH.add_view(h, S, {"type": "siteplan", "width": width, "name": "Plan", **both})
        b = SH.add_view(h, S, {"type": "siteprofile", "vexag": pick, "name": "Profile", **both})
        boxes = [SH._paper_box(SH.view_prims(h, S, q), scale) for q in (a, b)]
        if boxes[0][1] > W + 0.5 or boxes[1][1] > W + 0.5 or boxes[0][2] + boxes[1][2] + 2 * SH.TITLE_BAND > H + 0.5:
            fit = plan_h - (boxes[0][2] + boxes[1][2] + 2 * SH.TITLE_BAND - H) - 1.0
            if raw.get("width") in (None, "") and fit > 40.0:
                a["width"] = fit * scale
                boxes[0] = SH._paper_box(SH.view_prims(h, S, a), scale)
        SH.place(S, s["id"], a["id"], [area[0], round(area[3] - boxes[0][2] - SH.TITLE_BAND, 1)])
        SH.place(S, s["id"], b["id"], [area[0], round(area[1], 1)])
        made.append({"id": s["id"], "number": s["number"], "from": round(cuts[i], 1), "to": round(cuts[i + 1], 1)})
    return {"sheets": made, "scale": scale, "vexag": pick, "alignment": aid}


def stretch(h: dict, S: dict, St: dict, aid: str) -> None:
    from app.building import sheets as SH

    tag, al = "along:" + aid, St["alignments"][aid]
    old = [s for s in S["sheets"] if s.get("set") == tag]
    pair = lambda s: {v["type"]: v for v in (S["views"].get(p["view"]) for p in s["views"]) if v and v.get("set") == tag}
    if not old or any(set(pair(s)) != {"siteplan", "siteprofile"} for s in old):
        return
    paper = SH._paper(old[0]["paper"])
    one = pair(old[0])
    scale, vx = one["siteplan"]["scale"], one["siteprofile"]["vexag"]
    _, _, area = SH.sheet_area(paper)
    W, H = area[2] - area[0], area[3] - area[1]
    lo, hi = P.span(al)
    usable = (W - 44.0) * scale
    n = max(1, int(math.ceil((hi - lo) / usable - 1e-9)))
    again = {"alignment": aid, "paper": paper["name"], "scale": scale, "first": "".join(c for c in old[0]["number"] if c.isdigit()) or 101}
    if n != len(old):
        along(h, S, St, again)
        return
    for i, s in enumerate(old):
        for v in pair(s).values():
            v["start"], v["end"] = lo + min(usable * i, hi - lo), lo + min(usable * (i + 1), hi - lo)
        a, b = (SH._paper_box(SH.view_prims(h, S, pair(s)[t]), scale) for t in ("siteplan", "siteprofile"))
        if a[2] + b[2] + 2 * SH.TITLE_BAND > H + 0.5:
            along(h, S, St, again)
            return


def _pages(St: dict, raw: dict) -> dict:
    from app.building import sheets as SH
    from app.site.corridor import sections_of

    cid = str(raw.get("corridor") or next(iter(St["corridors"]), ""))
    c = St["corridors"].get(cid)
    if c is None:
        raise SiteError("Make a corridor first." if not cid else "No corridor %s." % cid)
    allr = sections_of(c)
    if not allr:
        raise SiteError("Corridor %s has no cross sections; make it again." % cid)
    every = float(raw.get("every") or 20000.0)
    sta = np.array([s["sta"] for s in allr])
    want = np.arange(math.ceil(sta[0] / every - 1e-9) * every, sta[-1] + 1.0, every)
    use = sorted({int(np.argmin(np.abs(sta - x))) for x in want} | {0, len(sta) - 1})
    rows = [allr[i] for i in use]
    paper = SH._paper(raw.get("paper") or "A1")
    vx = float(raw.get("vexag") or 1.0)
    _, _, area = SH.sheet_area(paper)
    W, H = area[2] - area[0] - 12.0, area[3] - area[1] - SH.TITLE_BAND - 14.0

    def fit(scale):
        cw, ch = _cell(rows, scale, vx)
        return int(W * scale // cw), int(H * scale // ch), cw, ch

    scale = int(float(raw.get("scale") or 0))
    if not scale:
        need = {q: math.ceil(len(rows) / (fit(q)[0] * fit(q)[1])) for q in (20, 25, 50, 100, 125, 150, 200, 250, 500, 1000) if fit(q)[0] and fit(q)[1]}
        most = need.get(200) or min(need.values(), default=1)
        scale = min((q for q, n in need.items() if n <= most), default=1000)
    nc, nr, cw, ch = fit(scale)
    if nc < 1 or nr < 1:
        raise SiteError("A cross section does not fit on %s at 1:%d; use a larger sheet or a smaller scale." % (paper["name"].split(" (")[0], scale))
    per = nc * nr
    pages = [rows[i:i + per] for i in range(0, len(rows), per)]
    if len(pages) > 60:
        raise SiteError("That makes %d sheets; space the sections further apart." % len(pages))
    lay = lambda n: min(nc, math.ceil(n / min(nr, max(math.ceil(n / nc), 1))))
    n = len(pages[0])
    cw, ch = min(W * scale / lay(n), 2.0 * cw), min(H * scale / math.ceil(n / lay(n)), 2.0 * ch)
    views = [{"type": "sitesections", "corridor": cid, "stations": [r["sta"] for r in pg], "columns": lay(len(pg)),"vexag": vx, "cell": [cw, ch], "every": every, "scale": scale} for pg in pages]
    return {"corridor": cid, "alignment": c["alignment"], "views": views, "paper": paper["name"], "area": area, "scale": scale, "sections": len(rows)}


def across(h: dict, S: dict, St: dict, raw: dict) -> dict:
    from app.building import sheets as SH

    plan = _pages(St, raw)
    cid, area, tag = plan["corridor"], plan["area"], "across:" + plan["corridor"]
    _drop(S, tag)
    al = St["alignments"].get(plan["alignment"], {"name": cid})
    made = []
    for i, one in enumerate(plan["views"]):
        s = SH.add_sheet(S, {"paper": plan["paper"], "number": _number(S, int(str(raw.get("first") or 301)) + i), "name": "%s cross sections %d of %d" % (al["name"], i + 1, len(plan["views"]))})
        s["set"] = tag
        v = SH.add_view(h, S, {**one, "set": tag, "name": "Cross sections"})
        _, _, high = SH._paper_box(SH.view_prims(h, S, v), plan["scale"])
        SH.place(S, s["id"], v["id"], [area[0], round(max(area[3] - high - SH.TITLE_BAND, area[1]), 1)])
        made.append({"id": s["id"], "number": s["number"], "sections": len(one["stations"])})
    return {"sheets": made, "scale": plan["scale"], "sections": plan["sections"], "corridor": cid}


def follow_across(h: dict, S: dict, St: dict, cid: str) -> bool:
    from app.building import sheets as SH

    tag = "across:" + cid
    old = [s for s in S["sheets"] if s.get("set") == tag]
    mine = [[S["views"][p["view"]] for p in s["views"] if S["views"].get(p["view"], {}).get("set") == tag] for s in old]
    if not old or cid not in St["corridors"] or any(len(m) != 1 for m in mine):
        return False
    views = [m[0] for m in mine]
    was = [x for v in views for x in v["stations"]]
    gaps = np.diff(was)
    every = views[0].get("every") or (float(np.median(gaps)) if len(gaps) else 20000.0)
    raw = {"corridor": cid, "every": every, "paper": old[0]["paper"], "scale": views[0]["scale"], "vexag": views[0]["vexag"], "first": "".join(c for c in old[0]["number"] if c.isdigit()) or 301}
    try:
        plan = _pages(St, raw)
    except SiteError:
        return False
    new = plan["views"]
    if [v["stations"] for v in new] == [v["stations"] for v in views] and np.allclose([v["cell"] for v in new], [v["cell"] for v in views], atol=1.0):
        return False
    if len(new) != len(old):
        across(h, S, St, raw)
        return True
    for s, v, n in zip(old, views, new):
        tall = SH._paper_box(SH.view_prims(h, S, v), v["scale"])[2] if v.get("cell") else 0.0
        v.update({k: n[k] for k in ("stations", "columns", "cell", "every")})
        high = SH._paper_box(SH.view_prims(h, S, v), v["scale"])[2]
        spot = next(p for p in s["views"] if S["views"].get(p["view"]) is v)
        if spot.get("at"):
            spot["at"] = [spot["at"][0], round(max(spot["at"][1] + tall - high, plan["area"][1]), 1)]
    return True


def tables(h: dict, S: dict, St: dict, raw: dict) -> dict:
    from app.building import sheets as SH

    kinds = [str(k) for k in raw.get("tables") or []] or [k for k, on in (("parcels", St.get("parcels")), ("alignment", St["alignments"]), ("parking", St.get("parking")), ("drainage", St["pipes"]), ("earthwork", St["corridors"])) if on]
    if not kinds:
        raise SiteError("The site has nothing to list yet.")
    paper = SH._paper(raw.get("paper") or "A1")
    _, _, area = SH.sheet_area(paper)
    fit = max(int((area[3] - area[1] - SH.TITLE_BAND) / 6.0) - 2, 5)
    tag = "tables"
    _drop(S, tag)
    ids = []
    for k in kinds:
        probe = SH.norm_view(h, S, {"type": "sitetable", "table": k})
        n = len(table(St, probe)["rows"])
        for a in range(0, max(n, 1), fit):
            ids.append(SH.add_view(h, S, {"type": "sitetable", "table": k, "first": a, "rows": fit, "set": tag, "scale": 1})["id"])
    before = {s["id"] for s in S["sheets"]}
    made = SH.layout_views(h, S, ids, paper["name"], "Site tables")
    for i, s in enumerate(x for x in S["sheets"] if x["id"] not in before):
        s["set"] = tag
        s["number"] = ""
        s["number"] = _number(S, int(str(raw.get("first") or 501)) + i)
    return {"sheets": [{"id": s["id"], "number": s["number"]} for s in made]}
