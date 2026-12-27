"""New PDF files made of pages of others: combine, split, insert, turn, reorder, flatten. Bookmarks, links, form fields, page labels, layers and attached files come along.

Runs in a helper process, started through app.core.pdfwork."""

import io
import os

from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject, NameObject, NullObject, NumberObject, StreamObject

from app.core.pdfwork import PdfError
from app.review import notelook as L
from app.review import notes as N
from app.review.pdffile import Book, dic, got, name, number, nums, put, raw, said, stream, text, value
from app.review.pdfread import PT_MM

MOST = 5000
OWN = {"/Pages", "/Outlines", "/PageLabels", "/Names", "/Dests", "/AcroForm", "/OCProperties", "/StructTreeRoot", "/MarkInfo", "/Type", "/Perms", "/DSS"}


class Source:
    """One file that gives pages, and how its objects are numbered in the new file."""

    def __init__(self, out, book, path: str, order: int) -> None:
        self.out, self.book, self.path, self.order = out, book, path, order
        self.done: dict = {}
        self.pages = {p.ref.idnum: i for i, p in enumerate(book.pages, 1)}
        self.used: dict = {}
        self.names: dict = {}
        self.todo: list = []

    def ref(self, v: IndirectObject, page_as: dict | None = None):
        n = v.idnum
        if page_as and n in page_as:
            return IndirectObject(page_as[n], 0, None)
        if n in self.pages:
            new = self.used.get(self.pages[n])
            return IndirectObject(new, 0, None) if new else NullObject()
        if n not in self.done:
            obj = value(v)
            if obj is None:
                return NullObject()
            if isinstance(obj, DictionaryObject) and str(got(obj, "/Type")) == "/Pages":
                return IndirectObject(2, 0, None)
            self.done[n] = self.out.reserve()
            self.todo.append((self.done[n], obj))
        return IndirectObject(self.done[n], 0, None)

    def copy(self, v, page_as=None, skip=(), depth: int = 0):
        if depth > 100:
            return NullObject()
        if isinstance(v, IndirectObject):
            return self.ref(v, page_as)
        if isinstance(v, DictionaryObject):
            d = StreamObject() if isinstance(v, StreamObject) else DictionaryObject()
            if v.get("/FT") == "/Sig" or "/ByteRange" in v:
                skip = (*skip, "/V", "/Lock", "/SV", "/Contents", "/ByteRange", "/Cert")
            for k, x in dict.items(v):
                if k in skip or k == "/Length" and isinstance(v, StreamObject):
                    continue
                if k in ("/Dest", "/D") and self.names and isinstance(value(x), str) and (k == "/Dest" or str(got(v, "/S")) == "/GoTo"):
                    x = text(self.names.get(said(x), said(x)))
                d[NameObject(k)] = self.copy(x, page_as, (), depth + 1)
            if isinstance(v, StreamObject):
                d._data = v._data
                d[name("Length")] = NumberObject(len(v._data))
            return d
        if isinstance(v, ArrayObject):
            return ArrayObject([self.copy(x, page_as, (), depth + 1) for x in v])
        return v if v is not None else NullObject()

    def finish(self) -> None:
        while self.todo:
            n, obj = self.todo.pop()
            self.out.objs[n - 1] = self.copy(obj)

    def lost(self, dest) -> bool:
        """A jump to a page that is not in the new file."""
        d = value(dest)
        if isinstance(d, DictionaryObject):
            d = got(d, "/D")
        if isinstance(d, ArrayObject) and d and isinstance(d[0], IndirectObject):
            return not self.used.get(self.pages.get(d[0].idnum))
        return isinstance(d, str) and said(d) in self.dead

    def tree(self, key: str) -> dict:
        """The names of a name tree with what they stand for."""
        names = got(self.book.root, "/Names", DictionaryObject)
        out: dict = {}
        todo, seen = [raw(names, key)] if names is not None else [], set()
        while todo and len(out) < 200000:
            node = value(todo.pop())
            if not isinstance(node, DictionaryObject) or id(node) in seen:
                continue
            seen.add(id(node))
            rows = got(node, "/Names", ArrayObject) or []
            for k, v in zip(rows[0::2], rows[1::2]):
                out[said(k)] = v
            todo += list(got(node, "/Kids", ArrayObject) or [])
        return out


class Made:
    def __init__(self) -> None:
        self.objs: list = [None, None]
        self.sources: list = []

    def reserve(self) -> int:
        self.objs.append(None)
        return len(self.objs)

    def add(self, obj) -> IndirectObject:
        n = self.reserve()
        self.objs[n - 1] = obj
        return IndirectObject(n, 0, None)


def _jumps(src: Source) -> None:
    olds = got(src.book.root, "/Dests", DictionaryObject)
    src.dests = {**({str(k)[1:]: v for k, v in dict.items(olds)} if olds is not None else {}), **src.tree("/Dests")}
    src.dead = set()
    src.dead = {k for k, v in src.dests.items() if src.lost(v)}


def _keep_note(src: Source, a) -> bool:
    if not isinstance(a, DictionaryObject):
        return False
    if str(got(a, "/Subtype")) != "/Link":
        return True
    act = got(a, "/A", DictionaryObject)
    to = raw(a, "/Dest") if raw(a, "/Dest") is not None else raw(act, "/D") if act is not None and str(got(act, "/S")) == "/GoTo" else None
    return to is None or not src.lost(to)


def _outline(src: Source) -> list:
    """The bookmarks as nested rows, without those whose pages are left out. A circle in a damaged file ends the walk."""
    seen: set = set()

    def level(first, depth: int) -> list:
        rows, node = [], value(first)
        while isinstance(node, DictionaryObject) and id(node) not in seen and len(seen) < 50000 and depth < 60:
            seen.add(id(node))
            kids = level(raw(node, "/First"), depth + 1)
            act = got(node, "/A", DictionaryObject)
            to = raw(node, "/Dest") if raw(node, "/Dest") is not None else raw(act, "/D") if act is not None and str(got(act, "/S")) == "/GoTo" else None
            gone = to is not None and src.lost(to)
            if kids or not gone:
                head = src.copy(DictionaryObject({k: v for k, v in dict.items(node) if k in ("/Title", "/C", "/F", *(() if gone else ("/Dest", "/A")))}))
                rows.append((head, kids, number(raw(node, "/Count")) >= 0))
            node = value(raw(node, "/Next"))
        return rows

    top = got(src.book.root, "/Outlines", DictionaryObject)
    return level(raw(top, "/First"), 0) if top is not None else []


def _hang(out: Made, rows: list, parent: IndirectObject) -> tuple:
    refs = [IndirectObject(out.reserve(), 0, None) for _ in rows]
    shown = 0
    for i, (head, kids, is_open) in enumerate(rows):
        head[name("Parent")] = parent
        if i:
            head[name("Prev")] = refs[i - 1]
        if i + 1 < len(rows):
            head[name("Next")] = refs[i + 1]
        shown += 1
        if kids:
            first, last, n = _hang(out, kids, refs[i])
            head[name("First")], head[name("Last")] = first, last
            head[name("Count")] = NumberObject(n if is_open else -n)
            shown += n if is_open else 0
        out.objs[refs[i].idnum - 1] = head
    return (refs[0], refs[-1], shown) if refs else (None, None, 0)


def _roman(n: int) -> str:
    out = ""
    for v, s in ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"), (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        out += s * (n // v)
        n %= v
    return out


def labels(book) -> list:
    """The label of every page as text, or an empty list when the file has none."""
    rows: dict = {}
    todo, seen = [raw(book.root, "/PageLabels")], set()
    while todo:
        node = value(todo.pop())
        if not isinstance(node, DictionaryObject) or id(node) in seen:
            continue
        seen.add(id(node))
        ns = got(node, "/Nums", ArrayObject) or []
        for k, v in zip(ns[0::2], ns[1::2]):
            if isinstance(value(v), DictionaryObject):
                rows[int(number(k))] = value(v)
        todo += list(got(node, "/Kids", ArrayObject) or [])
    if not rows:
        return []
    out, cur, at = [], None, 0
    for i in range(len(book.pages)):
        if i in rows:
            cur, at = rows[i], i
        if cur is None:
            out.append(str(i + 1))
            continue
        n = int(number(raw(cur, "/St"), 1)) + i - at
        s = str(got(cur, "/S") or "")
        body = {"/D": str(n), "/R": _roman(n), "/r": _roman(n).lower(), "/A": chr(65 + (n - 1) % 26) * ((n - 1) // 26 + 1), "/a": chr(97 + (n - 1) % 26) * ((n - 1) // 26 + 1)}.get(s, "")
        out.append(said(raw(cur, "/P")) + body)
    return out


def _form(out: Made, live: list) -> DictionaryObject | None:
    fields, form = ArrayObject(), None
    taken: set = set()
    for src in live:
        old = got(src.book.root, "/AcroForm", DictionaryObject)
        if old is None:
            continue
        for ref in got(old, "/Fields", ArrayObject) or []:
            f = value(ref)
            if not isinstance(f, DictionaryObject) or not _placed(src, ref, f, set()):
                continue
            told = said(raw(f, "/T"))
            new = src.copy(ref) if isinstance(ref, IndirectObject) else out.add(src.copy(f))
            if told in taken:
                src.finish()
                k = next(i for i in range(2, 10000) if "%s~%d" % (told, i) not in taken)
                told = "%s~%d" % (told, k)
                out.objs[new.idnum - 1][name("T")] = text(told)
            taken.add(told)
            fields.append(new)
        if form is None:
            form = src.copy(old, None, ("/Fields", "/XFA", "/SigFlags"))
            first = src
        elif got(old, "/DR") is not None:
            _fonts(out, form, src.copy(value(raw(old, "/DR"))))
    if form is None or not fields:
        return None
    first.finish()
    form[name("Fields")] = fields
    return form


def _fonts(out: Made, form, more) -> None:
    def own(v):
        return out.objs[v.idnum - 1] if isinstance(v, IndirectObject) else v

    for s in out.sources:
        s.finish()
    dr = own(raw(form, "/DR"))
    if dr is None:
        form[name("DR")] = more
        return
    a, b = own(raw(dr, "/Font")), own(raw(more, "/Font"))
    if isinstance(a, DictionaryObject) and isinstance(b, DictionaryObject):
        for k, v in dict.items(b):
            if k not in a:
                a[NameObject(k)] = v


def _placed(src: Source, ref, f, seen: set) -> bool:
    """Whether a form field has a place on a page of the new file."""
    if id(f) in seen or len(seen) > 100000:
        return False
    seen.add(id(f))
    if isinstance(ref, IndirectObject) and ref.idnum in src.widgets:
        return True
    return any(isinstance(value(k), DictionaryObject) and _placed(src, k, value(k), seen) for k in got(f, "/Kids", ArrayObject) or [])


def _layers(live: list) -> DictionaryObject | None:
    whole = None
    for src in live:
        oc = got(src.book.root, "/OCProperties", DictionaryObject)
        if oc is None:
            continue
        d = got(oc, "/D", DictionaryObject)
        new = src.copy(DictionaryObject({**{k: v for k, v in dict.items(oc) if k != "/D"}, NameObject("/D"): d if d is not None else DictionaryObject(), NameObject("/OCGs"): got(oc, "/OCGs", ArrayObject) or ArrayObject()}))
        for k in ("/Order", "/OFF", "/ON", "/Locked", "/AS", "/RBGroups"):
            if d is not None and got(d, k, ArrayObject) is not None:
                new["/D"][NameObject(k)] = src.copy(got(d, k, ArrayObject))
        if whole is None:
            whole = new
            continue
        whole[name("OCGs")] = ArrayObject([*whole["/OCGs"], *new["/OCGs"]])
        for k in ("/Order", "/OFF", "/ON", "/Locked", "/AS", "/RBGroups"):
            both = [*(dict.get(whole["/D"], k) or []), *(dict.get(new["/D"], k) or [])]
            if both:
                whole["/D"][NameObject(k)] = ArrayObject(both)
    return whole


def assemble(plan: list, target: str, books: dict | None = None) -> dict:
    """Writes a new file. plan: {"src": (path, password), "page": n, "turn": 90} or {"blank": [width, height] in mm}, in the order of the new pages."""
    if not 0 < len(plan) <= MOST:
        raise PdfError("A new PDF has 1 to %d pages." % MOST)
    out = Made()
    by: dict = {}
    rows = []
    for p in plan:
        if p.get("blank"):
            rows.append((None, 0, p))
            continue
        path = p["src"][0]
        if path not in by:
            by[path] = Source(out, (books or {}).get(path) or Book(tuple(p["src"])), path, len(by))
            out.sources.append(by[path])
        src = by[path]
        n = int(p["page"])
        src.book.page(n)
        rows.append((src, n, p))
    refs = []
    for src, n, _p in rows:
        refs.append(out.reserve())
        if src is not None and n not in src.used:
            src.used[n] = refs[-1]
    taken: set = set()
    for src in out.sources:
        _jumps(src)
        src.widgets = set()
        for n in src.used:
            src.widgets.update(r.idnum for r in got(src.book.page(n).obj, "/Annots", ArrayObject) or [] if isinstance(r, IndirectObject))
        for k in src.dests:
            if k not in src.dead and k in taken:
                src.names[k] = next("%s~%d" % (k, i) for i in range(2, 100000) if "%s~%d" % (k, i) not in taken)
            taken.add(src.names.get(k, k))
    keys = []
    for at, (src, n, p) in zip(refs, rows):
        if src is None:
            w, h = (float(v) / PT_MM for v in p["blank"])
            out.objs[at - 1] = dic(Type=name("Page"), Parent=IndirectObject(2, 0, None), MediaBox=nums((0, 0, w, h)), Resources=DictionaryObject())
            keys.append({})
            continue
        pg = src.book.page(n)
        again = src.used[n] != at
        own = {pg.ref.idnum: at}
        new = src.copy(DictionaryObject({k: v for k, v in dict.items(pg.obj) if k not in ("/Parent", "/Annots", "/B", "/StructParents")}), own)
        for k in ("/MediaBox", "/CropBox", "/Rotate", "/Resources"):
            if raw(new, k) is None and pg.passed.get(k) is not None:
                new[NameObject(k)] = src.copy(pg.passed[k])
        new[name("Type")], new[name("Parent")] = name("Page"), IndirectObject(2, 0, None)
        turn = (pg.frame()[1] + int(p.get("turn") or 0)) % 360
        if p.get("turn"):
            new[name("Rotate")] = NumberObject(turn)
        notes, moved = ArrayObject(), {}
        rows_ = [r for r in got(pg.obj, "/Annots", ArrayObject) or [] if _keep_note(src, value(r))]
        if again:
            for r in rows_:
                if isinstance(r, IndirectObject):
                    own[r.idnum] = out.reserve()
        for r in rows_:
            if isinstance(r, IndirectObject) and again:
                a = src.copy(value(r), own)
                if said(raw(a, "/NM")):
                    a[name("NM")] = text("%s~%d" % (said(raw(a, "/NM")), at))
                fc = raw(a, "/FormCAD")
                if isinstance(fc, DictionaryObject):
                    fc[name("Set")] = text("")
                out.objs[own[r.idnum] - 1] = a
                notes.append(IndirectObject(own[r.idnum], 0, None))
            else:
                notes.append(src.copy(r, own))
            if isinstance(r, IndirectObject) and isinstance(notes[-1], IndirectObject):
                moved["o:%d" % r.idnum] = "o:%d" % notes[-1].idnum
        if notes:
            new[name("Annots")] = notes
        out.objs[at - 1] = new
        keys.append(moved)
    _whole(out, refs, rows)
    root = 1
    buf = io.BytesIO()
    info = value(raw(out.sources[0].book.reader.trailer, "/Info")) if out.sources else None
    extra = {}
    if isinstance(info, DictionaryObject):
        extra["Info"] = out.add(out.sources[0].copy(info)).idnum
        out.sources[0].finish()
    N.write_file(buf, [o if o is not None else NullObject() for o in out.objs], root, extra)
    put(buf.getvalue(), target, "", len(refs))
    from app.review.signed import look

    return {"pages": len(refs), "keys": keys, "unprotected": any(s.book.reader.is_encrypted for s in out.sources), "signatures": sum(len(look(s.book)) for s in out.sources)}


def _whole(out: Made, refs: list, rows: list) -> None:
    live = out.sources
    cat = DictionaryObject()
    if live:
        cat = live[0].copy(DictionaryObject({k: v for k, v in dict.items(live[0].book.root) if k not in OWN and (len(live) == 1 or k not in ("/OpenAction", "/AA"))}))
    cat[name("Type")], cat[name("Pages")] = name("Catalog"), IndirectObject(2, 0, None)
    if live and "/OpenAction" in cat and live[0].lost(raw(live[0].book.root, "/OpenAction")):
        del cat["/OpenAction"]
    kids = ArrayObject([IndirectObject(r, 0, None) for r in refs])
    out.objs[1] = dic(Type=name("Pages"), Kids=kids, Count=NumberObject(len(refs)))
    marks = []
    for src in live:
        found = _outline(src)
        whole = len(live) > 1 and len(src.used) == len(src.book.pages) and len(src.used) > 0
        if whole:
            first = min(refs.index(r) for r in src.used.values())
            head = DictionaryObject({name("Title"): text(os.path.splitext(os.path.basename(src.path))[0]), name("Dest"): ArrayObject([IndirectObject(refs[first], 0, None), name("Fit")])})
            marks.append((head, found, True))
        else:
            marks += found
    if marks:
        top = IndirectObject(out.reserve(), 0, None)
        first, last, n = _hang(out, marks, top)
        out.objs[top.idnum - 1] = dic(Type=name("Outlines"), First=first, Last=last, Count=NumberObject(n))
        cat[name("Outlines")] = top
    told = {id(s): labels(s.book) for s in live}
    if any(told.values()):
        ns = ArrayObject()
        for i, (src, n, _p) in enumerate(rows):
            said_ = told[id(src)][n - 1] if src is not None and told[id(src)] else str(i + 1)
            ns += [NumberObject(i), dic(P=text(said_))]
        cat[name("PageLabels")] = dic(Nums=ns)
    names = DictionaryObject()
    dests = {src.names.get(k, k): src.copy(v) for src in live for k, v in src.dests.items() if k not in src.dead}
    if dests:
        names[name("Dests")] = dic(Names=ArrayObject([x for k in sorted(dests, key=lambda s: said(text(s)).encode("utf-8")) for x in (text(k), dests[k])]))
    files: dict = {}
    for src in live:
        for k, v in src.tree("/EmbeddedFiles").items():
            files[k if k not in files else "%s~%d" % (k, len(files))] = src.copy(v)
    if files:
        names[name("EmbeddedFiles")] = dic(Names=ArrayObject([x for k in sorted(files) for x in (text(k), files[k])]))
    if len(live) == 1:
        old = got(live[0].book.root, "/Names", DictionaryObject)
        for k, v in dict.items(old) if old is not None else ():
            if k not in ("/Dests", "/EmbeddedFiles"):
                names[NameObject(k)] = live[0].copy(v)
    if names:
        cat[name("Names")] = names
    form = _form(out, live)
    if form is not None:
        cat[name("AcroForm")] = form
    layers = _layers(live)
    if layers is not None:
        cat[name("OCProperties")] = layers
    for src in live:
        src.finish()
    out.objs[0] = cat


def flatten_page(book, page, keep: bool = True) -> int:
    """Draws the markups of a page into the page itself, in their order, and takes the annotations away. With keep off they are only taken away."""
    notes = got(page.obj, "/Annots", ArrayObject)
    if not notes:
        return 0
    frame, turn = page.frame()
    left, ops, forms = ArrayObject(), [], DictionaryObject()
    for i, ref in enumerate(notes):
        a = value(ref)
        sub = str(got(a, "/Subtype")) if isinstance(a, DictionaryObject) else ""
        own = sub == "/Link" and raw(a, "/FormCAD") is not None
        if sub not in N.SUBTYPES and sub != "/Popup" and not own:
            left.append(ref)
            continue
        if own and keep:
            left.append(ref)
        if not keep or sub == "/Popup" or int(number(raw(a, "/F"))) & 2:
            continue
        placed = N.place(a)
        if placed is None:
            m = N.read(a, "", frame, turn)
            if m is None or got(a, "/IRT") is not None:
                continue
            seen = L.draw(book, m, [N.pdf_point(p, frame, turn) for p in L.four(m)], turn)
            placed = seen["form"], (1, 0, 0, 1, 0, 0), None
        key = "FcMk%d" % i
        forms[name(key)] = placed[0]
        ops.append("q %s cm /%s Do Q" % (" ".join("%.5f" % v for v in placed[1]), key))
        if own:
            a.pop(name("AP"), None)
            a.pop(name("FormCAD"), None)
    page.obj[name("Annots")] = left
    if ops:
        old = raw(page.obj, "/Contents")
        body = value(old)
        parts = list(body) if isinstance(body, ArrayObject) else [old] if old is not None else []
        page.obj[name("Contents")] = ArrayObject([book.add(stream(DictionaryObject(), b"q\n", False)), *parts, book.add(stream(DictionaryObject(), ("\nQ\n" + "\n".join(ops)).encode("ascii")))])
        res = page.inherited("/Resources")
        res = DictionaryObject(dict.items(res)) if isinstance(res, DictionaryObject) else DictionaryObject()
        have = got(res, "/XObject", DictionaryObject)
        res[name("XObject")] = DictionaryObject({**(dict(dict.items(have)) if have is not None else {}), **dict(dict.items(forms))})
        page.obj[name("Resources")] = res
    return len(ops)


def flat(src, target: str, marks: list, gone: dict, uid: str, pages: list | None = None, keep: bool = True) -> dict:
    """A copy in which the markups are part of the drawing: nothing is left that can be picked, listed or taken away."""
    book = Book(tuple(src))
    by: dict = {}
    for m in marks:
        by.setdefault(int(m["page"]), []).append(m)
    n = 0
    want = pages or list(range(1, len(book.pages) + 1))
    for i in sorted(set(want)):
        N.apply(book, i, by.get(i, []), set(gone.get(str(i)) or ()), uid)
        n += flatten_page(book, book.page(i), keep)
    done = assemble([{"src": src, "page": i} for i in want], target, {src[0]: book})
    return {"annotations": n, "pages": done["pages"], "unprotected": done["unprotected"]}


def split(src, parts: list) -> list:
    """Several new files from one, read once. parts: [path, [pages]]."""
    book = Book(tuple(src))
    return [assemble([{"src": src, "page": n} for n in pages], path, {src[0]: book})["pages"] for path, pages in parts]
