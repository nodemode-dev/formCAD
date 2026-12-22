import struct
import time

from app.interchange.xt.schema import BASE, EARLIER, fields

MAX_NODES = 4_000_000
MAX_RUN = 20_000_000
NULL_INT = -32764
NULL_REAL = -3.14158e13
SECONDS = 240.0
REALS = {"f": 1, "i": 2, "v": 3, "h": 3, "b": 6}


class XtError(Exception):
    pass


class Node:
    __slots__ = ("type", "v", "at")

    def __init__(self, type_, v, at):
        self.type, self.v, self.at = type_, v, at

    def __getitem__(self, name):
        return self.v[self.at[name]]

    def get(self, name, default=None):
        i = self.at.get(name)
        return default if i is None else self.v[i]


class Binary:
    """Neutral binary: big-endian, small indices in two bytes, larger ones in four."""

    def __init__(self, data, pos=0):
        self.b = data
        self.i = pos

    def _take(self, fmt, n):
        try:
            v = struct.unpack_from(fmt, self.b, self.i)
        except struct.error:
            raise XtError("The data ends early.")
        self.i += n
        return v

    def byte(self):
        return self._take(">B", 1)[0]

    def short(self):
        return self._take(">h", 2)[0]

    def int(self):
        return self._take(">i", 4)[0]

    def index(self):
        r = self._take(">h", 2)[0]
        q = 0
        if r < 0:
            q = self._take(">h", 2)[0]
            r = -r
        return q * 32767 + r - 1

    def chars(self, n):
        if n < 0 or self.i + n > len(self.b):
            raise XtError("The data ends early.")
        s = self.b[self.i:self.i + n].decode("latin-1")
        self.i += n
        return s

    def word(self):
        return self.chars(self.byte())

    def flag(self):
        return self.byte()

    def char(self):
        return self.chars(1)

    def run(self, code, n):
        if n < 0 or n > MAX_RUN:
            raise XtError("A run is longer than the data allows.")
        k = REALS.get(code)
        if k:
            v = self._take(">%dd" % (n * k), 8 * n * k)
            v = [None if x == NULL_REAL else x for x in v]
            return v if k == 1 else [None if v[j] is None else tuple(v[j:j + k]) for j in range(0, n * k, k)]
        if code in "p":
            return [self.index() for _ in range(n)]
        if code in "dt":
            return [None if x == NULL_INT else x for x in self._take(">%di" % n, 4 * n)]
        if code in "nw":
            return list(self._take(">%dh" % n, 2 * n))
        if code in "ul":
            return list(self._take(">%dB" % n, n))
        if code == "c":
            return list(self.chars(n))
        raise XtError("The data uses an unknown field type.")

    def header(self):
        n = self.short()
        version = self.chars(n)
        return version, self.chars(self.int())


class Text:
    """The text form: numbers end with a space, characters and logicals do not, and a question mark is an unset value.
    Line ends mean nothing, but a line cut short lost the space at its end on the way."""

    def __init__(self, data, pos=0):
        lines = data[pos:].decode("latin-1").replace("\r", "").split("\n")
        wide = max(map(len, lines))
        self.b = "".join(x if len(x) == wide or x.endswith(" ") or y.startswith(" ") else x + " " for x, y in zip(lines, lines[1:] + [" "]))
        self.i = 0

    def token(self):
        b, i = self.b, self.i
        while i < len(b) and b[i] == " ":
            i += 1
        if i >= len(b):
            raise XtError("The data ends early.")
        if b[i] == "?":
            self.i = i + 1
            return None
        j = b.find(" ", i)
        j = len(b) if j < 0 else j
        self.i = j + 1
        return b[i:j]

    def int(self):
        t = self.token()
        if t is None:
            return NULL_INT
        try:
            return int(t)
        except ValueError:
            raise XtError("A number was expected.")

    short = byte = index = int

    def chars(self, n):
        if n < 0 or n > len(self.b) - self.i:
            raise XtError("The data ends early.")
        out, b, i = [], self.b, self.i
        while len(out) < n:
            if i >= len(b):
                raise XtError("The data ends early.")
            c = b[i]
            i += 1
            if c == "\\" and i < len(b):
                e = b[i]
                i += 1
                if e == "9":
                    out.extend(" " * 9)
                    continue
                c = {"0": "\0", "n": "\n", "r": "\r"}.get(e, e)
            out.append(c)
        self.i = i
        return "".join(out[:n])

    def word(self):
        return self.chars(self.int())

    def flag(self):
        return 1 if self.chars(1) == "T" else 0

    def char(self):
        return self.chars(1)

    def real(self):
        t = self.token()
        if t is None:
            return None
        try:
            return float(t)
        except ValueError:
            raise XtError("A number was expected.")

    def run(self, code, n):
        if n < 0 or n > MAX_RUN or n > len(self.b):
            raise XtError("A run is longer than the data allows.")
        k = REALS.get(code)
        if k == 1:
            return [self.real() for _ in range(n)]
        if k:
            out = []
            for _ in range(n):
                first = self.real()
                out.append(None if first is None else (first,) + tuple(self.real() or 0.0 for _ in range(k - 1)))
            return out
        if code == "c":
            return list(self.chars(n))
        if code == "l":
            return [self.flag() for _ in range(n)]
        v = [self.int() for _ in range(n)]
        return [None if x == NULL_INT else x for x in v] if code in "dt" else v

    def header(self):
        version = self.chars(self.int())
        return version, self.chars(self.int())


class Part:
    """One transmitted part, partition or list of parts: its nodes by index."""

    def __init__(self, version, schema, nodes, unread=0):
        self.version, self.schema, self.nodes, self.unread = version, schema, nodes, unread

    def get(self, i):
        return self.nodes.get(i) if i and i > 0 else None

    def chain(self, i, step="next", limit=MAX_NODES):
        seen = set()
        while i and i > 0 and i not in seen and len(seen) < limit:
            n = self.nodes.get(i)
            if n is None:
                return
            seen.add(i)
            yield i, n
            i = n.get(step)


def _field(r):
    name = r.word()
    cls = r.short()
    n = r.index() if isinstance(r, Binary) else r.int()
    code = "p" if cls else r.word()
    if n == 1:
        r.flag()
    if len(code) != 1 or n < 0 or n > 4096:
        raise XtError("The embedded layout is damaged.")
    return name, code, n


def _layout(r, kind):
    """The fields of a node type, from the base schema and the changes written before the first node of that type."""
    base = BASE.get(kind)
    count = r.byte()
    if base is None:
        if count == 255 or count > 250:
            raise XtError("The data holds a node type this reader does not know (%d)." % kind)
        r.word()
        r.word()
        return [_field(r) for _ in range(count)]
    old = fields(base[1])
    if count == 255:
        return old
    out, k = [], 0
    for _ in range(2 * 256):
        op = r.char()
        if op == "Z":
            if len(out) != count:
                raise XtError("The embedded layout of node type %d does not add up." % kind)
            return out
        if op in "CD":
            if k >= len(old):
                raise XtError("The embedded layout of node type %d does not fit the base." % kind)
            if op == "C":
                out.append(old[k])
            k += 1
        elif op in "IA":
            out.append(_field(r))
        else:
            break
    raise XtError("The embedded layout of node type %d is damaged." % kind)


def start_of(data):
    """The reader and position for XT data that may carry the file header lines first."""
    head = data[:16384]
    if head.lstrip()[:2] == b"**":
        k = head.find(b"**END_OF_HEADER")
        if k < 0:
            raise XtError("The file header does not end.")
        nl = head.find(b"\n", k)
        if nl < 0:
            raise XtError("The file header does not end.")
        pos = nl + 1
    else:
        pos = 0
    if data[pos:pos + 4] == b"PS\0\0":
        r = Binary(data, pos + 4)
    elif data[pos:pos + 1] == b"T":
        r = Text(data, pos + 1)
    elif data[pos:pos + 1] == b"B" or data[pos:pos + 2] == b"PS":
        raise XtError("The data is in the machine-bound binary form, which only the machine type that wrote it reads. Save it as neutral binary or as text.")
    else:
        raise XtError("The data does not start like an XT file.")
    return r


def parse(data):
    r = start_of(data)
    version, schema = r.header()
    if "TRANSMIT FILE" not in version or not schema.startswith("SCH_"):
        raise XtError("The data does not name its version.")
    words = schema.split("_")
    embedded = len(words) == 4
    old = EARLIER if words[-1].isdigit() and int(words[-1]) < 13000 else None
    if embedded:
        r.short()
    user = r.int()
    if user < 0 or user > 16:
        raise XtError("The header is damaged.")
    layouts, nodes = {}, {}
    until = time.monotonic() + SECONDS
    while True:
        kind = r.short()
        if kind == 1:
            break
        lay = layouts.get(kind)
        if lay is None:
            if embedded:
                f = _layout(r, kind)
            elif kind in BASE:
                f = fields((old.get(kind) if old else None) or BASE[kind][1])
            else:
                raise XtError("The data holds a node type this reader does not know (%d)." % kind)
            lay = layouts[kind] = (f, bool(f) and f[-1][2] == 1, {n: i for i, (n, _, _) in enumerate(f)})
        f, varies, at = lay
        length = r.int() if varies else 0
        index = r.index()
        v = []
        for name, code, n in f:
            if n == 0:
                v.append(r.run(code, 1)[0])
            elif n == 1:
                v.append(r.run(code, length))
            else:
                v.append(r.run(code, n))
        if user:
            r.run("d", user)
        nodes[index] = Node(kind, v, at)
        if len(nodes) > MAX_NODES or (len(nodes) % 1000 == 0 and time.monotonic() > until):
            raise XtError("The data is too large to read here.")
    return Part(version, schema, nodes)
