import ast
import math
import operator
import re

import numpy as np

from app.review import pages as P
from app.review import store as S

SHEET_NO = re.compile(r"\b([A-Z]{1,3}[- .]?\d{1,3}(?:\.\d{1,3})?)\b")


def _pdf(path: str):
    return P._pdfium().PdfDocument(path)


def index_set(R: dict, sid: str) -> dict:
    st = S.get_set(R, sid)
    path = st["path"]
    labels, toc = {}, {}
    if P.kind_of(path) == "pdf":
        pdf = _pdf(path)
        try:
            for i in range(len(pdf)):
                try:
                    lab = pdf.get_page_label(i)
                except Exception:
                    lab = ""
                if lab:
                    labels[i + 1] = str(lab)
            try:
                for item in pdf.get_toc():
                    dest = item.get_dest()
                    idx = dest.get_index() if dest is not None else None
                    if idx is not None:
                        toc.setdefault(int(idx) + 1, item.get_title())
            except Exception:
                pass
        finally:
            pdf.close()
    out = []
    for pg in st["pages"]:
        n = pg["n"]
        number = labels.get(n) or ""
        if not number:
            hits = SHEET_NO.findall(P.page_text(path, n)[-600:] if P.kind_of(path) == "pdf" else "")
            number = hits[-1] if hits else ""
        pg["number"] = number or pg.get("label") or str(n)
        pg["title"] = toc.get(n) or pg.get("title") or ""
        out.append({"page": n, "number": pg["number"], "title": pg["title"]})
    return {"set": sid, "sheets": out}


def search(R: dict, query: str, sets: list | None = None) -> list:
    q = (query or "").strip().lower()
    if len(q) < 2:
        raise S.ReviewError("Search for at least two characters.")
    hits = []
    for st in R["sets"].values():
        if sets and st["id"] not in sets:
            continue
        if P.kind_of(st["path"]) != "pdf":
            continue
        for pg in st["pages"]:
            text = P.page_text(st["path"], pg["n"])
            low = text.lower()
            i = low.find(q)
            while i >= 0 and len(hits) < 500:
                a, b = max(0, i - 40), min(len(text), i + len(q) + 40)
                hits.append({"set": st["id"], "page": pg["n"], "sheet": pg.get("number") or pg.get("label") or str(pg["n"]), "text": " ".join(text[a:b].split())})
                i = low.find(q, i + len(q))
    return hits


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
        s = float(raw["scale"])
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
    pg = S.page_of(R, sid, n)
    a, b = S._pts(points, 2)[:2]
    k = scale_at(pg, [a, b])
    if not k:
        raise S.ReviewError("Calibrate the sheet first.")
    measured = math.dist(a, b) * k
    err = (measured - float(distance)) / max(float(distance), 1e-9) * 100.0
    return {"measured_mm": round(measured, 1), "expected_mm": float(distance), "error_percent": round(err, 2), "ok": abs(err) <= 1.0}


def scale_at(pg: dict, pts: list):
    for reg in pg.get("regions") or []:
        x0, y0, x1, y1 = reg["box"]
        if all(x0 <= p[0] <= x1 and y0 <= p[1] <= y1 for p in pts):
            return reg["scale"]
    return pg.get("scale")


def count_any(path: str, pages: list, page: int, box: list, threshold: float = 0.82, dpi: float = 100.0, scales=(1.0,)) -> list:
    from scipy import ndimage

    mm = 25.4 / dpi
    src = P.gray(P.render(path, page, dpi))
    x0, y0, x1, y1 = [int(round(v / mm)) for v in (min(box[0], box[2]), min(box[1], box[3]), max(box[0], box[2]), max(box[1], box[3]))]
    tpl = src[max(y0, 0):y1, max(x0, 0):x1]
    if tpl.shape[0] < 4 or tpl.shape[1] < 4:
        raise P.PageError("Draw a box around one symbol, at least 1 mm across.")
    if tpl.size > 250 * 250:
        raise P.PageError("The symbol box is too large; draw it close around one symbol.")
    variants = []
    for f in (tpl, tpl[:, ::-1]):
        for k in range(4):
            v = np.rot90(f, k)
            for s in scales:
                vv = ndimage.zoom(v, s, order=1) if abs(s - 1.0) > 1e-6 else v
                t = vv - vv.mean()
                tn = float(np.sqrt((t * t).sum()))
                if tn > 1e-6 and min(t.shape) >= 4:
                    variants.append((t, tn))
    if not variants:
        raise P.PageError("The box holds no drawing.")
    sep = max(tpl.shape) * mm * 0.5
    hits = []
    for pn in pages:
        img = P.gray(P.render(path, pn, dpi))
        found = []
        for t, tn in variants:
            for x, y in P._match(img, t, tn, threshold):
                q = [x * mm, y * mm]
                if all(math.dist(q, o) > sep for o in found):
                    found.append(q)
        hits += [{"page": pn, "at": q} for q in found]
    return hits


OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow, ast.USub: operator.neg, ast.UAdd: operator.pos}
FUNCS = {"ceil": math.ceil, "floor": math.floor, "round": round, "sqrt": math.sqrt, "max": max, "min": min}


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
            return OPS[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp) and type(n.op) in OPS:
            return OPS[type(n.op)](ev(n.operand))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in FUNCS and not n.keywords:
            return float(FUNCS[n.func.id](*[ev(a) for a in n.args]))
        raise S.ReviewError("A formula uses numbers, + - * / **, the quantity q, perimeter p, area a, depth d and ceil, floor, round, sqrt, max, min.")

    if len(str(expr)) > 200:
        raise S.ReviewError("A formula is at most 200 characters.")
    return ev(tree)


def annotate_pdf(R: dict, sid: str, target: str) -> dict:
    from pypdf import PdfReader, PdfWriter
    from pypdf.annotations import FreeText, Line, PolyLine, Rectangle
    from pypdf.generic import ArrayObject, FloatObject, NameObject

    st = S.get_set(R, sid)
    if P.kind_of(st["path"]) != "pdf":
        raise S.ReviewError("Only a PDF set can take its markups back as PDF annotations.")
    reader = PdfReader(st["path"])
    writer = PdfWriter()
    writer.append(reader)
    colours = {"red": (1, 0, 0), "blue": (0, 0, 1), "green": (0, 0.6, 0), "orange": (1, 0.5, 0), "black": (0, 0, 0), "yellow": (1, 0.9, 0)}
    k = 72.0 / 25.4
    n = 0
    for m in R["marks"]:
        if m["set"] != sid:
            continue
        page = writer.pages[m["page"] - 1]
        h = float(page.mediabox.height)
        ox, oy = float(page.mediabox.left), float(page.mediabox.bottom)
        pts = [(ox + p[0] * k, oy + h - p[1] * k) for p in m["pts"]]
        col = colours.get(m.get("colour", "red"), (1, 0, 0))
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        rect = (min(xs) - 2, min(ys) - 2, max(xs) + 2, max(ys) + 2)
        text = m.get("text") or ""
        if m["kind"] in ("rect", "cloud", "highlight") and len(pts) >= 2:
            a = Rectangle(rect=rect)
        elif m["kind"] in ("line", "arrow") and len(pts) >= 2:
            a = Line(p1=pts[0], p2=pts[-1], rect=rect)
        elif m["kind"] in ("text", "stamp", "callout"):
            x, y = pts[0]
            w = max(60.0, 5.5 * len(text))
            a = FreeText(text=text or m["kind"], rect=(x, y - 14, x + w, y + 4), font_size="10pt", border_color="%02x%02x%02x" % tuple(int(c * 255) for c in col))
        elif len(pts) >= 2:
            a = PolyLine(vertices=pts, rect=rect)
        else:
            continue
        a[NameObject("/C")] = ArrayObject([FloatObject(c) for c in col])
        a[NameObject("/T")] = NameObject("/" + re.sub(r"[^A-Za-z0-9]", "_", m.get("author") or "formCAD"))
        if text and m["kind"] not in ("text", "stamp", "callout"):
            from pypdf.generic import TextStringObject

            a[NameObject("/Contents")] = TextStringObject(text)
        writer.add_annotation(page_number=m["page"] - 1, annotation=a)
        n += 1
    with open(target, "wb") as fh:
        writer.write(fh)
    return {"path": target, "annotations": n}
