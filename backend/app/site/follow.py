import math

import numpy as np

from app.site import align as A
from app.site import plan as P

NEAR = 1.0


def _same(a: list, b: list) -> bool:
    row = lambda p: [*p[:2], p[2] if len(p) > 2 else 0.0]
    return len(a) == len(b) and all(abs(x - y) <= NEAR for p, q in zip(sorted(a), sorted(b)) for x, y in zip(row(p), row(q)))


def keeps(old: dict, given: list | None) -> bool:
    pv = sorted(old.get("profile") or [])
    if not pv:
        return False
    if given is None or _same(pv, given):
        return True
    lo, hi = P.span(old)
    g = sorted(given)
    return len(g) > 1 and abs(g[0][0] - lo) <= NEAR and abs(g[-1][0] - hi) <= NEAR


def moved(old: dict, new: dict) -> bool:
    key = lambda al: (al["start"], round(al["bearing"], 9), al["station"], al["elements"])
    return key(old) != key(new)


def _alike(old: list, new: list) -> float:
    run = 0.0
    for a, b in zip(old, new):
        if {k: v for k, v in a.items() if k != "length"} != {k: v for k, v in b.items() if k != "length"}:
            break
        if abs(a["length"] - b["length"]) > 1e-3:
            return run + (min(a["length"], b["length"]) if a["type"] != "spiral" else 0.0)
        run += a["length"]
    return run


def _pairs(old: dict, new: dict) -> list:
    (a0, a1), (b0, b1) = P.span(old), P.span(new)
    here = max(abs(p - q) for p, q in zip(old["start"], new["start"])) <= NEAR and abs(old["bearing"] - new["bearing"]) < 1e-6
    e, f = P.locate(old, [a1]), P.locate(new, [b1])
    there = max(abs(e["x"][0] - f["x"][0]), abs(e["y"][0] - f["y"][0])) <= NEAR and math.cos(e["th"][0] - f["th"][0]) > 1.0 - 1e-12
    head = _alike(old["elements"], new["elements"]) if here else 0.0
    tail = _alike(old["elements"][::-1], new["elements"][::-1]) if there else 0.0
    tail = min(tail, a1 - a0 - head, b1 - b0 - head)
    mid = [p for p in _anchors(old, new) if a0 + head + 1e-3 < p[0] < a1 - tail - 1e-3 and b0 + head + 1e-3 < p[1] < b1 - tail - 1e-3]
    known = [(a0, b0), (a0 + head, b0 + head), *mid, (a1 - tail, b1 - tail), (a1, b1)] if tail or not _grown(old, new) else [(a0, b0), (a0 + head, b0 + head), *mid]
    out = known[:1]
    for a, b in known[1:]:
        if a > out[-1][0] + 1e-3 and b > out[-1][1] + 1e-3:
            out.append((a, b))
    return out


def _grown(old: dict, new: dict) -> bool:
    return _anchors(old, new)[-1] != (P.span(old)[1], P.span(new)[1])


def _anchors(old: dict, new: dict) -> list:
    (a0, a1), (b0, b1) = P.span(old), P.span(new)
    ends = [(a0, b0), (a1, b1)]
    ca, cb = P.to_corners(old), P.to_corners(new)
    if ca is None or cb is None:
        sa, sb = A.stations(old), A.stations(new)
        return list(zip(sa, sb)) if len(sa) == len(sb) else ends
    at = lambda al, c: [float(s) for s in P.project(al, np.array([[q["x"], q["y"]] for q in c]))[0]]
    sa, sb = at(old, ca), at(new, cb)
    sa[0], sa[-1], sb[0], sb[-1] = a0, a1, b0, b1
    if len(ca) == len(cb):
        return list(zip(sa, sb))
    near = lambda i, j: math.hypot(ca[i]["x"] - cb[j]["x"], ca[i]["y"] - cb[j]["y"]) <= NEAR
    m, head = min(len(ca), len(cb)), 0
    while head < m and near(head, head):
        head += 1
    tail = 0
    while tail < m - head and near(-1 - tail, -1 - tail):
        tail += 1
    if not head and not tail:
        return ends
    return [(sa[i], sb[i]) for i in range(head)] + [(sa[i], sb[i]) for i in range(-tail, 0)]


def _shorter(pv: list) -> list:
    half = [p[2] / 2.0 if len(p) > 2 and 0 < i < len(pv) - 1 else 0.0 for i, p in enumerate(pv)]
    out = []
    for i, p in enumerate(pv):
        fit = min([(pv[max(i, j)][0] - pv[min(i, j)][0]) / (half[i] + half[j]) for j in (i - 1, i + 1) if 0 <= j < len(pv)], default=1.0) if half[i] else 1.0
        out.append([*p[:2]] + ([round(p[2] * min(fit, 1.0) - (0.1 if fit < 1.0 else 0.0), 1)] if half[i] else []))
    return out


def profile(old: dict, new: dict, ground=None) -> list:
    pv = [list(p) for p in sorted(old["profile"])]
    (a0, a1), (b0, b1) = P.span(old), P.span(new)
    pairs = _pairs(old, new)
    fa, fb = np.array([p[0] for p in pairs]), np.array([p[1] for p in pairs])

    def to(s):
        if s <= fa[0]:
            return float(fb[0] + s - fa[0])
        if s >= fa[-1]:
            return float(fb[-1] + s - fa[-1])
        return float(np.interp(s, fa, fb))

    whole = [abs(pv[0][0] - a0) <= NEAR, abs(pv[-1][0] - a1) <= NEAR]
    out = []
    for p in pv:
        s = round(to(p[0]), 4)
        if not out or s - out[-1][0] >= NEAR:
            out.append([s, *p[1:]])
    if whole[1] and len(out) > 1 and out[-1][0] < b1 - NEAR and not _grown(old, new):
        out[-1] = [round(b1, 4), pv[-1][1]]
    line = {"profile": out}

    def level(s, near, step):
        if ground is not None:
            g, h = ground(new, s), ground(old, a1 if near is out[-1] else a0)
            if g is not None and h is not None:
                return near[1] + g - h
        d = (near[1] - step[1]) / (near[0] - step[0]) if step is not near else 0.0
        return near[1] + d * (s - near[0])

    inside = [p for p in out if b0 + NEAR < p[0] < b1 - NEAR]
    first = [round(b0, 4), A.profile_z(line, b0) if out[0][0] <= b0 + NEAR else level(b0, out[0], out[min(1, len(out) - 1)])] if whole[0] or out[0][0] <= b0 + NEAR else None
    last = [round(b1, 4), A.profile_z(line, b1) if out[-1][0] >= b1 - NEAR else level(b1, out[-1], out[max(-2, -len(out))])] if whole[1] or out[-1][0] >= b1 - NEAR else None
    first, last = ([p[0], round(p[1], 1)] if p else None for p in (first, last))
    return _shorter(([first] if first else []) + inside + ([last] if last else []))


def sections(d, St: dict) -> None:
    from app.building import model as M
    from app.building import sheets as SH
    from app.site import plansheets as PS

    sets = {str(v.get("set") or "") for v in ((d.drawing.header.get(SH.HEADER) or {}).get("views") or {}).values()}
    cids = sorted(s[7:] for s in sets if s.startswith("across:"))
    if not cids:
        return
    S = SH.header(d.drawing)
    S["_site"] = lambda: St
    h = M.header(d.drawing)
    if [c for c in cids if PS.follow_across(h, S, St, c)]:
        SH.save(d.drawing, S)


def sheets(d, St: dict, aid: str, old: dict) -> None:
    from app.building import model as M
    from app.building import sheets as SH
    from app.site import plansheets as PS

    if not d.drawing.header.get(SH.HEADER):
        return
    S = SH.header(d.drawing)
    mine = [v for v in S["views"].values() if v["type"] in ("siteplan", "siteprofile") and v.get("alignment") == aid]
    if not mine:
        return
    (a0, a1), (lo, hi) = P.span(old), P.span(St["alignments"][aid])
    S["_site"] = lambda: St
    tag = "along:" + aid
    if any(v.get("set") == tag for v in mine):
        PS.stretch(M.header(d.drawing), S, St, aid)
    for v in mine:
        if v.get("set") == tag:
            continue
        s0 = lo if abs(v["start"] - a0) <= NEAR else max(v["start"], lo)
        s1 = hi if abs(v["end"] - a1) <= NEAR else min(v["end"], hi)
        v["start"], v["end"] = (s0, s1) if s1 - s0 >= 1000.0 else (lo, hi)
    SH.save(d.drawing, S)
