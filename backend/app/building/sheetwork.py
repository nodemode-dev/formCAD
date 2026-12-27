"""What makes a sheet readable: numbers that no line runs through, letters that a PDF can be searched for, and the revisions
of a sheet with their clouds."""

import copy
import math
import re
from datetime import datetime

import numpy as np

from app.building import model as M
from app.core.eastern import EASTERN
from app.doc.entities import LwPolyline

BROKEN = {"A-GRID", "A-SECT-MARK", "A-LEVL", "A-DIMS", "A-OVHD", "A-CLNG", "A-CALL-MARK"}
TICK = 3.5
WIDE = 0.8
FACES = ("arial.ttf", "helvetica", "LiberationSans-Regular.ttf", "DejaVuSans.ttf", "NotoSans-Regular.ttf", "segoeui.ttf")
MAX_REVISIONS = 60
MAX_CLOUDS = 200


def _boxes(prims: list, s: float) -> list:
    out = []
    for i, p in enumerate(prims):
        if p["k"] != "t" or p.get("paper") or not str(p["s"]).strip():
            continue
        h = float(p.get("h", 2.5)) * s
        w = len(str(p["s"])) * WIDE * h
        a = math.radians(float(p.get("rot", 0.0)))
        u, v = np.array([math.cos(a), math.sin(a)]), np.array([-math.sin(a), math.cos(a)])
        al = p.get("al", "bl")
        c = np.asarray(p["p"][:2], float) + u * w * {"l": 0.5, "c": 0.0, "r": -0.5}[al[1]] + v * h * {"b": 0.5, "m": 0.0, "t": -0.5}[al[0]]
        pad = (1.0 if p["L"] == "A-AREA-IDEN" else 0.4) * s
        out.append([i, c, u, v, w / 2.0 + pad, h / 2.0 + pad])
    return out


def _inside(a: np.ndarray, b: np.ndarray, box: list) -> tuple:
    _i, c, u, v, hw, hh = box
    t0, t1 = np.zeros(len(a)), np.ones(len(a))
    for axis, half in ((u, hw), (v, hh)):
        p, q = (a - c) @ axis, (b - c) @ axis
        d = q - p
        flat = np.abs(d) < 1e-9
        with np.errstate(divide="ignore", invalid="ignore"):
            k0, k1 = (-half - p) / d, (half - p) / d
        lo, hi = np.minimum(k0, k1), np.maximum(k0, k1)
        off = flat & (np.abs(p) >= half)
        lo, hi = np.where(flat, np.where(off, 2.0, 0.0), lo), np.where(flat, np.where(off, -1.0, 1.0), hi)
        t0, t1 = np.maximum(t0, lo), np.minimum(t1, hi)
    return t0, t1


def clear_numbers(prims: list, s: float) -> list:
    """The drawing with its thin lines open where a number or a name stands. Numbers of dimensions that would stand on each
    other or on a tick move up by a row first."""
    boxes = _boxes(prims, s)
    if not boxes:
        return prims
    out = list(prims)
    where, starts, ends = [], [], []
    for i, p in enumerate(prims):
        if p["k"] == "pl" and p["L"] in BROKEN:
            for j in range(len(p["pts"]) - 1):
                where.append((i, j))
                starts.append(p["pts"][j][:2])
                ends.append(p["pts"][j + 1][:2])
    if not where:
        return prims
    a, b = np.asarray(starts, float), np.asarray(ends, float)
    length = np.hypot(*(b - a).T)
    dims = np.array([prims[i]["L"] == "A-DIMS" for i, _ in where])
    ticks = np.nonzero(dims & (length < TICK * s))[0]
    stood: list = []
    for box in boxes:
        p = prims[box[0]]
        if p["L"] != "A-DIMS" or p.get("al") != "bc":
            continue
        first = box[1].copy()
        for _ in range(5):
            near = [o for o in stood if abs(float(o[2] @ box[2])) > 0.999 and abs(float((o[1] - box[1]) @ box[2])) < o[4] + box[4] - 0.6 * s and abs(float((o[1] - box[1]) @ box[3])) < o[5] + box[5] - 0.6 * s]
            hit = False
            if len(ticks):
                t0, t1 = _inside(a[ticks], b[ticks], [0, box[1], box[2], box[3], box[4] - 0.4 * s, box[5] - 0.4 * s])
                hit = bool((t1 - t0 > 1e-6).any())
            if not near and not hit:
                break
            box[1] = box[1] + box[3] * 2.0 * box[5] * (0.6 if hit and not near else 1.0)
        stood.append(box)
        moved = box[1] - first
        if moved.any():
            out[box[0]] = {**p, "p": [float(p["p"][0] + moved[0]), float(p["p"][1] + moved[1])]}
    cuts: dict = {}
    low, high = np.minimum(a, b), np.maximum(a, b)
    long = length >= TICK * s
    for box in boxes:
        r = np.abs(box[2]) * box[4] + np.abs(box[3]) * box[5]
        near = np.nonzero(long & (low <= box[1] + r).all(1) & (high >= box[1] - r).all(1))[0]
        if not len(near):
            continue
        t0, t1 = _inside(a[near], b[near], box)
        for n, k0, k1 in zip(near, t0, t1):
            if k1 - k0 > 1e-6:
                cuts.setdefault(where[n][0], {}).setdefault(where[n][1], []).append((float(k0), float(k1)))
    if not cuts:
        return out
    res = []
    for i, p in enumerate(out):
        res += _opened(p, cuts[i], 0.5 * s) if i in cuts else [p]
    return res


def _opened(p: dict, cuts: dict, least: float) -> list:
    runs, run = [], [list(p["pts"][0])]
    for j in range(len(p["pts"]) - 1):
        a, b = p["pts"][j], p["pts"][j + 1]
        at = lambda k: [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k]  # noqa: B023, E731
        for k0, k1 in sorted(cuts.get(j, [])):
            if k0 > 0.0 and run:
                run.append(at(k0))
            if len(run) > 1:
                runs.append(run)
            run = [at(k1)]
        run.append(list(b))
    if len(run) > 1:
        runs.append(run)
    keep = [r for r in runs if sum(math.dist(x, y) for x, y in zip(r, r[1:])) >= least]
    return [{**p, "pts": r, **({"arrow": False} if p.get("arrow") and r is not keep[-1] else {})} for r in keep]


def lettering(d, fmt: str) -> None:
    """Sheets are lettered in an outline font, so that a PDF keeps the words as words. Without one on this computer the
    drawn letters stay."""
    from app.text import fonts

    name = "arial.ttf" if fmt in ("dxf", "dwg") else next((n for n in FACES if fonts.registry.by_stem(n) is not None), "")
    if name:
        rec = copy.deepcopy(d.tables["textstyles"].get("Standard"))
        rec["font"] = name
        d.tables["textstyles"].put(rec)


def _day() -> str:
    return datetime.now(EASTERN).strftime("%Y-%m-%d")


def _next(codes: list) -> str:
    used = {str(c).upper() for c in codes}
    if codes and all(str(c).isdigit() for c in codes):
        return str(max(int(c) for c in codes) + 1)
    return next((c for c in [chr(65 + i) for i in range(26)] + ["A%s" % chr(65 + i) for i in range(26)] if c not in used), str(len(codes) + 1))


def revise(sheet: dict, raw) -> dict:
    """Adds a revision to the sheet, or changes the one with the same letter."""
    from app.building.sheets import SheetError

    if not isinstance(raw, dict):
        raise SheetError("A revision is {code, date, text, by}.")
    unknown = sorted(set(raw) - {"code", "date", "text", "by"})
    if unknown:
        raise SheetError("A revision has code, date, text and by, not %s." % ", ".join(unknown))
    rows = sheet.setdefault("revisions", [])
    code = str(raw.get("code") or "").strip()[:6] or _next([r["code"] for r in rows])
    old = next((r for r in rows if r["code"] == code), None)
    date = str(raw.get("date") or (old or {}).get("date") or _day()).strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        raise SheetError("The date of a revision is year-month-day, 2027-01-31.")
    rec = {"code": code, "date": date, "text": str(raw.get("text") if raw.get("text") is not None else (old or {}).get("text", ""))[:200], "by": str(raw.get("by") if raw.get("by") is not None else (old or {}).get("by", ""))[:20]}
    if old is not None:
        old.update(rec)
        return old
    if len(rows) >= MAX_REVISIONS:
        raise SheetError("A sheet keeps at most %d revisions." % MAX_REVISIONS)
    rows.append(rec)
    return rec


def unrevise(sheet: dict, code: str) -> None:
    from app.building.sheets import SheetError

    left = [r for r in sheet.get("revisions") or [] if r["code"] != code]
    if len(left) == len(sheet.get("revisions") or []):
        raise SheetError("Sheet %s has no revision %s." % (sheet["number"], code))
    sheet["revisions"] = left
    sheet["clouds"] = [c for c in sheet.get("clouds") or [] if c["rev"] != code]


def _box(v) -> list:
    from app.building.sheets import SheetError

    if not isinstance(v, (list, tuple)) or len(v) != 4:
        raise SheetError("A revision cloud goes round box [x0, y0, x1, y1].")
    q = [M.num(x, "box") for x in v]
    q = [min(q[0], q[2]), min(q[1], q[3]), max(q[0], q[2]), max(q[1], q[3])]
    if q[2] - q[0] < 1e-6 or q[3] - q[1] < 1e-6:
        raise SheetError("A revision cloud needs a width and a height.")
    return q


def cloud(S: dict, sheet: dict, raw) -> dict:
    """Draws a cloud on the sheet, or moves the one with the given id. In a view the box is in the view's own millimetres and
    goes along with the view; without a view it is in millimetres of the paper."""
    from app.building import sheets as SH

    if not isinstance(raw, dict):
        raise SH.SheetError("A cloud is {box, view, rev, text}.")
    rows = sheet.setdefault("clouds", [])
    old = next((c for c in rows if c["id"] == raw.get("id")), None) if raw.get("id") else None
    if raw.get("id") and old is None:
        raise SH.SheetError("No cloud %s on sheet %s." % (raw["id"], sheet["number"]))
    view = raw.get("view") if "view" in raw else (old or {}).get("view", "")
    if view and not any(p["view"] == view for p in sheet["views"]):
        raise SH.SheetError("View %s is not on sheet %s." % (view, sheet["number"]))
    revs = sheet.setdefault("revisions", [])
    code = str(raw.get("rev") or (old or {}).get("rev") or (revs[-1]["code"] if revs else ""))
    box = _box(raw["box"] if raw.get("box") is not None else (old or {}).get("box"))
    if not code or not any(r["code"] == code for r in revs):
        code = revise(sheet, {**({"code": code} if code else {}), "text": raw.get("text") or ""})["code"]
    rec = {"id": (old or {}).get("id") or SH._new_id(S, "C"), "view": str(view or ""), "box": box, "rev": code}
    if old is not None:
        old.clear()
        old.update(rec)
        return old
    if len(rows) >= MAX_CLOUDS:
        raise SH.SheetError("A sheet holds at most %d clouds." % MAX_CLOUDS)
    rows.append(rec)
    return rec


def uncloud(sheet: dict, cid: str) -> None:
    from app.building.sheets import SheetError

    left = [c for c in sheet.get("clouds") or [] if c["id"] != cid]
    if len(left) == len(sheet.get("clouds") or []):
        raise SheetError("No cloud %s on sheet %s." % (cid, sheet["number"]))
    sheet["clouds"] = left


def on_paper(c: dict, rows: list) -> list | None:
    """The box of a cloud in millimetres of the paper."""
    if not c.get("view"):
        return c["box"]
    r = next((r for r in rows if r["view"]["id"] == c["view"]), None)
    if r is None:
        return None
    s = 1.0 if r["tables"] else float(r["view"]["scale"])
    o, b = r["origin"], r["base"]
    x0, y0, x1, y1 = c["box"]
    return [(x0 - o[0]) / s + b[0], (y0 - o[1]) / s + b[1], (x1 - o[0]) / s + b[0], (y1 - o[1]) / s + b[1]]


def draw_clouds(pen, sheet: dict, rows: list, text) -> None:
    for c in sheet.get("clouds") or []:
        q = on_paper(c, rows)
        if q is None:
            continue
        x0, y0, x1, y1 = q
        ring = []
        for a, b in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))):
            n = max(1, round(math.dist(a, b) / 7.0))
            ring += [{"p": [a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n], "bulge": 0.5} for k in range(n)]
        pen.add(LwPolyline(vertices=ring, closed=True), {"L": "A-ANNO-REVC"})
        delta(pen, [x1 + 3.5, y1 + 3.0], c["rev"], text)


def delta(pen, at: list, code: str, text) -> None:
    x, y = at
    pen.add(LwPolyline(vertices=[{"p": p, "bulge": 0.0} for p in ([x - 3.6, y - 2.1], [x + 3.6, y - 2.1], [x, y + 4.2])], closed=True), {"L": "A-ANNO-REVC"})
    text(pen, [x, y - 0.2], code, 2.5 if len(code) < 2 else 1.8, "mc", "A-ANNO-REVC")


def table(pen, sheet: dict, x0: float, x1: float, y: float, top: float, text, line) -> float:
    """The revision table above the title block, the newest on top. Returns its height."""
    rows = list(sheet.get("revisions") or [])
    if not rows:
        return 0.0
    cols = (0.0, 10.0, 29.0, x1 - x0 - 12.0)
    per = max(8, int((cols[3] - cols[2] - 3.0) / (2.0 * 0.68)))
    y0 = y
    for i, cell in enumerate(("Rev", "Date", "Revision", "By")):
        text(pen, [x0 + cols[i] + 1.5, y + 3.0], cell, 1.8, "ml", "A-ANNO-TTLB")
    y += 6.0
    line(pen, [x0, y], [x1, y], "A-ANNO-TTLB")
    for r in rows[::-1]:
        words = _wrap(r["text"], per) or [""]
        rh = max(6.0, 3.2 * len(words) + 2.8)
        if y + rh > top:
            break
        text(pen, [x0 + cols[0] + 1.5, y + rh / 2.0], r["code"], 2.0, "ml", "A-ANNO-TTLB")
        text(pen, [x0 + cols[1] + 1.5, y + rh / 2.0], r["date"], 2.0, "ml", "A-ANNO-TTLB")
        text(pen, [x0 + cols[3] + 1.5, y + rh / 2.0], r["by"], 2.0, "ml", "A-ANNO-TTLB")
        for j, w in enumerate(words):
            text(pen, [x0 + cols[2] + 1.5, y + rh / 2.0 + (len(words) - 1) * 1.6 - j * 3.2], w, 2.0, "ml", "A-ANNO-TTLB")
        y += rh
        line(pen, [x0, y], [x1, y], "A-ANNO-TTLB")
    for c in cols[1:]:
        line(pen, [x0 + c, y0], [x0 + c, y], "A-ANNO-TTLB")
    return y - y0


def _wrap(s: str, per: int) -> list:
    out, line = [], ""
    for w in s.split():
        while len(w) > per:
            if line:
                out.append(line)
                line = ""
            out.append(w[:per])
            w = w[per:]
        if line and len(line) + 1 + len(w) > per:
            out.append(line)
            line = w
        else:
            line = (line + " " + w).strip()
    return out + ([line] if line else [])
