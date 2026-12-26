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
FINE = 200.0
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
    used, left, moved, same = set(), [], [], []
    for s, q in a:
        x, y = mid(q)
        near = [i for i in places.get(s, ()) if i not in used and abs(mid(b[i][1])[0] - x) < 3.0 and abs(mid(b[i][1])[1] - y) < 3.0]
        if near:
            used.add(near[0])
            same.append(q)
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
    return {"changed": changed[:MOST_WORDS], "added": fresh[:MOST_WORDS], "removed": gone[:MOST_WORDS], "moved": moved[:MOST_WORDS], "counts": [len(changed), len(fresh), len(gone), len(moved)], "same": same}


def without(regions: list, told: dict) -> list:
    """On a scan heavy lettering runs a little. Where both sheets read the same, that is no change."""
    same = told.pop("same", [])
    if not told.get("note"):
        return regions
    return [r for r in regions if not any(b[0] - 4 < r["box"][0] and b[1] - 4 < r["box"][1] and r["box"][2] < b[2] + 4 and r["box"][3] < b[3] + 4 for b in same)]


def _over(p, q) -> float:
    w, h = min(p[2], q[2]) - max(p[0], q[0]), min(p[3], q[3]) - max(p[1], q[1])
    small = min((p[2] - p[0]) * (p[3] - p[1]), (q[2] - q[0]) * (q[3] - q[1]))
    return w * h / small if w > 0 and h > 0 and small > 0 else 0.0


def _apart(a: np.ndarray, b: np.ndarray, box: list) -> float:
    """How much the pictures of one line of lettering differ where they differ most, about one letter wide: 0 is the same."""
    from scipy import ndimage

    px = FINE / 25.4
    tall = min(box[2] - box[0], box[3] - box[1]) * px
    r = max(2, round(0.12 * tall))
    pad = r + 2
    y0, y1, x0, x1 = int(box[1] * px) - 1, int(box[3] * px) + 2, int(box[0] * px) - 1, int(box[2] * px) + 2
    if y0 < pad or x0 < pad or y1 + pad > a.shape[0] or x1 + pad > a.shape[1]:
        return 1.0
    p, q = (ndimage.gaussian_filter(v[y0 - pad:y1 + pad, x0 - pad:x1 + pad].astype(np.float32), 0.05 * tall) for v in (a, b))
    if box[3] - box[1] > box[2] - box[0]:
        p, q = p.T, q.T
    p = p[pad:-pad, pad:-pad]
    wide = np.ones(max(3, int(0.8 * tall)))

    def along(v: np.ndarray) -> np.ndarray:
        return np.convolve(v.sum(axis=0), wide, "valid")

    best = None
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            c = q[pad + dy:pad + dy + p.shape[0], pad + dx:pad + dx + p.shape[1]]
            ink = along(p * p) + along(c * c)
            off = along((p - c) ** 2) / np.maximum(ink, max(float(np.median(ink)), 1e-6))
            best = off if best is None else np.minimum(best, off)
    return float(best.max())


def said(path_a: str, a: int, path_b: str, b: int, m: tuple) -> dict:
    """The words of two sheets. Lettering of a scan is read first, and what is not sure is never called a change."""
    scans = P._scanned(path_a, a), P._scanned(path_b, b)
    if not any(scans):
        told = words(T.live(path_a, a), T.live(path_b, b), m)
        if not T.partly(path_a, a) and not T.partly(path_b, b):
            told = words(T.lines(path_a, a, False), T.lines(path_b, b, False), m)
        return told
    rows = T.lines(path_a, a), T.lines(path_b, b)
    if not any(r["source"] != "likely" for r in rows[0]) or not any(r["source"] != "likely" for r in rows[1]):
        return {"changed": [], "added": [], "removed": [], "moved": [], "unsure": [], "counts": [0, 0, 0, 0], "note": NOT_READ}
    told = words(*([{**r, "source": "scan"} if r["source"] == "likely" else r for r in x] for x in rows), m)
    inks = P.inks(path_a, a, path_b, b, DPI, None if m == tuple(G.IDENTITY) else m)
    unsure = []
    doubt = [{" ".join(r["text"].split()) for r in x if r["source"] == "likely"} for x in rows]

    def ink(k: int, box: list) -> float:
        px = DPI / 25.4
        cut = inks[k][max(0, int(box[1] * px)):int(box[3] * px) + 1, max(0, int(box[0] * px)):int(box[2] * px) + 1]
        return float(cut.mean()) if cut.size else 0.0

    changed = []
    for r in told["changed"]:
        if _reads(r["was"]) == _reads(r["now"]):
            continue
        (unsure if r["was"] in doubt[0] or r["now"] in doubt[1] else changed).append(r)
    if changed:
        fine = P.inks(path_a, a, path_b, b, FINE, None if m == tuple(G.IDENTITY) else m)
        for r in list(changed):
            old = next((x["box"] for x in rows[0] if " ".join(x["text"].split()) == r["was"] and _over(x["box"], r["box"]) > 0.3), r["box"])
            both = [min(old[0], r["box"][0]), min(old[1], r["box"][1]), max(old[2], r["box"][2]), max(old[3], r["box"][3])]
            if _apart(*fine, both) < (0.145 if _really(r["was"], r["now"]) else 0.22):
                changed.remove(r)
                unsure.append(r)
    kept: dict = {"removed": [], "added": []}
    for what, k in (("removed", 1), ("added", 0)):
        for r in told[what]:
            if ink(k, r["box"]) < 0.3 * ink(1 - k, r["box"]):
                kept[what].append(r)
            else:
                unsure.append({"was": r["text"] if what == "removed" else "", "now": r["text"] if what == "added" else "", "box": r["box"]})
    told.update(changed=changed, **kept, unsure=unsure[:MOST_WORDS], note=READ)
    told["counts"] = [len(changed), len(kept["added"]), len(kept["removed"]), len(told["moved"])]
    return told


READ = "One of the sheets is a scan. Its lettering was read from the picture, and lines that moved by less than half a millimetre are not looked for."
NOT_READ = "One of the sheets is a scan whose lettering cannot be read here, so the words were not compared. Only the pictures were."


ALIKE = frozenset(("1t", "1f", "1j", "0d", "0q", "0c", "5s", "8b", "2z", "6g", "6b", "9g", "4a", "7t"))


def _reads(s: str) -> str:
    return T._fold("".join(s.split())).replace(",", ".")


def _really(was: str, now: str) -> bool:
    """A misread letter looks like a small change of a long word; another digit or another word does not."""
    import difflib

    a, b = _reads(was), _reads(now)
    if len(a) == len(b) and all(x == y or x + y in ALIKE or y + x in ALIKE for x, y in zip(a, b)):
        return False
    if [w for w in was.split() if any(c.isdigit() for c in w)] != [w for w in now.split() if any(c.isdigit() for c in w)]:
        return True
    return difflib.SequenceMatcher(None, _reads(was), _reads(now)).ratio() < 0.75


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
    told = said(path_a, a, path_b, b, m)
    regions = without(regions, told)
    text = sum(told["counts"][:3])
    out = {"what": "changed" if regions or text else "same", "places": len(regions), "regions": [{"what": r["what"], "box": r["box"]} for r in regions[:60]], "words": told, "fit": fit, "poor": not fit["ok"], **({"note": told["note"]} if told.get("note") else {})}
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
        detail += [[p["b"]["number"], "changed", x["was"], x["now"]] for x in w["changed"]] + [[p["b"]["number"], "added", "", x["text"]] for x in w["added"]] + [[p["b"]["number"], "removed", x["text"], ""] for x in w["removed"]] + [[p["b"]["number"], "not sure", x["was"], x["now"]] for x in w.get("unsure") or []] + ([[p["b"]["number"], "note", w["note"], ""]] if w.get("note") else [])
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
