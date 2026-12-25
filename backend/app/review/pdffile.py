"""A PDF that is changed by adding to it: everything that is not touched stays byte for byte, so bookmarks, links, form fields, page labels, layers and signatures survive.

Runs in a helper process, started through app.core.pdfwork."""

import hashlib
import io
import os
import re
import secrets

from pypdf import PdfReader
from pypdf.generic import ArrayObject, ByteStringObject, DictionaryObject, FloatObject, IndirectObject, NameObject, NullObject, NumberObject, StreamObject, TextStringObject

from app.core.pdfwork import PDFIUM, PdfError, PdfLocked

MAX_PAGES = 20000
HEAD = re.compile(rb"\s*(\d+)\s+(\d+)\s+obj")


def name(s: str) -> NameObject:
    return NameObject("/" + s)


def num(v: float):
    v = round(float(v), 4)
    return NumberObject(int(v)) if v == int(v) else FloatObject("%.4f" % v)


def nums(vals) -> ArrayObject:
    return ArrayObject([num(v) for v in vals])


def text(s: str) -> TextStringObject:
    return TextStringObject(str(s).encode("utf-16", "surrogatepass").decode("utf-16", "replace"))


def dic(**kw) -> DictionaryObject:
    return DictionaryObject({name(k): v for k, v in kw.items() if v is not None})


def stream(head: DictionaryObject, data: bytes, pack: bool = True) -> StreamObject:
    st = StreamObject()
    if pack:
        import zlib

        data = zlib.compress(data, 6)
        st[name("Filter")] = name("FlateDecode")
    st._data = data
    st.update(head)
    st[name("Length")] = NumberObject(len(data))
    return st


def value(obj):
    """The object behind a reference; damaged and endless references count as nothing."""
    for _ in range(20):
        if not isinstance(obj, IndirectObject):
            return None if isinstance(obj, NullObject) else obj
        try:
            obj = obj.get_object()
        except (PdfError, PdfLocked):
            raise
        except Exception:
            return None
    return None


def raw(d, key: str):
    return dict.get(d, NameObject(key)) if isinstance(d, dict) else None


def got(d, key: str, kind=None):
    v = value(raw(d, key))
    return v if kind is None or isinstance(v, kind) else None


def number(v, default: float = 0.0) -> float:
    v = value(v)
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return v if abs(v) < 1e9 else default


def numbers(v) -> list:
    v = value(v)
    return [number(x) for x in v] if isinstance(v, ArrayObject) else []


def said(v) -> str:
    v = value(v)
    if isinstance(v, StreamObject):
        v = v.get_data()
    if isinstance(v, bytes):
        v = v.decode("utf-16", "replace") if v[:2] in (b"\xfe\xff", b"\xff\xfe") else v.decode("latin-1")
    return str(v).replace("\r\n", "\n").replace("\r", "\n") if isinstance(v, str) else ""


class Page:
    def __init__(self, ref, obj, passed: dict):
        self.ref, self.obj, self.passed = ref, obj, passed

    def inherited(self, key: str):
        v = got(self.obj, key)
        return v if v is not None else value(self.passed.get(key))

    def frame(self) -> tuple:
        """What is shown of the page in PDF points, and how it is turned."""
        def box(key):
            b = numbers(self.inherited(key))
            if len(b) != 4:
                return None
            x0, x1 = sorted((b[0], b[2]))
            y0, y1 = sorted((b[1], b[3]))
            return (x0, y0, x1, y1) if x1 > x0 and y1 > y0 else None

        media = box("/MediaBox") or (0.0, 0.0, 612.0, 792.0)
        crop = box("/CropBox") or media
        both = (max(media[0], crop[0]), max(media[1], crop[1]), min(media[2], crop[2]), min(media[3], crop[3]))
        return both if both[2] > both[0] and both[3] > both[1] else media, int(number(self.inherited("/Rotate"))) % 360


class Book:
    def __init__(self, src):
        path, password = src
        with open(path, "rb") as fh:
            self.data = fh.read()
        self.password = password
        self.repaired = False
        self._open()
        if not self._sound():
            self._repair()

    def _open(self) -> None:
        try:
            self.reader = PdfReader(io.BytesIO(self.data), strict=False)
        except Exception as err:
            if self.repaired:
                raise PdfError("The PDF is damaged and cannot be changed (%s)." % type(err).__name__)
            return self._repair()
        if self.reader.is_encrypted and not self.reader._encryption.is_decrypted() and not self.reader.decrypt(self.password or ""):
            raise PdfLocked("This PDF is protected. Give its password to open it." if not self.password else "That is not the password of this PDF.")
        self.changed: dict = {}
        self.fresh: dict = {}
        most = max([int(number(raw(self.reader.trailer, "/Size")))] + [n + 1 for t in self.reader.xref.values() for n in t] + [n + 1 for n in self.reader.xref_objStm])
        self.next = most
        self.pages = self._pages()

    def _start(self) -> int:
        at = self.data.rfind(b"startxref")
        m = re.match(rb"startxref\s+(\d+)", self.data[at:at + 40]) if at >= 0 else None
        return int(m.group(1)) if m else -1

    def _sound(self) -> bool:
        at = self._start()
        here = self.data[at:at + 40] if at >= 0 else b""
        self.table = here.lstrip().startswith(b"xref")
        if not self.pages or not (self.table or HEAD.match(here)):
            return False
        for gen, rows in self.reader.xref.items():
            if gen == 65535:
                continue
            for n, off in rows.items():
                m = HEAD.match(self.data, off) if off else None
                if off and (m is None or int(m.group(1)) != n):
                    return False
        return True

    def _repair(self) -> None:
        import pypdfium2 as pdfium

        if self.repaired:
            raise PdfError("The PDF is damaged and cannot be changed.")
        self.repaired = True
        out = io.BytesIO()
        with PDFIUM:
            try:
                pdf = pdfium.PdfDocument(self.data, password=self.password or None)
                pdf.save(out)
                pdf.close()
            except pdfium.PdfiumError as err:
                raise PdfError("The PDF is damaged and cannot be repaired: %s" % err)
        self.data = out.getvalue()
        self._open()
        if not self._sound():
            raise PdfError("The PDF is damaged and cannot be repaired.")

    def _pages(self) -> list:
        out: list = []
        seen: set = set()
        passed_on = ("/MediaBox", "/CropBox", "/Rotate", "/Resources")
        root = got(value(raw(self.reader.trailer, "/Root")), "/Pages", DictionaryObject)
        todo = [(raw(value(raw(self.reader.trailer, "/Root")), "/Pages"), root, {})]
        while todo:
            ref, node, passed = todo.pop()
            if not isinstance(node, DictionaryObject) or id(node) in seen:
                continue
            seen.add(id(node))
            kids = got(node, "/Kids", ArrayObject)
            if kids is None:
                if isinstance(ref, IndirectObject):
                    out.append(Page(ref, node, passed))
                if len(out) > MAX_PAGES:
                    raise PdfError("The PDF has too many pages.")
                continue
            down = {**passed, **{k: raw(node, k) for k in passed_on if raw(node, k) is not None}}
            todo += [(k, value(k), down) for k in reversed(kids)]
        return out

    @property
    def root(self) -> DictionaryObject:
        return value(raw(self.reader.trailer, "/Root"))

    def page(self, n: int) -> Page:
        if not 1 <= n <= len(self.pages):
            raise PdfError("The PDF has no page %d." % n)
        return self.pages[n - 1]

    def get_object(self, ref):
        return self.fresh.get(ref.idnum)

    def add(self, obj) -> IndirectObject:
        ref = IndirectObject(self.next, 0, self)
        self.next += 1
        self.fresh[ref.idnum] = obj
        return ref

    def touch(self, ref) -> None:
        if ref.idnum not in self.fresh:
            self.changed[(ref.idnum, ref.generation)] = value(ref)

    def touch_root(self) -> DictionaryObject:
        ref = raw(self.reader.trailer, "/Root")
        self.touch(ref)
        return value(ref)

    def _body(self, obj, n: int, g: int) -> bytes:
        enc = self.reader._encryption
        if enc is not None:
            obj = enc.encrypt_object(obj, n, g)
        buf = io.BytesIO()
        obj.write_to_stream(buf)
        return buf.getvalue()

    def save(self, target: str) -> None:
        """Adds the changes to the end of the file, checks the result with a second reader, and only then puts it in place."""
        out = bytearray(self.data)
        if out[-1:] not in (b"\n", b"\r"):
            out += b"\n"
        where = {}
        for (n, g), obj in sorted([*self.changed.items(), *(((n, 0), o) for n, o in self.fresh.items())], key=lambda kv: kv[0]):
            where[n] = (len(out), g)
            out += b"%d %d obj\n" % (n, g) + self._body(obj, n, g) + b"\nendobj\n"
        if where:
            self._xref(out, where)
        put(bytes(out), target, self.password, len(self.pages))

    def _xref(self, out: bytearray, where: dict) -> None:
        tr = DictionaryObject()
        for k in ("/Root", "/Info", "/Encrypt"):
            v = raw(self.reader.trailer, k)
            if v is not None:
                tr[NameObject(k)] = v
        tr[name("ID")] = self._id(out)
        tr[name("Prev")] = NumberObject(self._start())
        at = len(out)
        if not self.table:
            where[self.next] = (at, 0)
            self.next += 1
        tr[name("Size")] = NumberObject(self.next)
        runs: list = []
        for n in sorted(where):
            if runs and runs[-1][-1] == n - 1:
                runs[-1].append(n)
            else:
                runs.append([n])
        if self.table:
            out += b"xref\n"
            for r in runs:
                out += b"%d %d\n" % (r[0], len(r)) + b"".join(b"%010d %05d n \n" % where[n] for n in r)
            buf = io.BytesIO()
            tr.write_to_stream(buf)
            out += b"trailer\n" + buf.getvalue()
        else:
            tr[name("Type")] = name("XRef")
            tr[name("W")] = nums((1, 5, 2))
            tr[name("Index")] = nums([v for r in runs for v in (r[0], len(r))])
            st = stream(tr, b"".join(b"\x01" + where[n][0].to_bytes(5, "big") + where[n][1].to_bytes(2, "big") for n in sorted(where)))
            buf = io.BytesIO()
            st.write_to_stream(buf)
            out += b"%d 0 obj\n" % (self.next - 1) + buf.getvalue() + b"\nendobj"
        out += b"\nstartxref\n%d\n%%%%EOF\n" % at

    def _id(self, out) -> ArrayObject:
        old = value(raw(self.reader.trailer, "/ID"))
        first = value(old[0]) if isinstance(old, ArrayObject) and old else None
        first = getattr(first, "original_bytes", None) or hashlib.md5(self.data[:4096]).digest()
        return ArrayObject([ByteStringObject(first), ByteStringObject(hashlib.md5(first + len(out).to_bytes(8, "big") + secrets.token_bytes(8)).digest())])


def put(data: bytes, target: str, password: str, pages: int) -> None:
    """Writes beside the target, reads it back with the other PDF library, then swaps it in: an old file is never lost to a bad one."""
    import pypdfium2 as pdfium

    with PDFIUM:
        try:
            pdf = pdfium.PdfDocument(data, password=password or None)
            n = len(pdf)
            pdf.close()
        except pdfium.PdfiumError as err:
            raise PdfError("The new PDF could not be read back and was not saved: %s" % err)
    if n != pages:
        raise PdfError("The new PDF has %d pages instead of %d and was not saved." % (n, pages))
    tmp = "%s.%s.part" % (target, secrets.token_hex(4))
    try:
        with open(tmp, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        if os.path.exists(target):
            import shutil

            shutil.copymode(target, tmp)
        os.replace(tmp, target)
    except OSError as err:
        raise PdfError("The PDF could not be saved: %s. The file that was there is unchanged." % (err.strerror or err))
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
