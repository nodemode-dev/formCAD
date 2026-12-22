"""The class descriptions that a Revit file carries: names, parents and typed fields. They change with every version, so
nothing about a class is fixed here."""

import struct

from app.interchange.errors import InterchangeError

FIRST = 12
MAX_CLASSES = 20000
OBJECT, NESTED = 14, 13


class Class:
    __slots__ = ("name", "number", "parent", "version", "fields", "chain")

    def __init__(self, name, number):
        self.name = name
        self.number = number
        self.parent = 0
        self.version = 0
        self.fields = []
        self.chain = None


class Schema:
    def __init__(self, data: bytes):
        self.b = data
        self.p = 0
        self.classes = {}
        self.names = {}
        self.depth = 0
        try:
            while self.p + 12 <= len(data) and data[self.p + 2:self.p + 4] != b"\0\0":
                self.one()
        except (struct.error, RecursionError, UnicodeDecodeError) as err:
            raise InterchangeError("The class table of the Revit file is damaged (%s)." % err, "badfile")
        self.b = b""

    def take(self, fmt: str):
        s = struct.unpack_from(fmt, self.b, self.p)
        self.p += struct.calcsize(fmt)
        return s if len(s) > 1 else s[0]

    def text(self, n: int) -> str:
        if n >= 1000 or self.p + n > len(self.b):
            raise struct.error("a name is too long")
        self.p += n
        return self.b[self.p - n:self.p].decode("latin-1")

    def ref(self) -> int:
        tag = self.take("<H")
        if tag & 0x8000:
            if (tag & 0x7FFF) != FIRST + len(self.classes):
                raise struct.error("a class number is out of order")
            self.one()
        return tag & 0x7FFF

    def one(self) -> None:
        self.depth += 1
        if self.depth > 200 or len(self.classes) > MAX_CLASSES:
            raise struct.error("too many classes")
        _zero, n = self.take("<HH")
        c = Class(self.text(n), FIRST + len(self.classes))
        self.classes[c.number] = c
        self.names[c.name] = c
        c.parent = self.ref()
        c.version, count = self.take("<II")
        if count > 5000:
            raise struct.error("a class has too many fields")
        for _ in range(count):
            name = self.text(self.take("<I"))
            c.fields.append((name, self.type()))
        extra = self.take("<I")
        self.p += 16 * extra
        self.depth -= 1

    def type(self) -> tuple:
        """Kind, form, fixed count and what is inside: a class number or another type."""
        kind, form, _x = self.take("<BBH")
        count = self.take("<I") if (form & 0xF0) == 0x10 else None
        inner = None
        if kind == OBJECT and (form & 15) == 0:
            inner = self.ref()
        if kind == NESTED:
            self.text(self.take("<I"))
            inner = self.type()
            if inner[0] == OBJECT and (inner[1] & 15) == 0:
                self.ref()
        return kind, form, count, inner

    def lineage(self, number: int) -> tuple:
        """The names of a class and its parents, nearest first."""
        out = []
        while number and number in self.classes and len(out) < 100:
            c = self.classes[number]
            out.append(c.name)
            number = c.parent
        return tuple(out)

    def fields(self, number: int) -> list:
        """All fields, those of the oldest parent first."""
        c = self.classes.get(number)
        if c is None:
            raise ValueError("class %d is not described" % number)
        if c.chain is None:
            c.chain = (self.fields(c.parent) if c.parent else []) + c.fields
        return c.chain
