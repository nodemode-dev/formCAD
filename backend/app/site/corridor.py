import math

import numpy as np

from app.site import align as A
from app.site import pack
from app.site import plan as P
from app.site import roads as R
from app.site import tin as T
from app.site.tin import SiteError

PAINT = {"lane": (0.30, 0.30, 0.32), "shoulder": (0.44, 0.42, 0.40), "curb": (0.72, 0.72, 0.70), "sidewalk": (0.62, 0.61, 0.58), "median": (0.45, 0.56, 0.36), "verge": (0.45, 0.56, 0.36), "ditch": (0.46, 0.42, 0.30), "daylight": (0.52, 0.58, 0.36)}
SECTION_SAMPLES = 200


def simple_assembly(raw: dict) -> dict:
    lanes = float(raw.get("lane", 3500.0)) * int(raw.get("lanes", 2)) / 2.0
    fall = float(raw.get("crossfall", 2.5))
    side = float(raw.get("side_slope", 3.0))
    parts = [{"type": "lane", "width": lanes, "slope": -fall}]
    if float(raw.get("shoulder", 1000.0)) > 0:
        parts.append({"type": "shoulder", "width": float(raw.get("shoulder", 1000.0)), "slope": -2 * fall})
    if side > 0:
        parts.append({"type": "daylight", "cut": side, "fill": side})
    return {"both": parts}


def follow_line(St: dict, al: dict, ref: dict) -> dict:
    if ref.get("alignment"):
        o = St["alignments"].get(str(ref["alignment"]))
        if o is None:
            raise KeyError("No alignment %s." % ref["alignment"])
        lo, hi = P.span(o)
        s = np.linspace(lo, hi, max(2, int((hi - lo) / 1000.0) + 1))
        q = P.locate(o, s)
        xy, z = np.c_[q["x"], q["y"]], A.profile_zs(o, s)
    else:
        if ref.get("offset"):
            o = (St.get("offsets") or {}).get(str(ref["offset"]))
            if o is None:
                raise KeyError("No offset line %s." % ref["offset"])
            pts, has_z = [p[:2] for p in o["points"]], False
        else:
            pts = ref.get("points") or []
            has_z = bool(pts) and all(len(p) > 2 for p in pts)
        if len(pts) < 2:
            raise SiteError("A line to follow has two points or more.")
        v = np.asarray([[float(c) for c in p[:3 if has_z else 2]] for p in pts])
        d = np.r_[0.0, np.cumsum(np.hypot(*np.diff(v[:, :2], axis=0).T))]
        s = np.unique(np.r_[d, np.arange(0.0, d[-1], 1000.0)])
        xy = np.c_[np.interp(s, d, v[:, 0]), np.interp(s, d, v[:, 1])]
        z = np.interp(s, d, v[:, 2]) if has_z else None
    sta, off = P.project(al, xy, 200000.0)
    ok = ~np.isnan(off)
    if ok.sum() < 2:
        raise SiteError("The line to follow does not run beside the alignment.")
    order = np.argsort(sta[ok], kind="stable")
    return {"sta": sta[ok][order], "off": off[ok][order], "z": None if z is None else z[ok][order]}


def _targets(St: dict, al: dict, raw: list) -> list:
    out = []
    lo, hi = P.span(al)
    for t in raw or []:
        side = str(t.get("side") or "right")
        kind = str(t.get("kind") or "width")
        if side not in ("left", "right") or kind not in ("width", "level", "both"):
            raise SiteError("A target names a side, left or right, and sets the width, the level or both.")
        line = follow_line(St, al, t.get("follow") or {})
        if kind != "width" and line["z"] is None:
            raise SiteError("The line to follow has no levels; give it a vertical profile or 3D points.")
        out.append({"side": side, "kind": kind, "part": t.get("part"), "from": float(t.get("from", lo)), "to": float(t.get("to", hi)), "line": line})
    return out


def _regions(al: dict, regions: list) -> list:
    lo, hi = P.span(al)
    out = []
    for r in regions or []:
        a, b = max(lo, float(r.get("from", lo))), min(hi, float(r.get("to", hi)))
        if b - a < 1.0:
            continue
        out.append({"from": a, "to": b, "assembly": R.check_assembly(r.get("assembly") or {}), "skip": r.get("skip") or []})
    if not out:
        raise SiteError("A corridor needs at least one region with an assembly.")
    out.sort(key=lambda r: r["from"])
    for a, b in zip(out, out[1:]):
        if b["from"] < a["to"] - 1.0:
            raise SiteError("Two regions of the corridor overlap at station %.3f m." % (b["from"] / 1000.0))
    return out


def _side(parts: list, sta: np.ndarray, zc: np.ndarray, lane_slope: np.ndarray, targets: list, sgn: float) -> tuple:
    n = len(sta)
    o, z = np.zeros(n), zc.copy()
    cols, names, day = [], [], None
    lanes = [i for i, c in enumerate(parts) if c["type"] == "lane"]

    def put(name):
        cols.append((o.copy(), z.copy()))
        names.append(name)

    for i, c in enumerate(parts):
        k = c["type"]
        if k == "lane":
            w = np.full(n, float(c.get("width", 3500.0)))
            s = lane_slope if c.get("slope", "super") == "super" else np.full(n, float(c["slope"]) / 100.0)
            level = None
            for t in targets:
                part = lanes[-1] if t["part"] in (None, "") else int(t["part"])
                if part != i:
                    continue
                L = t["line"]
                on = (sta >= max(t["from"], L["sta"][0]) - 1e-6) & (sta <= min(t["to"], L["sta"][-1]) + 1e-6)
                if t["kind"] in ("width", "both"):
                    w = np.where(on, np.maximum(np.interp(sta, L["sta"], L["off"]) * sgn - o, 0.0), w)
                if t["kind"] in ("level", "both"):
                    level = (on, np.interp(sta, L["sta"], L["z"]))
            o = o + w
            z = z + s * w
            if level is not None:
                z = np.where(level[0], level[1], z)
            put("lane")
        elif k in ("shoulder", "sidewalk", "median", "verge"):
            w = float(c.get("width", 1500.0))
            o, z = o + w, z + float(c.get("slope", -4.0 if k == "shoulder" else 0.0 if k == "median" else 2.0)) / 100.0 * w
            put(k)
        elif k == "curb":
            h, w = float(c.get("height", 150.0)), float(c.get("width", 150.0))
            z = z + h
            put(k)
            o = o + w
            put(k)
        elif k == "ditch":
            fs, d, b, bs = float(c.get("foreslope", 4.0)), float(c.get("depth", 600.0)), float(c.get("bottom", 600.0)), float(c.get("backslope", 3.0))
            o, z = o + fs * d, z - d
            put(k)
            o = o + b
            put(k)
            o, z = o + bs * d, z + d
            put(k)
        elif k == "daylight":
            day = {"cut": float(c.get("cut", 2.0)), "fill": float(c.get("fill", 3.0)), "max": float(c.get("max", 30000.0))}
            if day["cut"] <= 0 or day["fill"] <= 0:
                raise SiteError("Side slopes are given as horizontal to one vertical, greater than zero.")
    return cols, names, day


def daylights(tin: dict, x, y, dx, dy, z, cut: float, fill: float, reach, step: float = 250.0) -> tuple:
    n = len(x)
    reach = np.broadcast_to(np.asarray(reach, float), (n,))
    g0 = T.sample(tin, np.c_[x, y])
    up = g0 > z
    run = np.where(up, cut, fill)
    sgn = np.where(up, 1.0, -1.0)
    m = max(1, int(math.ceil(float(reach.max()) / step))) if n else 1
    lo, hi, found, off = np.zeros(n), np.zeros(n), np.zeros(n, bool), np.isnan(g0)
    last = np.where(off, 0.0, reach)
    live = np.nonzero(~off)[0]
    for a in range(1, m + 1, 24):
        if not len(live):
            break
        d = np.arange(a, min(a + 24, m + 1)) * step
        X = x[live, None] + dx[live, None] * d
        Y = y[live, None] + dy[live, None] * d
        g = T.sample(tin, np.c_[X.ravel(), Y.ravel()]).reshape(X.shape)
        zz = z[live, None] + sgn[live, None] * d / run[live, None]
        hit = (zz - g) * sgn[live, None] >= 0
        gone = np.isnan(g) | (d > reach[live, None] + step)
        first = np.where(hit.any(axis=1), hit.argmax(axis=1), 10 ** 6)
        lost = np.where(gone.any(axis=1), gone.argmax(axis=1), 10 ** 6)
        ok = first < lost
        i = live[ok]
        found[i], hi[i], lo[i] = True, d[first[ok]], d[first[ok]] - step
        bad = ~ok & (lost < 10 ** 6)
        off[live[bad]] = np.isnan(g[bad, lost[bad]])
        last[live[bad]] = np.minimum(d[lost[bad]] - step, reach[live[bad]])
        live = live[~ok & (lost == 10 ** 6)]
    i = np.nonzero(found)[0]
    if len(i):
        a, b = lo[i], hi[i]
        for _ in range(24):
            c = (a + b) / 2.0
            g = T.sample(tin, np.c_[x[i] + dx[i] * c, y[i] + dy[i] * c])
            h = (z[i] + sgn[i] * c / run[i] - np.where(np.isnan(g), z[i] - 1e9 * sgn[i], g)) * sgn[i] >= 0
            b, a = np.where(h, c, b), np.where(h, a, c)
        hi[i] = b
    found &= hi <= reach + 1e-6
    return {"ok": found, "dist": np.where(found, hi, 0.0), "z": np.where(found, z + sgn * hi / run, z), "off": off, "up": up, "last": last}


def corridor(al: dict, regions: list, tin=None, step: float = 5000.0, crossfall: float = 2.5, e_max=None, targets: list | None = None, extra=(), St: dict | None = None) -> dict:
    if not al.get("profile"):
        raise SiteError("Give the alignment a vertical profile before making a corridor.")
    regs = _regions(al, regions)
    tg = _targets(St or {"alignments": {}}, al, targets)
    extra = list(extra) + [t[k] for t in tg for k in ("from", "to")] + [r[k] for r in regs for k in ("from", "to")]
    keys = P.key_stations(al, step, [e for e in extra if P.span(al)[0] <= e <= P.span(al)[1]])
    if len(keys) > 20000:
        raise SiteError("The corridor would have more than 20,000 sections; use a larger step.")
    verts, by_part, sections, rings = [], {}, [], []
    base = misses = 0
    cut = fill = 0.0
    for r in regs:
        sta = keys[(keys >= r["from"] - 0.5) & (keys <= r["to"] + 0.5)]
        if len(sta) < 2:
            continue
        p = P.locate(al, sta)
        zc = A.profile_zs(al, sta)
        sl = np.array([R.slopes(al, float(s), crossfall, e_max) for s in sta])
        nx, ny = -np.sin(p["th"]), np.cos(p["th"])
        halves = []
        for side, sgn, si in (("left", 1.0, 0), ("right", -1.0, 1)):
            cols, names, day = _side(r["assembly"][side], sta, zc, sl[:, si], [t for t in tg if t["side"] == side], sgn)
            if day is not None and tin is not None and cols:
                o, z = cols[-1]
                hit = daylights(tin, p["x"] + nx * sgn * o, p["y"] + ny * sgn * o, nx * sgn, ny * sgn, z, day["cut"], day["fill"], day["max"])
                misses += int((~hit["ok"]).sum())
                cols.append((o + hit["dist"], hit["z"]))
                names.append("daylight")
            halves.append((cols, names, sgn))
        (lc, ln, _), (rc, rn, _) = halves
        O = np.column_stack([c[0] for c in lc[::-1]] + [np.zeros(len(sta))] + [-c[0] for c in rc])
        Z = np.column_stack([c[1] for c in lc[::-1]] + [zc] + [c[1] for c in rc])
        names = ln[::-1] + rn
        n, m = O.shape
        V = np.stack([p["x"][:, None] + nx[:, None] * O, p["y"][:, None] + ny[:, None] * O, Z], axis=2)
        i = np.arange(n - 1)[:, None] * m + np.arange(m - 1)[None, :] + base
        quads = np.stack([np.stack([i, i + m, i + 1], axis=2), np.stack([i + 1, i + m, i + m + 1], axis=2)], axis=2)
        for j, name in enumerate(names):
            by_part.setdefault(name, []).append(quads[:, j].reshape(-1, 3))
        verts.append(V.reshape(-1, 3))
        rings.append(np.vstack([V[:, 0], V[::-1, -1]]))
        base += n * m
        rows = [{"sta": round(float(s), 3), "label": R.station_text(al, float(s)), "design": np.c_[np.round(O[k, ::-1], 1), np.round(Z[k, ::-1], 1)].tolist()} for k, s in enumerate(sta)]
        if tin is not None:
            c, f = _earth(tin, p, nx, ny, O, Z, sta, rows)
            cut, fill = cut + c, fill + f
        sections += rows
    if not verts:
        raise SiteError("The corridor regions cover fewer than two stations; use a smaller step or longer regions.")
    V = np.vstack(verts)
    tris, parts, at = [], [], 0
    for name, ts in by_part.items():
        t = np.vstack(ts)
        a = V[t]
        area = np.abs((a[:, 1, 0] - a[:, 0, 0]) * (a[:, 2, 1] - a[:, 0, 1]) - (a[:, 1, 1] - a[:, 0, 1]) * (a[:, 2, 0] - a[:, 0, 0]))
        t = t[(area > 1.0) | (np.ptp(a[:, :, 2], axis=1) > 1.0)]
        tris.append(t)
        parts.append([name, at, len(t)])
        at += len(t)
    vol = {"cut_m3": round(cut, 2), "fill_m3": round(fill, 2), "net_m3": round(cut - fill, 2)} if tin is not None else None
    return {"verts": V, "tris": np.vstack(tris), "parts": parts, "sections": sections, "volumes": vol, "rings": rings, "misses": misses}


def _earth(tin, p, nx, ny, O, Z, sta, rows) -> tuple:
    n = len(sta)
    lo, hi = O.min(axis=1), O.max(axis=1)
    u = np.linspace(0.0, 1.0, SECTION_SAMPLES)
    o = lo[:, None] + (hi - lo)[:, None] * u
    zd = np.stack([np.interp(o[k], O[k, ::-1], Z[k, ::-1]) for k in range(n)])
    zg = T.sample(tin, np.c_[(p["x"][:, None] + nx[:, None] * o).ravel(), (p["y"][:, None] + ny[:, None] * o).ravel()]).reshape(o.shape)
    ok = ~np.isnan(zg)
    diff = np.where(ok, zd - np.nan_to_num(zg), 0.0)
    du = ((hi - lo) / (SECTION_SAMPLES - 1))[:, None]

    def area(d):
        a, b = d[:, :-1], d[:, 1:]
        s = np.where((a > 0) & (b > 0), (a + b) / 2.0, np.where((a > 0) | (b > 0), np.maximum(a, b) ** 2 / np.maximum(2.0 * np.abs(a - b), 1e-12), 0.0))
        return (s * du).sum(axis=1) / 1e6

    af, ac = area(diff), area(-diff)
    for k in range(n):
        g = ok[k]
        i = np.nonzero(g)[0]
        i = np.unique(np.r_[i[::10], i[-1:]])
        rows[k]["ground"] = np.c_[np.round(o[k][i], 1), np.round(zg[k][i], 1)].tolist()
        rows[k]["cut_m2"], rows[k]["fill_m2"] = round(float(ac[k]), 3), round(float(af[k]), 3)
    L = np.diff(sta) / 1000.0
    return float(((ac[:-1] + ac[1:]) / 2.0 * L).sum()), float(((af[:-1] + af[1:]) / 2.0 * L).sum())


def painted(c: dict) -> list:
    from app.site.store import mesh_of

    m = mesh_of(c)
    out = []
    for name, a, n in c.get("parts") or [["lane", 0, len(m["tris"])]]:
        t = m["tris"][a:a + n]
        if not len(t):
            continue
        used, inv = np.unique(t, return_inverse=True)
        out.append((name, PAINT.get(name, PAINT["lane"]), m["verts"][used], inv.reshape(-1, 3)))
    return out


FIELDS = ("alignment", "surface", "regions", "targets", "step", "crossfall", "superelevation", "extra")


def make(St: dict, spec: dict, cid: str = "") -> dict:
    from app.site import store as S

    aid = str(spec.get("alignment") or "")
    al = St["alignments"].get(aid)
    if al is None:
        raise KeyError("No alignment %s." % aid)
    sid = str(spec.get("surface") or next(iter(St["surfaces"]), ""))
    tin = S.tin_of(St, sid) if sid else None
    regions = spec.get("regions") or []
    if not regions:
        regions = [{"assembly": simple_assembly(spec.get("assembly") or {})}]
    e = spec.get("superelevation")
    c = corridor(al, regions, tin, max(float(spec.get("step") or 5000.0), 1000.0), float(spec.get("crossfall", 2.5)), float(e) if e else None, spec.get("targets"), spec.get("extra") or (), St)
    cid = cid or S.new_id(St, "CR")
    rec = {"id": cid, "alignment": aid, "surface": sid, "regions": regions, "targets": spec.get("targets") or [], "step": float(spec.get("step") or 5000.0), "crossfall": float(spec.get("crossfall", 2.5)),
           "superelevation": float(e) if e else None, "extra": [float(x) for x in spec.get("extra") or []], "parts": c["parts"], "sections": pack.rows(c["sections"]), "volumes": c["volumes"],
           "rings": [pack.points(r) for r in c["rings"]], "misses": c["misses"], **({"junction": spec["junction"]} if spec.get("junction") else {})}
    S.set_mesh(rec, c["verts"], c["tris"])
    St["corridors"][cid] = rec
    return {"id": cid, "triangles": len(c["tris"]), "sections": len(c["sections"]), "volumes": c["volumes"], "misses": c["misses"]}


def remake(St: dict, aid: str) -> list:
    from app.site import junction as J

    out = []
    for c in list(St["corridors"].values()):
        refs = {str((t.get("follow") or {}).get("alignment") or "") for t in c.get("targets") or []}
        if (c["alignment"] == aid or aid in refs) and not c.get("junction") and c.get("regions"):
            make(St, {k: c[k] for k in FIELDS if c.get(k) is not None}, c["id"])
            out.append(c["id"])
    return out + J.remake(St, aid)


def sections_of(c: dict) -> list:
    s = c.get("sections")
    return pack.unrows(s) if isinstance(s, str) else s or []
