"""Sheet numbers in the text of a sheet that lead to another sheet: A-301, 3/A-501, SEE S2.01."""

import re

from app.review import sheettext as T
from app.review import store as S

CODE = re.compile(r"(?<![A-Za-z0-9.\-])([A-Z]{1,4}[- .]?\d{1,4}(?:[.\-]\d{1,3})?[A-Za-z]?)(?![A-Za-z0-9]|[.\-]\d)")
PLAIN = re.compile(r"\b(?:sheet|sht|drawing|dwg|blatt|plan|page)\.?\s*(?:no\.?\s*|nr\.?\s*)?(\d{1,4}[A-Za-z]?)\b", re.I)
MOST = 400


def key(s: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(s or "").upper())


def register(R: dict, sid: str) -> dict:
    """Every sheet that can be meant, the own set first. A number that two sheets of a set carry leads nowhere."""
    out: dict = {}
    for s in [sid, *(x for x in R["order"] if x != sid)]:
        mine: dict = {}
        for p in R["sets"].get(s, {}).get("pages") or []:
            k = key(p.get("number") or (p.get("label") if any(c.isdigit() for c in str(p.get("label") or "")) and not str(p.get("label")).startswith("Page ") else ""))
            if k:
                mine[k] = None if k in mine else (s, p["n"])
        for k, v in mine.items():
            if v is not None:
                out.setdefault(k, v)
    return out


def found(R: dict, sid: str, n: int, path: str, book: dict | None = None) -> list:
    """The places on a sheet that name another one: box, set and page."""
    book = register(R, sid) if book is None else book
    S.page_of(R, sid, n)
    out = []
    for r in T.live(path, n) if T.partly(path, n) else T.lines(path, n, False):
        said, box = r["text"], r["box"]
        for m in (*CODE.finditer(said), *PLAIN.finditer(said)):
            to = book.get(key(m.group(1)))
            if to is None and m.re is CODE and m.group(1)[-1:].isalpha():
                to = book.get(key(m.group(1)[:-1]))
            if to is None or to == (sid, n) or m.re is PLAIN and to[0] != sid:
                continue
            a, b = m.span(1)
            k = max(len(said), 1)
            x0, y0, x1, y1 = box
            if x1 - x0 >= y1 - y0 or len(said) < 3:
                place = [x0 + (x1 - x0) * a / k, y0, x0 + (x1 - x0) * b / k, y1]
            else:
                place = box
            out.append({"box": [round(v, 2) for v in place], "set": to[0], "page": to[1], "url": "", "text": m.group(1), "found": True})
            if len(out) >= MOST:
                return out
    return out


def every(R: dict, sid: str, path: str) -> dict:
    """The links of the whole set to its own sheets, by page."""
    pages = [p["n"] for p in S.get_set(R, sid)["pages"]]
    T.read_ahead(path, pages)
    book = {k: v for k, v in register(R, sid).items() if v[0] == sid}
    return {n: rows for n in pages if (rows := found(R, sid, n, path, book))}


def write(src, target: str, rows: dict, sheets: list, bookmarks: bool = True) -> dict:
    """Puts links and bookmarks into the PDF, for every program. Runs in a helper process."""
    from pypdf.generic import ArrayObject, DictionaryObject, NumberObject

    from app.review.pdffile import Book, dic, got, name, numbers, nums, raw, text, value
    from app.review.pdfread import pdf_point

    book = Book(tuple(src))
    made = 0
    for n, links in rows.items():
        page = book.page(int(n))
        frame, turn = page.frame()
        have = [numbers(raw(value(a), "/Rect")) for a in got(page.obj, "/Annots", ArrayObject) or [] if isinstance(value(a), DictionaryObject) and str(got(value(a), "/Subtype")) == "/Link"]
        new = []
        for r in links:
            p, q = pdf_point(r["box"][:2], frame, turn), pdf_point(r["box"][2:], frame, turn)
            b = (min(p[0], q[0]), min(p[1], q[1]), max(p[0], q[0]), max(p[1], q[1]))
            c = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
            if any(len(h) == 4 and min(h[0], h[2]) <= c[0] <= max(h[0], h[2]) and min(h[1], h[3]) <= c[1] <= max(h[1], h[3]) for h in have):
                continue
            new.append(book.add(dic(Type=name("Annot"), Subtype=name("Link"), Rect=nums(b), Border=nums((0, 0, 0)), F=NumberObject(4), P=page.ref, Dest=ArrayObject([book.page(int(r["page"])).ref, name("Fit")]))))
        if new:
            page.obj[name("Annots")] = ArrayObject([*(got(page.obj, "/Annots", ArrayObject) or []), *new])
            book.touch(page.ref)
            made += len(new)
    marks = 0
    if bookmarks and got(book.root, "/Outlines", DictionaryObject) is None and sheets:
        root = book.touch_root()
        top = dic(Type=name("Outlines"))
        tref = book.add(top)
        refs = []
        for n, title in sheets:
            refs.append(book.add(dic(Title=text(title), Parent=tref, Dest=ArrayObject([book.page(int(n)).ref, name("Fit")]))))
        for a, b in zip(refs, refs[1:]):
            book.fresh[a.idnum][name("Next")], book.fresh[b.idnum][name("Prev")] = b, a
        top[name("First")], top[name("Last")], top[name("Count")] = refs[0], refs[-1], NumberObject(len(refs))
        root[name("Outlines")] = tref
        marks = len(refs)
    book.save(target)
    return {"links": made, "bookmarks": marks}
