import copy
import math

import numpy as np

from app.review import pages as P
from app.review import plansets as PS
from app.review import registration as G
from app.review import store as S
from app.review import symbols as Y
from app.review import takeoff as T
from app.review import vectors as V

DPI = 110.0
EDGE = 1.6
ROUND = 3.5
REACH = 45.0
SAME = 0.35
LEAST_INK = 8
STATUS = ("same", "moved", "check", "gone")


def pairs(R: dict, a_set: str, b_set: str) -> dict:
    A, B = S.get_set(R, a_set), S.get_set(R, b_set)
    if a_set == b_set:
        raise S.ReviewError("Pick two different sets: the earlier issue and the new one.")

    def name(p):
        s = str(p.get("number") or p.get("label") or "").strip().upper()
        return "" if not s or s.startswith("PAGE ") or not any(c.isdigit() for c in s) else s

    by = {}
    for p in B["pages"]:
        if name(p):
            by.setdefault(name(p), p["n"])
    out, used = [], set()
    for p in A["pages"]:
        n = by.get(name(p)) if name(p) else None
        if n and n not in used:
            used.add(n)
            out.append({"a_page": p["n"], "b_page": n, "by": "number"})
    if not out and len(A["pages"]) == len(B["pages"]):
        out = [{"a_page": p["n"], "b_page": q["n"], "by": "order"} for p, q in zip(A["pages"], B["pages"])]
        used = {q["n"] for q in B["pages"]}
    elif len(A["pages"]) == len(B["pages"]) == 1 and not out:
        out = [{"a_page": A["pages"][0]["n"], "b_page": B["pages"][0]["n"], "by": "order"}]
    have = {r["a_page"] for r in out}
    items = {}
    for it in R["items"]:
        if it.get("set") == a_set:
            items[it["page"]] = items.get(it["page"], 0) + 1
    for r in out:
        r["items"] = items.get(r["a_page"], 0)
    return {"pairs": out, "only_a": [p["n"] for p in A["pages"] if p["n"] not in have], "only_b": [p["n"] for p in B["pages"] if p["n"] not in used]}


def _matrix(R: dict, a: tuple, b: tuple, raw=None) -> dict:
    pa, pb = S.file_of(R, a[0]), S.file_of(R, b[0])
    S.page_of(R, *a)
    S.page_of(R, *b)
    if raw and raw.get("a_points"):
        m = G.from_pairs(raw["a_points"], raw["b_points"])
        return {"matrix": list(m), "scale": round(G.scale_of(m), 5), "angle": round(G.angle_of(m), 3), "how": "by two points", "ok": True}
    if raw and raw.get("align") == "none":
        return {"matrix": list(G.IDENTITY), "scale": 1.0, "angle": 0.0, "how": "as drawn", "ok": True}
    return G.align(pa, a[1], pb, b[1])


class Lines:
    def __init__(self, path: str, page: int, m=None):
        v = V.of(path, page)
        A, B, _ = v.lines(2.0)
        if m is not None and len(A):
            A, B = G.apply(m, A), G.apply(m, B)
        self.A, self.B = A, B
        self.D = (B - A) / np.maximum(np.hypot(*(B - A).T), 1e-9)[:, None] if len(A) else np.zeros((0, 2))
        self.count = len(v.segments()[0])

    def offsets(self, p: np.ndarray, t: np.ndarray, lo: float, hi: float, share: float) -> list:
        if not len(self.A):
            return []
        n = np.array([-t[1], t[0]])
        para = np.abs(self.D @ n) < 0.02
        o = ((self.A - p) @ n + (self.B - p) @ n) / 2.0
        k = np.nonzero(para & (np.abs(o) <= REACH))[0]
        rows: dict = {}
        for i in k:
            s0, s1 = sorted((float((self.A[i] - p) @ t), float((self.B[i] - p) @ t)))
            lap = min(s1, hi) - max(s0, lo)
            if lap > 0:
                rows.setdefault(round(float(o[i]) / 0.12), []).append((float(o[i]), max(s0, lo), min(s1, hi)))
        out: list = []
        for q in sorted(rows):
            spans = sorted((a, b) for r in (q - 1, q, q + 1) for _o, a, b in rows.get(r, []))
            cover, end = 0.0, -1e18
            for a, b in spans:
                if b > end:
                    cover += b - max(a, end)
                    end = b
            if cover >= share * (hi - lo):
                off = float(np.mean([x[0] for x in rows[q]]))
                if not out or off - out[-1] > 0.2:
                    out.append(off)
        return out


def _slide(A: Lines, B: Lines, p: np.ndarray, t: np.ndarray, lo: float, hi: float, share: float) -> tuple:
    a, b = A.offsets(p, t, lo, hi, share), B.offsets(p, t, lo, hi, share)
    near = [o for o in a if abs(o) <= 1.0]
    if not near:
        return "free", 0.0
    own = min(near, key=abs)
    if any(abs(o - own) <= SAME for o in b):
        return "same", 0.0
    gone = [o for o in a if not any(abs(o - q) <= SAME for q in b)]
    new = [o for o in b if not any(abs(o - q) <= SAME for q in a)]
    best = None
    for q in new:
        d = q - own
        hits = sum(1 for g in gone if any(abs(g + d - n) <= SAME for n in new))
        s = (-hits, abs(d))
        if best is None or s < best[0]:
            best = (s, d)
    return ("moved", best[1]) if best else ("lost", 0.0)


def _refit(A: Lines, B: Lines, pts: list, closed: bool) -> tuple:
    q = [np.array(p, float) for p in pts]
    if closed and len(q) > 3 and np.hypot(*(q[0] - q[-1])) < 1e-6:
        q = q[:-1]
    n = len(q)
    edges, moved, lost = [], 0, 0
    for i in range(n if closed else n - 1):
        p0, p1 = q[i], q[(i + 1) % n]
        L = float(np.hypot(*(p1 - p0)))
        if L < 1.0:
            return pts, 0, 0
        t = (p1 - p0) / L
        how, d = _slide(A, B, p0, t, 0.02 * L, 0.98 * L, 0.45)
        moved += how == "moved"
        lost += how == "lost"
        edges.append((p0 + np.array([-t[1], t[0]]) * d, t, L))
    out = []
    for i in range(n):
        if not closed and i in (0, n - 1):
            p, t, L = edges[0] if i == 0 else edges[-1]
            foot = p if i == 0 else p + t * L
            how, d = _slide(A, B, foot, np.array([-t[1], t[0]]), -3.0, 3.0, 0.3)
            moved += how == "moved"
            lost += how == "lost"
            out.append(foot - t * d)
            continue
        p, t, L = edges[i - 1]
        r, u, _ = edges[i]
        det = t[0] * -u[1] + t[1] * u[0]
        if abs(det) < 0.05:
            out.append((p + t * L + r) / 2.0)
        else:
            w = r - p
            out.append(p + t * ((w[0] * -u[1] + w[1] * u[0]) / det))
    return [[float(x[0]), float(x[1])] for x in out], moved, lost


def _band(shape: tuple, pts: list, closed: bool, wide: float, fill: bool) -> tuple:
    mm = 25.4 / DPI
    h, w = shape
    q = np.asarray(pts, float) / mm
    if closed:
        q = np.vstack([q, q[:1]])
    lo = np.maximum(np.floor(q.min(axis=0) - wide / mm - 2).astype(int), 0)
    hi = np.minimum(np.ceil(q.max(axis=0) + wide / mm + 3).astype(int), [w, h])
    if (hi <= lo).any():
        return None, None, None
    yy, xx = np.mgrid[lo[1]:hi[1], lo[0]:hi[0]]
    near = np.zeros(yy.shape, bool)
    inside = np.zeros(yy.shape, bool)
    for a, b in zip(q[:-1], q[1:]):
        d = b - a
        L2 = float(d @ d) or 1e-9
        t = np.clip(((xx - a[0]) * d[0] + (yy - a[1]) * d[1]) / L2, 0.0, 1.0)
        near |= (xx - a[0] - t * d[0]) ** 2 + (yy - a[1] - t * d[1]) ** 2 <= (wide / mm) ** 2
        if fill and a[1] != b[1]:
            cross = (a[1] > yy) != (b[1] > yy)
            inside ^= cross & (xx < (b[0] - a[0]) * (yy - a[1]) / (b[1] - a[1]) + a[0])
    return (slice(lo[1], hi[1]), slice(lo[0], hi[0])), near, inside & ~near


def sheet(R: dict, a_set: str, a_page: int, b_set: str, b_page: int, raw=None) -> dict:
    from scipy import ndimage

    fit = _matrix(R, (a_set, a_page), (b_set, b_page), raw)
    m = tuple(fit["matrix"])
    back = G.invert(m)
    pa, pb = S.file_of(R, a_set), S.file_of(R, b_set)
    ink_a, ink_b = P.inks(pa, a_page, pb, b_page, DPI, m)
    slack = np.ones((3, 3), bool)
    only_a = ink_a & ~ndimage.binary_dilation(ink_b, slack, iterations=2)
    only_b = ink_b & ~ndimage.binary_dilation(ink_a, slack, iterations=2)
    regions = P._regions(only_a, only_b, DPI)
    changed = only_a | only_b
    A, B = Lines(pa, a_page), Lines(pb, b_page, m)
    drawn = A.count >= 40 and B.count >= 40
    W = {k: R[k] for k in R if k != "sets"}
    W["sets"] = {**R["sets"], b_set: copy.deepcopy(R["sets"][b_set])}
    page_a, page_b = S.page_of(R, a_set, a_page), S.page_of(W, b_set, b_page)
    note = _scales(page_a, page_b, back, G.scale_of(m))
    rows = []
    for it in R["items"]:
        if it.get("set") != a_set or it.get("page") != a_page or it.get("source") == "model":
            continue
        rows.append(_item(R, W, it, (A, B) if drawn else None, m, back, changed, only_a, ink_a, (pa, a_page, pb, b_page), (b_set, b_page)))
    boxes = []
    for r in regions[:120]:
        x0, y0, x1, y1 = r["box"]
        c = G.apply(back, [[x0, y0], [x1, y0], [x1, y1], [x0, y1]])
        boxes.append({**r, "box": [round(v, 2) for v in r["box"]], "b_box": [round(float(v), 2) for v in (*c.min(axis=0), *c.max(axis=0))]})
    return {"a": {"set": a_set, "page": a_page}, "b": {"set": b_set, "page": b_page, "scale": page_b.get("scale")}, "fit": fit, "note": note, "drawn": drawn, "regions": boxes, "rows": rows,
            "cost_a": round(sum(r["cost_a"] or 0.0 for r in rows), 2), "cost_b": round(sum(r["cost_b"] or 0.0 for r in rows), 2), "currency": R.get("currency", "USD")}


def _scales(page_a: dict, page_b: dict, back: tuple, s: float) -> str:
    note = ""
    if page_a.get("scale"):
        want, have = float(page_a["scale"]) * s, page_b.get("scale")
        if not have:
            page_b["scale"], page_b["calibrated"] = want, "from the earlier issue"
        elif abs(float(have) / want - 1.0) > 0.01:
            if str(page_b.get("calibrated") or "").startswith("from the title block"):
                note = "The new sheet says 1:%g, but it is drawn at %.4g times the size of the earlier one, so 1:%.4g is used." % (float(have), 1.0 / s, want)
                page_b["scale"], page_b["calibrated"] = want, "from the earlier issue"
            else:
                note = "The new sheet is calibrated at 1:%.4g; lined up with the earlier one it should be 1:%.4g. Check its scale." % (float(have), want)
    if page_a.get("regions") and not page_b.get("regions"):
        page_b["regions"] = []
        for g in page_a["regions"]:
            x0, y0, x1, y1 = g["box"]
            c = G.apply(back, [[x0, y0], [x1, y0], [x1, y1], [x0, y1]])
            page_b["regions"].append({**g, "box": [round(float(v), 3) for v in (*c.min(axis=0), *c.max(axis=0))], "scale": g["scale"] * s})
    if page_a.get("scale_xy") and page_b.get("calibrated") == "from the earlier issue":
        xy = page_a["scale_xy"]
        page_b["scale_xy"] = {"x": xy["x"] * s, "y": xy["y"] * s, "base": page_b["scale"], "said": page_b["calibrated"]}
    return note


def _money(R: dict, it: dict) -> tuple:
    q = T.quantity(R, it)
    c = T.cost(q, it)
    mats = T.materials(R, it, q)
    return q, None if c["total"] is None else round(c["total"] + sum(x["total"] for x in mats), 2)


def _item(R: dict, W: dict, it: dict, lines, m: tuple, back: tuple, changed, only_a, ink_a, where: tuple, target: tuple) -> dict:
    kind = it["kind"]
    status, note = "same", ""
    pts = [list(p) for p in it["pts"]]
    holes = [[list(p) for p in hole] for hole in it.get("holes") or []]
    lit: list = []
    if kind == "count":
        pts, status, note, lit = _count(it, m, changed, only_a, ink_a, where)
    else:
        closed = kind == "area"
        rings = [pts] + holes
        hit, touched = 0, 0
        for ring in rings:
            at, near, inside = _band(changed.shape, ring, closed, EDGE, closed)
            if at is not None:
                hit += int((changed[at] & near).sum())
                touched += int((changed[at] & inside).sum())
        if hit >= LEAST_INK or touched >= 4 * LEAST_INK:
            moved = lost = 0
            if lines:
                got = [_refit(lines[0], lines[1], ring, closed) for ring in rings]
                moved, lost = sum(g[1] for g in got), sum(g[2] for g in got)
                if moved:
                    pts, holes = got[0][0], [g[0] for g in got[1:]]
            if moved:
                status, note = "moved", "%d of its lines moved; the measurement follows them" % moved
                if lost:
                    status, note = "check", note + ", %d were not found again" % lost
            elif lost:
                status, note = "check", "a line it was measured on is gone"
            elif hit >= LEAST_INK and not lines:
                status, note = "check", "the drawing changed along it"
            elif hit >= 6 * LEAST_INK:
                status, note = "check", "the drawing changed along it"
            elif touched >= 4 * LEAST_INK:
                status, note = "same", "something inside it changed"
    new = {**it, "set": target[0], "page": target[1], "pts": [[round(float(v), 3) for v in p] for p in G.apply(back, pts)] if pts else []}
    if holes:
        new["holes"] = [[[round(float(v), 3) for v in p] for p in G.apply(back, h)] for h in holes]
    qa, ca = _money(R, it)
    qb, cb = _money(W, new) if new["pts"] else ({"value": 0.0, "unit": qa["unit"]}, 0.0)
    row = {"id": it["id"], "name": it["name"], "kind": kind, "unit": qa["unit"], "a": qa["value"], "b": qb["value"], "cost_a": ca, "cost_b": cb, "status": status, "note": note, "pts": new["pts"], "a_pts": pts}
    if holes:
        row["holes"] = new["holes"]
    if lit:
        row["lit"] = lit
    if qa["value"] is not None and qb["value"] is not None:
        row["change"] = round(qb["value"] - qa["value"], 6)
        row["cost_change"] = None if ca is None or cb is None else round(cb - ca, 2)
    return row


def _count(it: dict, m: tuple, changed, only_a, ink_a, where: tuple) -> tuple:
    mm = 25.4 / DPI
    pa, a_page, pb, b_page = where
    sym = it.get("symbol") or {}
    pts = [np.array(p, float) for p in it["pts"]]
    if sym.get("box") and sym.get("page"):
        got = Y.again(pa, int(sym["page"]), sym["box"], pb, b_page, 1.0 / G.scale_of(m), bool(sym.get("any_rotation")), tuple(sym.get("scales") or (1.0,)))
        if got is not None:
            there = [G.apply(m, [f["at"]])[0] for f in got]
            wide = max(2.0, 0.4 * max(abs(sym["box"][2] - sym["box"][0]), abs(sym["box"][3] - sym["box"][1])))
            left = [p for p in pts if not any(np.hypot(*(p - q)) <= wide for q in there)]
            more = [q for q in there if not any(np.hypot(*(p - q)) <= wide for p in pts)]
            lit = [{"what": "removed", "at": [round(float(v), 2) for v in p]} for p in left] + [{"what": "added", "at": [round(float(v), 2) for v in q]} for q in more]
            if not left and not more:
                return [list(p) for p in pts], "same", "", []
            return [list(q) for q in there], "moved" if there else "gone", "%d gone, %d new, counted again on the new sheet" % (len(left), len(more)), lit
    keep, left = [], []
    r = int(ROUND / mm)
    for p in pts:
        x, y = int(p[0] / mm), int(p[1] / mm)
        cut = (slice(max(y - r, 0), y + r + 1), slice(max(x - r, 0), x + r + 1))
        have, lost = int(ink_a[cut].sum()), int(only_a[cut].sum())
        (left if have > 12 and lost > 0.5 * have else keep).append(p)
    if not left:
        return [list(p) for p in keep], "same", "", []
    lit = [{"what": "removed", "at": [round(float(v), 2) for v in p]} for p in left]
    return [list(p) for p in keep], "check" if keep else "gone", "%d marks have nothing under them now; new ones are not counted, because this count was not made from a symbol" % len(left), lit


def summary(rows: list) -> list:
    out: dict = {}
    for r in rows:
        g = out.setdefault((r["name"], r["unit"]), {"name": r["name"], "unit": r["unit"], "a": 0.0, "b": 0.0, "cost_a": 0.0, "cost_b": 0.0, "check": 0, "items": 0})
        for k in ("a", "b", "cost_a", "cost_b"):
            g[k] += r[k] or 0.0
        g["items"] += 1
        g["check"] += r["status"] in ("check", "gone")
    for g in out.values():
        for k in ("a", "b"):
            g[k] = round(g[k], 4)
        g["cost_a"], g["cost_b"] = round(g["cost_a"], 2), round(g["cost_b"], 2)
        g["change"], g["cost_change"] = round(g["b"] - g["a"], 4), round(g["cost_b"] - g["cost_a"], 2)
    return sorted(out.values(), key=lambda g: (-abs(g["cost_change"]), -abs(g["change"]), g["name"]))


def prepare(R: dict, a_set: str, b_set: str, rows: list | None, raw=None) -> tuple:
    if a_set == b_set:
        raise S.ReviewError("Pick two different sets: the earlier issue and the new one.")
    todo = (rows or [p for p in pairs(R, a_set, b_set)["pairs"] if p["items"]])[:P.MAX_PAGES]
    if not todo:
        raise S.ReviewError("No sheet of the earlier issue has measurements and a sheet with the same number in the new one.")
    return todo, [sheet(R, a_set, int(p["a_page"]), b_set, int(p["b_page"]), {**(raw or {}), **{k: p[k] for k in ("a_points", "b_points", "align") if k in p}}) for p in todo]


def carry(R: dict, a_set: str, b_set: str, todo: list, ready: list) -> dict:
    made, flagged, moved, dropped, seen = [], 0, 0, 0, []
    for p, got in zip(todo, ready):
        a_page, b_page = int(p["a_page"]), int(p["b_page"])
        old = S.page_of(R, a_set, a_page)
        if (old.get("superseded") or {}).get("set") in R["sets"]:
            raise S.ReviewError("Sheet %s was already carried over to %s." % (old.get("number") or old["label"], R["sets"][old["superseded"]["set"]]["name"]))
        page_b = S.page_of(R, b_set, b_page)
        _scales(old, page_b, G.invert(tuple(got["fit"]["matrix"])), G.scale_of(got["fit"]["matrix"]))
        by = {r["id"]: r for r in got["rows"]}
        for it in [x for x in R["items"] if x["id"] in by]:
            r = by[it["id"]]
            if r["status"] == "gone" or not r["pts"]:
                dropped += 1
                continue
            if len(R["items"]) >= S.MAX_ITEMS:
                raise S.ReviewError("A project holds at most %d takeoff items." % S.MAX_ITEMS)
            new = {**copy.deepcopy(it), "id": S.new_id(R, "T"), "set": b_set, "page": b_page, "pts": r["pts"], "from": it["id"], "when": S.now()}
            if r.get("holes"):
                new["holes"] = r["holes"]
            if r["status"] in ("check", "moved"):
                new["flag"], new["flag_note"] = r["status"], r["note"]
                flagged += r["status"] == "check"
                moved += r["status"] == "moved"
            if new.get("symbol"):
                s = new["symbol"]
                sp = G.apply(G.invert(tuple(got["fit"]["matrix"])), [s["box"][:2], s["box"][2:]]) if int(s["page"]) == a_page else None
                if sp is not None and any(math.dist(q, [(sp[0][0] + sp[1][0]) / 2, (sp[0][1] + sp[1][1]) / 2]) < 8.0 for q in new["pts"]):
                    new["symbol"] = {**s, "page": b_page, "box": [round(float(v), 3) for v in (*sp.min(axis=0), *sp.max(axis=0))]}
                else:
                    new.pop("symbol")
            R["items"].append(new)
            made.append(new["id"])
        old["superseded"] = {"set": b_set, "page": b_page}
        seen.append(b_page)
    return {"items": made, "sheets": len(seen), "check": flagged, "moved": moved, "gone": dropped}
