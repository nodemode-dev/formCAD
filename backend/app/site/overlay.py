import math

import numpy as np

from app.site import align as A
from app.site import plan as P
from app.site import survey as V
from app.site import tin as T
from app.site.store import mesh_of, tin_of

MAX_MARKS = 20_000


def shown_surface(St: dict) -> str:
    return next((k for k, s in reversed(list(St["surfaces"].items())) if not s.get("hidden")), "")


def _drape(tin, xy: np.ndarray, lift: float = 60.0) -> np.ndarray:
    if tin is None:
        return np.c_[xy, np.full(len(xy), lift)]
    z = T.sample(tin, xy)
    ok = ~np.isnan(z)
    if not ok.any():
        z = np.full(len(xy), float(tin["verts"][:, 2].mean()))
    elif not ok.all():
        i = np.arange(len(z))
        z = np.interp(i, i[ok], z[ok])
    return np.c_[xy, z + lift]


def _dense(pts, step: float, closed: bool = False) -> np.ndarray:
    p = np.asarray(pts, float)[:, :2]
    if closed:
        p = np.vstack([p, p[:1]])
    out = [p[:1]]
    for a, b in zip(p, p[1:]):
        n = max(1, int(math.ceil(float(np.hypot(*(b - a))) / step)))
        out.append(a + (b - a) * (np.arange(1, n + 1) / n)[:, None])
    return np.vstack(out)


def build(St: dict, origin) -> dict:
    from app.site import parcels as L
    from app.site.mapio import map_lines
    from app.site.plansheets import _nice
    from app.site.roads import station_text

    o = np.asarray(origin or [0.0, 0.0, 0.0], float)
    sid = shown_surface(St)
    tin = tin_of(St, sid) if sid else None
    lines, labels, marks, handles = [], [], [], []

    def line(cls, oid, pts, color=None, out=False):
        lines.append({"c": cls, "id": oid, "pts": np.round(np.asarray(pts, float) - o, 1).ravel().tolist(), **({"color": color} if color else {}), **({"out": True} if out else {})})

    def label(cls, p, text, oid="", side=None):
        labels.append({"c": cls, "id": oid, "p": np.round(np.asarray(p, float) - o, 1).tolist(), "t": text, **({"s": np.round(_drape(tin, np.asarray(side, float)[:, :2], 90.0) - o, 1).tolist()} if side is not None else {})})

    for k, al in St["alignments"].items():
        lo, hi = P.span(al)
        s = P.key_stations(al, max((hi - lo) / 600.0, 2000.0))
        q = P.locate(al, s)
        xy = np.c_[q["x"], q["y"]]
        z = A.profile_zs(al, s)
        p = _drape(tin, xy) if z is None else np.c_[xy, z + 80.0]
        line("alignment", k, p)
        every = _nice((hi - lo) / 24.0)
        t = np.arange(math.ceil(lo / every) * every, hi + 1.0, every)
        if len(t):
            w = P.locate(al, t)
            zz = np.interp(t, s, p[:, 2])
            r = min(every / 20.0, 4000.0)
            n = np.c_[-np.sin(w["th"]), np.cos(w["th"])]
            for i, x in enumerate(t):
                c = np.array([w["x"][i], w["y"][i]])
                line("alignment", k, [[*(c - n[i] * r), zz[i]], [*(c + n[i] * r), zz[i]]])
                label("alignment", [*(c + n[i] * r * 1.6), zz[i]], station_text(al, float(x)), k)
        c = P.to_corners(al)
        if c:
            cz = _drape(tin, np.array([[v["x"], v["y"]] for v in c]))
            if tin is None:
                cz[:, 2] = p[0, 2]
            handles.append({"id": k, "name": al["name"], "corners": [{**v, "p": np.round(cz[i] - o, 1).tolist()} for i, v in enumerate(c)]})
    for ref in (St.get("offsets") or {}).values():
        line("offset", ref["id"], _drape(tin, np.asarray(ref["points"], float)[::2, :2] if len(ref["points"]) > 2000 else np.asarray(ref["points"], float)[:, :2]))
    for p in (St.get("parcels") or {}).values():
        line("parcel", p["id"], _drape(tin, _dense(p["ring"], 5000.0, True), 90.0))
        d = L.describe(p)
        label("parcel", _drape(tin, np.array([L._inner(p["ring"])]), 90.0)[0], "%s  %s m²" % (p["name"], format(round(d["area_m2"], 1), ",")), p["id"])
        if len(St["parcels"]) <= 60:
            for c in d["courses"]:
                if c["length_m"] >= 5.0:
                    m = c["mid"] if c["type"] == "curve" else [(c["from"][0] + c["to"][0]) / 2.0, (c["from"][1] + c["to"][1]) / 2.0]
                    label("course", _drape(tin, np.array([m[:2]]), 90.0)[0], "%s %.2f" % (c["bearing"], c["length_m"]) if c["type"] == "line" else "R %.2f L %.2f" % (c["radius_m"], c["length_m"]), p["id"], [c["from"][:2], c["to"][:2]])
    for p in (St.get("parking") or {}).values():
        flat = p.get("level")
        put = (lambda r: _drape(tin, _dense(r, 5000.0, True), 110.0)) if flat in (None, "") else (lambda r: np.c_[_dense(r, 1e9, True), np.full(len(r) + 1, float(flat) + 40.0)])
        for r in p["stalls"]:
            line("parking", p["id"], put(r))
        for r in p["accessible"]:
            line("accessible", p["id"], put(r))
        for r in p["access_aisles"]:
            line("accessible", p["id"], put(r))
            line("accessible", p["id"], put([r[0], r[2]])[:2])
        for r in p["islands"]:
            line("island", p["id"], put(r))
        line("parking", p["id"], put(p["outline"]))
        label("parking", put([np.mean(p["outline"], axis=0).tolist()] * 2)[0], "%s  %d stalls" % (p["name"], p["count"]), p["id"])
    W = St.get("water") or {}
    for n in (W.get("nodes") or {}).values():
        marks.append({"c": "water", "id": n["id"], "m": {"junction": "circle", "reservoir": "square", "tank": "triangle"}[n["kind"]], "p": np.round(np.array([*n["at"], n["z"]]) - o, 1).tolist()})
        r = (W.get("last") or {}).get("nodes", {}).get(n["id"])
        label("water", [*n["at"], n["z"]], n["name"] + ("  %.1f m" % r if r is not None else ""), n["id"])
    for l in (W.get("links") or {}).values():
        a, b = W["nodes"][l["from"]], W["nodes"][l["to"]]
        line("water", l["id"], [[*a["at"], a["z"]], [*b["at"], b["z"]]])
        r = (W.get("last") or {}).get("links", {}).get(l["id"])
        label("water", [(a["at"][0] + b["at"][0]) / 2, (a["at"][1] + b["at"][1]) / 2, (a["z"] + b["z"]) / 2], "%s  %s%s" % (l["id"], "pump" if l["kind"] == "pump" else "%d mm" % l["diameter"], "  %.1f l/s" % r if r is not None else ""), l["id"])
    pts = St.get("points") or {}
    if pts:
        S = V._state(St)
        off = {i for g in S["groups"].values() if g.get("hidden") for i in V.members(St, g)}
        few = len(pts) <= 400
        lost = V.stray(St)
        every = max(1, math.ceil(len(pts) / MAX_MARKS))
        for i, p in enumerate(pts.values()):
            if i % every or p["id"] in off:
                continue
            st = V.style_of(S["styles"], p["code"])
            if st["mark"] == "none":
                continue
            marks.append({"c": "survey", "id": p["id"], "m": st["mark"], "color": st["color"], "p": np.round(np.array([p["x"], p["y"], p["z"]]) - o, 1).tolist(), **({"t": "%s %s" % (p["name"], p["code"])} if few else {}), **({"out": True} if p["id"] in lost else {})})
        for l in V.linework(St):
            line("survey", l["code"], np.asarray(l["points"]) + [0, 0, 40.0], l["color"], not lost.isdisjoint(l["ids"]))
    for m in (St.get("maps") or {}).values():
        for l in map_lines(m)[:20000]:
            q = l if np.abs(l[:, 2]).max() > 0 else _drape(tin, l[:, :2])
            line("map", m["id"], q)
    for s in St["structures"].values():
        label("drain", [*s["at"], s["rim"] + 90.0], s["name"], s["id"])
        marks.append({"c": "drain", "id": s["id"], "m": "circle", "p": np.round(np.array([*s["at"], s["rim"] + 90.0], float) - o, 1).tolist()})
    for p in St["pipes"].values():
        a, b = St["structures"].get(p["from"]), St["structures"].get(p["to"])
        if a and b:
            t = np.linspace(0.0, 1.0, 1 + max(1, min(80, int(math.dist(a["at"], b["at"]) / 2000.0))))[:, None]
            path = _drape(tin, np.asarray(a["at"], float) * (1 - t) + np.asarray(b["at"], float) * t, 90.0)
            if tin is None or np.isnan(path).any():
                path[:, 2] = (a["rim"] * (1 - t) + b["rim"] * t)[:, 0] + 90.0
            line("drain", p["id"], path)
            label("drain", [(a["at"][0] + b["at"][0]) / 2, (a["at"][1] + b["at"][1]) / 2, max(a["rim"], b["rim"])], "%s  %d mm" % (p["id"], p["diameter"]), p["id"])
    if St["show"].get("contours", True):
        every = float(St.get("contour") or 1000.0)
        for s in St["surfaces"].values():
            if not s.get("hidden"):
                for x, y, z in contour_labels(mesh_of(s), every):
                    label("contour", [x, y, z + 60.0], ("%.2f" % (z / 1000.0)).rstrip("0").rstrip("."), s["id"])
    return {"lines": lines, "labels": labels[:3000], "marks": marks, "handles": handles, "surface": sid}


def _step(tin: dict, step: float) -> float:
    while len(tin["verts"]) and float(np.ptp(tin["verts"][:, 2])) / step > 400:
        step *= 2.0
    return step


def contour_labels(tin: dict, step: float) -> list:
    """Places for the level on the heavier contours: one near the middle of each level and up to two more far from it."""
    step = _step(tin, step) * 5.0
    if not len(tin["tris"]) or len(tin["tris"]) > 250_000:
        return []
    size = float(np.ptp(tin["verts"][:, :2], axis=0).max())
    out = []
    for lv in T.contours(tin, step, True):
        m = lv["segments"].mean(axis=1)[:, :2]
        far = np.hypot(*(m - np.median(m, axis=0)).T)
        i = int(far.argmin())
        gap = np.hypot(*(m - m[i]).T)
        for _ in range(3):
            out.append((float(m[i][0]), float(m[i][1]), lv["z"]))
            i = int(gap.argmax())
            if gap[i] < size * 0.35:
                break
            gap = np.minimum(gap, np.hypot(*(m - m[i]).T))
    return out


def contours(St: dict, origin) -> bytes:
    if not St["show"].get("contours", True):
        return b""
    o = np.asarray(origin or [0.0, 0.0, 0.0], float)
    base = float(St.get("contour") or 1000.0)
    minor, major = [], []
    for s in St["surfaces"].values():
        if s.get("hidden"):
            continue
        step = _step(mesh_of(s), base)
        for lv in T.contours(mesh_of(s), step, True):
            (major if abs(round(lv["z"] / step)) % 5 == 0 else minor).append(lv["segments"] + [0.0, 0.0, 30.0] - o)
    a = np.vstack(minor).astype("<f4") if minor else np.zeros((0, 2, 3), "<f4")
    b = np.vstack(major).astype("<f4") if major else np.zeros((0, 2, 3), "<f4")
    return np.array([len(a), len(b)], "<u4").tobytes() + a.tobytes() + b.tobytes()
