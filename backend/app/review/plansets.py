import ast
import math
import operator
import os

from app.core import pdfwork, reach
from app.review import marks as M
from app.review import pages as P
from app.review import sheettext as T
from app.review import shown
from app.review import store as S


INDEXED = ("number", "label", "title", "text", "scale_hint", "scale", "calibrated")


def take_index(R: dict, sid: str, sheets: dict) -> None:
    """Puts what index_set found, worked out outside the drawing's lock, on the sheets of the project."""
    for pg in S.get_set(R, sid)["pages"]:
        pg.update({k: v for k, v in sheets.get(pg["n"], {}).items() if k not in ("scale", "calibrated") or not pg.get("scale")})


def index_set(R: dict, sid: str) -> dict:
    st = S.get_set(R, sid)
    path = S.file_of(R, sid)
    labels, toc = {}, {}
    if P.kind_of(path) == "pdf":
        labels, toc, _tree = P.apart("app.review.pdfread:names", path)
        T.read_ahead(path, [pg["n"] for pg in st["pages"]])
    out, each = [], _each(toc, st["pages"])
    for pg in st["pages"]:
        n = pg["n"]
        number = labels.get(n) or ""
        read, title = "", ""
        plain = not any(c.isdigit() for c in number) or number.isdigit()
        if toc.get(n) in (number, "Model"):
            toc.pop(n)
        if plain or not each or not toc.get(n):
            read, title = T.number_of(path, n, pg["w"], pg["h"])
        if plain and read:
            number = read
        pg["number"] = number or pg.get("label") or str(n)
        if number:
            pg["label"] = number
        pg["title"] = (toc.get(n) or title if each else title or toc.get(n)) or pg.get("title") or ""
        pg["text"] = "text" if T.partly(path, n) else T.nature(path, n)
        if not pg.get("scale"):
            hint = P._scale_hint("\n".join(r["text"] for r in T.quick(path, n)))
            if hint:
                pg["scale_hint"], pg["scale"], pg["calibrated"] = hint, float(hint), "from the title block (1:%d)" % hint
        out.append({"page": n, "number": pg["number"], "title": pg["title"], "text": pg["text"]})
    return {"set": sid, "sheets": out, "scans": sum(1 for p in out if p["text"] == "scan"), "unread": sum(1 for p in out if p["text"] == "lines")}


def _each(toc: dict, pages: list) -> bool:
    """Whether the bookmarks name single sheets. A few of them only name the parts of a set, such as Plans or Details."""
    return len(toc) >= 0.6 * len(pages)


def name_pages(path: str, info: dict) -> None:
    """Numbers and titles that can be had at once when a set is added: from page labels, bookmarks and the text of the title block. Lettering drawn as lines waits until it is asked for."""
    if info["kind"] != "pdf":
        return
    try:
        labels, toc, _tree = P.apart("app.review.pdfread:names", path)
        T.read_ahead(path, [pg["n"] for pg in info["pages"]])
        for pg in info["pages"]:
            n = pg["n"]
            read, title = T.number_at_once(path, n, pg["w"], pg["h"])
            number = labels.get(n) or ""
            if not any(c.isdigit() for c in number) or number.isdigit():
                number = read
            if number:
                pg["number"] = pg["label"] = number
                mark = toc.get(n) if toc.get(n) not in (number, "Model") else ""
                pg["title"] = (mark or title if _each(toc, info["pages"]) else title or mark) or ""
        same: dict = {}
        for pg in info["pages"]:
            same.setdefault(pg["label"], []).append(pg)
        for rows in same.values():
            for pg in rows if len(rows) > 1 else ():
                if not pg.get("number"):
                    pg["label"] = labels.get(pg["n"]) or "Page %d" % pg["n"]
    except (P.PageError, pdfwork.PdfError):
        return


SLOW_PAGES = 12


def partly(R: dict, sets: list | None = None) -> int:
    return sum(1 for st in R["sets"].values() if (not sets or st["id"] in sets) and S.here(st) and st["kind"] == "pdf" for pg in st["pages"] if T.partly(st["path"], pg["n"]))


def search(R: dict, query: str, sets: list | None = None) -> list:
    q = (query or "").strip().lower()
    if len(q) < 2:
        raise S.ReviewError("Search for at least two characters.")
    hits = []
    for st in R["sets"].values():
        if sets and st["id"] not in sets or not S.here(st):
            continue
        T.read_ahead(st["path"], [pg["n"] for pg in st["pages"]])
        quick = sum(1 for pg in st["pages"] if T.partly(st["path"], pg["n"])) > SLOW_PAGES
        for pg in st["pages"]:
            if len(hits) >= 500:
                return hits
            for f in T.find(st["path"], pg["n"], q, 500 - len(hits), quick):
                hits.append({"set": st["id"], "page": pg["n"], "sheet": pg.get("number") or pg.get("label") or str(pg["n"]), **f})
    return hits


def unread(R: dict, sets: list | None = None) -> int:
    return sum(1 for st in R["sets"].values() if (not sets or st["id"] in sets) and S.here(st) and st["kind"] == "pdf" for pg in st["pages"] if not T.partly(st["path"], pg["n"]) and T.unread(st["path"], pg["n"]))


def add_binder(R: dict, name: str, sets: list) -> dict:
    for sid in sets:
        S.get_set(R, sid)
    b = {"id": S.new_id(R, "BN"), "name": str(name or "Plan set")[:80], "sets": list(sets)}
    R.setdefault("binders", []).append(b)
    return b


def calibrate_region(R: dict, sid: str, n: int, box: list, raw: dict) -> dict:
    pg = S.page_of(R, sid, n)
    b = S._pts(box, 2)[:2]
    x0, x1 = sorted((b[0][0], b[1][0]))
    y0, y1 = sorted((b[0][1], b[1][1]))
    if x1 - x0 < 5 or y1 - y0 < 5:
        raise S.ReviewError("A scale region is at least 5 mm across.")
    if raw.get("scale") is not None:
        s = S.ratio(raw["scale"])
    else:
        a, c = S._pts(raw.get("points"), 2)[:2]
        d = math.dist(a, c)
        real = float(raw.get("distance") or 0.0)
        if d < 1.0 or real <= 0:
            raise S.ReviewError("Pick two points in the region and give the real distance in mm.")
        s = real / d
    if not 0.001 <= s <= 1e6:
        raise S.ReviewError("A scale is a number such as 50 for 1:50.")
    reg = {"box": [x0, y0, x1, y1], "scale": s, "name": str(raw.get("name") or "")[:40]}
    pg.setdefault("regions", []).append(reg)
    return reg


def verify_scale(R: dict, sid: str, n: int, points: list, distance: float) -> dict:
    from app.review import takeoff

    pg = S.page_of(R, sid, n)
    a, b = S._pts(points, 2)[:2]
    x, y, odd = takeoff.scales(pg, [a, b])
    if not x:
        raise S.ReviewError("Calibrate the sheet first.")
    if odd:
        raise S.ReviewError(M.CROSSES)
    measured = M.length([a, b], x, y)
    err = (measured - float(distance)) / max(float(distance), 1e-9) * 100.0
    return {"measured_mm": round(measured, 1), "expected_mm": float(distance), "error_percent": round(err, 2), "ok": abs(err) <= 1.0}


def scale_at(pg: dict, pts: list):
    for reg in pg.get("regions") or []:
        x0, y0, x1, y1 = reg["box"]
        if all(x0 <= p[0] <= x1 and y0 <= p[1] <= y1 for p in pts):
            return reg["scale"]
    return pg.get("scale")


OPS ={ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow, ast.USub: operator.neg, ast.UAdd: operator.pos}
FUNCS = {"ceil": math.ceil, "floor": math.floor, "round": round, "sqrt": math.sqrt, "max": max, "min": min}
CMPS = {ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge, ast.Eq: operator.eq, ast.NotEq: operator.ne}


def formula(expr: str, names: dict) -> float:
    try:
        tree = ast.parse(str(expr), mode="eval")
    except SyntaxError:
        raise S.ReviewError("The formula %s cannot be read." % expr)

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return float(n.value)
        if isinstance(n, ast.Name) and n.id in names:
            return float(names[n.id])
        if isinstance(n, ast.BinOp) and type(n.op) in OPS:
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow) and (abs(b) > 100 or abs(a) > 1e100):
                raise S.ReviewError("A power in a formula is at most 100.")
            return OPS[type(n.op)](a, b)
        if isinstance(n, ast.UnaryOp) and type(n.op) in OPS:
            return OPS[type(n.op)](ev(n.operand))
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not):
            return 0.0 if ev(n.operand) else 1.0
        if isinstance(n, ast.Compare) and len(n.ops) == len(n.comparators) and all(type(o) in CMPS for o in n.ops):
            left = ev(n.left)
            for o, c in zip(n.ops, n.comparators):
                right = ev(c)
                if not CMPS[type(o)](left, right):
                    return 0.0
                left = right
            return 1.0
        if isinstance(n, ast.BoolOp):
            vals = [ev(v) for v in n.values]
            return 1.0 if (all(vals) if isinstance(n.op, ast.And) else any(vals)) else 0.0
        if isinstance(n, ast.IfExp):
            return ev(n.body) if ev(n.test) else ev(n.orelse)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in FUNCS and not n.keywords:
            return float(FUNCS[n.func.id](*[ev(a) for a in n.args]))
        raise S.ReviewError("A formula uses numbers, the names it is given, + - * / **, comparisons, and, or, not, x if test else y, and ceil, floor, round, sqrt, max, min.")

    if len(str(expr)) > 200:
        raise S.ReviewError("A formula is at most 200 characters.")
    return ev(tree)


def current(R: dict, sid: str) -> tuple | None:
    """Before a set is written: takes over what somebody else did to its file since it was read, so that nothing of theirs is undone."""
    st = S.get_set(R, sid)
    if st["kind"] != "pdf" or not st.get("marks_read"):
        return None
    path = S.file_of(R, sid)
    when = M.stamp(path)
    if when in (st.get("stamp"), M.as_left(R, st)[0]):
        return None
    found = P.apart("app.review.notes:read_all", path, S.MAX_MARKS, limit=60.0, doing="Reading the markups", heavy=True)
    if found["size"] != len(st["pages"]):
        raise S.ReviewError("%s has %d sheets now and had %d when it was added, so the markups cannot be written into it. Add it as a new set and take the markups over." % (S.file_name(st), found["size"], len(st["pages"])))
    return M.sync(R, sid, found, when), found, when


def annotate_pdf(R: dict, sid: str, target: str) -> dict:
    """Writes the markups of a set into its PDF, outside the drawing's lock. The target may be the set's own file."""
    st = S.get_set(R, sid)
    if st["kind"] != "pdf":
        raise S.ReviewError("Only a PDF set can take its markups back as PDF annotations.")
    for _ in range(3):
        current(R, sid)
        path = shown.to_write(R, sid)
        marks = to_write(R, sid)
        if not st.get("stamp") or M.stamp(S.file_of(R, sid)) in (st["stamp"], M.as_left(R, st)[0]):
            break
    done = P.apart("app.review.notes:write", path, target, marks, st.get("gone") or {}, st.get("uid") or "", limit=pdfwork.LONG, doing="Writing the markups", heavy=True)
    return {"path": target, "annotations": len(marks), **{k: done[k] for k in ("added", "changed", "removed", "kept", "repaired")}}


REPORT_PICTURES = 200


def marks_report(R: dict, items: list, target: str, title: str, filt: dict) -> dict:
    import tempfile

    with tempfile.TemporaryDirectory(prefix="formcad-markups-") as tmp:
        drawn, left = {}, [REPORT_PICTURES]

        def picture(m: dict) -> str:
            sid = m["set"]
            if left[0] <= 0 or sid not in R["sets"]:
                return ""
            try:
                if sid not in drawn:
                    drawn[sid] = S.file_of(R, sid)
                    if R["sets"][sid]["kind"] == "pdf":
                        drawn[sid] = os.path.join(tmp, sid + ".pdf")
                        pdfwork.unlock(drawn[sid], pdfwork.source(S.file_of(R, sid))[1])
                        annotate_pdf(R, sid, drawn[sid])
                if not drawn[sid]:
                    return ""
                xs, ys = [p[0] for p in m["pts"]], [p[1] for p in m["pts"]]
                w, h = max(max(xs) - min(xs) + 40.0, 100.0), max(max(ys) - min(ys) + 30.0, 40.0)
                w, h = max(w, h * 2.0), max(h, w / 4.0)
                cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
                px = P.region(drawn[sid], m["page"], [cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2], min(200.0, 25.4 * 1200.0 / w), True)
            except (P.PageError, S.ReviewError, OSError):
                drawn.setdefault(sid, "")
                return ""
            left[0] -= 1
            path = os.path.join(tmp, m["id"] + ".png")
            with open(path, "wb") as fh:
                fh.write(P.png(px))
            return path

        return M.report_pdf(R, items, target, title, filt, picture)


def to_write(R: dict, sid: str) -> list:
    out = []
    for m in R["marks"]:
        if m["set"] != sid:
            continue
        m = {**m, "nm": M.name_of(m), "replies": M.answers(m)}
        for k in ("image", "file"):
            why = reach.linked(m.get(k) or "", reach.HOST.get()) if m.get(k) else ""
            if why and k == "file" and not m.get("src"):
                raise S.ReviewError(why)
            if why:
                m[k] = ""
        out.append(m)
    return out
