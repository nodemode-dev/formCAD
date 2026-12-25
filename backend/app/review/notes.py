"""Markups as real PDF annotations: read from any file, and written back so that other programs list, show and change them.

Runs in a helper process, started through app.core.pdfwork."""

import datetime
import hashlib
import json
import math
import os
import re

from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject, NameObject, NumberObject, StreamObject

from app.core.pdfwork import PdfError
from app.review import notelook as L
from app.review.pdffile import Book, dic, got, name, num, number, numbers, nums, raw, said, stream, text, value
from app.review.pdfread import pdf_point, sheet_point

SUBTYPES = ("/Text", "/FreeText", "/Line", "/Square", "/Circle", "/Polygon", "/PolyLine", "/Highlight", "/Underline", "/Squiggly", "/StrikeOut", "/Stamp", "/Caret", "/Ink", "/FileAttachment")
SPAN = {"/Highlight": "highlight", "/Underline": "underline", "/Squiggly": "squiggly", "/StrikeOut": "strikeout"}
STATES = ("Accepted", "Rejected", "Cancelled", "Completed")
LOOKS = ("colour", "width", "opacity", "fill", "dash", "font_size", "cuts", "ends")
UNITS = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "km": 1e6, "in": 25.4, "inch": 25.4, '"': 25.4, "ft": 304.8, "'": 304.8, "yd": 914.4, "ft-in": 304.8}
MOST_POINTS = 2000
MAX_FILE = 200 * 1024 * 1024


def _when(v) -> str:
    m = re.match(r"D?:?(\d{4})(\d\d)?(\d\d)?(\d\d)?(\d\d)?(\d\d)?\s*([Zz+-])?(\d\d)?'?(\d\d)?", said(v))
    if not m:
        return ""
    y, mo, d, h, mi, s = (int(x) if x else e for x, e in zip(m.groups()[:6], (0, 1, 1, 0, 0, 0)))
    zone = None
    if m.group(7):
        off = datetime.timedelta(hours=int(m.group(8) or 0), minutes=int(m.group(9) or 0))
        zone = datetime.timezone(-off if m.group(7) == "-" else off)
    try:
        return datetime.datetime(y, mo, d, h, mi, min(s, 59), tzinfo=zone).isoformat(timespec="seconds")
    except ValueError:
        return ""


def _date(iso: str):
    try:
        t = datetime.datetime.fromisoformat(str(iso))
    except ValueError:
        t = datetime.datetime.now(datetime.timezone.utc)
    z = t.strftime("%z")
    return text("D:%s%s" % (t.strftime("%Y%m%d%H%M%S"), "%s%s'%s'" % (z[0], z[1:3], z[3:5]) if z else ""))


def rows_of(page) -> list:
    """The annotations of a page: its key, the reference and the dictionary."""
    out = []
    for i, ref in enumerate(got(page.obj, "/Annots", ArrayObject) or []):
        a = value(ref)
        if isinstance(a, DictionaryObject):
            out.append(("o:%d" % ref.idnum if isinstance(ref, IndirectObject) else "p:%d:%d" % (page.obj.indirect_reference.idnum if getattr(page.obj, "indirect_reference", None) else 0, i), ref, a))
    return out


def _mark(a) -> str:
    v = value(raw(a, "/Subtype"))
    return str(v) if v is not None else ""


def _family(rows: list) -> tuple:
    """Which annotation answers which: replies, states and members of a group, each under the first of its line."""
    by = {id(a): (k, ref, a) for k, ref, a in rows}
    top, group = {}, {}
    for k, ref, a in rows:
        up = got(a, "/IRT")
        if isinstance(up, str):
            up = next((x for _k, _r, x in rows if said(raw(x, "/NM")) == str(up)), None)
        if not isinstance(up, DictionaryObject) or id(up) not in by or up is a:
            continue
        if str(got(a, "/RT") or "/R") == "/Group":
            group[id(a)] = up
        else:
            top[id(a)] = up

    def root(a):
        for _ in range(200):
            up = top.get(id(a))
            if up is None:
                return a
            a = up
        return None

    under: dict = {}
    for k, ref, a in rows:
        if id(a) in top:
            r = root(a)
            if r is not None:
                under.setdefault(id(r), []).append((k, ref, a))
    return top, group, under


def _nm(a, key: str) -> str:
    return said(raw(a, "/NM"))[:120] or key


def _private(a) -> dict:
    p = got(a, "/FormCAD", DictionaryObject)
    if p is None:
        return {}
    try:
        m = json.loads(said(raw(p, "/Mark")))
    except ValueError:
        return {}
    m = m if isinstance(m, dict) else {}
    try:
        good = isinstance(m.get("kind"), str) and all(math.isfinite(float(v)) for q in m["pts"] for v in q[:2]) and min(len(q) for q in m["pts"]) >= 2
    except (KeyError, TypeError, ValueError):
        good = False
    return {"set": said(raw(p, "/Set")), "at": numbers(raw(p, "/At")), "page": numbers(raw(p, "/Page")), "mark": m if good else {}}


def _style(a, m: dict) -> None:
    col = L.colour_name(numbers(raw(a, "/C")))
    if col:
        m["colour"] = col
    inside = numbers(raw(a, "/IC"))
    if inside and _mark(a) in ("/Square", "/Circle", "/Polygon"):
        m["fill"] = L.colour_name(inside)
    see = raw(a, "/CA")
    if see is not None and number(see, 1.0) < 0.995:
        m["opacity"] = round(number(see, 1.0), 3)
    bs, border = got(a, "/BS", DictionaryObject), got(a, "/Border", ArrayObject)
    w = number(raw(bs, "/W"), 1.0) if bs is not None else number(border[2], 1.0) if border is not None and len(border) > 2 else 1.0
    m["width"] = round(min(100.0, max(0.0, w)) / L.MM, 3)
    d = numbers(raw(bs, "/D")) if bs is not None and str(got(bs, "/S")) == "/D" else numbers(border[3]) if border is not None and len(border) > 3 else []
    if bs is not None and str(got(bs, "/S")) == "/D" and not d:
        d = [3.0]
    if d and any(v > 0 for v in d):
        m["dash"] = [round(v / L.MM, 3) for v in (d if len(d) > 1 else d * 2)][:8]


def _corners(p: list) -> list:
    """One marked line of text as top left, top right, bottom right, bottom left. Programs store the four points in two different orders."""
    a, b, c, d = p
    cross = (b[0] - a[0]) * (d[1] - c[1]) - (b[1] - a[1]) * (d[0] - c[0]), (b[0] - a[0]) * (d[0] - c[0]) + (b[1] - a[1]) * (d[1] - c[1])
    if cross[1] >= 0:
        return [a, b, d, c]
    return [d, c, b, a] if (b[0] - a[0]) * (d[1] - a[1]) - (b[1] - a[1]) * (d[0] - a[0]) > 0 else [a, b, c, d]


def _measured(a, m: dict) -> None:
    me = got(a, "/Measure", DictionaryObject)
    x = got(me, "/X", ArrayObject) if me is not None else None
    first = value(x[0]) if x else None
    if not isinstance(first, DictionaryObject):
        return
    unit = UNITS.get(said(raw(first, "/U")).strip().lower())
    c = number(raw(first, "/C"))
    if unit and c > 0:
        m["scale"] = round(c * unit * L.MM, 6)


def _ink(a) -> str:
    c = re.search(r"((?:[\d.]+\s+){1,4})(rg|g|k)\b", said(raw(a, "/DA")))
    try:
        return L.colour_name([float(v) for v in c.group(1).split()]) if c else ""
    except ValueError:
        return ""


def _shape(a, sub: str, at) -> dict | None:
    """Kind and points of an annotation from any program, in sheet millimetres."""
    r = numbers(raw(a, "/Rect"))
    if len(r) != 4:
        return None
    r = [min(r[0], r[2]), min(r[1], r[3]), max(r[0], r[2]), max(r[1], r[3])]
    lean = str(got(a, "/IT") or "")

    def pairs(v) -> list:
        return [at(p) for p in zip(v[0::2], v[1::2])]

    def cloudy() -> bool:
        be = got(a, "/BE", DictionaryObject)
        return be is not None and str(got(be, "/S")) == "/C"

    def square() -> list:
        d = numbers(raw(a, "/RD"))
        d = d if len(d) == 4 and all(v >= 0 for v in d) and d[0] + d[2] < r[2] - r[0] and d[1] + d[3] < r[3] - r[1] else [0.0] * 4
        p, q = at((r[0] + d[0], r[3] - d[3])), at((r[2] - d[2], r[1] + d[1]))
        x0, y0, x1, y1 = L.bounds([p, q])
        return [(x0, y0), (x1, y1)]

    if sub == "/Square":
        return {"kind": "cloud" if cloudy() else "rect", "pts": square()}
    if sub == "/Circle":
        return {"kind": "ellipse", "pts": square()}
    if sub in ("/Polygon", "/PolyLine"):
        pts = pairs(numbers(raw(a, "/Vertices")))
        if len(pts) < 2:
            return None
        if sub == "/PolyLine":
            return {"kind": "perimeter" if lean == "/PolyLineDimension" else "polyline", "pts": pts}
        if len(pts) > 3 and math.dist(pts[0], pts[-1]) < 0.01:
            pts.pop()
        if len(pts) < 3:
            return {"kind": "polyline", "pts": pts}
        return {"kind": "cloud" if cloudy() or lean == "/PolygonCloud" else "area" if lean == "/PolygonDimension" else "polygon", "pts": pts}
    if sub == "/Line":
        pts = pairs(numbers(raw(a, "/L")))[:2]
        if len(pts) != 2:
            return None
        ends = [str(value(v))[1:] for v in got(a, "/LE", ArrayObject) or []][:2]
        ends = ends if len(ends) == 2 else ["None", "None"]
        if lean == "/LineDimension" or got(a, "/Measure") is not None:
            return {"kind": "dimension", "pts": pts}
        pointed = ["Arrow" in e for e in ends]
        if pointed == [False, True]:
            return {"kind": "arrow", "pts": pts[::-1]}
        return {"kind": "arrow" if any(pointed) else "line", "pts": pts, **({"ends": ends} if pointed == [True, True] else {})}
    if sub == "/Ink":
        pts, cuts = [], []
        for line in got(a, "/InkList", ArrayObject) or []:
            more = pairs(numbers(line))
            if more:
                cuts.append(len(pts))
                pts += more
        return {"kind": "ink", "pts": pts, **({"cuts": cuts[1:]} if len(cuts) > 1 else {})} if len(pts) > 1 else None
    if sub in SPAN:
        q = [p for p in zip(*[iter(numbers(raw(a, "/QuadPoints")))] * 2)]
        q = q[: len(q) // 4 * 4]
        pts = [at(p) for i in range(0, len(q), 4) for p in _corners(q[i:i + 4])]
        return {"kind": SPAN[sub], "pts": pts or square()}
    if sub == "/FreeText":
        da = said(raw(a, "/DA"))
        out = {"kind": "textbox", "pts": square()}
        z = re.search(r"([\d.]+)\s+Tf", da)
        if z and 1.0 <= float(z.group(1)) <= 400:
            out["font_size"] = round(float(z.group(1)) / L.MM, 3)
        out["ink"] = _ink(a) or "black"
        cl = pairs(numbers(raw(a, "/CL")))
        if lean == "/FreeTextCallout" and len(cl) >= 2:
            out.update(kind="callout", pts=[cl[0], out["pts"][0]])
        elif lean == "/FreeTextTypeWriter":
            out.update(kind="text", pts=[out["pts"][0]])
        return out
    x0, y0, x1, y1 = L.bounds([at((r[0], r[1])), at((r[2], r[3]))])
    if sub == "/Stamp":
        return {"kind": "stamp", "pts": [(x0, y0), (x1, y1)]}
    return {"kind": "attachment" if sub == "/FileAttachment" else "note", "pts": [(x0, y0)]}


def read(a, key: str, frame: tuple, turn: int, under: list = (), leader: str = "") -> dict | None:
    """One annotation as a markup of the review, or None when it is none."""
    sub = _mark(a)
    own = _private(a)
    if sub not in SUBTYPES and not (sub == "/Link" and own):
        return None

    def at(p):
        return sheet_point(p[0], p[1], frame, turn)

    m = {"kind": "", "pts": [], "text": said(raw(a, "/Contents"))[:2000], "subject": said(raw(a, "/Subj"))[:120], "author": said(raw(a, "/T"))[:120], "colour": "red",
         "when": _when(raw(a, "/CreationDate")) or _when(raw(a, "/M")), "status": "Open", "replies": []}
    changed = _when(raw(a, "/M"))
    if changed and changed != m["when"]:
        m["changed"] = changed
    r = numbers(raw(a, "/Rect"))
    _style(a, m)
    kept = own.get("mark") if own and len(own["at"]) == 4 and len(r) == 4 else None
    by = (0.0, 0.0)
    if kept and max(abs((r[2] - r[0]) - (own["at"][2] - own["at"][0])), abs((r[3] - r[1]) - (own["at"][3] - own["at"][1]))) < 0.05:
        p, q = at((own["at"][0], own["at"][1])), at((r[0], r[1]))
        by = (q[0] - p[0], q[1] - p[1])
        by = by if max(map(abs, by)) > 0.01 else (0.0, 0.0)
        for k in ("width", "dash", "fill", "opacity"):
            m.pop(k, None)
        shown = m["colour"]
        if sub == "/FreeText":
            shown = _ink(a) or shown
        m.update({k: v for k, v in kept.items() if k in ("kind", "pts", "url", "link", "stamped", "value", "unit", "scale", "scale_up", "depth", "group", "name", "pic", *LOOKS)})
        if raw(a, "/C") is not None and L.rgb(shown) != L.rgb(m["colour"]):
            m["colour"] = shown
        if len(own["page"]) == 5 and max(abs(p - q) for p, q in zip(own["page"], (*frame, turn))) > 0.01:
            m["pts"] = [at(pdf_point(q, tuple(own["page"][:4]), int(own["page"][4]))) for q in m["pts"]]
        m["pts"] = [(q[0] + by[0], q[1] + by[1]) for q in m["pts"]]
        if m["kind"] == "image":
            m["look"] = True
        if m["kind"] == "stamp" and kept.get("text"):
            m["text"] = str(kept["text"])
    else:
        shape = _shape(a, sub, at)
        if shape is None:
            return None
        ink = shape.pop("ink", None)
        if ink is not None:
            back = L.colour_name(numbers(raw(a, "/C")))
            m["colour"] = ink or "black"
            m["fill"] = back or None
        m.update(shape)
        if len(m["pts"]) > MOST_POINTS:
            step = len(m["pts"]) / MOST_POINTS
            m["pts"] = [m["pts"][int(i * step)] for i in range(MOST_POINTS)]
            m.pop("cuts", None)
            m["thinned"] = True
        if m["kind"] in ("dimension", "perimeter", "area"):
            _measured(a, m)
        if sub == "/Stamp" and not m["text"]:
            m["text"] = said(got(a, "/Name")).lstrip("/#")[:200] or m["subject"]
        m["look"] = got(a, "/AP", DictionaryObject) is not None and sub in ("/Stamp", "/Caret", "/FileAttachment", "/FreeText")
    if sub == "/FileAttachment":
        m["name"] = _file_name(a)
    if int(number(raw(a, "/F"))) & 128:
        m["locked"] = True
    if leader:
        m["group"] = leader
    m["pts"] = [[round(x, 3), round(y, 3)] for x, y in m["pts"]]
    m = {k: v for k, v in m.items() if v is not None and v is not False}
    m["nm"] = _nm(a, key)
    last = ("", 0)
    for i, (k, _ref, x) in enumerate(under):
        when = _when(raw(x, "/M")) or _when(raw(x, "/CreationDate"))
        state = said(raw(x, "/State"))
        if state and said(raw(x, "/StateModel")) == "Marked":
            continue
        r_ = {"author": said(raw(x, "/T"))[:120], "when": when, "text": said(raw(x, "/Contents"))[:4000], "nm": _nm(x, k)}
        if state:
            r_["status"] = state if state in STATES else "Open"
            if (when, i) >= last:
                last = (when, i)
                m["status"] = r_["status"]
        m["replies"].append(r_)
    m["replies"].sort(key=lambda v: v["when"])
    m["src"] = {"key": key, "is": sub[1:], "was": print_of(m), **({"set": own["set"]} if own.get("set") else {})}
    return m


def print_of(m: dict) -> str:
    kept = {k: v for k, v in m.items() if k not in ("src", "id", "set", "page")}
    return hashlib.sha1(json.dumps(kept, sort_keys=True, default=str).encode()).hexdigest()[:16]


def page_marks(page) -> list:
    rows = rows_of(page)
    if not rows:
        return []
    top, group, under = _family(rows)
    frame, turn = page.frame()
    names = {id(a): _nm(a, k) for k, _r, a in rows}
    led = {id(up) for up in group.values()}
    out = []
    for key, _ref, a in rows:
        if id(a) in top:
            continue
        lead = names[id(group[id(a)])] if id(a) in group else names[id(a)] if id(a) in led else ""
        m = read(a, key, frame, turn, under.get(id(a), ()), lead)
        if m is not None:
            out.append(m)
    return out


def read_all(src, most: int = 20000) -> dict:
    """Every markup of the file by page, and how many could not be taken."""
    book = Book(src)
    out, n = {}, 0
    for i, pg in enumerate(book.pages, 1):
        found = page_marks(pg)
        if not found:
            continue
        if n + len(found) > most:
            return {"pages": out, "to": i - 1, "size": len(book.pages)}
        n += len(found)
        out[i] = found
    return {"pages": out, "to": len(book.pages), "size": len(book.pages)}


def _file_name(a) -> str:
    fs = got(a, "/FS")
    if isinstance(fs, DictionaryObject):
        return os.path.basename((said(raw(fs, "/UF")) or said(raw(fs, "/F"))).replace("\\", "/"))[:200]
    return os.path.basename(said(fs).replace("\\", "/"))[:200]


def attached(src, page: int, key: str) -> tuple:
    """The file inside an attachment markup."""
    a = _find(Book(src).page(page), key)
    fs = got(a, "/FS", DictionaryObject)
    ef = got(fs, "/EF", DictionaryObject) if fs is not None else None
    st = (got(ef, "/UF", StreamObject) or got(ef, "/F", StreamObject)) if ef is not None else None
    if st is None:
        raise PdfError("The markup holds no file.")
    return _file_name(a) or "attachment", st.get_data()


def _find(page, key: str):
    for k, _ref, a in rows_of(page):
        if key in (k, said(raw(a, "/NM"))):
            return a
    raise PdfError("That markup is no longer in the PDF.")


def look(src, page: int, key: str, dpi: float = 150.0):
    """The picture that another program stored for a markup, on a clear ground."""
    import io

    import numpy as np
    import pypdfium2 as pdfium

    from app.core.pdfwork import PDFIUM

    book = Book(src)
    pg = book.page(page)
    a = _find(pg, key)
    placed = place(a)
    if placed is None:
        raise PdfError("The markup has no picture of its own.")
    form, cm, rect = placed
    _frame, turn = pg.frame()
    out = io.BytesIO()
    small = Small(book)
    small.write(out, form, cm, rect, turn)
    with PDFIUM:
        pdf = pdfium.PdfDocument(out.getvalue())
        try:
            sheet = pdf[0]
            w, h = sheet.get_size()
            k = min(dpi / 72.0, 2000.0 / max(w, h, 1.0))
            bm = sheet.render(scale=k, rev_byteorder=True, fill_color=(255, 255, 255, 0), force_bitmap_format=pdfium.raw.FPDFBitmap_BGRA)
            return np.ascontiguousarray(np.asarray(bm.to_numpy())[:, :, :4])
        finally:
            pdf.close()


def normal(a):
    """The form that is shown for an annotation, or None."""
    ap = got(a, "/AP", DictionaryObject)
    n = raw(ap, "/N") if ap is not None else None
    v = value(n)
    if isinstance(v, DictionaryObject) and not isinstance(v, StreamObject):
        state = got(a, "/AS")
        n = raw(v, str(state)) if state is not None else None
        v = value(n)
    return (n, v) if isinstance(v, StreamObject) else None


def place(a):
    """The form of an annotation, the matrix that puts it in its rectangle, and that rectangle."""
    form = normal(a)
    r = numbers(raw(a, "/Rect"))
    if form is None or len(r) != 4:
        return None
    b = numbers(raw(form[1], "/BBox"))
    if len(b) != 4:
        return None
    m = numbers(raw(form[1], "/Matrix"))
    m = m if len(m) == 6 else [1, 0, 0, 1, 0, 0]
    q = L.bounds([(m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]) for x in (b[0], b[2]) for y in (b[1], b[3])])
    r = [min(r[0], r[2]), min(r[1], r[3]), max(r[0], r[2]), max(r[1], r[3])]
    if q[2] - q[0] < 1e-6 or q[3] - q[1] < 1e-6 or r[2] - r[0] < 1e-6 or r[3] - r[1] < 1e-6:
        return None
    sx, sy = (r[2] - r[0]) / (q[2] - q[0]), (r[3] - r[1]) / (q[3] - q[1])
    return form[0], (sx, 0, 0, sy, r[0] - q[0] * sx, r[1] - q[1] * sy), r


class Small:
    """A PDF of one page that holds nothing but one form of another file."""

    def __init__(self, book) -> None:
        self.book, self.done, self.objs = book, {}, []

    def copy(self, v, depth: int = 0):
        if isinstance(v, IndirectObject):
            if v.idnum not in self.done:
                if len(self.objs) > 5000 or depth > 200:
                    raise PdfError("The picture of the markup is too large.")
                self.objs.append(None)
                n = self.done[v.idnum] = len(self.objs) + 4
                self.objs[n - 5] = self.copy(value(v), depth + 1)
            return IndirectObject(self.done[v.idnum], 0, None)
        if isinstance(v, StreamObject):
            st = StreamObject()
            st._data = v._data
            st.update({k: self.copy(x, depth + 1) for k, x in dict.items(v) if k not in ("/Length", "/StructParent", "/OC")})
            st[name("Length")] = NumberObject(len(v._data))
            return st
        if isinstance(v, DictionaryObject):
            return DictionaryObject({k: self.copy(x, depth + 1) for k, x in dict.items(v) if k not in ("/P", "/Parent", "/OC")})
        if isinstance(v, ArrayObject):
            return ArrayObject([self.copy(x, depth + 1) for x in v])
        return v if v is not None else NumberObject(0)

    def write(self, out, form, cm, rect, turn) -> None:
        ref = self.copy(form)
        head = [dic(Type=name("Catalog"), Pages=IndirectObject(2, 0, None)), dic(Type=name("Pages"), Kids=ArrayObject([IndirectObject(3, 0, None)]), Count=NumberObject(1)),
                dic(Type=name("Page"), Parent=IndirectObject(2, 0, None), MediaBox=nums(rect), Rotate=NumberObject(turn), Contents=IndirectObject(4, 0, None), Resources=dic(XObject=dic(F=ref))),
                stream(DictionaryObject(), ("q %s cm /F Do Q" % " ".join("%.5f" % v for v in cm)).encode())]
        write_file(out, [*head, *self.objs], 1)


def write_file(out, objs: list, root: int, extra: dict | None = None) -> None:
    import hashlib as H

    out.write(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
    at = []
    for i, o in enumerate(objs, 1):
        at.append(out.tell())
        out.write(b"%d 0 obj\n" % i)
        o.write_to_stream(out)
        out.write(b"\nendobj\n")
    start = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % a for a in at))
    ident = H.md5(b"%d %d" % (start, len(objs)) + os.urandom(8)).hexdigest()
    out.write(b"trailer\n<< /Size %d /Root %d 0 R%s /ID [<%s> <%s>] >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, root, b"".join(b" /%s %d 0 R" % (k.encode(), v) for k, v in (extra or {}).items()), ident.encode(), ident.encode(), start))


def _measure(m: dict) -> DictionaryObject | None:
    k = float(m.get("scale") or 0.0)
    if not k:
        return None

    def fmt(unit: str, c: float, d: int):
        v = dic(Type=name("NumberFormat"), U=text(unit), D=NumberObject(d))
        v[name("C")] = _fine(c)
        return ArrayObject([v])

    up = float(m.get("scale_up") or 0.0)
    out = dic(Type=name("Measure"), Subtype=name("RL"), R=text("1:%g" % k if not up else "1:%g across, 1:%g up" % (k, up)), X=fmt("mm", k / L.MM, 10), D=fmt("mm", 1.0, 1), A=fmt("m\u00b2", 1e-6, 100))
    if up:
        out[name("Y")], out[name("CYX")] = fmt("mm", up / L.MM, 10), _fine(1.0)
    return out


def _fine(v: float):
    from pypdf.generic import FloatObject

    return FloatObject("%.9f" % v)


def _tuple_of(m: dict, keys) -> str:
    return json.dumps([m.get(k) for k in keys], sort_keys=True, default=str)


def _move(a, dx: float, dy: float) -> None:
    for k in ("/Rect", "/L", "/Vertices", "/QuadPoints", "/CL"):
        v = numbers(raw(a, k))
        if v:
            a[NameObject(k)] = nums([x + (dy if i % 2 else dx) for i, x in enumerate(v)])
    lines = got(a, "/InkList", ArrayObject)
    if lines:
        a[name("InkList")] = ArrayObject([nums([x + (dy if i % 2 else dx) for i, x in enumerate(numbers(q))]) for q in lines])


KEPT = ("kind", "pts", "url", "link", "stamped", "value", "unit", "scale", "scale_up", "depth", "group", "name", "pic", *LOOKS)


def _pic(m: dict) -> str:
    try:
        st = os.stat(m.get("image") or "")
    except OSError:
        return ""
    if m.get("kept"):
        return str(m["kept"])[7:23]
    return hashlib.sha1(("%s|%d|%d" % (m["image"], st.st_mtime_ns, st.st_size)).encode("utf-8", "replace")).hexdigest()[:16]


def _build(book, a, m: dict, frame: tuple, turn: int, uid: str) -> None:
    """Fills in the geometry, the style and the look of an annotation."""
    pts = [pdf_point(p, frame, turn) for p in L.four(m)]
    kind = m["kind"]
    col = L.rgb(m.get("colour"))
    w = float(m.get("width") or 0.0) * L.MM or L.WIDTH
    size = float(m.get("font_size") or 0.0) * L.MM or L.SIZE
    seen = L.draw(book, m, pts, turn)
    rect = seen["rect"]
    for k in ("/IT", "/BE", "/BS", "/Border", "/IC", "/CA", "/RD", "/LE", "/L", "/Vertices", "/QuadPoints", "/InkList", "/CL", "/DA", "/DS", "/RC", "/Measure", "/Name", "/AS", "/A", "/Q", "/LL", "/LLE", "/Cap", "/Rotation"):
        a.pop(NameObject(k), None)
    a[name("Rect")] = nums(rect)
    a[name("AP")] = dic(N=seen["form"])
    a[name("C")] = nums(col)
    if m.get("opacity") is not None:
        a[name("CA")] = num(m["opacity"])
    dash = m.get("dash")
    d = L.DASHES.get(dash) if isinstance(dash, str) else [float(v) * L.MM for v in dash or []]
    a[name("BS")] = dic(Type=name("Border"), W=num(w), S=name("D" if d else "S"), D=nums(d) if d else None)
    if m.get("fill") and kind in ("rect", "ellipse", "cloud", "polygon", "area", "volume"):
        a[name("IC")] = nums(L.rgb(m["fill"]))
    flat = [v for p in pts for v in p]
    x0, y0, x1, y1 = L.bounds(pts)
    inside = nums((x0 - rect[0], y0 - rect[1], rect[2] - x1, rect[3] - y1))

    def sub(s: str, lean: str = "") -> None:
        a[name("Subtype")] = name(s)
        if lean:
            a[name("IT")] = name(lean)

    if kind in ("rect", "ellipse") or kind == "cloud" and len(pts) < 3:
        sub("Circle" if kind == "ellipse" else "Square")
        a[name("RD")] = inside
        if kind == "cloud":
            a[name("BE")] = dic(S=name("C"), I=num(1))
    elif kind in ("cloud", "polygon", "area", "volume"):
        sub("Polygon", {"cloud": "PolygonCloud", "polygon": ""}.get(kind, "PolygonDimension"))
        a[name("Vertices")] = nums(flat)
        if kind == "cloud":
            a[name("BE")] = dic(S=name("C"), I=num(1))
    elif kind in ("line", "arrow") or kind == "dimension" and len(pts) == 2:
        sub("Line", {"line": "", "arrow": "LineArrow"}.get(kind, "LineDimension"))
        a[name("L")] = nums([*pts[0], *pts[-1]])
        both = m.get("ends") or (["ClosedArrow", "None"] if kind == "arrow" else ["None", "None"] if kind == "line" else ["ClosedArrow", "ClosedArrow"])
        a[name("LE")] = ArrayObject([name(str(e)) for e in both])
        if kind != "line":
            a[name("IC")] = nums(col)
        if kind == "dimension":
            a[name("Cap")] = _yes()
    elif kind in ("polyline", "perimeter", "dimension", "angle"):
        sub("PolyLine", "PolyLineDimension" if kind in ("perimeter", "dimension") else "")
        a[name("Vertices")] = nums(flat)
    elif kind in ("ink", "count"):
        sub("Ink")
        lines = L.strokes(m, pts) if kind == "ink" else [[(p[0] - 3.1, p[1]), (p[0] - 0.6, p[1] - 2.0), (p[0] + 3.0, p[1] + 2.5)] for p in pts]
        a[name("InkList")] = ArrayObject([nums([v for p in q for v in p]) for q in lines])
    elif kind in SPAN.values():
        sub(next(k for k, v in SPAN.items() if v == kind)[1:])
        a[name("QuadPoints")] = nums([v for q in L.quads(pts) for p in (q[0], q[1], q[3], q[2]) for v in p])
    elif kind in ("text", "textbox", "callout"):
        sub("FreeText", {"text": "FreeTextTypeWriter", "callout": "FreeTextCallout"}.get(kind, ""))
        a[name("DA")] = text("/Helv %.4g Tf %s rg" % (size, " ".join("%.6g" % v for v in col)))
        a[name("BS")] = dic(W=num(0 if kind == "text" else w), S=name("S"))
        a.pop(name("C"), None)
        back = L.rgb(m["fill"]) if m.get("fill") else (1.0, 1.0, 1.0) if kind != "text" else None
        if back:
            a[name("C")] = nums(back)
        if turn:
            a[name("Rotation")] = NumberObject(turn)
        bx = seen["box"]
        a[name("RD")] = nums((bx[0] - rect[0], bx[1] - rect[1], rect[2] - bx[2], rect[3] - bx[3]))
        if kind == "callout" and len(pts) > 1:
            a[name("CL")] = nums([*pts[0], *L.edge(bx, pts[0])])
            a[name("LE")] = name("ClosedArrow")
    elif kind in ("stamp", "image"):
        sub("Stamp")
        known = {"approved": "Approved", "for information": "ForPublicRelease", "rejected": "NotApproved"}
        a[name("Name")] = name("FormCADPicture" if kind == "image" else known.get(str(m.get("text")).lower(), "FormCAD" + re.sub(r"[^A-Za-z0-9]", "", str(m.get("text") or ""))[:40]))
    elif kind == "link":
        sub("Link")
        a[name("A")] = dic(Type=name("Action"), S=name("URI"), URI=text(m.get("url") or ""))
        a[name("Border")] = nums((0, 0, 0))
        a.pop(name("BS"), None)
    elif kind == "attachment":
        sub("FileAttachment")
        a[name("Name")] = name("Paperclip")
    else:
        sub("Text")
        a[name("Name")] = name("Comment")
    if kind in ("dimension", "area", "volume", "perimeter"):
        me = _measure(m)
        if me is not None:
            a[name("Measure")] = me
    keep = {k: m[k] for k in KEPT if m.get(k) is not None}
    if kind == "image":
        keep["pic"] = _pic(m)
    if kind == "stamp":
        keep["text"] = m.get("text") or ""
    a[name("FormCAD")] = dic(V=NumberObject(1), Set=text(uid), Mark=text(json.dumps(keep, separators=(",", ":"))), At=nums(rect), Page=nums((*frame, turn)))


def _yes():
    from pypdf.generic import BooleanObject

    return BooleanObject(True)


def _words(a, m: dict) -> None:
    """The fields that are listed in every program: author, subject, text and lock."""
    a[name("T")] = text(m.get("author") or "FormCAD")
    for k, v in (("Subj", m.get("subject")), ("Contents", m.get("text") or (_file_name(a) if m["kind"] == "attachment" else ""))):
        if v:
            if said(raw(a, "/" + k)) != v:
                a[name(k)] = text(v)
                a.pop(name("RC"), None) if k == "Contents" else None
        else:
            a.pop(NameObject("/" + k), None)
    f = int(number(raw(a, "/F"), 4.0)) if raw(a, "/F") is not None else 4 + (24 if m["kind"] in ("note", "attachment") else 0)
    a[name("F")] = NumberObject(f | 128 if m.get("locked") else f & ~128)


def _file(book, m: dict) -> DictionaryObject:
    path = m.get("file") or ""
    try:
        if os.path.getsize(path) > MAX_FILE:
            raise PdfError("An attached file is at most %d MB." % (MAX_FILE // 1048576))
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError:
        raise PdfError("The attached file %s was not found." % (m.get("name") or os.path.basename(path)))
    told = m.get("name") or os.path.basename(path)
    st = stream(dic(Type=name("EmbeddedFile"), Params=dic(Size=NumberObject(len(data)))), data)
    ref = book.add(st)
    return dic(Type=name("Filespec"), F=text(told), UF=text(told), EF=dic(F=ref, UF=ref))


def _reply(r: dict, up, rect: tuple, page) -> DictionaryObject:
    a = dic(Type=name("Annot"), Subtype=name("Text"), Rect=nums((rect[0], rect[3] - 20, rect[0] + 20, rect[3])), Contents=text(r.get("text") or ""), T=text(r.get("author") or "FormCAD"), IRT=up, RT=name("R"),
            NM=text(r.get("nm") or ""), CreationDate=_date(r.get("when")), M=_date(r.get("when")), F=NumberObject(30), P=page.ref)
    if r.get("status"):
        a[name("StateModel")] = text("Review")
        a[name("State")] = text(r["status"] if r["status"] in STATES else "None")
    return a


def _same_place(a: list, b: list):
    """The shift from one row of points to the other, or None when the shape is another."""
    if len(a) != len(b):
        return None
    dx, dy = b[0][0] - a[0][0], b[0][1] - a[0][1]
    return (dx, dy) if all(abs(q[0] - p[0] - dx) < 0.004 and abs(q[1] - p[1] - dy) < 0.004 for p, q in zip(a, b)) else None


def apply(book, n: int, marks: list, gone: set, uid: str) -> dict:
    """Brings the annotations of one page in line with the markups of the review."""
    page = book.page(n)
    rows = rows_of(page)
    top, group, under = _family(rows)
    frame, turn = page.frame()
    refs = {id(a): ref for _k, ref, a in rows}
    count = {"added": 0, "changed": 0, "removed": 0, "kept": 0}
    keys: dict = {}
    by_key = {k: a for k, _r, a in rows}
    by_nm: dict = {}
    for k, _r, a in rows:
        by_nm.setdefault(_nm(a, k), a)
    here, drop, new = set(), set(), []
    touched = False

    def store(a) -> None:
        nonlocal touched
        ref = refs.get(id(a))
        if isinstance(ref, IndirectObject):
            book.touch(ref)
        else:
            touched = True

    led: dict = {}
    for m in marks:
        src = m.get("src") or {}
        a = by_nm.get(m.get("nm") or "")
        if a is None and src.get("key") in by_key and not said(raw(by_key[src["key"]], "/NM")):
            a = by_key[src["key"]]
        if a is not None and (id(a) in here or id(a) in top):
            a = None
        base = read(a, src.get("key") or "", frame, turn, under.get(id(a), ())) if a is not None else None
        if base is None:
            a = dic(Type=name("Annot"), P=page.ref, NM=text(m["nm"]), CreationDate=_date(m.get("when")), M=_date(m.get("changed") or m.get("when")))
            if m["kind"] == "attachment":
                a[name("FS")] = _file(book, m)
            _build(book, a, m, frame, turn, uid)
            _words(a, m)
            ref = book.add(a)
            refs[id(a)] = ref
            new.append(ref)
            count["added"] += 1
        else:
            shift = _same_place(base["pts"], m["pts"]) if m["kind"] == base["kind"] else None
            texty = m["kind"] in L.TEXTY or base["kind"] != "note" and "value" in m
            redraw = shift is None or _tuple_of(base, LOOKS) != _tuple_of(m, LOOKS) or texty and base["text"] != m.get("text") or base["kind"] != m["kind"]
            if m["kind"] == "image" and _pic(m) and _pic(m) != base.get("pic"):
                redraw = True
            words = _tuple_of(base, ("text", "subject", "author", "locked")) != _tuple_of({"text": "", "subject": "", "author": "", **{k: v for k, v in m.items() if v}}, ("text", "subject", "author", "locked"))
            moved = shift is not None and max(map(abs, shift)) > 0.004
            if redraw and base.get("look") and m["kind"] == base["kind"] and (m["kind"] in ("stamp", "note", "attachment") or m["kind"] == "image" and not _pic(m)):
                if shift is None and len(m["pts"]) == 2:
                    a[name("Rect")] = nums(L.bounds([pdf_point(p, frame, turn) for p in m["pts"]]))
                if m.get("colour") != base.get("colour"):
                    a[name("C")] = nums(L.rgb(m.get("colour")))
                redraw, words = False, True
            if redraw:
                if m["kind"] == "ink" and base.get("thinned"):
                    raise PdfError("A drawn line with more than %d points can be moved but not redrawn." % MOST_POINTS)
                _build(book, a, m, frame, turn, uid)
            elif moved:
                o, p = pdf_point((0, 0), frame, turn), pdf_point(shift, frame, turn)
                _move(a, p[0] - o[0], p[1] - o[1])
                own = got(a, "/FormCAD", DictionaryObject)
                if own is not None:
                    keep = {**_private(a)["mark"], "pts": m["pts"]}
                    a[name("FormCAD")] = dic(V=NumberObject(1), Set=text(said(raw(own, "/Set"))), Mark=text(json.dumps(keep, separators=(",", ":"))), At=raw(a, "/Rect"), Page=nums((*frame, turn)))
            if redraw or moved or words:
                _words(a, m)
                a[name("M")] = _date(m.get("changed") or "")
                store(a)
                count["changed"] += 1
            else:
                count["kept"] += 1
        here.add(id(a))
        keys[m["id"]] = {"is": _mark(a)[1:], "key": "o:%d" % refs[id(a)].idnum if isinstance(refs[id(a)], IndirectObject) else src.get("key", "")}
        if m.get("group"):
            if m["group"] in led and isinstance(led[m["group"]], IndirectObject):
                if got(a, "/IRT") is not value(led[m["group"]]):
                    a[name("IRT")], a[name("RT")] = led[m["group"]], name("Group")
                    store(a)
            else:
                led[m["group"]] = refs[id(a)]
        elif str(got(a, "/RT")) == "/Group":
            a.pop(name("IRT"), None)
            a.pop(name("RT"), None)
            store(a)
        have = {r["nm"] for r in (base or {}).get("replies") or []}
        want = {r.get("nm") for r in m.get("replies") or []}
        for r in m.get("replies") or []:
            if r.get("nm") not in have and isinstance(refs[id(a)], IndirectObject):
                new.append(book.add(_reply(r, refs[id(a)], numbers(raw(a, "/Rect")), page)))
        for k, _r, x in under.get(id(a), ()):
            if _nm(x, k) not in want and said(raw(x, "/StateModel")) != "Marked":
                drop.add(id(x))
    for k, _r, a in rows:
        if id(a) in here or id(a) in top:
            continue
        if _nm(a, k) in gone or k in gone or uid and _private(a).get("set") == uid:
            drop.add(id(a))
            drop.update(id(x) for _k, _r2, x in under.get(id(a), ()))
            count["removed"] += 1
    if drop or new or touched:
        left = []
        for ref in got(page.obj, "/Annots", ArrayObject) or []:
            a = value(ref)
            up = got(a, "/Parent") if isinstance(a, DictionaryObject) and _mark(a) == "/Popup" else None
            if isinstance(a, DictionaryObject) and (id(a) in drop or up is not None and id(up) in drop):
                continue
            left.append(ref)
        page.obj[name("Annots")] = ArrayObject([*left, *new])
        book.touch(page.ref)
    return {**count, "keys": keys}


def write(src, target: str, marks: list, gone: dict, uid: str) -> dict:
    """Writes the markups into the PDF. Pages without a change are not touched."""
    book = Book(src)
    by: dict = {}
    for m in marks:
        by.setdefault(int(m["page"]), []).append(m)
    total = {"added": 0, "changed": 0, "removed": 0, "kept": 0, "keys": {}}
    for n in range(1, len(book.pages) + 1):
        if n not in by and str(n) not in gone and got(book.pages[n - 1].obj, "/Annots", ArrayObject) is None:
            continue
        got_ = apply(book, n, by.get(n, []), set(gone.get(str(n)) or ()), uid)
        for k in ("added", "changed", "removed", "kept"):
            total[k] += got_[k]
        total["keys"].update(got_["keys"])
    book.save(target)
    return {**total, "repaired": book.repaired}
