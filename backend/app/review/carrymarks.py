"""Markups and pins of an earlier issue taken over to the new one, turned and moved with the drawing."""

import copy

import numpy as np

from app.review import marks as M
from app.review import registration as G
from app.review import setcompare as C
from app.review import store as S

SKIP = ("id", "src", "look", "nm", "set", "page", "pts")


def fits(R: dict, a_set: str, b_set: str, by: str = "number") -> dict:
    """Lines up every pair of sheets that has something on it. Runs outside the lock of the drawing."""
    todo = {x["page"] for key in ("marks", "punch") for x in R[key] if x.get("set") == a_set}
    got = C.plan(R, a_set, b_set, by)
    rows = [p for p in got["pairs"] if p["a_page"] in todo]
    if not todo:
        raise S.ReviewError("The earlier set has no markups and no pins.")
    if not rows:
        raise S.ReviewError("No sheet with markups has a partner in the new set. Number the sheets of both sets, or pair them by order.")
    a, b = S.file_of(R, a_set), S.file_of(R, b_set)
    out = {}
    for p in rows:
        r = C.sheet(a, p["a_page"], b, p["b_page"])
        out[p["a_page"]] = {"page": p["b_page"], "matrix": list(r["fit"]["matrix"]), "ok": r["fit"]["ok"], "regions": [x["box"] for x in r["regions"]] + [x["box"] for k in ("changed", "added", "removed") for x in r["words"][k]]}
    return {"to": out, "left": sorted(todo - set(out))}


def carry(R: dict, a_set: str, b_set: str, got: dict, only_open: bool = False, pins: bool = True) -> dict:
    S.get_set(R, b_set)
    have = {(m["set"], m.get("from")) for m in R["marks"] if m.get("from")}
    made, near, seen, skipped = [], 0, 0, 0
    for m in [x for x in R["marks"] if x["set"] == a_set]:
        to = got["to"].get(m["page"])
        if to is None:
            skipped += 1
            continue
        if only_open and m.get("status", "Open") != "Open":
            continue
        if (b_set, m["id"]) in have:
            seen += 1
            continue
        if len(R["marks"]) >= S.MAX_MARKS:
            raise S.ReviewError("A project holds at most %d markups." % S.MAX_MARKS)
        back = G.invert(tuple(to["matrix"]))
        new = {k: copy.deepcopy(v) for k, v in m.items() if k not in SKIP}
        new.update(id=S.new_id(R, "K"), set=b_set, page=to["page"], nm=M.new_nm(), pts=_moved(back, m["pts"]))
        new["from"] = m["id"]
        if (m.get("link") or {}).get("set") == a_set:
            p = got["to"].get(m["link"]["page"])
            new["link"] = {"set": b_set, "page": p["page"] if p else to["page"]}
        if m["kind"] == "attachment" and m.get("src") and not m.get("file"):
            new["kind"] = "note"
        if _touched(m["pts"], to["regions"]):
            new["check"] = True
            near += 1
        if m["kind"] in M.MEASURED and m["kind"] != "count" and m.get("value") is not None:
            try:
                was = m.get("text") == M.reading(m)
                M.measure(S.page_of(R, b_set, to["page"]), new)
                if was:
                    new["text"] = M.reading(new)
            except S.ReviewError:
                new["check"] = True
        R["marks"].append(new)
        made.append(new["id"])
    moved = 0
    for p in R["punch"] if pins else ():
        to = got["to"].get(p.get("page")) if p.get("set") == a_set else None
        if to is None:
            continue
        p["set"], p["page"], p["changed"] = b_set, to["page"], S.now()
        if p.get("at"):
            p["at"] = _moved(G.invert(tuple(to["matrix"])), [p["at"]])[0]
        moved += 1
    return {"marks": made, "check": near, "pins": moved, "already": seen, "without_sheet": skipped, "sheets_without_partner": got["left"]}


def _moved(m, pts: list) -> list:
    return [[round(float(v), 3) for v in p] for p in G.apply(m, np.array([p[:2] for p in pts], float))]


def _touched(pts: list, boxes: list) -> bool:
    x0, y0, x1, y1 = min(p[0] for p in pts) - 2, min(p[1] for p in pts) - 2, max(p[0] for p in pts) + 2, max(p[1] for p in pts) + 2
    return any(b[0] < x1 and b[2] > x0 and b[1] < y1 and b[3] > y0 for b in boxes)
