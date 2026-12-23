"""The archive both Grasshopper forms hold: named chunks with typed items and more chunks inside. The .ghx form is XML, the .gh
form is the same tree in deflated binary. The type numbers are the ones the XML form names."""

import base64
import struct

from app.interchange import compound, safexml
from app.interchange.errors import InterchangeError

MAX_PLAIN = 256 * 1024 * 1024
MAX_PARTS = 2_000_000
MAX_DEPTH = 64
NUMBERS = {2: "<B", 3: "<i", 4: "<q", 5: "<f", 6: "<d", 8: "<q"}
RUNS = {30: "<2i", 31: "<2f", 32: "<2i", 33: "<2f", 34: "<4i", 35: "<4f", 50: "<2d", 51: "<3d", 52: "<4d", 60: "<2d", 61: "<4d", 70: "<6d", 71: "<6d", 72: "<9d", 80: "<3i"}
XML_RUN = {30: "XY", 31: "XY", 32: "WH", 33: "WH", 34: "XYWH", 35: "XYWH", 50: "xy", 51: "xyz", 52: "xyzw"}


class Chunk:
    __slots__ = ("name", "index", "items", "chunks")

    def __init__(self, name, index):
        self.name, self.index, self.items, self.chunks = name, index, {}, []

    def get(self, name, default=None, index=None):
        rows = self.items.get(name)
        if not rows:
            return default
        return rows.get(index, default) if index is not None else next(iter(rows.values()))

    def child(self, name, index=None):
        return next((c for c in self.chunks if c.name == name and (index is None or c.index == index)), None)

    def all(self, name):
        return [c for c in self.chunks if c.name == name]


class Reader:
    def __init__(self, data):
        self.b, self.i, self.parts = data, 0, 0

    def take(self, fmt):
        try:
            v = struct.unpack_from(fmt, self.b, self.i)
        except struct.error:
            raise InterchangeError("The Grasshopper file ends early.", "damaged")
        self.i += struct.calcsize(fmt)
        return v

    def text(self):
        n = shift = 0
        while True:
            c = self.take("<B")[0]
            n |= (c & 127) << shift
            shift += 7
            if not c & 128:
                break
            if shift > 28:
                raise InterchangeError("The Grasshopper file is damaged.", "damaged")
        return self.raw(n).decode("utf-8", "replace")

    def raw(self, n):
        if n < 0 or self.i + n > len(self.b):
            raise InterchangeError("The Grasshopper file ends early.", "damaged")
        s = self.b[self.i : self.i + n]
        self.i += n
        return s

    def value(self, kind):
        if kind == 1:
            return bool(self.take("<B")[0])
        if kind in NUMBERS:
            return self.take(NUMBERS[kind])[0]
        if kind == 7:
            return self.raw(16)
        if kind == 9:
            a, b, c = self.take("<IHH")
            d = self.raw(8)
            return "%08x-%04x-%04x-%s-%s" % (a, b, c, d[:2].hex(), d[2:].hex())
        if kind == 10:
            return self.text()
        if kind == 20:
            return self.raw(self.take("<i")[0])
        if kind == 21:
            return self.take("<%dd" % self.count(8))
        if kind == 36:
            b, g, r, a = self.raw(4)
            return a, r, g, b
        if kind == 37:
            return self.raw(self.take("<i")[0])
        if kind in RUNS:
            return self.take(RUNS[kind])
        raise InterchangeError("The Grasshopper file holds a value of an unknown type (%d)." % kind, "damaged")

    def count(self, size):
        n = self.take("<i")[0]
        if n < 0 or self.i + n * size > len(self.b):
            raise InterchangeError("The Grasshopper file is damaged.", "damaged")
        return n

    def chunk(self, depth=0):
        name = self.text()
        out = Chunk(name, self.take("<i")[0])
        items, chunks = self.take("<ii")
        self.parts += max(items, 0) + max(chunks, 0)
        if min(items, chunks) < 0 or self.parts > MAX_PARTS or depth > MAX_DEPTH:
            raise InterchangeError("The Grasshopper file is damaged.", "damaged")
        for _ in range(items):
            key = self.text()
            index, kind = self.take("<ii")
            out.items.setdefault(key, {})[index] = self.value(kind)
        for _ in range(chunks):
            out.chunks.append(self.chunk(depth + 1))
        return out


def number(text, make=float):
    try:
        return make((text or "0").strip())
    except ValueError:
        return make(0)


def xml_value(e, kind):
    text = e.text or ""
    if kind == 1:
        return text.strip().lower() == "true"
    if kind in (2, 3, 4, 8):
        return number(text, int)
    if kind in (5, 6):
        return number(text)
    if kind == 36:
        for c in e:
            if safexml.tag(c) == "ARGB":
                return tuple((number(x, int) for x in (c.text or "").split(";"))) or (255, 0, 0, 0)
        return (255, 0, 0, 0)
    if kind in (20, 37):
        try:
            return base64.b64decode("".join((c.text or "") for c in e) or text)
        except ValueError:
            return b""
    if kind in RUNS:
        return tuple(number(c.text) for c in e)
    return text


def from_xml(e, depth=0):
    if depth > MAX_DEPTH:
        raise InterchangeError("The Grasshopper file is damaged.", "damaged")
    out = Chunk(e.get("name") or "", number(e.get("index") or "-1", int))
    for part in e:
        kind = safexml.tag(part)
        if kind == "items":
            for it in part:
                code = number(it.get("type_code") or "10", int)
                out.items.setdefault(it.get("name") or "", {})[number(it.get("index") or "-1", int)] = xml_value(it, code)
        elif kind == "chunks":
            for c in part:
                out.chunks.append(from_xml(c, depth + 1))
    return out


def load(path):
    data = compound.load(path, MAX_PLAIN)
    head = data[:64].lstrip(b"\xef\xbb\xbf \r\n\t")
    if head.startswith(b"<"):
        root = safexml.parse(data)
        if root is None or safexml.tag(root) != "Archive":
            raise InterchangeError("The file is not a Grasshopper definition.", "unknown")
        return from_xml(root)
    return Reader(compound.inflate(data, MAX_PLAIN, -15)).chunk()
