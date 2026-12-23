"""The outer layer of a JT file: header, table of contents, and the data segments, unpacked when they are asked for."""

import lzma
import os
import struct
import uuid
import zlib

MAX_FILE = 2 * 1024 * 1024 * 1024
MAX_SEGMENTS = 2_000_000
MAX_SEGMENT = 256 * 1024 * 1024
MAX_TOTAL = 2 * 1024 * 1024 * 1024
MAX_NUMBERS = 40_000_000
LZMA_MEMORY = 256 * 1024 * 1024
PACKED = {1, 2, 3, 4, 17, 18, 20, 23, 24, 30, 31}
SCENE, JT_BREP, PMI, META, SHAPE, XT_BREP, WIRE, XT_MULTI = 1, 2, 3, 4, 6, 17, 18, 30
END = "ffffffff-ffff-ffff-ffff-ffffffffffff"


class JtError(Exception):
    pass


class Cursor:
    """Reads numbers from bytes. Every count is held against what is left, so that a damaged file cannot ask for memory."""

    __slots__ = ("b", "i", "e", "major", "room")

    def __init__(self, data, major, order="<", at=0):
        self.b, self.i, self.e, self.major = data, at, order, major
        self.room = MAX_NUMBERS

    def spend(self, n):
        """Packed lists can be far longer than their bytes. What one segment may unpack to is limited."""
        self.room -= n
        if n < 0 or self.room < 0:
            raise JtError("A packed list has a length out of range.")
        return n

    def take(self, fmt):
        s = struct.Struct(self.e + fmt)
        try:
            v = s.unpack_from(self.b, self.i)
        except struct.error:
            raise JtError("The data ends early.")
        self.i += s.size
        return v

    def left(self):
        return len(self.b) - self.i

    def u8(self):
        return self.take("B")[0]

    def i16(self):
        return self.take("h")[0]

    def u16(self):
        return self.take("H")[0]

    def i32(self):
        return self.take("i")[0]

    def u32(self):
        return self.take("I")[0]

    def u64(self):
        return self.take("Q")[0]

    def f32(self):
        return self.take("f")[0]

    def f64(self):
        return self.take("d")[0]

    def count(self, size=1):
        n = self.i32()
        if n < 0 or n * size > self.left():
            raise JtError("A count is larger than the data that follows.")
        return n

    def many(self, code, n):
        if n < 0 or n * struct.calcsize("<" + code) > self.left():
            raise JtError("A list is longer than the data that follows.")
        return self.take("%d%s" % (n, code))

    def raw(self, n):
        if n < 0 or n > self.left():
            raise JtError("The data ends early.")
        v = self.b[self.i:self.i + n]
        self.i += n
        return v

    def guid(self):
        v = bytes(self.raw(16))
        return str(uuid.UUID(bytes_le=v) if self.e == "<" else uuid.UUID(bytes=v))

    def text(self):
        n = self.count(2)
        return bytes(self.raw(2 * n)).decode("utf-16-le" if self.e == "<" else "utf-16-be", "replace")

    def bytetext(self):
        return bytes(self.raw(self.count())).decode("latin-1")

    def version(self):
        """The number that precedes most groups of fields: absent in 8, two bytes in 9, one byte in 10."""
        return 0 if self.major < 9 else self.i16() if self.major == 9 else self.u8()


class Box:
    def __init__(self, path):
        size = os.path.getsize(path)
        if size > MAX_FILE:
            raise JtError("The file is larger than %d MB." % (MAX_FILE >> 20))
        with open(path, "rb") as fh:
            self.data = fh.read()
        head = self.data[:80]
        words = head.split()
        if len(self.data) < 105 or not head.startswith(b"Version ") or b"JT" not in head:
            raise JtError("It does not begin like a JT file.")
        try:
            self.version = words[1].decode("ascii")
            self.major, self.minor = (int(x) for x in self.version.split(".")[:2])
        except (ValueError, UnicodeDecodeError):
            raise JtError("Its version cannot be read.")
        if not 8 <= self.major <= 10:
            raise JtError("It has version %s; versions 8 to 10 are read." % self.version)
        self.writer = head[:75].decode("latin-1").split(self.version, 1)[1].strip()
        self.order = ">" if self.data[80] == 1 else "<"
        c = self.cursor(self.data, 85)
        at = c.u64() if self.major >= 10 else c.u32()
        self.root = c.guid()
        if at >= len(self.data):
            raise JtError("The table of contents lies outside the file.")
        c.i = at
        n = c.count(28)
        if n > MAX_SEGMENTS:
            raise JtError("The table of contents has too many entries.")
        self.toc = {}
        for _ in range(n):
            g = c.guid()
            off, length = (c.u64(), c.u32()) if self.major >= 10 else (c.u32(), c.u32())
            kind = c.u32() >> 24
            if off + 24 <= len(self.data):
                self.toc[g] = (off, min(length, len(self.data) - off), kind)
        self.spent = 0

    def cursor(self, data, at=0):
        return Cursor(data, self.major, self.order, at)

    def kinds(self, *kinds):
        return [g for g, row in self.toc.items() if row[2] in kinds]

    def segment(self, guid):
        """The content of a segment as a cursor, unpacked."""
        row = self.toc.get(guid)
        if row is None:
            raise JtError("A part of the file that is referred to is missing.")
        off, length, _ = row
        c = self.cursor(self.data, off + 16)
        kind = c.i32()
        body = memoryview(self.data)[off + 24:off + length]
        if kind not in PACKED:
            return self.cursor(body)
        c = self.cursor(body)
        c.u32()
        c.i32()
        how = c.u8()
        if how in (2, 3):
            return self.cursor(self.unpack(body[9:], how))
        return self.cursor(body[9:])

    def unpack(self, data, how):
        room = min(MAX_SEGMENT, MAX_TOTAL - self.spent)
        try:
            if how == 2:
                out = zlib.decompressobj().decompress(data, room)
            else:
                out = lzma.LZMADecompressor(memlimit=LZMA_MEMORY).decompress(data, room)
        except (zlib.error, lzma.LZMAError, EOFError, ValueError) as err:
            raise JtError("A packed part of the file is damaged (%s)." % err)
        self.spent += len(out)
        if len(out) >= room:
            raise JtError("The file unpacks to more than FormCAD takes.")
        return out

    def elements(self, c):
        """The objects of a list: type, and a cursor at the byte after the type. Stops at the mark that ends a list."""
        while c.left() >= 20:
            n = c.i32()
            if n < 16 or n > c.left():
                raise JtError("An object is longer than the data that follows.")
            end = c.i + n
            g = c.guid()
            if g == END:
                c.i = end
                return
            yield g, self.cursor(c.b[c.i:end])
            c.i = end
