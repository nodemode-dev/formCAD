"""Digital signatures in a PDF: who signed, when, and what a change of the file does to them.

Runs in a helper process, started through app.core.pdfwork."""

from pypdf.generic import ArrayObject, DictionaryObject

from app.review.pdffile import Book, got, number, numbers, raw, said, value

ALLOWS = {1: "nothing", 2: "fields", 3: "markups"}


def _fields(book) -> list:
    form = got(book.root, "/AcroForm", DictionaryObject)
    out, todo, seen = [], [(r, "", None) for r in got(form, "/Fields", ArrayObject) or []] if form is not None else [], set()
    while todo and len(seen) < 100000:
        ref, above, kind = todo.pop(0)
        f = value(ref)
        if not isinstance(f, DictionaryObject) or id(f) in seen:
            continue
        seen.add(id(f))
        own = said(raw(f, "/T"))
        told = ".".join(x for x in (above, own) if x)
        kind = str(got(f, "/FT") or kind or "")
        if kind == "/Sig":
            out.append((told, f))
        todo += [(k, told, kind) for k in got(f, "/Kids", ArrayObject) or []]
    return out


def look(book) -> list:
    from app.review.notes import _when

    perms = got(book.root, "/Perms", DictionaryObject)
    cert = got(perms, "/DocMDP", DictionaryObject) if perms is not None else None
    out, seen = [], set()
    for told, f in _fields(book):
        v = got(f, "/V", DictionaryObject)
        if v is None or id(v) in seen:
            continue
        seen.add(id(v))
        span = [int(x) for x in numbers(raw(v, "/ByteRange"))]
        level = 0
        for r in got(v, "/Reference", ArrayObject) or []:
            r = value(r)
            if isinstance(r, DictionaryObject) and str(got(r, "/TransformMethod")) == "/DocMDP":
                level = int(number(raw(got(r, "/TransformParams"), "/P"), 2.0))
        if not level and cert is not None and cert is v:
            level = 2
        end = span[2] + span[3] if len(span) == 4 else 0
        out.append({"field": told, "name": said(raw(v, "/Name")), "when": _when(raw(v, "/M")), "reason": said(raw(v, "/Reason")), "allows": ALLOWS.get(level, ""), "end": end, "whole": end > 0 and not book.data[end:].strip()})
    return out


def read(src) -> list:
    return look(Book(tuple(src)))


def verdict(rows: list, what: str = "markups") -> str:
    """What adding markups or filling fields does to the signatures: nothing to tell, 'later' or 'breaks'."""
    if not rows:
        return ""
    strict = {r["allows"] for r in rows if r["allows"]}
    if "nothing" in strict or what == "markups" and "fields" in strict:
        return "breaks"
    return "later"


def words(rows: list, how: str) -> str:
    who = ", ".join(dict.fromkeys(r["name"] or r["field"] or "a signature" for r in rows))
    if how == "breaks":
        return "This PDF is signed by %s, and the signature does not allow this change: other programs would show it as invalid." % who
    return "This PDF is signed by %s. The signed version stays inside the file, but other programs will say that it was changed after signing." % who
