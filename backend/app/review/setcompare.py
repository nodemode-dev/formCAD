"""Two issues of a set compared sheet by sheet: which sheets came, went and changed, and which words read otherwise."""

import threading
from collections import OrderedDict

import numpy as np

from app.review import pages as P
from app.review import registration as G
from app.review import revisions as RV
from app.review import sheettext as T
from app.review import store as S

DPI = 110.0
MOST_WORDS = 300
_lock = threading.Lock()
_done: "OrderedDict[tuple, dict]" = OrderedDict()


def plan(R: dict, a_set: str, b_set: str, by: str = "number") -> dict:
    """Which sheet stands against which. by is number or order."""
    if by not in ("number", "order"):
        raise S.ReviewError("Sheets are paired by number or by order.")
    if by == "number":
        got = RV.pairs(R, a_set, b_set)
        rows = [(r["a_page"], r["b_page"], r["by"]) for r in got["pairs"]]
        only_a, only_b = got["only_a"], got["only_b"]
    else:
        if a_set == b_set:
            raise S.ReviewError("Pick two different sets: the earlier issue and the new one.")
        a, b = ([p["n"] for p in S.get_set(R, s)["pages"]] for s in (a_set, b_set))
        rows = [(x, y, "order") for x, y in zip(a, b)]
        only_a, only_b = a[len(rows):], b[len(rows):]
    out = [{"a_page": x, "b_page": y, "by": how, "a": label(R, a_set, x), "b": label(R, b_set, y)} for x, y, how in rows]
    return {"a_set": a_set, "b_set": b_set, "by": by, "pairs": out, "only_a": [{"page": n, **label(R, a_set, n)} for n in only_a], "only_b": [{"page": n, **label(R, b_set, n)} for n in only_b]}


def label(R: dict, sid: str, n: int) -> dict:
    p = S.page_of(R, sid, n)
    return {"number": str(p.get("number") or p.get("label") or n), "title": str(p.get("title") or "")}


def words(was: list, now: list, m: tuple) -> dict:
    """Lines of text that were changed, added, removed or only moved. Places are on the first sheet."""
    def rows(src, fit) -> list:
        out = []
        for r in src:
            if r["source"] not in ("text", "drawn", "scan") or not any(c.isalnum() for c in r["text"]):
                continue
            b = r["box"]
            q = G.apply(fit, np.array([[b[0], b[1]], [b[2], b[1]], [b[2], b[3]], [b[0], b[3]]], float))
            out.append([" ".join(r["text"].split()), [round(float(v), 2) for v in (*q.min(axis=0), *q.max(axis=0))]])
        return out

    a, b = rows(was, G.IDENTITY), rows(now, m)

    def mid(q) -> tuple:
        return (q[0] + q[2]) / 2, (q[1] + q[3]) / 2

    places: dict = {}
    for i, (s, _q) in enumerate(b):
        places.setdefault(s, []).append(i)
    used, left, moved = set(), [], []
    for s, q in a:
        x, y = mid(q)
        near = [i for i in places.get(s, ()) if i not in used and abs(mid(b[i][1])[0] - x) < 3.0 and abs(mid(b[i][1])[1] - y) < 3.0]
        if near:
            used.add(near[0])
        else:
            left.append((s, q))
    rest, changed = [], []
    for s, q in left:
        hit = next((i for i, (t, r) in enumerate(b) if i not in used and t != s and _over(q, r) > 0.3), None)
        if hit is None:
            rest.append((s, q))
            continue
        used.add(hit)
        changed.append({"was": s, "now": b[hit][0], "box": b[hit][1]})
    gone = []
    for s, q in rest:
        hit = next((i for i in places.get(s, ()) if i not in used), None)
        if hit is None:
            gone.append({"text": s, "box": q})
        else:
            used.add(hit)
            moved.append({"text": s, "box": b[hit][1]})
    fresh = [{"text": s, "box": q} for i, (s, q) in enumerate(b) if i not in used]
    return {"changed": changed[:MOST_WORDS], "added": fresh[:MOST_WORDS], "removed": gone[:MOST_WORDS], "moved": moved[:MOST_WORDS], "counts": [len(changed), len(fresh), len(gone), len(moved)]}


def _over(p, q) -> float:
    w, h = min(p[2], q[2]) - max(p[0], q[0]), min(p[3], q[3]) - max(p[1], q[1])
    small = min((p[2] - p[0]) * (p[3] - p[1]), (q[2] - q[0]) * (q[3] - q[1]))
    return w * h / small if w > 0 and h > 0 and small > 0 else 0.0


def sheet(path_a: str, a: int, path_b: str, b: int, align: str = "auto") -> dict:
    """One pair of sheets: what kind of change it has, the places in the picture and the words."""
    key = (path_a, P._mtime(path_a), a, path_b, P._mtime(path_b), b, align)
    with _lock:
        if key in _done:
            _done.move_to_end(key)
            return _done[key]
    fit = {"matrix": list(G.IDENTITY), "scale": 1.0, "angle": 0.0, "how": "as drawn", "ok": True} if align == "none" else G.align(path_a, a, path_b, b)
    m = tuple(fit["matrix"])
    _img, regions = P.compare(path_a, a, path_b, b, DPI, None if m == tuple(G.IDENTITY) else m)
    told = words(T.live(path_a, a), T.live(path_b, b), m)
    if not T.partly(path_a, a) and not T.partly(path_b, b):
        told = words(T.lines(path_a, a, False), T.lines(path_b, b, False), m)
    text = sum(told["counts"][:3])
    out = {"what": "changed" if regions or text else "same", "places": len(regions), "regions": [{"what": r["what"], "box": r["box"]} for r in regions[:60]], "words": told, "fit": fit, "poor": not fit["ok"]}
    with _lock:
        _done[key] = out
        while len(_done) > 3000:
            _done.popitem(last=False)
    return out


HEAD = ("Sheet", "Title", "New sheet", "Change", "Places", "Words changed", "Words added", "Words removed")


def table(plan_: dict, rows: list) -> list:
    """The report as rows: one line for every sheet, then one for every word."""
    by = {(r["a_page"], r["b_page"]): r for r in rows}
    out = [list(HEAD)]
    detail = [[], ["Sheet", "What", "Was", "Now"]]
    for p in plan_["pairs"]:
        r = by.get((p["a_page"], p["b_page"]))
        if r is None:
            out.append([p["a"]["number"], p["a"]["title"], p["b"]["number"], "not compared", "", "", "", ""])
            continue
        w = r["words"]
        out.append([p["a"]["number"], p["b"]["title"] or p["a"]["title"], p["b"]["number"], r["what"], r["places"], *w["counts"][:3]])
        detail += [[p["b"]["number"], "changed", x["was"], x["now"]] for x in w["changed"]] + [[p["b"]["number"], "added", "", x["text"]] for x in w["added"]] + [[p["b"]["number"], "removed", x["text"], ""] for x in w["removed"]]
    out += [[x["number"], x["title"], "", "only in the first set", "", "", "", ""] for x in plan_["only_a"]] + [["", x["title"], x["number"], "only in the second set", "", "", "", ""] for x in plan_["only_b"]]
    return out + (detail if len(detail) > 2 else [])


def report(plan_: dict, rows: list, names: tuple, path: str) -> dict:
    from app.review import marks as M

    if path.lower().endswith(".pdf"):
        return _pdf(plan_, rows, names, path)
    got = table(plan_, rows)
    S.write_rows(path, M.plain(got) if path.lower().endswith(".csv") else got, "Comparison")
    return {"path": path, "sheets": len(plan_["pairs"])}


def _pdf(plan_: dict, rows: list, names: tuple, path: str) -> dict:
    from app.review.report import Report

    title = "%s against %s" % (names[1], names[0])
    rep = Report(title)
    rep.text(title, 16, bold=True)
    n = sum(1 for r in rows if r["what"] == "changed")
    rep.text("%d sheets compared, %d changed, %d only in the first set, %d only in the second" % (len(rows), n, len(plan_["only_a"]), len(plan_["only_b"])), 10, grey=True)
    rep.rule()
    widths = [60, 170, 60, 90, 45, 45, 45]
    rep.row(["Sheet", "Title", "New sheet", "Change", "Places", "Added", "Gone"], widths, bold=True)
    got = table({**plan_}, rows)
    k = 1
    while k < len(got) and got[k]:
        r = got[k]
        rep.row([str(v) for v in (r[0], r[1], r[2], r[3], r[4], r[6], r[7])], widths)
        k += 1
    if k + 1 < len(got):
        rep.rule()
        for r in got[k + 2:]:
            rep.para("%s \u00b7 %s: %s" % (r[0], r[1], "%s -> %s" % (r[2], r[3]) if r[2] and r[3] else r[2] or r[3]), 9)
    return {"path": path, "sheets": len(plan_["pairs"]), "pages": rep.save(path)}
