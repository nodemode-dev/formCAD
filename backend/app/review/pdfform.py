"""The form in a PDF: its fields with their places, and filling them so that every program shows the values.

Runs in a helper process, started through app.core.pdfwork."""

import re

from pypdf.generic import ArrayObject, BooleanObject, DictionaryObject, IndirectObject, NameObject, StreamObject

from app.core.pdfwork import PdfError
from app.review import notelook as L
from app.review import pdflayers
from app.review.pdffile import Book, dic, got, name, number, numbers, nums, raw, said, stream, text, value
from app.review.pdfread import _boxed

MOST = 20000
PASSED = ("/FT", "/Ff", "/V", "/DA", "/Q", "/MaxLen", "/Opt")
TICK = "0.15 0.5 m 0.4 0.2 l 0.85 0.85 l S"


def _walk(book) -> list:
    """Every end field with the values it takes over and its places."""
    form = got(book.root, "/AcroForm", DictionaryObject)
    if form is None:
        return []
    out, seen = [], set()
    todo = [(r, "", {k: raw(form, k) for k in ("/DA", "/Q") if raw(form, k) is not None}) for r in reversed(got(form, "/Fields", ArrayObject) or [])]
    while todo and len(out) < MOST:
        ref, above, passed = todo.pop()
        f = value(ref)
        if not isinstance(f, DictionaryObject) or id(f) in seen:
            continue
        seen.add(id(f))
        told = ".".join(x for x in (above, said(raw(f, "/T"))) if x)
        have = {**passed, **{k: raw(f, k) for k in PASSED if raw(f, k) is not None}}
        kids = [k for k in got(f, "/Kids", ArrayObject) or [] if isinstance(value(k), DictionaryObject)]
        deeper = [k for k in kids if raw(value(k), "/T") is not None]
        if deeper:
            todo += [(k, told, have) for k in reversed(deeper)]
            continue
        out.append((told, ref, f, have, kids or [ref]))
    return out


def _states(w) -> list:
    n = got(got(w, "/AP", DictionaryObject), "/N", DictionaryObject)
    return [str(k)[1:] for k in dict.keys(n) if k != "/Off"] if n is not None and not isinstance(n, StreamObject) else []


def _kind(have: dict) -> str:
    ft, ff = str(value(have.get("/FT")) or ""), int(number(have.get("/Ff")))
    if ft == "/Tx":
        return "lines" if ff & 4096 else "text"
    if ft == "/Btn":
        return "" if ff & 65536 else "radio" if ff & 32768 else "check"
    if ft == "/Ch":
        return "choice" if ff & 131072 else "list"
    return "signature" if ft == "/Sig" else ""


def _options(have: dict) -> list:
    out = []
    for o in value(have.get("/Opt")) or []:
        o = value(o)
        out.append([said(o[0]), said(o[1])] if isinstance(o, ArrayObject) and len(o) > 1 else [said(o), said(o)])
    return out[:2000]


def look(book) -> list:
    pages = {}
    for n, pg in enumerate(book.pages, 1):
        for r in got(pg.obj, "/Annots", ArrayObject) or []:
            a = value(r)
            if isinstance(a, DictionaryObject) and str(got(a, "/Subtype")) == "/Widget":
                pages[id(a)] = (n, *pg.frame())
    out = []
    for told, _ref, f, have, kids in _walk(book):
        kind = _kind(have)
        if not kind:
            continue
        v = value(have.get("/V"))
        places = []
        for k in kids:
            w = value(k)
            r = numbers(raw(w, "/Rect"))
            if id(w) not in pages or len(r) != 4 or int(number(raw(w, "/F"))) & 2:
                continue
            n, frame, turn = pages[id(w)]
            places.append({"page": n, "box": _boxed(tuple(r), frame, turn), **({"is": (_states(w) or ["Yes"])[0]} if kind in ("check", "radio") else {})})
        if not places:
            continue
        ff = int(number(have.get("/Ff")))
        if kind == "signature":
            now = "signed" if isinstance(v, DictionaryObject) else ""
        elif isinstance(v, ArrayObject):
            now = [said(x) for x in v]
        else:
            now = str(v)[1:] if isinstance(v, NameObject) else said(v)
        if kind in ("check", "radio") and now == "Off":
            now = ""
        row = {"name": told, "kind": kind, "value": now, "places": places, "tip": said(raw(f, "/TU"))}
        if ff & 1:
            row["fixed"] = True
        if ff & 2:
            row["needed"] = True
        if kind in ("choice", "list"):
            row["options"] = _options(have)
            if ff & 262144:
                row["free"] = True
            if ff & 2097152:
                row["many"] = True
        most = int(number(have.get("/MaxLen")))
        if kind in ("text", "lines") and most:
            row["most"] = most
        out.append(row)
    return out


def read(src) -> dict:
    book = Book(tuple(src))
    form = got(book.root, "/AcroForm", DictionaryObject)
    return {"fields": look(book), "xfa": form is not None and raw(form, "/XFA") is not None}


def checked(row: dict, v):
    """A value as the field takes it, or a refusal in words."""
    what = row["name"]
    if row["kind"] == "signature":
        raise PdfError("%s is a place for a digital signature. Sign it with a program that holds your certificate." % what)
    if row.get("fixed"):
        raise PdfError("The field %s cannot be changed." % what)
    if row["kind"] in ("check", "radio"):
        states = [p["is"] for p in row["places"]]
        if v in (None, False, "", "Off"):
            return ""
        if v is True:
            return states[0]
        if str(v) not in states:
            raise PdfError("%s takes %s, or nothing." % (what, ", ".join(dict.fromkeys(states))))
        return str(v)
    if row["kind"] in ("choice", "list"):
        many = v if isinstance(v, (list, tuple)) else [v] if v not in (None, "") else []
        if len(many) > 1 and not row.get("many"):
            raise PdfError("%s takes one entry." % what)
        out = []
        for x in many:
            x = str(x)
            hit = next((o[0] for o in row["options"] if x in o), None)
            if hit is None and not row.get("free"):
                raise PdfError("%s takes one of: %s." % (what, ", ".join(o[1] for o in row["options"][:20])))
            out.append(hit if hit is not None else x)
        return out if row.get("many") else out[0] if out else ""
    v = "" if v is None else str(v)
    if row["kind"] == "text":
        v = " ".join(v.split("\n"))
    if row.get("most") and len(v) > row["most"]:
        raise PdfError("%s holds at most %d letters." % (what, row["most"]))
    return v[:20000]


def check(src, values: dict) -> dict:
    rows = {r["name"]: r for r in look(Book(tuple(src)))}
    out = {}
    for k, v in values.items():
        if k not in rows:
            near = ", ".join(list(rows)[:20])
            raise PdfError("The form has no field %s. It has: %s." % (k, near) if near else "This PDF has no form fields.")
        out[k] = checked(rows[k], v)
    return out


def _size(have: dict) -> tuple:
    da = said(have.get("/DA"))
    z = re.search(r"(-?[\d.]+)\s+Tf", da)
    c = re.search(r"((?:[\d.]+\s+){1,4})(rg|g|k)\b", da)
    try:
        ink = c.group(0).strip() if c and c.group(2) != "k" else " ".join(L._pt(*((1 - float(a)) * (1 - float(k)) for a in cmy)) for *cmy, k in [c.group(1).split()]) + " rg" if c else "0 g"
    except (ValueError, TypeError):
        ink = "0 g"
    return abs(float(z.group(1))) if z else 0.0, ink


def _look(book, w, have: dict, kind: str, shown: str) -> IndirectObject:
    r = numbers(raw(w, "/Rect"))
    mk = got(w, "/MK", DictionaryObject)
    turn = int(number(raw(mk, "/R"))) % 360 if mk is not None else 0
    wide, high = abs(r[2] - r[0]), abs(r[3] - r[1])
    if turn in (90, 270):
        wide, high = high, wide
    size, ink = _size(have)
    ops = []

    def colour(v, op: str) -> str:
        v = numbers(v)
        return "%s %s" % (L._pt(*v), {1: ("g", "G"), 3: ("rg", "RG"), 4: ("k", "K")}[len(v)][op == "S"]) if len(v) in (1, 3, 4) else ""

    back, edge = (colour(raw(mk, k), o) if mk is not None else "" for k, o in (("/BG", "f"), ("/BC", "S")))
    bs = got(w, "/BS", DictionaryObject)
    lw = number(raw(bs, "/W"), 1.0) if bs is not None else 1.0
    if back:
        ops.append("%s 0 0 %s re f" % (back, L._pt(wide, high)))
    if edge and lw:
        ops.append("%s %s w %s re S" % (edge, L._n(lw), L._pt(lw / 2, lw / 2, wide - lw, high - lw)))
    most, ff, q = int(number(have.get("/MaxLen"))), int(number(have.get("/Ff"))), int(number(have.get("/Q")))
    pad = 2.0 + (lw if edge else 0.0)
    ops += ["/Tx BMC q %s re W n" % L._pt(1, 1, max(wide - 2, 1), max(high - 2, 1)), ink, ink.replace("rg", "RG") if ink.endswith("rg") else ink[:-1] + "G"]
    if kind == "text" and ff & 0x1000000 and most:
        size = size or min(12.0, high * 0.7)
        cell = wide / most
        start = {1: (most - len(shown)) // 2, 2: most - len(shown)}.get(q, 0)
        for i, c in enumerate(shown):
            ops.append(L.write(c, (start + i + 0.5) * cell - L.wide(c, size) / 2, (high - size * L.CAP) / 2, size, (1, 0)))
    elif kind == "lines":
        room = max(wide - 2 * pad, 4.0)
        for z in [size] if size else (12.0, 11.0, 10.0, 9.0, 8.0, 7.0, 6.0, 5.0, 4.0):
            size = z
            rows = L.wrap(shown, z, room)
            if len(rows) * z * 1.2 <= high - 2 * pad:
                break
        for i, row in enumerate(rows):
            x = pad + (room - L.wide(row, size)) * {1: 0.5, 2: 1.0}.get(q, 0.0)
            if row:
                ops.append(L.write(row, x, high - pad - size * (0.85 + 1.2 * i), size, (1, 0)))
    elif shown:
        if not size:
            size = max(4.0, min(12.0, (high - 2) * 0.75))
            size = max(4.0, min(size, size * (wide - 2 * pad) / max(L.wide(shown, size), 1e-6)))
        x = pad + (wide - 2 * pad - L.wide(shown, size)) * {1: 0.5, 2: 1.0}.get(q, 0.0)
        ops.append(L.write(shown, x, (high - size * L.CAP) / 2, size, (1, 0)))
    ops.append("Q EMC")
    form = dic(Type=name("XObject"), Subtype=name("Form"), BBox=nums((0, 0, wide, high)), Resources=dic(Font=dic(F1=L.font(book), F2=L.font(book, True))))
    if turn:
        form[name("Matrix")] = nums({90: (0, 1, -1, 0, high, 0), 180: (-1, 0, 0, -1, wide, high), 270: (0, -1, 1, 0, 0, wide)}[turn])
    return book.add(stream(form, "\n".join(ops).encode("cp1252", "replace")))


def _tick(book, w, state: str) -> None:
    """A box whose file does not say how it looks when it is ticked."""
    r = numbers(raw(w, "/Rect"))
    wide, high = abs(r[2] - r[0]), abs(r[3] - r[1])
    box = dic(Type=name("XObject"), Subtype=name("Form"), BBox=nums((0, 0, wide, high)), Resources=DictionaryObject())
    frame = "0 G 1 w %s re S" % L._pt(0.5, 0.5, wide - 1, high - 1)
    w[name("AP")] = dic(N=DictionaryObject({name(state): book.add(stream(DictionaryObject(box), ("%s q %s 0 0 cm 0.1 w %s Q" % (frame, "%s 0 0 %s" % (L._n(wide), L._n(high)), TICK)).encode())), name("Off"): book.add(stream(DictionaryObject(box), frame.encode()))}))


def fill(book, values: dict) -> int:
    n = 0
    rows = {r["name"]: r for r in look(book)}

    def store(ref) -> None:
        if isinstance(ref, IndirectObject):
            book.touch(ref)

    for told, ref, f, have, kids in _walk(book):
        if told not in values or told not in rows:
            continue
        kind, v = rows[told]["kind"], checked(rows[told], values[told])
        n += 1
        if kind in ("check", "radio"):
            state = name(v) if v else name("Off")
            f[name("V")] = state
            for k in kids:
                w = value(k)
                if not _states(w):
                    _tick(book, w, v or "Yes")
                w[name("AS")] = state if v and v in _states(w) else name("Off")
                store(k)
            store(ref)
            continue
        labels = {o[0]: o[1] for o in rows[told].get("options") or []}
        if isinstance(v, list):
            f[name("V")] = ArrayObject([text(x) for x in v])
            shown = "\n".join(labels.get(x, x) for x in v)
            f.pop(name("I"), None)
        else:
            f[name("V")] = text(v)
            shown = labels.get(v, v)
            f.pop(name("I"), None)
        f.pop(name("RV"), None)
        for k in kids:
            w = value(k)
            w[name("AP")] = dic(N=_look(book, w, {**have, **{x: raw(w, x) for x in ("/DA", "/Q") if raw(w, x) is not None}}, "lines" if kind == "list" else kind, shown))
            store(k)
        store(ref)
    if n:
        ref = raw(book.root, "/AcroForm")
        form = value(ref)
        if raw(form, "/XFA") is not None or raw(form, "/NeedAppearances") is not None:
            form.pop(name("XFA"), None)
            form[name("NeedAppearances")] = BooleanObject(False)
            if isinstance(ref, IndirectObject):
                book.touch(ref)
            else:
                book.touch_root()
    return n


def view(src, target: str, form: dict, layers: dict) -> dict:
    """A copy with other layers shown and the form filled; the rest stays byte for byte."""
    book = Book(tuple(src))
    n = pdflayers.switch(book, layers) if layers else 0
    k = fill(book, form) if form else 0
    book.save(target)
    return {"layers": n, "fields": k}

