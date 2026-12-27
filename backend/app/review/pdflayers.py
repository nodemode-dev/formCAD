"""The layers of a PDF: their names and groups, and a copy in which other ones are shown.

Runs in a helper process, started through app.core.pdfwork."""

from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject, NameObject

from app.review.pdffile import Book, got, name, raw, said, value

MOST = 5000


def _props(book) -> tuple:
    ref = raw(book.root, "/OCProperties")
    oc = value(ref)
    return (ref, oc) if isinstance(oc, DictionaryObject) else (None, None)


def _groups(oc) -> dict:
    return {r.idnum: value(r) for r in got(oc, "/OCGs", ArrayObject) or [] if isinstance(r, IndirectObject) and isinstance(value(r), DictionaryObject)}


def _state(oc, groups: dict) -> dict:
    d = got(oc, "/D", DictionaryObject)
    on = str(got(d, "/BaseState") or "/ON") != "/OFF"
    out = dict.fromkeys(groups, on)
    for key, v in (("/ON", True), ("/OFF", False)):
        for r in got(d, key, ArrayObject) or []:
            if isinstance(r, IndirectObject) and r.idnum in out:
                out[r.idnum] = v
    return out


def look(book) -> list:
    """The layers in the order a reader shows them: id, name, on, level; a heading has no id."""
    _ref, oc = _props(book)
    if oc is None:
        return []
    groups = _groups(oc)
    state = _state(oc, groups)
    d = got(oc, "/D", DictionaryObject)
    locked = {r.idnum for r in got(d, "/Locked", ArrayObject) or [] if isinstance(r, IndirectObject)}
    alone: dict = {}
    for i, row in enumerate(got(d, "/RBGroups", ArrayObject) or []):
        for r in value(row) or []:
            if isinstance(r, IndirectObject):
                alone[r.idnum] = i
    out, seen = [], set()

    def walk(rows, level: int) -> None:
        for i, r in enumerate(rows or []):
            v = value(r)
            if len(out) > MOST or level > 20:
                return
            if isinstance(v, ArrayObject):
                walk(v, level + (1 if i else 0))
            elif isinstance(v, str):
                out.append({"id": 0, "name": said(v), "level": max(0, level - 1) if i == 0 else level})
            elif isinstance(r, IndirectObject) and r.idnum in groups and r.idnum not in seen:
                seen.add(r.idnum)
                out.append({"id": r.idnum, "name": said(raw(v, "/Name")) or "Layer", "on": state[r.idnum], "level": level, **({"locked": True} if r.idnum in locked else {}), **({"alone": alone[r.idnum]} if r.idnum in alone else {})})

    walk(got(d, "/Order", ArrayObject), 0)
    for n, g in groups.items():
        if n not in seen:
            out.append({"id": n, "name": said(raw(g, "/Name")) or "Layer", "on": state[n], "level": 0, **({"locked": True} if n in locked else {}), **({"alone": alone[n]} if n in alone else {})})
    return out


def read(src) -> list:
    return look(Book(tuple(src)))


def switch(book, want: dict) -> int:
    """Shows and hides layers as asked, for every program that opens the file."""
    ref, oc = _props(book)
    if oc is None:
        return 0
    groups = _groups(oc)
    state = _state(oc, groups)
    n = 0
    for k, on in want.items():
        k = int(k)
        if k in state and state[k] != bool(on):
            state[k] = bool(on)
            n += 1
    if not n:
        return 0
    refs = {r.idnum: r for r in got(oc, "/OCGs", ArrayObject) if isinstance(r, IndirectObject)}
    old = got(oc, "/D", DictionaryObject)
    d = DictionaryObject({k: v for k, v in dict.items(old) if k not in ("/ON", "/OFF", "/AS", "/BaseState")} if old is not None else {})
    d[name("BaseState")] = name("ON")
    d[name("OFF")] = ArrayObject([refs[k] for k, on in state.items() if not on])
    dref = raw(oc, "/D")
    if isinstance(dref, IndirectObject):
        old.clear()
        old.update(d)
        book.touch(dref)
    else:
        oc[NameObject("/D")] = d
        if isinstance(ref, IndirectObject):
            book.touch(ref)
        else:
            book.touch_root()
    return n
