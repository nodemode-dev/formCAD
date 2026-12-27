import math
import re

import numpy as np

from app.building import model as M
from app.building import steel as S

RULES = {"lap": 50.0, "anchorage": 40.0, "hook": 135.0, "hook_ext": 10.0, "stock": 12000.0, "splice": "lap", "coupler_from": 20.0}
SPLICES = ("lap", "coupler")
SLEEVE_AT = 500.0
FACES = ("top", "bottom", "sides", "ends")
HOSTS = ("beam", "column", "wall", "slab")


class RebarError(ValueError):
    pass


def rules(h: dict) -> dict:
    return {**RULES, **((h.get("project") or {}).get("rebar_rules") or {})}


def set_rules(h: dict, raw: dict) -> dict:
    cur = rules(h)
    lim = {"lap": (20, 120), "anchorage": (15, 100), "hook": (90, 180), "hook_ext": (4, 20), "stock": (3000, 24000)}
    for k, (lo, hi) in lim.items():
        if k in raw:
            cur[k] = M.num(raw[k], k, lo, hi)
    if cur["hook"] not in (90.0, 135.0, 180.0):
        raise RebarError("A hook bends 90, 135 or 180 degrees.")
    if "splice" in raw:
        if raw["splice"] not in SPLICES:
            raise RebarError("Long bars are joined by a lap or a coupler.")
        cur["splice"] = raw["splice"]
    if "coupler_from" in raw:
        cur["coupler_from"] = M.num(raw["coupler_from"], "smallest bar with couplers", 6, 60)
    h.setdefault("project", {})["rebar_rules"] = cur
    return cur


def coupled(R: dict, d: float) -> bool:
    return R.get("splice") == "coupler" and d >= R.get("coupler_from", 20.0) - 1e-6


def couplers(sets: list) -> list:
    ends: dict = {}
    for e in sets:
        for bar in e["bars"]:
            if len(bar) < 2 or len(bar) > 40:
                continue
            for p, q in ((bar[0], bar[1]), (bar[-1], bar[-2])):
                v = np.asarray(p, float) - np.asarray(q, float)
                n = float(np.linalg.norm(v))
                if n > 1e-6:
                    ends.setdefault((e["diameter"], *(int(round(c / 2.0)) for c in p)), []).append((p, v / n))
    out = []
    for key, rows in ends.items():
        while len(rows) > 1:
            p, v = rows.pop()
            mate = next((i for i, (_q, w) in enumerate(rows) if float(np.dot(v, w)) < -0.999), None)
            if mate is None:
                continue
            rows.pop(mate)
            out.append({"at": [float(c) for c in p], "dir": [float(c) for c in v], "diameter": key[0]})
    return out


def covers(raw, default: float = 30.0) -> dict:
    if isinstance(raw, dict):
        return {k: M.num(raw.get(k, default), "%s cover" % k, 0, 300) for k in FACES}
    v = M.num(default if raw is None else raw, "cover", 0, 300)
    return {k: v for k in FACES}


def _cut(poly: list, s0: float, s1: float) -> list:
    out = []
    acc = 0.0
    pts = [np.asarray(p, float) for p in poly]
    for a, b in zip(pts, pts[1:]):
        L = float(np.linalg.norm(b - a))
        lo, hi = acc, acc + L
        if hi >= s0 and lo <= s1 and L > 0:
            t0 = max(0.0, (s0 - lo) / L)
            t1 = min(1.0, (s1 - lo) / L)
            p0, p1 = a + (b - a) * t0, a + (b - a) * t1
            if not out or np.linalg.norm(out[-1] - p0) > 1e-6:
                out.append(p0)
            out.append(p1)
        acc = hi
    return [[round(float(c), 3) for c in p] for p in out]


def split(bar: list, d: float, R: dict) -> list:
    L = S.bar_length(bar)
    stock = R["stock"]
    if L <= stock:
        return [bar]
    lap = 0.0 if coupled(R, d) else R["lap"] * d
    if lap >= stock / 2.0:
        raise RebarError("The lap is longer than half a stock bar.")
    out = []
    s = 0.0
    while s < L - 1e-6:
        e = min(L, s + stock)
        out.append(_cut(bar, s, e))
        if e >= L:
            break
        s = e - lap
    return out


def _hooks(p0, along, inward, d: float, R: dict) -> list:
    ext = R["hook_ext"] * d
    if R["hook"] == 90.0:
        return [p0 + inward * max(ext, 12.0 * d)]
    if R["hook"] == 180.0:
        return [p0 + inward * (4.0 * d), p0 + inward * (4.0 * d) + along * ext]
    return [p0 + (inward + along) / math.sqrt(2.0) * ext]


def _link(c, ya, za, side, up, d: float, R: dict) -> list:
    TL, TR = c - side * ya + up * za, c + side * ya + up * za
    BR, BL = c + side * ya - up * za, c - side * ya - up * za
    ext = R["hook_ext"] * d
    ax = np.cross(side, up) * d
    if R["hook"] == 90.0:
        return [(TL - up * ext).tolist(), TL.tolist(), TR.tolist(), BR.tolist(), (BL + ax).tolist(), (TL + ax).tolist(), (TL + ax + side * ext).tolist()]
    tail = (side - up) / math.sqrt(2.0) * ext
    return [(TL + tail).tolist(), TL.tolist(), TR.tolist(), BR.tolist(), (BL + ax).tolist(), (TL + ax).tolist(), (TL + ax + tail).tolist()]


def _frame(h: dict, e: dict) -> tuple:
    if e["kind"] in ("beam", "column"):
        a, b = S.axis(h, e)
        _, t, side, up = S.frame(h, e)
        return a, float(np.linalg.norm(b - a)), t, side, up
    raise RebarError("That host has no member axis.")


def _add(h: dict, host: dict, bars: list, d: float, cov: dict, mark: str, role: str, lapped: bool = True, also: tuple = (), bent: bool = False) -> dict:
    R = rules(h)
    if host["kind"] in ("slab", "wall"):
        from app.building import rebarvoids

        bars = rebarvoids.cut_all([rebarvoids.Voids(h, w) for w in (host, *also)], bars, d, cov)
        if bent:
            bars = [b for b in bars if len(b) > 2]
        if not bars:
            raise RebarError("The openings leave no room for bars.")
    out = []
    for bar in bars:
        out += split(bar, d, R) if lapped else [bar]
    return keep(h, {"kind": "rebar", "storey": host["storey"], "bars": out, "diameter": d, "host": host["id"], "cover": cov, "mark": mark, "role": role})


def keep(h: dict, raw: dict) -> dict:
    """Adds a bar set and takes away the one that was placed under the same name in the same host."""
    name = str(raw["mark"]).removeprefix(raw["host"] + "-")
    e = M.add(h, raw)
    for o in [x["id"] for x in h["elements"].values() if x["kind"] == "rebar" and x["host"] == e["host"] and x["id"] != e["id"] and (x.get("fab") or {}).get("set") == name]:
        M.remove(h, [o])
    e["fab"] = {"set": name}
    return e


def beam_cage(h: dict, host: dict, o: dict) -> list:
    if host["profile"]["kind"] != "rect":
        raise RebarError("A cage goes in a rectangular concrete beam or column.")
    R = rules(h)
    cov = covers(o.get("cover"), 30.0)
    a, L, t, side, up = _frame(h, host)
    w, dd = host["profile"]["w"], host["profile"]["d"]
    dl, db, dt = o.get("link_d", 8.0), o.get("bottom_d", 16.0), o.get("top_d", 12.0)
    nb, nt = int(o.get("bottom", 3)), int(o.get("top", 2))
    s = float(o.get("spacing", 200.0))
    if not 50.0 <= s <= 600.0 or not 2 <= nb <= 40 or not 2 <= nt <= 40:
        raise RebarError("Links are 50 to 600 mm apart, with 2 to 40 bars top and bottom.")
    from app.structure.concrete import beam_layout

    legs = max(2, int(o.get("legs", 2)))
    made = []
    for n, dia, sg, name in ((nb, db, 1.0, "B"), (nt, dt, -1.0, "T")):
        rows = (o.get("layers") or {}).get("bottom" if name == "B" else "top") or [n]
        if len(rows) == 1 and (w - 2.0 * (cov["sides"] + dl) - dia) / max(n - 1, 1) < dia + 5.0:
            raise RebarError("%d bars of %g mm do not fit side by side in %s." % (n, dia, host["id"]))
        pitch = float(o.get("pitch") or 2.0 * dia)
        face = cov["bottom"] if name == "B" else cov["top"]
        low = name == "B"
        pts = beam_layout(w - 2.0 * (cov["sides"] - face), dd, n if low else 0, 0 if low else n, face + dl + dia / 2.0, rows if low else [], [] if low else rows, pitch)
        bars = []
        for y, z in pts:
            deep = dd / 2.0 + sg * z - face - dl - dia / 2.0
            inset = cov["ends"] + (dia / 2.0 + deep if o.get("hooks", True) else 0.0)
            p0 = a + t * inset + side * y + up * z
            p1 = a + t * (L - inset) + side * y + up * z
            leg = up * sg
            if o.get("hooks", True):
                h0 = _hooks(p0, t, leg, dia, {**R, "hook": 90.0})
                h1 = _hooks(p1, -t, leg, dia, {**R, "hook": 90.0})
                bars.append([q.tolist() for q in h0[::-1]] + [p0.tolist(), p1.tolist()] + [q.tolist() for q in h1])
            else:
                bars.append([p0.tolist(), p1.tolist()])
        made.append(_add(h, host, bars, dia, cov, "%s-%s" % (host["id"], name), "MAIN"))
    ztop = dd / 2.0 - cov["top"] - dl / 2.0
    zbot = -dd / 2.0 + cov["bottom"] + dl / 2.0
    ya = w / 2.0 - cov["sides"] - dl / 2.0
    xs = _link_rows(L, cov["ends"] + dl / 2.0, s, dl * (1 + 2 * ((legs + 1) // 2 - 1)))
    links = []
    for x in xs:
        c = a + t * x + up * ((ztop + zbot) / 2.0)
        links.append(_link(c, ya, (ztop - zbot) / 2.0, side, up, dl, R))
        for j in range(1, (legs + 1) // 2):
            links.append(_link(c + t * 2.0 * dl * j, ya * (1.0 - 2.0 * j / (2 * ((legs + 1) // 2) - 1)), (ztop - zbot) / 2.0, side, up, dl, R))
    made.append(_add(h, host, links, dl, cov, "%s-L" % host["id"], "LIGATURE"))
    return made


def _link_rows(L: float, inset: float, s: float, d: float) -> list:
    room = L - 2.0 * inset - d
    n = max(1, int(math.floor(room / s + 1e-6)) + 1)
    x0 = inset + (room - (n - 1) * s) / 2.0
    return [x0 + k * s for k in range(n)]


def _stacks(h: dict) -> list:
    from app.building import detailing

    return detailing.column_stacks(h)


def column_cage(h: dict, host: dict, o: dict) -> list:
    R = rules(h)
    cov = covers(o.get("cover"), 40.0)
    p = host["profile"]
    a, L, t, side, up = _frame(h, host)
    dl, dm = o.get("link_d", 8.0), o.get("bar_d", 16.0)
    s = float(o.get("spacing", 200.0))
    sleeve = coupled(R, dm)
    lap = (SLEEVE_AT if sleeve else R["lap"] * dm) if o.get("starters", True) else 0.0
    foot = cov["ends"]
    if sleeve and any(s["upper"] == host["id"] for s in _stacks(h)):
        foot = SLEEVE_AT
    made = []
    if p["kind"] == "circle":
        rad = p["d"] / 2.0 - cov["sides"] - dl - dm / 2.0
        n = int(o.get("bars", 6))
        bars = []
        for i in range(n):
            ang = 2.0 * math.pi * i / n
            off = side * math.cos(ang) * rad + up * math.sin(ang) * rad
            bars.append([(a + off + t * foot).tolist(), (a + off + t * (L + lap)).tolist()])
        made.append(_add(h, host, bars, dm, cov, "%s-V" % host["id"], "MAIN"))
        rs = p["d"] / 2.0 - cov["sides"] - dl / 2.0
        z0, z1 = cov["ends"] + dl / 2.0, L - cov["ends"] - dl / 2.0
        turns = max(1.0, (z1 - z0) / s)
        steps = int(math.ceil(turns * 16))
        spiral = [(a + t * (z0 + (z1 - z0) * k / steps) + side * math.cos(2 * math.pi * turns * k / steps) * rs + up * math.sin(2 * math.pi * turns * k / steps) * rs).tolist() for k in range(steps + 1)]
        if len(spiral) > 4000:
            raise RebarError("That spiral is too long; use a larger pitch.")
        made.append(_add(h, host, [spiral], dl, cov, "%s-SP" % host["id"], "LIGATURE", lapped=False))
        return made
    if p["kind"] != "rect":
        raise RebarError("A cage goes in a rectangular or round concrete column.")
    w, dd = p["w"], p["d"]
    nper = int(o.get("per_face", 3))
    if not 2 <= nper <= 10:
        raise RebarError("A column face holds 2 to 10 bars.")
    yi, zi = w / 2.0 - cov["sides"] - dl - dm / 2.0, dd / 2.0 - cov["sides"] - dl - dm / 2.0
    ring = set()
    if o.get("count"):
        from app.structure.concrete import rect_layout

        ring = {(round(float(y), 3), round(float(z), 3)) for y, z in rect_layout(w, dd, int(o["count"]), cov["sides"] + dl + dm / 2.0)}
    else:
        for i in range(nper):
            f = -1.0 + 2.0 * i / (nper - 1)
            for y, z in ((f * yi, -zi), (f * yi, zi), (-yi, f * zi), (yi, f * zi)):
                ring.add((round(y, 3), round(z, 3)))
    bars = []
    crank = bool(o.get("crank", True)) and lap > 0 and not sleeve
    for y, z in sorted(ring):
        base = a + side * y + up * z
        if crank:
            inward = -(side * np.sign(y) * (abs(y) >= yi - 1e-6) + up * np.sign(z) * (abs(z) >= zi - 1e-6))
            inward = inward / (np.linalg.norm(inward) or 1.0)
            k0 = L - lap - 6.0 * dm
            bars.append([(base + t * cov["ends"]).tolist(), (base + t * k0).tolist(), (base + t * (k0 + 6.0 * dm) + inward * dm).tolist(), (base + t * (L + lap) + inward * dm).tolist()])
        else:
            bars.append([(base + t * foot).tolist(), (base + t * (L + lap)).tolist()])
    made.append(_add(h, host, bars, dm, cov, "%s-V" % host["id"], "MAIN"))
    ya, za = w / 2.0 - cov["sides"] - dl / 2.0, dd / 2.0 - cov["sides"] - dl / 2.0
    links = [_link(a + t * x, ya, za, side, up, dl, R) for x in _link_rows(L, cov["ends"] + dl / 2.0, s, dl)]
    made.append(_add(h, host, links, dl, cov, "%s-L" % host["id"], "LIGATURE"))
    return made


def wall_mesh(h: dict, host: dict, o: dict) -> list:
    R = rules(h)
    cov = covers(o.get("cover"), 30.0)
    a = np.array([host["start"][0], host["start"][1], M.base_z(h, host)], float)
    b = np.array([host["end"][0], host["end"][1], M.base_z(h, host)], float)
    L = float(np.linalg.norm(b - a))
    if L < 300.0 or abs(host.get("bulge", 0.0)) > 1e-9:
        raise RebarError("Wall reinforcement goes in a straight wall at least 300 mm long.")
    t = (b - a) / L
    n = np.array([-t[1], t[0], 0.0])
    up = np.array([0.0, 0.0, 1.0])
    H = M.top_z(h, host, host["height"]) - a[2]
    th = host["thickness"]
    dv, dh = o.get("vertical_d", 12.0), o.get("horizontal_d", 10.0)
    sv, sh = float(o.get("vertical_spacing", 200.0)), float(o.get("horizontal_spacing", 200.0))
    if th - 2.0 * cov["sides"] - 2.0 * (dv + dh) < 20.0:
        raise RebarError("The wall is too thin for two faces of bars with that cover.")
    lap = R["lap"] * dv if o.get("starters", True) else 0.0
    made = []
    yh = th / 2.0 - cov["sides"] - dh / 2.0
    yv = th / 2.0 - cov["sides"] - dh - dv / 2.0
    nv = int((L - 2.0 * cov["ends"] - 2.0 * dh) // sv) + 1
    v0 = (L - (nv - 1) * sv) / 2.0
    vert = []
    for sg in (-1.0, 1.0):
        for k in range(nv):
            p = a + t * (v0 + k * sv) + n * (yv * sg)
            vert.append([(p + up * cov["bottom"]).tolist(), (p + up * (H + lap)).tolist()])
    made.append(_add(h, host, vert, dv, cov, "%s-V" % host["id"], "MAIN"))
    nh = int((H - cov["bottom"] - cov["top"]) // sh) + 1
    hz = []
    ubars = []
    xa, xb = cov["ends"] + dh, L - cov["ends"] - dh
    for k in range(nh):
        z = cov["bottom"] + k * sh
        for sg in (-1.0, 1.0):
            hz.append([(a + t * xa + n * (yh * sg) + up * z).tolist(), (a + t * xb + n * (yh * sg) + up * z).tolist()])
        if o.get("end_bars", True):
            lu = R["lap"] * dh
            for x, sgx in ((cov["ends"] + dh / 2.0, 1.0), (L - cov["ends"] - dh / 2.0, -1.0)):
                ubars.append([(a + t * (x + sgx * lu) + n * yh + up * (z + dh)).tolist(), (a + t * x + n * yh + up * (z + dh)).tolist(),
                              (a + t * x - n * yh + up * (z + dh)).tolist(), (a + t * (x + sgx * lu) - n * yh + up * (z + dh)).tolist()])
    made.append(_add(h, host, hz, dh, cov, "%s-H" % host["id"], "MAIN"))
    if ubars:
        made.append(_add(h, host, ubars, dh, cov, "%s-U" % host["id"], "MAIN", bent=True))
    return made


def footing_mat(h: dict, host: dict, o: dict) -> list:
    cov = covers(o.get("cover"), 50.0)
    d = float(o.get("bar_d", 16.0))
    s = float(o.get("spacing", 200.0))
    if not 75.0 <= s <= 500.0:
        raise RebarError("Footing bars are 75 to 500 mm apart.")
    top = M.base_z(h, host)
    bot = top - host["thickness"]
    from app.building import rebarvoids

    V = rebarvoids.Voids(h, host)
    xs, ys = [p[0] for p in V.edge], [p[1] for p in V.edge]
    bent = bool(o.get("bend_up", True))
    along, across = cov["ends"] + (d / 2.0 if bent else 0.0), cov["sides"] + d / 2.0
    made = []
    layers = [q for q in (("bottom", 1.0), ("top", -1.0)) if q[0] in (o.get("layers") or (("bottom", "top") if o.get("top", False) else ("bottom",)))]
    for layer, sg in layers:
        for direction, k in (("x", 0), ("y", 1)):
            z = (bot + cov["bottom"] + d / 2.0 + k * d) if layer == "bottom" else (top - cov["top"] - d / 2.0 - k * d)
            zt = (top - cov["top"] - d / 2.0) if layer == "bottom" else (bot + cov["bottom"] + d / 2.0)
            lo, hi = (min(ys), max(ys)) if direction == "x" else (min(xs), max(xs))
            lo, hi = lo + across, hi - across
            if hi < lo:
                raise RebarError("The slab is too small for that cover.")
            n = int((hi - lo) / s + 1e-6) + 1
            start = lo + ((hi - lo) - (n - 1) * s) / 2.0
            bars = []
            e0, e1 = (min(xs), max(xs)) if direction == "x" else (min(ys), max(ys))
            for i in range(n):
                c = start + i * s
                for u, w in V.runs(*(((e0, c), (e1, c)) if direction == "x" else ((c, e0), (c, e1))), along, across):
                    p0, p1 = round(float(e0 + (e1 - e0) * u), 3), round(float(e0 + (e1 - e0) * w), 3)
                    if p1 - p0 < 4.0 * d:
                        continue
                    A = [p0, c, z] if direction == "x" else [c, p0, z]
                    B = [p1, c, z] if direction == "x" else [c, p1, z]
                    if bent:
                        bars.append([[A[0], A[1], zt], A, B, [B[0], B[1], zt]])
                    else:
                        bars.append([A, B])
            if bars:
                made.append(_add(h, host, bars, d, cov, "%s-%s%s" % (host["id"], layer[0].upper(), direction.upper()), "MAIN"))
    if o.get("trim"):
        made += rebarvoids.trim_slab(h, host, {**o, "cover": cov, "bar_d": d, "spacing": s, "layers": [q[0] for q in layers]})
    return made


def place(h: dict, host_id: str, o: dict) -> list:
    from app.building import rebarfollow

    return rebarfollow.noted(h, host_id, "place", o, _place(h, host_id, o))


def _place(h: dict, host_id: str, o: dict) -> list:
    host = h["elements"].get(host_id)
    if host is None:
        raise RebarError("Give the id of a beam, column, wall, footing, stair, door or window.")
    from app.building import rebarhosts as RH

    what = str(o.get("what") or "")
    if what == "corbel":
        return RH.corbel(h, host, o)
    if what in ("corner", "starters"):
        other = h["elements"].get(str(o.get("other") or ""))
        if other is None:
            raise RebarError("Give the other %s in other, by id." % ("wall" if what == "corner" else "element, the column that stands on the footing"))
        if what == "corner":
            return RH.corner(h, host, other, o)
        if host["kind"] != "slab":
            raise RebarError("Starter bars stand in a footing, which is a slab.")
        return RH.starters(h, host, other, o)
    if what == "pilecap":
        if host["kind"] != "slab":
            raise RebarError("A pile cap is a slab.")
        return RH.pile_cap(h, host, o.get("piles") or [], o)
    if what:
        raise RebarError("Bars can be placed as corbel, corner, starters or pilecap, or left to the kind of host.")
    if host["kind"] == "stair":
        return RH.stair(h, host, o)
    if host["kind"] in M.HOSTED or (host["kind"] == "opening" and host.get("width")):
        return RH.trimmers(h, host, o)
    if host["kind"] == "opening":
        from app.building import rebarvoids

        made = []
        for s in [e for e in h["elements"].values() if e["kind"] == "slab"]:
            made += rebarvoids.trim_slab(h, s, {**o, "trim_bars": o.get("bars") or o.get("trim_bars")}, host["id"])
        if not made:
            raise RebarError("That opening goes through no slab.")
        return made
    if host["kind"] == "beam":
        return beam_cage(h, host, o)
    if host["kind"] == "column":
        return column_cage(h, host, o)
    if host["kind"] == "wall":
        return wall_mesh(h, host, o)
    if host["kind"] == "slab":
        return footing_mat(h, host, o)
    raise RebarError("Reinforcement is placed in a beam, column, wall, slab, footing or stair, or round a door, window or opening.")


def signature(bar: list, d: float) -> tuple:
    pts = [np.asarray(p, float) for p in bar]
    segs = tuple(int(round(float(np.linalg.norm(b - a)) / 5.0)) * 5 for a, b in zip(pts, pts[1:]))
    turns = []
    for i in range(1, len(pts) - 1):
        u, v = pts[i] - pts[i - 1], pts[i + 1] - pts[i]
        c = float(np.dot(u, v) / ((np.linalg.norm(u) * np.linalg.norm(v)) or 1.0))
        turns.append(int(round(math.degrees(math.acos(max(-1.0, min(1.0, c)))) / 5.0)) * 5)
    if len(segs) > 1 and segs[::-1] < segs:
        segs, turns = segs[::-1], turns[::-1]
    return (round(d, 1), S.shape_code(bar), segs, tuple(turns))


def auto_marks(h: dict, prefix: str = "") -> dict:
    groups: dict = {}
    order = []
    sets = [e for e in sorted(h["elements"].values(), key=lambda x: (x.get("host") or "", x["id"])) if e["kind"] == "rebar" and M.visible(h, e)]
    for e in sets:
        e["bar_marks"] = []
        for bar in e["bars"]:
            k = signature(bar, e["diameter"])
            if k not in groups:
                order.append(k)
                groups[k] = "%s%02d" % (prefix[:6], len(order))
            e["bar_marks"].append(groups[k])
        _title(e)
    h.setdefault("project", {})["bar_numbers"] = {"prefix": prefix[:6], "last": len(order)}
    return {"marks": len(order), "sets": len(sets)}


def _title(e: dict) -> None:
    uniq = sorted(set(e["bar_marks"]))
    e["mark"] = uniq[0] if len(uniq) == 1 else "%s-%s" % (uniq[0], uniq[-1])


def remark(h: dict) -> int:
    """After a change, bars of a numbered set that became others get the number of a bar like them, or the next free one."""
    given = (h.get("project") or {}).get("bar_numbers")
    if not given:
        return 0
    sets = [e for e in sorted(h["elements"].values(), key=lambda x: (len(x["id"]), x["id"])) if e["kind"] == "rebar"]
    form = r"%s\d{2,}" % re.escape(given["prefix"])
    lost = [e for e in sets if not e.get("bar_marks") and re.fullmatch("%s(-%s)?" % (form, form), e.get("mark") or "")]
    if not lost:
        return 0
    known = {signature(b, e["diameter"]): m for e in sets for b, m in zip(e["bars"], e.get("bar_marks") or [])}
    for e in lost:
        for bar in e["bars"]:
            k = signature(bar, e["diameter"])
            if k not in known:
                given["last"] += 1
                known[k] = "%s%02d" % (given["prefix"], given["last"])
            e["bar_marks"].append(known[k])
        _title(e)
    return len(lost)


def bar_names(e: dict) -> list:
    """The mark of every bar of a set. Bars of one set that are not alike get a letter behind its mark until they are numbered."""
    given = e.get("bar_marks") or []
    if given:
        return list(given)
    name, kinds = e.get("mark") or e["id"], {}
    keys = [signature(b, e["diameter"]) for b in e["bars"]]
    for k in keys:
        kinds.setdefault(k, len(kinds))
    if len(kinds) == 1:
        return [name] * len(keys)
    letter = lambda n: chr(97 + n) if n < 26 else str(n + 1)
    return [name + letter(kinds[k]) for k in keys]


def rule_check(h: dict) -> list:
    R = rules(h)
    out = []
    for e in sorted(h["elements"].values(), key=lambda x: x["id"]):
        if e["kind"] != "rebar" or not M.visible(h, e):
            continue
        d = e["diameter"]
        short_hooks = 0
        for bar in e["bars"]:
            ks = S.shape_keys(bar)
            if ks[0] in ("hooked_one_end", "hooked_both_ends", "link_hooked"):
                pts = [np.asarray(p, float) for p in bar]
                tails = [np.linalg.norm(pts[1] - pts[0]), np.linalg.norm(pts[-1] - pts[-2])]
                if min(tails) < min(R["hook_ext"], 6.0) * d - 0.5:
                    short_hooks += 1
        if short_hooks:
            out.append({"element": e["id"], "check": "hook extension", "check_id": "hook_extension", "bars": short_hooks, "need_mm": round(min(R["hook_ext"], 6.0) * d, 1), "ok": False})
        laps = _laps(e["bars"])
        if laps:
            worst = min(laps)
            out.append({"element": e["id"], "check": "lap length", "check_id": "lap_length", "bars": sum(1 for v in laps if v < R["lap"] * d - 0.5), "value_mm": round(worst, 1), "need_mm": round(R["lap"] * d, 1), "ok": worst >= R["lap"] * d - 0.5})
        too_long = sum(1 for bar in e["bars"] if S.bar_length(bar) > R["stock"] + 0.5 and S.shape_class(bar) != "spiral")
        if too_long:
            out.append({"element": e["id"], "check": "longer than a stock bar", "check_id": "longer_than_a_stock_bar", "bars": too_long, "need_mm": R["stock"], "ok": False})
    return out


def _laps(bars: list) -> list:
    st = []
    for b in bars:
        if len(b) < 2 or len(b) > 12:
            continue
        pts = [np.asarray(p, float) for p in b]
        k = max(range(len(pts) - 1), key=lambda i: float(np.linalg.norm(pts[i + 1] - pts[i])))
        st.append((pts[k], pts[k + 1]))
    out = []
    for i, (a0, a1) in enumerate(st):
        da = a1 - a0
        La = float(np.linalg.norm(da))
        if La < 1e-6:
            continue
        u = da / La
        for j in range(i + 1, len(st)):
            b0, b1 = st[j]
            if np.linalg.norm(np.cross(b1 - b0, u)) > 1e-3 * max(1.0, float(np.linalg.norm(b1 - b0))) or np.linalg.norm(np.cross(b0 - a0, u)) > 1.0:
                continue
            s0, s1 = sorted((float(np.dot(b0 - a0, u)), float(np.dot(b1 - a0, u))))
            ov = min(La, s1) - max(0.0, s0)
            if ov > 1e-3:
                out.append(ov)
    return out


def ifc_attributes(e: dict) -> dict:
    d = e["diameter"]
    total = sum(S.bar_length(b) for b in e["bars"])
    role = e.get("role") or ("LIGATURE" if any(S.shape_keys(b)[0] in ("closed_rectangle", "link_hooked", "spiral") for b in e["bars"][:1]) else "MAIN")
    return {"diameter": d, "area": math.pi * d * d / 4.0, "length": total / max(len(e["bars"]), 1), "role": role, "grade": e.get("grade") or "B500B", "count": len(e["bars"]), "mark": e.get("mark") or ""}


def cover_check(h: dict) -> list:
    from app.building import rebarvoids

    out = []
    voids: dict = {}
    for e in h["elements"].values():
        if e["kind"] != "rebar" or e.get("host") not in h["elements"]:
            continue
        host = h["elements"][e["host"]]
        cv = e.get("covers") or covers(e.get("cover"))
        if host["kind"] in ("slab", "wall"):
            V = voids.get(host["id"]) or voids.setdefault(host["id"], rebarvoids.Voids(h, host))
            n = rebarvoids.touching(V, e["bars"], e["diameter"], cv)
            if n:
                out.append({"element": e["id"], "host": host["id"], "bars": n, "detail": "%d bars in an opening or too close to its edge" % n, "detail_id": "bars_in_opening"})
        if (e.get("fab") or {}).get("free"):
            continue
        r = e["diameter"] / 2.0
        bad = 0
        if host["kind"] in ("beam", "column") and host["profile"]["kind"] in ("rect", "circle"):
            a, L, t, side, up = _frame(h, host)
            w, dd = host["profile"]["w"], host["profile"]["d"]
            for bar in e["bars"]:
                P = [np.asarray(p, float) for p in bar]
                turned = [any(abs(float(np.dot(q - v, t))) < 0.3 * float(np.linalg.norm(q - v)) for q in P[max(i - 1, 0):i] + P[i + 1:i + 2]) for i, v in enumerate(P)]
                for p, square in zip(bar, turned):
                    ce = cv["ends"] + (r if square else 0.0) - 0.5
                    rel = np.asarray(p, float) - a
                    x, y, z = float(np.dot(rel, t)), float(np.dot(rel, side)), float(np.dot(rel, up))
                    top_c, bot_c = (cv["top"], cv["bottom"]) if host["kind"] == "beam" else (cv["sides"], cv["sides"])
                    if host["profile"]["kind"] == "circle":
                        inside = math.hypot(y, z) + r <= dd / 2.0 - cv["sides"] + 0.5
                    else:
                        inside = abs(y) + r <= w / 2.0 - cv["sides"] + 0.5 and z - r >= -dd / 2.0 + bot_c - 0.5 and z + r <= dd / 2.0 - top_c + 0.5
                    if not inside or (host["kind"] == "beam" and not ce <= x <= L - ce) or (host["kind"] == "column" and x < ce):
                        bad += 1
                        break
        elif host["kind"] == "wall":
            a = np.array([host["start"][0], host["start"][1]], float)
            b = np.array([host["end"][0], host["end"][1]], float)
            t = (b - a) / (np.linalg.norm(b - a) or 1.0)
            n = np.array([-t[1], t[0]])
            for bar in e["bars"]:
                if any(abs(float(np.dot(np.asarray(p[:2], float) - a, n))) + r > host["thickness"] / 2.0 - cv["sides"] + 0.5 for p in bar):
                    bad += 1
        elif host["kind"] == "slab":
            top = M.base_z(h, host)
            bot = top - host["thickness"]
            for bar in e["bars"]:
                if any(p[2] - r < bot + cv["bottom"] - 0.5 or p[2] + r > top - cv["top"] + 0.5 for p in bar) or rebarvoids.outside(voids[host["id"]], [bar], e["diameter"], cv):
                    bad += 1
        if bad:
            out.append({"element": e["id"], "host": host["id"], "bars": bad, "detail": "%d bars closer to a face than the cover" % bad, "detail_id": "bars_inside_cover"})
    return out
