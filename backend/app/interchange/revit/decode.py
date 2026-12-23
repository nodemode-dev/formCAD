"""Reads one element record with the help of the file's own class descriptions. An object that is owned through a pointer
is not stored in place: it follows after the object that is being read, in the order in which the pointers were met."""

import struct
from collections import deque

from app.interchange.revit.schema import NESTED, OBJECT

FLAT = {1: "B", 2: "B", 3: "h", 4: "i", 5: "I", 6: "f", 7: "d", 10: "q", 11: "q"}
SIZES = {k: struct.calcsize("<" + v) for k, v in FLAT.items()}
MAX_DEPTH = 40


class Bad(ValueError):
    pass


class Obj(dict):
    """An object: its fields, its class name in `kind`, and the number other objects call it by in `num`."""
    __slots__ = ("kind", "num")


class Decoder:
    def __init__(self, schema):
        self.schema = schema
        self.plans = {}

    def plan(self, number: int) -> list:
        """The fields of a class, runs of plain numbers taken together."""
        got = self.plans.get(number)
        if got is not None:
            return got
        out, run = [], []

        def close():
            if run:
                names = [(n, c) for n, _k, c in run]
                out.append(("run", struct.Struct("<" + "".join("%d%s" % (c or 1, FLAT[k]) for _n, k, c in run)), names))
                run.clear()

        for name, (kind, form, count, inner) in self.schema.fields(number):
            group = form & 0xF0
            if kind in FLAT and group in (0, 0x10):
                run.append((name, kind, count if group == 0x10 else None))
                continue
            if kind == OBJECT and group == 0 and (form & 15) not in (0, 1, 2):
                run.append((name, 4, None))
                continue
            close()
            out.append((name, kind, form, count, inner))
        close()
        self.plans[number] = out
        return out

    def start(self, data, at: int, end: int) -> None:
        self.b, self.p, self.end = data, at, end
        self.later = deque()
        self.numbered = {}
        self.depth = 0
        self.all = []

    def read(self, data, at: int, end: int, number: int) -> Obj:
        self.start(data, at, end)
        try:
            top = self.obj(number)
            while self.later:
                o, num = self.later.popleft()
                self.fill(o, num)
        except (struct.error, IndexError) as err:
            raise Bad(str(err))
        if self.p != self.end:
            raise Bad("%d bytes are left over" % (self.end - self.p))
        return top

    def loose(self, data, at: int, end: int, number: int) -> Obj:
        """The record as far as it can be followed. Data of add-on programs stands in the middle of some records in a form
        of its own; the record's own fields and what they point at directly come before it."""
        self.start(data, at, end)
        try:
            top = self.obj(number)
        except (struct.error, IndexError) as err:
            raise Bad(str(err))
        while self.later:
            o, num = self.later.popleft()
            try:
                self.fill(o, num)
            except (Bad, struct.error, IndexError):
                o.clear()
                o.kind = ""
                break
        return top

    def head(self, data, at: int, end: int, number: int) -> Obj:
        """Only the fields of the record itself, without what its pointers own."""
        self.start(data, at, end)
        try:
            return self.obj(number)
        except (struct.error, IndexError) as err:
            raise Bad(str(err))

    def obj(self, number: int) -> Obj:
        o = Obj()
        o.num = 0
        self.fill(o, number)
        return o

    def fill(self, o: Obj, number: int) -> None:
        c = self.schema.classes.get(number)
        if c is None:
            raise Bad("class %d is not described" % number)
        o.kind = c.name
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise Bad("nested too deeply")
        for row in self.plan(number):
            if row[0] == "run":
                form, names = row[1], row[2]
                vals = form.unpack_from(self.b, self.p)
                self.p += form.size
                if self.p > self.end:
                    raise Bad("the record ends too early")
                i = 0
                for name, count in names:
                    if count is None:
                        o[name] = vals[i]
                        i += 1
                    else:
                        o[name] = vals[i:i + count]
                        i += count
            else:
                name, kind, form, count, inner = row
                o[name] = self.value(kind, form, count, inner)
        self.depth -= 1

    def number(self) -> int:
        n = struct.unpack_from("<I", self.b, self.p)[0]
        self.p += 4
        if n > self.end - self.p:
            raise Bad("a count is impossible")
        return n

    def pointer(self):
        num = struct.unpack_from("<i", self.b, self.p)[0]
        self.p += 4
        if num == 0:
            return None
        cls = struct.unpack_from("<H", self.b, self.p)[0]
        self.p += 2
        o = Obj()
        o.num = num if num > 0 else 0
        o.kind = ""
        if num > 0:
            self.numbered[num] = o
        self.later.append((o, cls))
        return o

    def value(self, kind: int, form: int, count, inner):
        group = form & 0xF0
        if group == 0x50:
            count = self.number()
        elif group != 0x10:
            return self.single(kind, form, inner)
        if kind in FLAT:
            size = SIZES[kind] * count
            if self.p + size > self.end:
                raise Bad("the record ends too early")
            out = struct.unpack_from("<%d%s" % (count, FLAT[kind]), self.b, self.p)
            self.p += size
            return out
        return [self.single(kind, form, inner) for _ in range(count)]

    def single(self, kind: int, form: int, inner):
        if kind == OBJECT:
            way = form & 15
            if way == 0:
                return self.obj(inner)
            if way in (1, 2):
                return self.pointer()
            if way == 4:
                raise Bad("a pointer of an unknown form")
            v = struct.unpack_from("<i", self.b, self.p)[0]
            self.p += 4
            return v
        if kind == 8:
            n = self.number()
            if self.p + 2 * n > self.end:
                raise Bad("a text is cut short")
            s = bytes(self.b[self.p:self.p + 2 * n]).decode("utf-16-le", "replace")
            self.p += 2 * n
            return s
        if kind == NESTED:
            return self.value(*inner)
        if kind == 9:
            self.p += 16
            return bytes(self.b[self.p - 16:self.p])
        if kind in FLAT:
            v = struct.unpack_from("<" + FLAT[kind], self.b, self.p)[0]
            self.p += SIZES[kind]
            return v
        raise Bad("a field of an unknown kind (%d)" % kind)


def bare(x):
    """What an object with a single field holds."""
    while isinstance(x, dict) and len(x) == 1:
        x = next(iter(x.values()))
    return x


def ident(x) -> int:
    """The number inside an element id."""
    while isinstance(x, dict):
        x = next(iter(x.values()), -1)
    return int(x) if isinstance(x, (int, float)) else -1
