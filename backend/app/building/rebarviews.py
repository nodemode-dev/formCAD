import math

import numpy as np

from app.building import model as M
from app.building import rebar as RB
from app.building import steel
from app.building.drawings import DrawingError, _dim

SCALES = (10, 20, 25, 50, 100)
CUTS = (2, 5, 10, 20, 25, 50)


def member_of(h: dict, eid: str) -> dict:
    e = h["elements"].get(eid)
    if e is None or e["kind"] not in ("beam", "column") or e["profile"]["kind"] not in ("rect", "circle"):
        raise DrawingError("A bar drawing shows a concrete beam or column.")
    if not sets_of(h, eid):
        raise DrawingError("%s has no bars yet; place them first." % eid)
    return e


def sets_of(h: dict, eid: str) -> list:
    return sorted((x for x in h["elements"].values() if x["kind"] == "rebar" and x.get("host") == eid and M.visible(h, x)), key=lambda x: x["id"])


def fitting(h: dict, eid: str) -> int:
    e = member_of(h, eid)
    a, b = steel.axis(h, e)
    span = float(np.linalg.norm(b - a))
    return next((s for s in SCALES if span / s <= (270.0 if e["kind"] == "beam" else 170.0)), SCALES[-1])


def _text(x, y, s, scale, h=2.5, al="bl", rot=0.0, layer="S-REBAR-TAG", e="") -> dict:
    return {"k": "t", "L": layer, "e": e, "p": [float(x), float(y)], "s": s, "h": h, "al": al, "rot": rot}


def _bars_of(e: dict) -> list:
    """The bars of a set by mark, each with its projected points still in the building."""
    marks = RB.bar_names(e)
    out: dict = {}
    for i, b in enumerate(e["bars"]):
        out.setdefault(marks[i] if i < len(marks) else e.get("mark") or e["id"], []).append(np.asarray(b, float))
    return sorted(out.items())


def _is_link(e: dict, t) -> bool:
    b = max((np.asarray(x, float) for x in e["bars"]), key=len)
    return float(np.ptp(b @ t)) < 60.0


def _slice(b: np.ndarray, at: float, t, a) -> list:
    s = (b - a) @ t - at
    out = []
    for p, q, u, v in zip(b, b[1:], s, s[1:]):
        if (u < 0.0) != (v < 0.0):
            out.append(p + (q - p) * (u / (u - v)))
    return out


def _spacing(xs: list) -> float:
    gaps = [round(q - p) for p, q in zip(xs, xs[1:])]
    return max(set(gaps), key=gaps.count) if gaps else 0.0


def prims(h: dict, eid: str, scale: float) -> list:
    e = member_of(h, eid)
    a, t, side, up = steel.frame(h, e)
    ca, cb = steel.axis(h, e)
    L = float(np.linalg.norm(cb - ca))
    w, d = float(e["profile"]["w"]), float(e["profile"]["d"])
    beam = e["kind"] == "beam"
    flat = (lambda p: [float((p - a) @ t), float((p - a) @ up) + d / 2.0]) if beam else (lambda p: [float((p - a) @ side) + w / 2.0, float((p - a) @ t)])
    out = [{"k": "pg", "L": "A-CUT", "e": eid, "pts": [[0, 0], [L, 0], [L, d], [0, d]] if beam else [[0, 0], [w, 0], [w, L], [0, L]]}]
    sets = sets_of(h, eid)
    seen = set()
    for r in sets:
        for b in r["bars"]:
            q = [flat(np.asarray(p, float)) for p in b]
            q = [p for i, p in enumerate(q) if not i or math.dist(p, q[i - 1]) > 0.5]
            if len(q) > 200:
                q = q[::2] + [q[-1]]
            key = tuple(round(c) for p in q for c in p)
            if len(q) > 1 and key not in seen:
                seen.add(key)
                out.append({"k": "pl", "L": "S-REBAR", "e": r["id"], "pts": q})
    main = [r for r in sets if not _is_link(r, t)]
    links = [r for r in sets if _is_link(r, t)]
    out += _tags(main, flat, beam, L, w, d, scale)
    out += _link_rows(links, a, t, beam, L, w, d, scale)
    title = "%s  %s  %g x %g, L = %d" % (eid, "Beam" if beam else "Column", w, d, round(L)) if e["profile"]["kind"] == "rect" else "%s  Column  D%g, L = %d" % (eid, w, round(L))
    high = max(p[1] for q in out for p in q.get("pts") or [])
    out.append(_text(0.0, high + 9.0 * scale, title, scale, 3.5, "bl", layer="A-AREA-IDEN", e=eid))
    if beam:
        out += _dim([0, 0], [L, 0], [0, -1], 24.0 * scale, scale)
        out += _dim([0, 0], [0, d], [-1, 0], 8.0 * scale, scale)
        x0, y0 = 0.0, -42.0 * scale
    else:
        out += _dim([0, 0], [0, L], [-1, 0], 24.0 * scale, scale)
        out += _dim([0, 0], [w, 0], [0, -1], 8.0 * scale, scale)
        x0, y0 = w + 62.0 * scale, L
    rows = sorted((float((np.mean(np.asarray(b, float), axis=0) - a) @ t) for r in links for b in r["bars"]))
    middle = L / 2.0
    if len(rows) > 1:
        k = min(range(len(rows) - 1), key=lambda i: abs((rows[i] + rows[i + 1]) / 2.0 - middle) + (1e6 if rows[i + 1] - rows[i] < 40.0 else 0.0))
        middle = (rows[k] + rows[k + 1]) / 2.0
    spots = [("A", middle)]
    if beam and _cross(main, middle, t, a) != _cross(main, 0.08 * L, t, a):
        spots.append(("B", 0.08 * L))
    one = next((c for c in CUTS if max(w, d) / c <= 48.0), CUTS[-1])
    k = scale / one
    x = x0
    for name, at in spots:
        out += _cut_marks(name, at, beam, w, d, scale)
        got, wide = _section(h, e, sets, links, name, at, one, k, x, y0, scale, a, t, side, up)
        out += got
        x += wide
    low = y0 - (d if d >= w else w) * k - 26.0 * scale
    out += _table(h, eid, x + 6.0 * scale if beam else x0, y0 if beam else low, scale)
    return out


def _cross(sets: list, at: float, t, a) -> list:
    return [sum(len(_slice(np.asarray(b, float), at, t, a)) for b in r["bars"]) for r in sets]


def _tags(sets: list, flat, beam: bool, L: float, w: float, d: float, scale: float) -> list:
    out = []
    n = [0, 0]
    for r in sets:
        for mark, bars in _bars_of(r):
            q = [flat(p) for p in max(bars, key=lambda b: float(np.linalg.norm(np.diff(b, axis=0), axis=1).max()))]
            k = max(range(len(q) - 1), key=lambda i: math.dist(q[i], q[i + 1]))
            s = "%d H%g  %s" % (len(bars), r["diameter"], mark)
            if beam:
                over = 0 if (q[k][1] + q[k + 1][1]) / 2.0 > d / 2.0 else 1
                x = q[k][0] + (q[k + 1][0] - q[k][0]) * (0.18 + 0.2 * n[over])
                y = d + 6.0 * scale if not over else -6.0 * scale
                n[over] += 1
                out += [{"k": "pl", "L": "S-REBAR-TAG", "e": r["id"], "pts": [[x, q[k][1]], [x + 3.0 * scale, y], [x + 34.0 * scale, y]]}, _text(x + 4.0 * scale, y + 0.7 * scale, s, scale, e=r["id"])]
            else:
                y = q[k][1] + (q[k + 1][1] - q[k][1]) * (0.35 + 0.12 * n[0])
                n[0] += 1
                out += [{"k": "pl", "L": "S-REBAR-TAG", "e": r["id"], "pts": [[q[k][0], y], [w + 6.0 * scale, y + 3.0 * scale], [w + 40.0 * scale, y + 3.0 * scale]]}, _text(w + 7.0 * scale, y + 3.7 * scale, s, scale, e=r["id"])]
    return out


def _link_rows(links: list, a, t, beam: bool, L: float, w: float, d: float, scale: float) -> list:
    out = []
    for i, r in enumerate(links):
        xs: list = []
        for v in sorted(float((np.mean(np.asarray(b, float), axis=0) - a) @ t) for b in r["bars"]):
            if not xs or v - xs[-1] > 40.0:
                xs.append(v)
        mark = r.get("mark") or r["id"]
        s = "%d H%g @ %d  %s" % (len(r["bars"]), r["diameter"], _spacing(xs), mark) if len(xs) > 1 else "%d H%g  %s" % (len(r["bars"]), r["diameter"], mark)
        if len(xs) < 2:
            continue
        far = (15.0 + 7.0 * i) * scale
        out += _dim([xs[0], 0], [xs[-1], 0], [0, -1], far, scale, "S-REBAR-TAG", s) if beam else _dim([0, xs[0]], [0, xs[-1]], [-1, 0], far, scale, "S-REBAR-TAG", s)
    return out


def _cut_marks(name: str, at: float, beam: bool, w: float, d: float, scale: float) -> list:
    r = 1.5 * scale
    ends = ([at, d + r], [at, d + 4.0 * r]), ([at, -r], [at, -4.0 * r])
    if not beam:
        ends = ([w + r, at], [w + 4.0 * r, at]), ([-r, at], [-4.0 * r, at])
    out = [{"k": "pl", "L": "A-SECT-MARK", "e": "", "pts": [p, q]} for p, q in ends]
    q = ends[0][1]
    out.append(_text(q[0] + (r if beam else 1.2 * r), q[1] - (0.0 if beam else 0.8 * r), name, scale, 3.0, layer="A-SECT-MARK"))
    return out


def _section(h, e, sets, links, name, at, one, k, x0, y0, scale, a, t, side, up) -> tuple:
    w, d = float(e["profile"]["w"]), float(e["profile"]["d"])
    X = x0 + 14.0 * scale
    Y = y0 - 8.0 * scale - d * k
    flat = lambda p: [X + (float((p - a) @ side) + w / 2.0) * k, Y + (float((p - a) @ up) + d / 2.0) * k]
    out = [_text(X, y0 - 3.0 * scale, "%s - %s   1:%d" % (name, name, one), scale, 3.0, "tl", layer="A-AREA-IDEN")]
    if e["profile"]["kind"] == "circle":
        out.append({"k": "c", "L": "A-CUT", "e": e["id"], "c": [X + w * k / 2.0, Y + d * k / 2.0], "r": w * k / 2.0})
    else:
        out.append({"k": "pg", "L": "A-CUT", "e": e["id"], "pts": [[X, Y], [X + w * k, Y], [X + w * k, Y + d * k], [X, Y + d * k]]})
    for r in links:
        rows = [np.asarray(b, float) for b in r["bars"]]
        near = min(abs(float((b.mean(axis=0) - a) @ t) - at) for b in rows)
        for b in rows:
            if abs(float((b.mean(axis=0) - a) @ t) - at) <= near + 30.0:
                out.append({"k": "pl", "L": "S-REBAR", "e": r["id"], "pts": [flat(p) for p in b]})
    labels = []
    for r in sets:
        if r in links:
            continue
        for mark, bars in _bars_of(r):
            hits = [flat(p) for b in bars for p in _slice(b, at, t, a)]
            q = r["diameter"] / 2.0 * k
            for x, y in hits:
                ring = [[x + q * math.cos(i * math.pi / 6), y + q * math.sin(i * math.pi / 6)] for i in range(12)]
                out += [{"k": "c", "L": "S-REBAR", "e": r["id"], "c": [x, y], "r": q}, {"k": "h", "L": "S-REBAR", "e": r["id"], "loops": [ring], "solid": True}]
            if hits:
                labels.append((max(hits, key=lambda p: (round(p[0]), p[1])), "%d H%g  %s" % (len(hits), r["diameter"], mark), r["id"]))
    for r in links:
        labels.append(([X + (w - 0.0) * k - float(e_cover(r)) * k, Y + d * k * 0.5], "H%g  %s" % (r["diameter"], r.get("mark") or r["id"]), r["id"]))
    last = None
    for p, s, eid in sorted(labels, key=lambda q: -q[0][1]):
        y = p[1] if last is None else min(p[1], last - 5.0 * scale)
        last = y
        x = X + w * k + 5.0 * scale
        out += [{"k": "pl", "L": "S-REBAR-TAG", "e": eid, "pts": [list(p), [x, y], [x + 26.0 * scale, y]]}, _text(x + 1.0 * scale, y + 0.7 * scale, s, scale, e=eid)]
    out += _dim([X, Y], [X + w * k, Y], [0, -1], 7.0 * scale, scale, text="%d" % round(w))
    if e["profile"]["kind"] != "circle":
        out += _dim([X, Y], [X, Y + d * k], [-1, 0], 6.0 * scale, scale, text="%d" % round(d))
    return out, w * k + 52.0 * scale


def e_cover(r: dict) -> float:
    return float((r.get("covers") or {}).get("sides", r.get("cover") or 0.0)) + r["diameter"] / 2.0


def _table(h: dict, eid: str, x0: float, y0: float, scale: float) -> list:
    s = steel.bending_schedule(h, "", eid)
    cols = [("Mark", 26), ("Size", 12), ("No.", 10), ("Length m", 20), ("Shape", 14), ("kg", 16)] + [(k, 12) for k in s["letters"]]
    rows = [[r["mark"], r["size_name"], r["number"], r["length_m"], r["shape"], r["mass_kg"], *(r["dims"].get(k, "") for k in s["letters"])] for r in s["rows"]]
    rows.append(["Total", "", sum(r["number"] for r in s["rows"]), "", "", s["mass_kg"], *([""] * len(s["letters"]))])
    rh, W = 5.0 * scale, sum(c for _, c in cols) * scale
    lines = [[n for n, _ in cols]] + rows
    H = rh * len(lines)
    y0 -= 3.0 * scale
    out = [{"k": "pg", "L": "A-ANNO-TABL", "e": "", "pts": [[x0, y0], [x0 + W, y0], [x0 + W, y0 - H], [x0, y0 - H]]}]
    out += [{"k": "pl", "L": "A-ANNO-TABL", "e": "", "pts": [[x0, y0 - i * rh], [x0 + W, y0 - i * rh]]} for i in range(1, len(lines))]
    x = x0
    for j, (_, c) in enumerate(cols):
        if j:
            out.append({"k": "pl", "L": "A-ANNO-TABL", "e": "", "pts": [[x, y0], [x, y0 - H]]})
        out += [_text(x + 1.2 * scale, y0 - (i + 0.5) * rh, str(line[j]), scale, 2.0, "ml", layer="A-ANNO-TABL") for i, line in enumerate(lines) if line[j] != ""]
        x += c * scale
    return out


def on_sheet(h: dict, S: dict, eid: str, paper: str = "") -> dict:
    """The bar drawing of one member on a sheet of its own; asked again, the same sheet follows the bars."""
    from app.building import sheets as SH

    member_of(h, eid)
    for v in S["views"].values():
        if v["type"] == "bars" and v["element"] == eid:
            home = next((s for s in S["sheets"] if any(p["view"] == v["id"] for p in s["views"])), None)
            if home:
                return {"view": v["id"], "sheet": home["id"], "number": home["number"], "again": True}
    v = SH.add_view(h, S, {"type": "bars", "element": eid})
    last = None
    for p in [paper] if paper else ("A3", "A2", "A1"):
        try:
            s = SH.layout_views(h, S, [v["id"]], p, "Bars of %s" % eid)[0]
            return {"view": v["id"], "sheet": s["id"], "number": s["number"], "again": False}
        except SH.SheetError as err:
            last = err
    raise last
