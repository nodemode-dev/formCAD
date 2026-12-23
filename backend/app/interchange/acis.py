import base64
import hashlib
import math
import re
import struct
import time
from collections import OrderedDict

import numpy as np

TYPES = ("REGION", "3DSOLID", "BODY")
TWO_PI = 2.0 * math.pi
EDGE_LIMIT = 4000
POINT_LIMIT = 2_000_000
BUDGET = 20.0


class AcisError(Exception):
    pass


class Ptr(int):
    pass


class Flag(int):
    pass


class Text(str):
    pass


class Mark:
    __slots__ = ("s",)

    def __init__(self, s):
        self.s = s

    def __repr__(self):
        return self.s


OPEN = Mark("{")
CLOSE = Mark("}")
WORDS = {"forward": 0, "reversed": 1, "forward_v": 0, "reverse_v": 1, "reversed_v": 1, "single": 0, "double": 1, "out": 0, "in": 1, "I": 0, "F": 1, "T": 0}
BOOL_TEXT = {0x0B: 0, 0x0A: 1}


def _num(tok):
    try:
        v = int(tok)
        return -0.0 if v == 0 and tok.startswith("-") else v
    except ValueError:
        pass
    try:
        return float(tok)
    except ValueError:
        return None


class Model:
    def __init__(self, version, header, records, subs):
        self.version = version
        self.header = header
        self.records = records
        self.subs = subs
        self.extras = False
        self.skip = 2
        for name, toks in records:
            if name == "body":
                self.extras = len(toks) > 2 and not isinstance(toks[1], Ptr) and isinstance(toks[1], int)
                if self.extras and len(toks) > 3 and isinstance(toks[2], int) and not isinstance(toks[2], (Ptr, Flag)) and isinstance(toks[3], Ptr):
                    self.skip = 3
                break
        self.cache = {}

    def kind(self, i):
        if i < 0 or i >= len(self.records):
            return ""
        return self.records[i][0]

    def cur(self, i):
        name, toks = self.records[i]
        c = Cur(toks, self)
        c.ptr()
        if self.extras:
            c.i += 1 if name == "transform" else (self.skip if not name.endswith("attrib") or self.skip == 2 else 1)
        return c


class Cur:
    __slots__ = ("t", "i", "m")

    def __init__(self, toks, model=None, i=0):
        self.t = toks
        self.i = i
        self.m = model

    def more(self):
        return self.i < len(self.t)

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else None

    def take(self):
        if self.i >= len(self.t):
            raise AcisError("A record ended early.")
        v = self.t[self.i]
        self.i += 1
        return v

    def ptr(self):
        v = self.take()
        if isinstance(v, Ptr):
            return int(v)
        raise AcisError("Expected a reference, found %r." % (v,))

    def num(self):
        v = self.take()
        if isinstance(v, (int, float)) and not isinstance(v, (Ptr, Flag)):
            return float(v)
        raise AcisError("Expected a number, found %r." % (v,))

    def vec(self):
        return np.array([self.num(), self.num(), self.num()], dtype=float)

    def flag(self):
        v = self.take()
        if isinstance(v, Flag):
            return int(v)
        if isinstance(v, str) and v in WORDS:
            return WORDS[v]
        if isinstance(v, int) and not isinstance(v, Ptr) and v in (0, 1):
            return int(v)
        raise AcisError("Expected a flag, found %r." % (v,))

    def word(self):
        v = self.take()
        if isinstance(v, (Mark, Ptr)):
            raise AcisError("Expected a word, found %r." % (v,))
        return v

    def bound(self):
        if self.flag() == 1:
            return self.num()
        return None

    def interval(self):
        return self.bound(), self.bound()

    def is_flag(self, ints=False):
        v = self.peek()
        if ints and isinstance(v, int) and not isinstance(v, Ptr) and v in (0, 1):
            return True
        return isinstance(v, Flag) or (isinstance(v, str) and v in WORDS)

    def is_num(self):
        v = self.peek()
        return isinstance(v, (int, float)) and not isinstance(v, (Ptr, Flag))

    def sub(self):
        v = self.take()
        if v is not OPEN:
            raise AcisError("Expected a subtype.")
        start = self.i
        depth = 1
        while depth:
            w = self.take()
            if w is OPEN:
                depth += 1
            elif w is CLOSE:
                depth -= 1
        inner = self.t[start:self.i - 1]
        if len(inner) >= 2 and inner[0] == "ref" and self.m is not None:
            k = int(inner[1])
            if 0 <= k < len(self.m.subs):
                return self.m.subs[k]
        return inner


def _collect_subs(records):
    subs = []
    for _, toks in records:
        stack = []
        for i, t in enumerate(toks):
            if t is OPEN:
                if i + 1 < len(toks) and toks[i + 1] == "ref":
                    stack.append(None)
                    continue
                stack.append(len(subs))
                subs.append((toks, i + 1))
            elif t is CLOSE and stack:
                k = stack.pop()
                if k is None:
                    continue
                src, s = subs[k]
                subs[k] = src[s:i]
    return [s if isinstance(s, list) else [] for s in subs]


def _end_name(name):
    return name.startswith("End-of-ACIS") or name.startswith("End-of-ASM")


def parse_sat(text):
    if isinstance(text, (list, tuple)):
        text = "\n".join(str(x) for x in text)
    n = len(text)
    i = 0

    def skip():
        nonlocal i
        while i < n and text[i] in " \t\r\n":
            i += 1

    def word():
        nonlocal i
        skip()
        s = i
        while i < n and text[i] not in " \t\r\n":
            i += 1
        return text[s:i]

    def counted():
        nonlocal i
        k = int(word().lstrip("@"))
        if i < n and text[i] == " ":
            i += 1
        s = text[i:i + k]
        i += k
        return s

    try:
        head = [int(word()) for _ in range(4)]
    except ValueError:
        raise AcisError("The SAT header is damaged.")
    version = head[0]
    header = {"version": version, "records": head[1], "bodies": head[2], "flags": head[3]}
    mark = i
    probe = word()
    i = mark
    if _num(probe.lstrip("@")) is not None:
        try:
            header["product"] = counted()
            header["acis"] = counted()
            header["date"] = counted()
            header["units"] = float(word())
            header["resabs"] = float(word())
            header["resnor"] = float(word())
        except (ValueError, IndexError):
            raise AcisError("The SAT header is damaged.")
    else:
        header.update({"product": "", "acis": "", "date": "", "units": 1.0, "resabs": 1e-06, "resnor": 1e-10, "short": True})
    records = []
    toks = []
    name = None
    history = False
    while True:
        skip()
        if i >= n:
            break
        c = text[i]
        if c == "@":
            i += 1
            k = 0
            s = i
            while i < n and text[i].isdigit():
                i += 1
            k = int(text[s:i] or 0)
            if i < n and text[i] == " ":
                i += 1
            tok = Text(text[i:i + k])
            i += k
            if name is not None:
                toks.append(tok)
            continue
        w = word()
        if name is None:
            if w.startswith("-") and w[1:].isdigit():
                continue
            if history:
                if w.startswith("End-of-ACIS-History"):
                    history = False
                continue
            if w.startswith("Begin-of-ACIS-History"):
                history = True
                continue
            if _end_name(w):
                break
            if w in ("T", "F") and not records:
                continue
            name = w
            toks = []
            continue
        if w == "#":
            records.append((name, toks))
            name = None
        elif w.startswith("$") and (w[1:].lstrip("-").isdigit()):
            toks.append(Ptr(int(w[1:])))
        elif w == "{":
            toks.append(OPEN)
        elif w == "}":
            toks.append(CLOSE)
        else:
            v = _num(w)
            toks.append(w if v is None or w in WORDS else v)
    return Model(version, header, records, _collect_subs(records))


SAB_MAGIC = (b"ACIS BinaryFile", b"ASM BinaryFile4", b"ASM BinaryFile8")


def is_sab(data):
    return isinstance(data, (bytes, bytearray, memoryview)) and bytes(data[:15]) in SAB_MAGIC


def parse_sab(data):
    b = bytes(data)
    if b[:15] not in SAB_MAGIC:
        raise AcisError("The ACIS binary data has an unknown header.")
    wide = b[:15] == b"ASM BinaryFile8"
    i = 15
    version, nrec, nbody, flags = struct.unpack_from("<4i", b, i)
    i += 16
    n = len(b)

    def tag():
        nonlocal i
        t = b[i]
        i += 1
        if t in (0x07, 0x0D, 0x0E):
            k = b[i]
            i += 1
            v = b[i:i + k].decode("utf-8", "replace")
            i += k
        elif t == 0x08:
            k = struct.unpack_from("<H", b, i)[0]
            i += 2
            v = b[i:i + k].decode("utf-8", "replace")
            i += k
        elif t in (0x09, 0x12):
            k = struct.unpack_from("<I", b, i)[0]
            i += 4
            v = b[i:i + k].decode("utf-8", "replace")
            i += k
        elif t == 0x04:
            if wide:
                v = struct.unpack_from("<q", b, i)[0]
                i += 8
            else:
                v = struct.unpack_from("<i", b, i)[0]
                i += 4
        elif t in (0x0C, 0x15):
            v = struct.unpack_from("<i", b, i)[0]
            i += 4
        elif t == 0x17:
            v = struct.unpack_from("<q", b, i)[0]
            i += 8
        elif t == 0x02:
            v = b[i]
            i += 1
        elif t == 0x03:
            v = struct.unpack_from("<h", b, i)[0]
            i += 2
        elif t == 0x05:
            v = struct.unpack_from("<f", b, i)[0]
            i += 4
        elif t == 0x06:
            v = struct.unpack_from("<d", b, i)[0]
            i += 8
        elif t in (0x13, 0x14):
            v = struct.unpack_from("<3d", b, i)
            i += 24
        elif t == 0x16:
            v = struct.unpack_from("<2d", b, i)
            i += 16
        elif t in (0x0A, 0x0B, 0x0F, 0x10, 0x11):
            v = None
        else:
            raise AcisError("Unknown ACIS binary tag 0x%02X at byte %d." % (t, i - 1))
        return t, v

    try:
        header = {"version": version, "records": nrec, "bodies": nbody, "flags": flags}
        header["product"] = tag()[1]
        header["acis"] = tag()[1]
        header["date"] = tag()[1]
        header["units"] = float(tag()[1])
        tag()
        tag()
        records = []
        while i < n:
            parts = []
            t, v = tag()
            while t == 0x0E:
                parts.append(v)
                t, v = tag()
            if t != 0x0D:
                raise AcisError("An ACIS binary record has no name.")
            parts.append(v)
            name = "-".join(parts)
            if _end_name(name):
                break
            toks = []
            pend = []
            while True:
                t, v = tag()
                if t == 0x11:
                    break
                if t == 0x0E:
                    pend.append(v)
                    continue
                if t == 0x0D:
                    toks.append("-".join(pend + [v]))
                    pend = []
                    continue
                if t == 0x0C:
                    toks.append(Ptr(v))
                elif t in (0x13, 0x14, 0x16):
                    toks.extend(float(x) for x in v)
                elif t in (0x0A, 0x0B):
                    toks.append(Flag(BOOL_TEXT[t]))
                elif t == 0x0F:
                    toks.append(OPEN)
                elif t == 0x10:
                    toks.append(CLOSE)
                elif t == 0x15:
                    toks.append(Flag(v))
                elif t in (0x05, 0x06):
                    toks.append(float(v))
                elif t in (0x07, 0x08, 0x09, 0x12):
                    toks.append(Text(v))
                else:
                    toks.append(v)
            records.append((name, toks))
    except (struct.error, IndexError):
        raise AcisError("The ACIS binary data is truncated.")
    return Model(version, header, records, _collect_subs(records))


def parse(data):
    if isinstance(data, Model):
        return data
    if is_sab(data):
        return parse_sab(data)
    if isinstance(data, (bytes, bytearray)):
        data = bytes(data).decode("latin-1")
    return parse_sat(data)


def unit(v):
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-300 else v


def perp(n):
    a = np.array([1.0, 0.0, 0.0]) if abs(n[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    return unit(np.cross(n, a))


def expand_knots(pairs, deg, nctrl=None):
    if not 1 <= deg <= 30 or sum(max(1, int(m)) for _, m in pairs) > 100000:
        raise AcisError("A spline has a degree or knot count out of range.")
    flat = []
    for val, mult in pairs:
        flat.extend([float(val)] * max(1, int(mult)))
    if nctrl is None:
        nctrl = len(flat) - deg + 1
    while len(flat) < nctrl + deg + 1:
        flat = [flat[0]] + flat + [flat[-1]]
    return flat[:nctrl + deg + 1], nctrl


def find_span(n, p, t, U):
    if t >= U[n + 1]:
        return n
    if t <= U[p]:
        return p
    lo, hi = p, n + 1
    mid = (lo + hi) // 2
    while t < U[mid] or t >= U[mid + 1]:
        if t < U[mid]:
            hi = mid
        else:
            lo = mid
        mid = (lo + hi) // 2
    return mid


def basis(span, t, p, U):
    N = [1.0] + [0.0] * p
    left = [0.0] * (p + 1)
    right = [0.0] * (p + 1)
    for j in range(1, p + 1):
        left[j] = t - U[span + 1 - j]
        right[j] = U[span + j] - t
        saved = 0.0
        for r in range(j):
            den = right[r + 1] + left[j - r]
            tmp = N[r] / den if den != 0.0 else 0.0
            N[r] = saved + right[r + 1] * tmp
            saved = left[j - r] * tmp
        N[j] = saved
    return N


def dbasis(span, t, p, U):
    N = basis(span, t, p, U)
    if p == 0:
        return N, [0.0]
    Nm = basis(span, t, p - 1, U)
    d = []
    for j in range(p + 1):
        i = span - p + j
        a = Nm[j - 1] if j >= 1 else 0.0
        b = Nm[j] if j <= p - 1 else 0.0
        da = U[i + p] - U[i]
        db = U[i + p + 1] - U[i + 1]
        d.append(p * ((a / da if da else 0.0) - (b / db if db else 0.0)))
    return N, d


def _closure(w):
    if isinstance(w, int) and not isinstance(w, Ptr):
        return {0: "open", 1: "closed", 2: "periodic"}.get(int(w), "open")
    return str(w)


def read_bs3(c, surface):
    while c.more():
        w = c.peek()
        if isinstance(w, str) and w == "nullbs":
            return None
        if isinstance(w, str) and w in ("nubs", "nurbs"):
            start = c.i
            try:
                got = _bs3_at(c, surface)
                if got is not None:
                    return got
            except (AcisError, ValueError, TypeError):
                pass
            c.i = start
        c.take()
    return None


def _bs3_at(c, surface):
    kind = c.word()
    rational = kind == "nurbs"
    if surface:
        if not (c.is_num() and isinstance(c.t[c.i + 1], (int, float)) and not isinstance(c.t[c.i + 1], (Ptr, Flag))):
            return None
    elif not c.is_num():
        return None
    if surface:
        du, dv = int(c.num()), int(c.num())
        if isinstance(c.peek(), str) and c.peek() in ("u", "v", "both"):
            c.take()
        cu, cv = _closure(c.word()), _closure(c.word())
        su, sv = c.word(), c.word()
        nku, nkv = int(c.num()), int(c.num())
        ku = [(c.num(), c.num()) for _ in range(nku)]
        kv = [(c.num(), c.num()) for _ in range(nkv)]
        Uk, nu = expand_knots(ku, du)
        Vk, nv = expand_knots(kv, dv)
        pts = []
        for _ in range(nu * nv):
            x, y, z = c.num(), c.num(), c.num()
            w = c.num() if rational else 1.0
            pts.append((x, y, z, w))
        return {"du": du, "dv": dv, "U": Uk, "V": Vk, "nu": nu, "nv": nv, "pts": pts, "cu": str(cu), "cv": str(cv), "su": su, "sv": sv, "ku": ku, "kv": kv,
                "rational": rational}
    deg = int(c.num())
    closure = _closure(c.word())
    nk = int(c.num())
    ks = [(c.num(), c.num()) for _ in range(nk)]
    Uk, n = expand_knots(ks, deg)
    pts = []
    for _ in range(n):
        x, y, z = c.num(), c.num(), c.num()
        w = c.num() if rational else 1.0
        pts.append((x, y, z, w))
    return {"deg": deg, "U": Uk, "n": n, "pts": pts, "closure": str(closure), "ks": ks, "rational": rational}


class Straight:
    closed = False

    def __init__(self, root, d):
        self.root = root
        self.d = d

    def eval(self, t):
        return self.root + t * self.d

    def param(self, p, hint=None):
        dd = float(self.d @ self.d) or 1.0
        return float((p - self.root) @ self.d) / dd


class Ellipse:
    closed = True
    period = TWO_PI

    def __init__(self, c, n, m, ratio):
        self.c = c
        self.n = unit(n)
        self.r = float(np.linalg.norm(m))
        self.e1 = unit(m)
        self.e2 = np.cross(self.n, self.e1)
        self.ratio = ratio if abs(ratio) > 1e-12 else 1.0

    def eval(self, t):
        return self.c + self.r * math.cos(t) * self.e1 + self.r * self.ratio * math.sin(t) * self.e2

    def param(self, p, hint=None):
        q = p - self.c
        return math.atan2(float(q @ self.e2) / self.ratio, float(q @ self.e1))


class BsCurve:
    def __init__(self, bs, reverse=False):
        self.p = bs["deg"]
        self.U = bs["U"]
        self.n = bs["n"] - 1
        pw = np.array(bs["pts"], dtype=float)
        self.w = pw[:, 3].copy()
        self.P = pw[:, :3] * self.w[:, None]
        self.lo = self.U[self.p]
        self.hi = self.U[self.n + 1]
        self.reverse = reverse
        self.bs = bs
        self.closed = bs["closure"] in ("closed", "periodic") or float(np.linalg.norm(pw[0, :3] - pw[-1, :3])) < 1e-9 * (1.0 + float(np.abs(pw[:, :3]).max()))
        self.period = self.hi - self.lo
        grid = np.linspace(self.lo, self.hi, max(16, 4 * (self.n + 1)))
        self.grid = grid
        self.gpts = np.array([self.eval(t) for t in grid])

    def eval(self, t):
        if self.closed and self.period > 0:
            t = self.lo + (t - self.lo) % self.period if (t < self.lo or t > self.hi) else t
        t = min(max(t, self.lo), self.hi)
        s = find_span(self.n, self.p, t, self.U)
        N = basis(s, t, self.p, self.U)
        a = np.zeros(3)
        w = 0.0
        for j in range(self.p + 1):
            k = s - self.p + j
            a += N[j] * self.P[k]
            w += N[j] * self.w[k]
        return a / w if w else a

    def param(self, p, hint=None):
        d = np.einsum("ij,ij->i", self.gpts - p, self.gpts - p)
        k = int(np.argmin(d))
        t = float(self.grid[k])
        h = (self.hi - self.lo) * 1e-6
        for _ in range(30):
            q = self.eval(t)
            d1 = (self.eval(min(t + h, self.hi)) - self.eval(max(t - h, self.lo))) / (min(t + h, self.hi) - max(t - h, self.lo))
            den = float(d1 @ d1)
            if den < 1e-300:
                break
            step = float((p - q) @ d1) / den
            t = min(max(t + step, self.lo), self.hi)
            if abs(step) < 1e-12 * (1.0 + abs(t)):
                break
        return t


class Surface:
    pu = None
    pv = None
    urange = (None, None)
    vrange = (None, None)
    uvsign = 1
    planar = False

    def prepare(self, pts):
        pass

    def deriv(self, u, v):
        h = 1e-6 * self.hstep
        du = (self.eval(u + h, v) - self.eval(u - h, v)) / (2 * h)
        dv = (self.eval(u, v + h) - self.eval(u, v - h)) / (2 * h)
        return du, dv

    hstep = 1.0


class Plane(Surface):
    planar = True

    def __init__(self, root, n, ud):
        self.root = root
        self.n = unit(n)
        e1 = ud - (ud @ self.n) * self.n if ud is not None else None
        self.e1 = unit(e1) if e1 is not None and np.linalg.norm(e1) > 1e-12 else perp(self.n)
        self.e2 = np.cross(self.n, self.e1)

    def eval(self, u, v):
        return self.root + u * self.e1 + v * self.e2

    def inv(self, p, hint=None):
        q = p - self.root
        return float(q @ self.e1), float(q @ self.e2)


class Cone(Surface):
    pu = TWO_PI

    def __init__(self, c, n, m, ratio, sine, cosine):
        self.c = c
        self.n = unit(n)
        self.r = float(np.linalg.norm(m)) or 1.0
        self.e1 = unit(m)
        self.e2 = np.cross(self.n, self.e1)
        self.ratio = ratio if abs(ratio) > 1e-12 else 1.0
        self.sine = sine
        self.cosine = cosine
        self.k = (sine / cosine) / self.r if abs(cosine) > 1e-12 else 0.0
        self.uvsign = -1 if cosine < 0 else 1
        self.hstep = self.r
        self.set_range()

    def set_range(self):
        if abs(self.k) > 1e-14:
            apex = -1.0 / self.k
            self.vrange = (apex, None) if self.k > 0 else (None, apex)
        else:
            self.vrange = (None, None)

    def local(self, p):
        q = p - self.c
        h = float(q @ self.n)
        x = float(q @ self.e1) / self.r
        y = float(q @ self.e2) / (self.r * self.ratio)
        return h, x, y

    def prepare(self, pts):
        num = den = 0.0
        for p in pts:
            h, x, y = self.local(p)
            rho = math.hypot(x, y)
            num += (rho - 1.0) * h
            den += h * h
        if den > 1e-18 * self.r * self.r * max(1, len(pts)):
            hs = [self.local(p)[0] for p in pts]
            if max(hs) - min(hs) > 1e-9 * self.r:
                self.k = num / den
                if abs(self.k) < 1e-12 / self.r:
                    self.k = 0.0
                self.set_range()

    def eval(self, u, v):
        rho = 1.0 + self.k * v
        return self.c + rho * self.r * (math.cos(u) * self.e1 + self.ratio * math.sin(u) * self.e2) + v * self.n

    def inv(self, p, hint=None):
        h, x, y = self.local(p)
        return math.atan2(y, x), h


class Sphere(Surface):
    pu = TWO_PI
    vrange = (-math.pi / 2, math.pi / 2)

    def __init__(self, c, r, origin, pole):
        self.c = c
        self.R = abs(r) or 1.0
        self.uvsign = -1 if r < 0 else 1
        self.e3 = unit(pole) if pole is not None and np.linalg.norm(pole) > 1e-12 else np.array([0.0, 0.0, 1.0])
        o = origin - (origin @ self.e3) * self.e3 if origin is not None else None
        self.e1 = unit(o) if o is not None and np.linalg.norm(o) > 1e-12 else perp(self.e3)
        self.e2 = np.cross(self.e3, self.e1)

    def eval(self, u, v):
        cv = math.cos(v)
        return self.c + self.R * (cv * math.cos(u) * self.e1 + cv * math.sin(u) * self.e2 + math.sin(v) * self.e3)

    def inv(self, p, hint=None):
        q = p - self.c
        z = float(q @ self.e3) / self.R
        return math.atan2(float(q @ self.e2), float(q @ self.e1)), math.asin(max(-1.0, min(1.0, z)))


class Torus(Surface):
    pu = TWO_PI
    pv = TWO_PI

    def __init__(self, c, n, major, minor, origin):
        self.c = c
        self.n = unit(n)
        self.R = major
        self.rr = abs(minor) or 1.0
        self.uvsign = -1 if minor < 0 else 1
        o = origin - (origin @ self.n) * self.n if origin is not None else None
        self.e1 = unit(o) if o is not None and np.linalg.norm(o) > 1e-12 else perp(self.n)
        self.e2 = np.cross(self.n, self.e1)
        self.hstep = self.rr

    def eval(self, u, v):
        d = self.R + self.rr * math.cos(v)
        return self.c + d * (math.cos(u) * self.e1 + math.sin(u) * self.e2) + self.rr * math.sin(v) * self.n

    def inv(self, p, hint=None):
        q = p - self.c
        x, y, z = float(q @ self.e1), float(q @ self.e2), float(q @ self.n)
        return math.atan2(y, x), math.atan2(z, math.hypot(x, y) - self.R)


class Spline(Surface):
    def __init__(self, bs, reverse=False, order="u"):
        self.du, self.dv = bs["du"], bs["dv"]
        self.U, self.V = bs["U"], bs["V"]
        nu, nv = bs["nu"], bs["nv"]
        pw = np.array(bs["pts"], dtype=float)
        if order == "u":
            pw = pw.reshape(nv, nu, 4).transpose(1, 0, 2)
        else:
            pw = pw.reshape(nu, nv, 4)
        self.w = pw[:, :, 3].copy()
        self.P = pw[:, :, :3] * self.w[:, :, None]
        self.nu, self.nv = nu - 1, nv - 1
        self.u0, self.u1 = self.U[self.du], self.U[self.nu + 1]
        self.v0, self.v1 = self.V[self.dv], self.V[self.nv + 1]
        self.urange = (self.u0, self.u1)
        self.vrange = (self.v0, self.v1)
        self.uvsign = -1 if reverse else 1
        if bs["cu"] in ("closed", "periodic"):
            self.pu = self.u1 - self.u0
            self.urange = (None, None)
        if bs["cv"] in ("closed", "periodic"):
            self.pv = self.v1 - self.v0
            self.vrange = (None, None)
        self.hstep = max(self.u1 - self.u0, self.v1 - self.v0) or 1.0
        ku, kv = len(set(self.U)), len(set(self.V))
        skinny = min(ku, kv) <= 8
        nu_g = min(max(12, ku * 2 if skinny else ku // 2), 600 if skinny else 96)
        nv_g = min(max(12, kv * 2 if skinny else kv // 2), 600 if skinny else 96)
        while (nu_g + 1) * (nv_g + 1) > (8000 if skinny else 1600) and max(nu_g, nv_g) > 12:
            if nu_g >= nv_g:
                nu_g = max(12, nu_g // 2)
            else:
                nv_g = max(12, nv_g // 2)
        self.gu = np.linspace(self.u0, self.u1, nu_g + 1)
        self.gv = np.linspace(self.v0, self.v1, nv_g + 1)
        self.grid = np.array([[self.eval(a, b) for b in self.gv] for a in self.gu])

    def wrap(self, u, v):
        if self.pu:
            u = self.u0 + (u - self.u0) % self.pu
        if self.pv:
            v = self.v0 + (v - self.v0) % self.pv
        return min(max(u, self.u0), self.u1), min(max(v, self.v0), self.v1)

    def eval(self, u, v):
        u, v = self.wrap(u, v)
        su = find_span(self.nu, self.du, u, self.U)
        sv = find_span(self.nv, self.dv, v, self.V)
        Nu = basis(su, u, self.du, self.U)
        Nv = basis(sv, v, self.dv, self.V)
        f = np.multiply.outer(Nu, Nv).ravel()
        a = f @ self.P[su - self.du:su + 1, sv - self.dv:sv + 1].reshape(-1, 3)
        w = float(f @ self.w[su - self.du:su + 1, sv - self.dv:sv + 1].ravel())
        return a / w if w else a

    def eval_d(self, u, v):
        u, v = self.wrap(u, v)
        su = find_span(self.nu, self.du, u, self.U)
        sv = find_span(self.nv, self.dv, v, self.V)
        Nu, dNu = dbasis(su, u, self.du, self.U)
        Nv, dNv = dbasis(sv, v, self.dv, self.V)
        P = self.P[su - self.du:su + 1, sv - self.dv:sv + 1].reshape(-1, 3)
        W = self.w[su - self.du:su + 1, sv - self.dv:sv + 1].ravel()
        out = []
        for a, b in ((Nu, Nv), (dNu, Nv), (Nu, dNv)):
            f = np.multiply.outer(a, b).ravel()
            out.append((f @ P, float(f @ W)))
        (S, w), (Su, wu), (Sv, wv) = out
        if not w:
            return S, Su, Sv
        p = S / w
        return p, (Su - p * wu) / w, (Sv - p * wv) / w

    def deriv(self, u, v):
        if "P" in self.__dict__:
            return self.eval_d(u, v)[1:]
        hu = 1e-6 * (self.u1 - self.u0 or 1.0)
        hv = 1e-6 * (self.v1 - self.v0 or 1.0)
        ua, ub = max(u - hu, self.u0) if not self.pu else u - hu, min(u + hu, self.u1) if not self.pu else u + hu
        va, vb = max(v - hv, self.v0) if not self.pv else v - hv, min(v + hv, self.v1) if not self.pv else v + hv
        du = (self.eval(ub, v) - self.eval(ua, v)) / ((ub - ua) or 1.0)
        dv = (self.eval(u, vb) - self.eval(u, va)) / ((vb - va) or 1.0)
        return du, dv

    def inv(self, p, hint=None):
        if hint is not None:
            u, v = hint
        else:
            d = np.einsum("ijk,ijk->ij", self.grid - p, self.grid - p)
            i, j = np.unravel_index(int(np.argmin(d)), d.shape)
            u, v = float(self.gu[i]), float(self.gv[j])
        best = None
        for start in ((u, v),) if hint is None else ((u, v), None):
            if start is None:
                d = np.einsum("ijk,ijk->ij", self.grid - p, self.grid - p)
                i, j = np.unravel_index(int(np.argmin(d)), d.shape)
                start = (float(self.gu[i]), float(self.gv[j]))
            u, v = start
            for _ in range(40):
                q = self.eval(u, v)
                r = p - q
                su, sv = self.deriv(u, v)
                a11, a12, a22 = float(su @ su), float(su @ sv), float(sv @ sv)
                b1, b2 = float(r @ su), float(r @ sv)
                det = a11 * a22 - a12 * a12
                if abs(det) < 1e-300:
                    if a11 > 1e-300:
                        du, dv = b1 / a11, 0.0
                    elif a22 > 1e-300:
                        du, dv = 0.0, b2 / a22
                    else:
                        break
                else:
                    du = (b1 * a22 - b2 * a12) / det
                    dv = (a11 * b2 - a12 * b1) / det
                u, v = u + du, v + dv
                if not self.pu:
                    u = min(max(u, self.u0), self.u1)
                if not self.pv:
                    v = min(max(v, self.v0), self.v1)
                if abs(du) + abs(dv) < 1e-13 * self.hstep:
                    break
            err = float(np.linalg.norm(self.eval(u, v) - p))
            if best is None or err < best[0]:
                best = (err, u, v)
            if err < 1e-9 * self.hstep:
                break
        span = getattr(self, "span", None)
        if span is None:
            g = self.grid.reshape(-1, 3)
            span = self.span = float(np.linalg.norm(g.max(axis=0) - g.min(axis=0))) or 1.0
        if best[0] > 1e-4 * span and self.grid.size > 3 * 13 * 13:
            d = np.einsum("ijk,ijk->ij", self.grid - p, self.grid - p).ravel()
            for k in np.argsort(d)[1:7]:
                i, j = np.unravel_index(int(k), self.grid.shape[:2])
                u, v, err = self.newton(p, float(self.gu[i]), float(self.gv[j]))
                if err < best[0]:
                    best = (err, u, v)
                if err < 1e-4 * span:
                    break
        return best[1], best[2]

    def newton(self, p, u, v):
        for _ in range(40):
            q = self.eval(u, v)
            r = p - q
            su, sv = self.deriv(u, v)
            a11, a12, a22 = float(su @ su), float(su @ sv), float(sv @ sv)
            b1, b2 = float(r @ su), float(r @ sv)
            det = a11 * a22 - a12 * a12
            if abs(det) < 1e-300:
                if a11 > 1e-300:
                    du, dv = b1 / a11, 0.0
                elif a22 > 1e-300:
                    du, dv = 0.0, b2 / a22
                else:
                    break
            else:
                du = (b1 * a22 - b2 * a12) / det
                dv = (a11 * b2 - a12 * b1) / det
            u, v = u + du, v + dv
            if not self.pu:
                u = min(max(u, self.u0), self.u1)
            if not self.pv:
                v = min(max(v, self.v0), self.v1)
            if abs(du) + abs(dv) < 1e-13 * self.hstep:
                break
        return u, v, float(np.linalg.norm(self.eval(u, v) - p))


CURVE_IDS =("straight", "ellipse", "intcurve", "null_curve")
SURFACE_IDS = ("plane", "cone", "sphere", "torus", "spline", "null_surface")
APPROX = ("full", "none", "summary")
CLOSURES = {"OPEN": 0, "CLOSED": 1, "PERIODIC": 2, "open": 0, "closed": 1, "periodic": 2}


def _word(v, names):
    return isinstance(v, str) and not isinstance(v, Text) and v in names


def _approx(c):
    v = c.peek()
    if _word(v, APPROX):
        return c.take()
    if isinstance(v, Flag) and c.i + 1 < len(c.t):
        nxt = c.t[c.i + 1]
        if _word(nxt, ("nubs", "nurbs", "nullbs")):
            c.take()
            return "full"
        if isinstance(nxt, Flag) or _word(nxt, ("I", "F")):
            c.take()
            return "none"
        if isinstance(nxt, int) and not isinstance(nxt, Ptr):
            c.take()
            return "summary"
    return None


def _summary(c, surface):
    out = []
    for _ in range(2 if surface else 1):
        n = int(c.num())
        if n < 0 or n > 1_000_000:
            raise AcisError("A summary approximation is damaged.")
        ks = [c.num() for _ in range(n)]
        out.append((ks[0], ks[-1]) if ks else (None, None))
    c.num()
    for _ in range(4 if surface else 1):
        _enum(c)
    return out


def _enum(c):
    v = c.take()
    if isinstance(v, str):
        return CLOSURES.get(v, v)
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, Ptr) else v


def _top_bs3(inner, m, surface):
    i = 0
    depth = 0
    while i < len(inner):
        w = inner[i]
        if w is OPEN:
            depth += 1
        elif w is CLOSE:
            depth -= 1
        elif depth == 0 and _word(w, ("nubs", "nurbs")):
            c = Cur(inner, m, i)
            try:
                got = _bs3_at(c, surface)
                if got is not None:
                    return got
            except (AcisError, ValueError, TypeError, IndexError):
                pass
        i += 1
    return None


def _crange(cur):
    sub = getattr(cur, "sub", None)
    if isinstance(cur, Ellipse):
        lo, hi, per = 0.0, TWO_PI, TWO_PI
    elif isinstance(cur, BsCurve):
        lo, hi, per = cur.lo, cur.hi, (cur.period if cur.closed else None)
    elif isinstance(cur, Proc1):
        lo, hi, per = cur.lo, cur.hi, None
    else:
        lo, hi, per = None, None, None
    if sub is not None and sub[0] is not None and sub[1] is not None and sub[1] > sub[0]:
        if isinstance(cur, BsCurve) and cur.reverse:
            sub = (-sub[1], -sub[0])
        if per is None or sub[1] - sub[0] < per - 1e-9:
            lo, hi, per = sub[0], sub[1], None
    return lo, hi, per


def _with_sub(cur, sub):
    if cur is not None:
        cur.sub = sub
    return cur


LAW_F1 = {"COS": math.cos, "SIN": math.sin, "TAN": math.tan, "ACOS": math.acos, "ASIN": math.asin, "ATAN": math.atan, "SQRT": math.sqrt,
          "EXP": math.exp, "LN": math.log, "LOG": math.log10, "ABS": abs, "COSH": math.cosh, "SINH": math.sinh, "TANH": math.tanh}
LAW_TOK = re.compile(r"\s*(?:(\d+\.?\d*(?:[eE][-+]?\d+)?|\.\d+(?:[eE][-+]?\d+)?)|([A-Za-z_][A-Za-z_0-9]*)|(\S))")


def _vec3(v):
    a = np.asarray(v, dtype=float)
    if a.shape != (3,):
        raise AcisError("A law expected a vector.")
    return a


class Law:
    def __init__(self, text, data):
        self.text = text
        self.data = data
        self.toks = []
        pos = 0
        text = text.strip()
        while pos < len(text):
            mt = LAW_TOK.match(text, pos)
            if mt is None or mt.end() == pos:
                break
            pos = mt.end()
            if mt.group(1):
                self.toks.append(("n", float(mt.group(1))))
            elif mt.group(2):
                self.toks.append(("w", mt.group(2).upper()))
            elif mt.group(3):
                self.toks.append(("o", mt.group(3)))
        if len(self.toks) > 20000:
            raise AcisError("A law is too long.")
        self.i = 0
        self.depth = 0
        self.f = self.expr()
        if self.i != len(self.toks):
            raise AcisError("A law could not be read.")

    def peek(self):
        return self.toks[self.i] if self.i < len(self.toks) else (None, None)

    def take(self, kind=None, val=None):
        t = self.peek()
        if t[0] is None or (kind and t[0] != kind) or (val and t[1] != val):
            raise AcisError("A law could not be read.")
        self.i += 1
        return t

    def expr(self):
        self.depth += 1
        if self.depth > 200:
            raise AcisError("A law is nested too deeply.")
        f = self.term()
        while self.peek() in (("o", "+"), ("o", "-")):
            op = self.take()[1]
            g = self.term()
            f = (lambda a, b: lambda x: a(x) + b(x))(f, g) if op == "+" else (lambda a, b: lambda x: a(x) - b(x))(f, g)
        self.depth -= 1
        return f

    def term(self):
        f = self.unary()
        while self.peek() in (("o", "*"), ("o", "/")):
            op = self.take()[1]
            g = self.unary()
            f = (lambda a, b: lambda x: a(x) * b(x))(f, g) if op == "*" else (lambda a, b: lambda x: a(x) / b(x))(f, g)
        return f

    def unary(self):
        if self.peek() == ("o", "-"):
            self.take()
            f = self.unary()
            return lambda x: -f(x)
        if self.peek() == ("o", "+"):
            self.take()
            return self.unary()
        return self.power()

    def power(self):
        f = self.atom()
        if self.peek() == ("o", "^"):
            self.take()
            g = self.unary()
            return lambda x: f(x) ** g(x)
        return f

    def args(self):
        self.take("o", "(")
        out = [self.expr()]
        while self.peek() == ("o", ","):
            self.take()
            out.append(self.expr())
        self.take("o", ")")
        return out

    def item(self, kind, ref):
        mt = re.fullmatch(r"([A-Z]+)(\d+)", ref)
        if mt is None or mt.group(1) != kind:
            raise AcisError("A law refers to unknown data.")
        n = int(mt.group(2)) - 1
        got = [d for d in self.data if d[0] == kind]
        if not 0 <= n < len(got):
            raise AcisError("A law refers to missing data.")
        return got[n]

    def atom(self):
        t = self.take()
        if t[0] == "n":
            v = t[1]
            return lambda x: v
        if t == ("o", "("):
            f = self.expr()
            self.take("o", ")")
            return f
        if t[0] != "w":
            raise AcisError("A law could not be read.")
        name = t[1]
        if name == "X":
            return lambda x: x
        if name == "PI":
            return lambda x: math.pi
        if name == "E" and self.peek() != ("o", "("):
            return lambda x: math.e
        if self.peek() != ("o", "("):
            raise AcisError("The law symbol %s is not supported." % name)
        if name in ("DCUR", "CUR", "TRANS", "ROTATE"):
            self.take("o", "(")
            if name in ("DCUR", "CUR"):
                d = self.item("EDGE", self.take("w")[1])
                k = 0
                if self.peek() == ("o", ","):
                    self.take()
                    k = int(self.take("n")[1])
                self.take("o", ")")
                return self.curve_law(d, k)
            f = self.expr()
            self.take("o", ",")
            d = self.item("TRANS", self.take("w")[1])
            self.take("o", ")")
            A, t, s = d[1], d[2], d[3]
            if name == "TRANS":
                return lambda x: (_vec3(f(x)) @ A) * s + t
            return lambda x: (_vec3(f(x)) @ A) * s
        a = self.args()
        if name in LAW_F1 and len(a) == 1:
            fn = LAW_F1[name]
            g = a[0]
            return lambda x: fn(g(x))
        if name == "VEC" and len(a) == 3:
            return lambda x: np.array([a[0](x), a[1](x), a[2](x)], dtype=float)
        if name == "DOMAIN" and a:
            return a[0]
        if name == "DOT" and len(a) == 2:
            return lambda x: float(_vec3(a[0](x)) @ _vec3(a[1](x)))
        if name == "CROSS" and len(a) == 2:
            return lambda x: np.cross(_vec3(a[0](x)), _vec3(a[1](x)))
        if name == "NORM" and len(a) == 1:
            return lambda x: unit(_vec3(a[0](x)))
        if name == "SIZE" and len(a) == 1:
            return lambda x: float(np.linalg.norm(_vec3(a[0](x))))
        if name == "TERM" and len(a) == 2:
            return lambda x: float(_vec3(a[0](x))[int(a[1](x)) - 1])
        if name in ("MIN", "MAX") and len(a) == 2:
            fn = min if name == "MIN" else max
            return lambda x: fn(a[0](x), a[1](x))
        if name == "ATAN2" and len(a) == 2:
            return lambda x: math.atan2(a[0](x), a[1](x))
        raise AcisError("The law symbol %s is not supported." % name)

    def curve_law(self, d, k):
        cur, lo, hi = d[1], d[2], d[3]
        if cur is None or k < 0 or k > 3:
            raise AcisError("A law refers to a curve it cannot use.")
        h = 1e-4 * ((hi - lo) if hi > lo else 1.0)

        def der(x, n):
            if n == 0:
                return cur.eval(x)
            return (der(x + h, n - 1) - der(x - h, n - 1)) / (2 * h)

        return lambda x: der(x, k)

    def __call__(self, x):
        try:
            return self.f(x)
        except (ArithmeticError, ValueError, TypeError, IndexError) as err:
            raise AcisError("A law could not be evaluated (%s)." % err)


def read_law(c):
    v = c.peek()
    if isinstance(v, str) and not isinstance(v, Text) and v == "null_law":
        c.take()
        return None
    if not isinstance(v, Text):
        raise AcisError("Expected a law.")
    s = str(c.take())
    if s == "null_law":
        return None
    n = int(c.num())
    if n < 0 or n > 1000:
        raise AcisError("A law has too much data.")
    data = []
    for _ in range(n):
        kind = str(c.take())
        if kind == "EDGE":
            cur = inline_curve(c)
            data.append(("EDGE", cur, c.num(), c.num()))
        elif kind == "TRANS":
            vals = [c.num() for _ in range(13)]
            for _ in range(3):
                c.take()
            data.append(("TRANS", np.array(vals[:9]).reshape(3, 3), np.array(vals[9:12]), vals[12]))
        else:
            raise AcisError("A law uses data of type %s." % kind)
    return Law(s, data)


def _skip_version(c):
    v = c.peek()
    if isinstance(v, int) and not isinstance(v, (Ptr, Flag)) and v >= 1000:
        c.take()
        return v
    return None


def read_bs2(c):
    w = c.peek()
    if _word(w, ("nullbs",)):
        c.take()
        return None
    if not _word(w, ("nubs", "nurbs")):
        raise AcisError("Expected a parameter curve.")
    rational = c.take() == "nurbs"
    deg = int(c.num())
    closure = _closure(c.word())
    nk = int(c.num())
    if nk < 0 or nk > 1_000_000:
        raise AcisError("A parameter curve is damaged.")
    ks = [(c.num(), c.num()) for _ in range(nk)]
    Uk, n = expand_knots(ks, deg)
    pts = []
    for _ in range(n):
        x, y = c.num(), c.num()
        w8 = c.num() if rational else 1.0
        pts.append((x, y, 0.0, w8))
    return BsCurve({"deg": deg, "U": Uk, "n": n, "pts": pts, "closure": str(closure)})


class OnSurf:
    def __init__(self, cands, lo, hi):
        self.cands = cands
        self.lo = lo
        self.hi = hi
        self.closed = False
        self.f = cands[0]

    def pick(self, P0, P1):
        best = None
        for f in self.cands:
            try:
                e = min(float(np.linalg.norm(f(self.lo) - P0)) + float(np.linalg.norm(f(self.hi) - P1)),
                        float(np.linalg.norm(f(self.lo) - P1)) + float(np.linalg.norm(f(self.hi) - P0)))
            except (AcisError, ArithmeticError, ValueError, TypeError, IndexError, AttributeError):
                continue
            if best is None or e < best[0]:
                best = (e, f)
        if best is not None:
            self.f = best[1]
        return best[0] if best else None

    def eval(self, t):
        return self.f(t)


class March:
    def __init__(self, s1, s2, lo=None, hi=None):
        self.s1 = s1
        self.s2 = s2
        self.lo = lo
        self.hi = hi
        self.closed = False
        self.rev = False

    def project(self, s, x, hint):
        u, v = s.inv(x, hint)
        p = s.eval(u, v)
        du, dv = s.deriv(u, v)
        n = np.cross(du, dv)
        ln = float(np.linalg.norm(n))
        return p, (n / ln if ln > 1e-300 else None), (u, v)

    def settle(self, x, t, q, hints):
        h1, h2 = hints
        for _ in range(12):
            p1, n1, h1 = self.project(self.s1, x, h1)
            p2, n2, h2 = self.project(self.s2, x, h2)
            if n1 is None or n2 is None:
                raise AcisError("An intersection curve meets a degenerate point.")
            A = np.array([n1, n2, t])
            b = np.array([n1 @ p1, n2 @ p2, t @ q])
            if abs(float(np.linalg.det(A))) < 1e-12:
                raise AcisError("An intersection curve is tangential.")
            y = np.linalg.solve(A, b)
            moved = float(np.linalg.norm(y - x))
            x = y
            if moved < 1e-12 * (1.0 + float(np.abs(x).max())):
                break
        p1, n1, h1 = self.project(self.s1, x, h1)
        p2, n2, h2 = self.project(self.s2, x, h2)
        tan = np.cross(n1, n2)
        ln = float(np.linalg.norm(tan))
        if ln < 1e-9:
            raise AcisError("An intersection curve is tangential.")
        return x, tan / ln, (h1, h2), max(float(np.linalg.norm(p1 - x)), float(np.linalg.norm(p2 - x)))

    def trace(self, P0, P1, same, tol, angle, size, check, sense=1):
        x = np.asarray(P0, dtype=float)
        _, n1, h1 = self.project(self.s1, x, None)
        _, n2, h2 = self.project(self.s2, x, None)
        if n1 is None or n2 is None:
            raise AcisError("An intersection curve meets a degenerate point.")
        t = np.cross(n1, n2)
        if float(np.linalg.norm(t)) < 1e-9:
            raise AcisError("An intersection curve is tangential.")
        t = unit(t) * sense
        hints = (h1, h2)
        if not same and float(t @ (P1 - P0)) < 0:
            t = -t
        total = float(np.linalg.norm(P1 - P0)) if not same else size
        h = max(min(total / 8.0, size / 8.0), size * 1e-4)
        hmin = size * 1e-6
        out = []
        travelled = 0.0
        for _ in range(4000):
            check()
            if not same:
                d = P1 - x
                dist = float(np.linalg.norm(d))
                if dist <= h * 1.2 and (float(d @ t) > 0 or dist < hmin * 10):
                    return out
            elif travelled > 2 * h and float(np.linalg.norm(P0 - x)) <= h * 1.2:
                return out
            while True:
                q = x + h * t
                try:
                    y, t2, nh, err = self.settle(q, t, q, hints)
                except AcisError:
                    if h <= hmin:
                        raise
                    h *= 0.5
                    continue
                if float(t2 @ t) < 0:
                    t2 = -t2
                turn = math.acos(max(-1.0, min(1.0, float(t2 @ t))))
                step = float(np.linalg.norm(y - x))
                sag = step * turn / 8.0
                if (turn > angle or sag > tol or err > tol) and h > hmin:
                    h *= 0.5
                    continue
                break
            out.append(y)
            travelled += step
            x, t, hints = y, t2, nh
            if turn < angle / 3 and sag < tol / 3:
                h = min(h * 1.5, size / 4.0)
            if len(out) >= EDGE_LIMIT:
                raise AcisError("An intersection curve needs too many points.")
        raise AcisError("An intersection curve could not be traced.")


def _surface_obj(s):
    if isinstance(s, tuple):
        try:
            return Spline(s[0], s[1])
        except Exception:
            return None
    if isinstance(s, list):
        return s[0] if s else None
    return s


def _intcurve_def(name, c, m, rev, sv, level="none"):
    if level == "summary":
        lo, hi = _summary(c, False)[0]
    else:
        lo, hi = c.interval()
        _enum(c)
    s1 = inline_surface(c)
    s2 = inline_surface(c)
    b1 = read_bs2(c)
    b2 = read_bs2(c)
    if c.more() and c.is_flag():
        c.interval()
    for _ in range(3):
        if c.more() and c.is_num():
            k = int(c.num())
            for _ in range(max(0, min(k, 1_000_000))):
                c.num()
    if sv is not None and c.more() and c.is_num():
        c.num()
    if name == "lawintcur":
        law = read_law(c)
        if law is None or lo is None or hi is None:
            return None
        law(lo)
        return Proc1(lambda t: _vec3(law(t)), lo, hi)
    d1 = d2 = 0.0
    if name == "offintcur":
        d1, d2 = c.num(), c.num()
    s1, s2 = _surface_obj(s1), _surface_obj(s2)
    if s1 is not None and s2 is not None:
        if name == "offintcur" and (d1 or d2):
            s1 = _offset_proc(s1, d1) if d1 else s1
            s2 = _offset_proc(s2, d2) if d2 else s2
        got = March(s1, s2, lo, hi)
        got.rev = rev
        return got
    for s, b in ((s1, b1), (s2, b2)):
        if s is not None and b is not None and isinstance(s, (Spline, Plane)):
            if isinstance(s, Spline):
                cands = [lambda t, s=s, b=b: s.eval(*b.eval(t)[:2]), lambda t, s=s, b=b: s.eval(*b.eval(t)[1::-1])]
            else:
                cands = [lambda t, s=s, b=b: s.eval(b.eval(t)[0], b.eval(t)[1]), lambda t, s=s, b=b: s.eval(b.eval(t)[0], -b.eval(t)[1])]
            return OnSurf(cands, lo if lo is not None else b.lo, hi if hi is not None else b.hi)
    return None


def _helix(c):
    lo, hi = c.interval()
    root, maj, mnr, pitch = c.vec(), c.vec(), c.vec(), c.vec()
    if lo is None or hi is None or not hi > lo:
        raise AcisError("A helix has no range.")
    return lo, hi, root, maj, mnr, pitch


def helix_curve(c):
    lo, hi, root, maj, mnr, pitch = _helix(c)
    return Proc1(lambda t: root + maj * math.cos(t) + mnr * math.sin(t) + pitch * (t / TWO_PI), lo, hi)


def proc_helixsur(c, m, sv=None):
    u0, u1 = c.interval()
    c.interval()
    lo, hi, root, maj, mnr, pitch = _helix(c)
    tail = [x for x in c.t[c.i:] if isinstance(x, (int, float)) and not isinstance(x, (Ptr, Flag))][-3:]
    if len(tail) < 3 or u0 is None or u1 is None or not u1 > u0:
        return None
    ax = np.cross(maj, mnr)
    ax = unit(ax) if float(np.linalg.norm(ax)) > 1e-300 else np.array([0.0, 0.0, 1.0])

    def line(v):
        cv, sn = math.cos(v), math.sin(v)
        rad = maj * cv + mnr * sn
        tan = -maj * sn + mnr * cv
        return root + rad + pitch * (v / TWO_PI), tail[0] * rad + tail[1] * tan + tail[2] * ax

    def f(u, v):
        o, d = line(v)
        return o + u * d

    e1 = unit(maj)
    e2 = unit(mnr - float(mnr @ e1) * e1)
    lead = float(pitch @ ax)

    def rough(p):
        q = p - root
        ang = math.atan2(float(q @ e2), float(q @ e1))
        if abs(lead) > 1e-12:
            k = round(((float(q @ ax) / lead) * TWO_PI - ang) / TWO_PI)
            v = ang + TWO_PI * k
        else:
            v = ang
        v = min(max(v, lo - TWO_PI), hi + TWO_PI)
        o, d = line(v)
        dd = float(d @ d)
        return (float((p - o) @ d) / dd if dd > 1e-300 else u0), v

    return Proc(f, (u0, u1), (lo, hi), None, None, rough, "helixsur")


def intcurve_from(inner, m, rev):
    c = Cur(inner, m)
    if not inner:
        return None
    name = ""
    if isinstance(inner[0], str) and not _word(inner[0], ("nubs", "nurbs", "nullbs")):
        name = canon(c.take())
    sv = _skip_version(c)
    if name == "helix_int_cur":
        try:
            return helix_curve(c)
        except (AcisError, ValueError, TypeError, IndexError):
            return None
    level = _approx(c)
    if level in ("full", None) and c.more() and _word(c.peek(), ("nubs", "nurbs")):
        try:
            bs = _bs3_at(c, False)
            if bs is not None:
                return BsCurve(bs, rev)
        except (AcisError, ValueError, TypeError, IndexError):
            pass
    if level is None:
        bs = _top_bs3(inner, m, False)
        if bs is not None:
            return BsCurve(bs, rev)
    if level in ("none", "summary"):
        try:
            return _intcurve_def(name, c, m, rev, sv, level)
        except (AcisError, ValueError, TypeError, IndexError, ZeroDivisionError):
            return None
    return None


def inline_curve(c):
    w = c.word()
    if w == "null_curve":
        return None
    if w == "straight":
        root, d = c.vec(), c.vec()
        sub = c.interval() if c.more() and c.is_flag() else None
        return _with_sub(Straight(root, d), sub)
    if w == "ellipse":
        cen, n, maj = c.vec(), c.vec(), c.vec()
        ratio = c.num()
        sub = c.interval() if c.more() and c.is_flag() else None
        return _with_sub(Ellipse(cen, n, maj, ratio), sub)
    if w == "intcurve":
        rev = c.flag() == 1 if c.is_flag(True) else False
        cur = intcurve_from(c.sub(), c.m, rev)
        sub = c.interval() if c.more() and c.is_flag() else None
        return _with_sub(cur, sub)
    raise AcisError("Unknown curve %r inside a surface definition." % (w,))


def _bounds4(c):
    for _ in range(4):
        if c.more() and c.is_flag():
            c.bound()


def inline_surface(c):
    w = c.word()
    if w == "null_surface":
        return None
    if w == "plane":
        root, n = c.vec(), c.vec()
        ud = c.vec() if c.is_num() else None
        if c.more() and c.is_flag(True):
            c.flag()
        _bounds4(c)
        return Plane(root, n, ud)
    if w == "cone":
        cen, n, maj, ratio = c.vec(), c.vec(), c.vec(), c.num()
        if c.is_flag():
            c.interval()
        sine, cosine = c.num(), c.num()
        if c.is_num():
            c.num()
        if c.more() and c.is_flag(True):
            c.flag()
        _bounds4(c)
        return Cone(cen, n, maj, ratio, sine, cosine)
    if w == "sphere":
        cen, r = c.vec(), c.num()
        o = c.vec() if c.is_num() else None
        p = c.vec() if c.is_num() else None
        if c.more() and c.is_flag(True):
            c.flag()
        _bounds4(c)
        return Sphere(cen, r, o, p)
    if w == "torus":
        cen, n, R, r = c.vec(), c.vec(), c.num(), c.num()
        o = c.vec() if c.is_num() else None
        if c.more() and c.is_flag(True):
            c.flag()
        _bounds4(c)
        return Torus(cen, n, R, r, o)
    if w == "spline":
        rev = c.flag() == 1 if c.is_flag(True) else False
        got = spline_from(c.sub(), c.m, rev)
        _bounds4(c)
        if isinstance(got, tuple):
            return Spline(got[0], got[1])
        if isinstance(got, list):
            return got[0]
        return got
    raise AcisError("Unknown surface %r inside a surface definition." % (w,))


def spl_common(c):
    out = {"level": None, "bs": None, "ur": None, "vr": None, "cu": None, "cv": None}
    try:
        lvl = _approx(c)
        out["level"] = lvl
        if lvl in ("full", None) and c.more() and _word(c.peek(), ("nubs", "nurbs", "nullbs")):
            if _word(c.peek(), ("nullbs",)):
                c.take()
            else:
                out["bs"] = _bs3_at(c, True)
        elif lvl == "none":
            out["ur"] = c.interval()
            out["vr"] = c.interval()
            out["cu"] = _enum(c)
            out["cv"] = _enum(c)
        elif lvl == "summary":
            out["ur"], out["vr"] = _summary(c, True)
    except (AcisError, ValueError, TypeError, IndexError):
        pass
    return out


def _rng(r):
    if r is None or r[0] is None or r[1] is None or not r[1] > r[0]:
        return None
    return float(r[0]), float(r[1])


class Proc1:
    def __init__(self, f, lo, hi):
        self.f = f
        self.lo = lo
        self.hi = hi
        self.closed = False

    def eval(self, t):
        return self.f(t)


def _cparam(cur, p, lo=None, hi=None):
    if isinstance(cur, Straight):
        return cur.param(p)
    if lo is not None and hi is not None and not isinstance(cur, Ellipse):
        ts = np.linspace(lo, hi, 65)
        pts = np.array([cur.eval(t) for t in ts])
        k = int(np.argmin(np.einsum("ij,ij->i", pts - p, pts - p)))
        t = float(ts[k])
        h = (hi - lo) * 1e-6
        for _ in range(25):
            d1 = (cur.eval(t + h) - cur.eval(t - h)) / (2 * h)
            den = float(d1 @ d1)
            if den < 1e-300:
                break
            step = float((p - cur.eval(t)) @ d1) / den
            t = min(max(t + step, lo), hi)
            if abs(step) < 1e-12 * (1.0 + abs(t)):
                break
        return t
    return cur.param(p)


class Proc(Spline):
    planar = False

    def __init__(self, f, ur=None, vr=None, pu=None, pv=None, rough=None, kind="proc"):
        self.f = f
        self.rough = rough
        self.kind = kind
        self.fixed_u = _rng(ur)
        self.fixed_v = _rng(vr)
        self.pu0 = pu
        self.pv0 = pv
        self.uvsign = 1
        self.ready = False
        self.seen_u = None
        self.seen_v = None
        if pu and self.fixed_u is None:
            self.fixed_u = (0.0, pu)
        if pv and self.fixed_v is None:
            self.fixed_v = (0.0, pv)
        if self.fixed_u is not None and self.fixed_v is not None:
            self.setup(self.fixed_u, self.fixed_v)

    def setup(self, ur, vr):
        self.u0, self.u1 = ur
        self.v0, self.v1 = vr
        self.pu = self.pu0
        self.pv = self.pv0
        if self.pu:
            self.u1 = self.u0 + self.pu
        if self.pv:
            self.v1 = self.v0 + self.pv
        self.urange = (None, None) if self.pu else (self.u0, self.u1)
        self.vrange = (None, None) if self.pv else (self.v0, self.v1)
        self.hstep = max(self.u1 - self.u0, self.v1 - self.v0) or 1.0
        n = 16
        self.gu = np.linspace(self.u0, self.u1, n + 1)
        self.gv = np.linspace(self.v0, self.v1, n + 1)
        self.grid = np.array([[self.f(a, b) for b in self.gv] for a in self.gu])
        if not np.all(np.isfinite(self.grid)) or float(np.abs(self.grid).max()) > 1e15 or not math.isfinite(self.hstep):
            raise AcisError("A procedural surface is out of range.")
        self.ready = True

    def prepare(self, pts):
        if self.fixed_u is not None and self.fixed_v is not None:
            if self.rough is None or getattr(self, "checked", False):
                return
            self.checked = True
            us, vs = [], []
            for p in pts:
                got = self.rough(np.asarray(p, dtype=float))
                if got is not None and math.isfinite(got[0]) and math.isfinite(got[1]):
                    us.append(got[0])
                    vs.append(got[1])
            if not us:
                return
            ur, vr = self.fixed_u, self.fixed_v
            if not self.pu0 and (min(us) < ur[0] - 1e-6 * (ur[1] - ur[0]) or max(us) > ur[1] + 1e-6 * (ur[1] - ur[0])):
                ur = (min(ur[0], min(us)), max(ur[1], max(us)))
            if not self.pv0 and (min(vs) < vr[0] - 1e-6 * (vr[1] - vr[0]) or max(vs) > vr[1] + 1e-6 * (vr[1] - vr[0])):
                vr = (min(vr[0], min(vs)), max(vr[1], max(vs)))
            if (ur, vr) != (self.fixed_u, self.fixed_v):
                self.fixed_u, self.fixed_v = ur, vr
                self.setup(ur, vr)
            return
        if self.rough is None:
            raise AcisError("A procedural surface has no parameter range.")
        us, vs = [], []
        for p in pts:
            got = self.rough(np.asarray(p, dtype=float))
            if got is not None:
                us.append(got[0])
                vs.append(got[1])
        if not us:
            raise AcisError("A procedural surface has no parameter range.")

        def grow(fixed, seen, vals):
            if fixed is not None:
                return fixed, seen
            lo, hi = min(vals), max(vals)
            if seen is not None:
                lo, hi = min(lo, seen[0]), max(hi, seen[1])
            span = (hi - lo) or 1.0
            return (lo - 0.05 * span, hi + 0.05 * span), (lo, hi)

        ur, self.seen_u = grow(self.fixed_u, self.seen_u, us)
        vr, self.seen_v = grow(self.fixed_v, self.seen_v, vs)
        self.setup(ur, vr)

    def eval(self, u, v):
        u, v = self.wrap(u, v)
        return self.f(u, v)

    def newton(self, p, u, v):
        for _ in range(40):
            q = self.eval(u, v)
            r = p - q
            su, sv = self.deriv(u, v)
            a11, a12, a22 = float(su @ su), float(su @ sv), float(sv @ sv)
            b1, b2 = float(r @ su), float(r @ sv)
            det = a11 * a22 - a12 * a12
            if abs(det) < 1e-300:
                if a11 > 1e-300:
                    du, dv = b1 / a11, 0.0
                elif a22 > 1e-300:
                    du, dv = 0.0, b2 / a22
                else:
                    break
            else:
                du = (b1 * a22 - b2 * a12) / det
                dv = (a11 * b2 - a12 * b1) / det
            u, v = u + du, v + dv
            if not self.pu:
                u = min(max(u, self.u0), self.u1)
            if not self.pv:
                v = min(max(v, self.v0), self.v1)
            if abs(du) + abs(dv) < 1e-13 * self.hstep:
                break
        return u, v, float(np.linalg.norm(self.eval(u, v) - p))

    def inv(self, p, hint=None):
        if not self.ready:
            self.prepare([p])
        starts = []
        if hint is not None:
            starts.append(hint)
        if self.rough is not None:
            got = self.rough(p)
            if got is not None:
                starts.append(got)
        d = np.einsum("ijk,ijk->ij", self.grid - p, self.grid - p)
        i, j = np.unravel_index(int(np.argmin(d)), d.shape)
        starts.append((float(self.gu[i]), float(self.gv[j])))
        best = None
        for u, v in starts:
            got = self.newton(p, float(u), float(v))
            if best is None or got[2] < best[2]:
                best = got
            if got[2] < 1e-9 * self.hstep:
                break
        return best[0], best[1]


def _rotate(x, a, d, ang):
    qx, qy, qz = float(x[0] - a[0]), float(x[1] - a[1]), float(x[2] - a[2])
    dx, dy, dz = float(d[0]), float(d[1]), float(d[2])
    c, s = math.cos(ang), math.sin(ang)
    k = (dx * qx + dy * qy + dz * qz) * (1.0 - c)
    return np.array([a[0] + qx * c + (dy * qz - dz * qy) * s + dx * k, a[1] + qy * c + (dz * qx - dx * qz) * s + dy * k, a[2] + qz * c + (dx * qy - dy * qx) * s + dz * k])


def proc_rotsur(c, m, sv=None):
    cur = inline_curve(c)
    a = c.vec()
    d = unit(c.vec())
    com = spl_common(c)
    if com["bs"] is not None or cur is None:
        return com["bs"]
    lo, hi, per = _crange(cur)
    ur = _rng(com["ur"]) or ((lo, hi) if lo is not None else None)

    def f(u, v):
        return _rotate(cur.eval(u), a, d, v)

    def hr(p):
        q = p - a
        h = float(q @ d)
        w = q - h * d
        return h, w

    def rough(p):
        h, w = hr(p)
        r = float(np.linalg.norm(w))
        if isinstance(cur, Straight):
            q0 = cur.root - a
            dd = float(cur.d @ d)
            if abs(dd) > 1e-9 * float(np.linalg.norm(cur.d)):
                t = (h - float(q0 @ d)) / dd
            else:
                w0 = q0 - float(q0 @ d) * d
                dp = cur.d - dd * d
                A2 = float(dp @ dp) or 1.0
                B = float(w0 @ dp)
                C = float(w0 @ w0) - r * r
                disc = max(B * B - A2 * C, 0.0)
                t = (-B + math.sqrt(disc)) / A2
        else:
            u0, u1 = (ur if ur is not None else (lo, hi))
            if u0 is None:
                return None
            if per and lo is not None:
                u0, u1 = u0, u0 + per
            ts = np.linspace(u0, u1, 97)
            best = None
            for t in ts:
                hq, wq = hr(cur.eval(t))
                e = (hq - h) ** 2 + (float(np.linalg.norm(wq)) - r) ** 2
                if best is None or e < best[0]:
                    best = (e, t)
            t = best[1]
        hq, wq = hr(cur.eval(t))
        if np.linalg.norm(wq) < 1e-12 or r < 1e-12:
            return t, 0.0
        ang = math.atan2(float(np.cross(wq, w) @ d), float(wq @ w))
        return t, ang

    pu = per if ur is not None and per and abs((ur[1] - ur[0]) - per) < 1e-9 * max(1.0, per) else None
    return Proc(f, ur, (0.0, TWO_PI), pu, TWO_PI, rough, "rotsur")


def _frames(path, lo, hi, x0, t0, n=256):
    ts = np.linspace(lo, hi, n + 1)
    pts = np.array([path.eval(t) for t in ts])
    h = (hi - lo) * 1e-6
    tans = np.array([unit((path.eval(t + h) - path.eval(t - h))) for t in ts])
    if t0 is not None and float(np.linalg.norm(t0)) > 1e-12 and float(tans[0] @ unit(t0)) < 0:
        tans = -tans
    r = x0 - float(x0 @ tans[0]) * tans[0]
    r = unit(r) if float(np.linalg.norm(r)) > 1e-12 else perp(tans[0])
    rs = [r]
    for i in range(n):
        v1 = pts[i + 1] - pts[i]
        c1 = float(v1 @ v1)
        if c1 < 1e-300:
            rs.append(rs[-1])
            continue
        rl = rs[-1] - (2.0 / c1) * float(v1 @ rs[-1]) * v1
        tl = tans[i] - (2.0 / c1) * float(v1 @ tans[i]) * v1
        v2 = tans[i + 1] - tl
        c2 = float(v2 @ v2)
        rn = rl - (2.0 / c2) * float(v2 @ rl) * v2 if c2 > 1e-300 else rl
        rs.append(unit(rn))
    return ts, tans, np.array(rs)


def proc_sweepsur(c, m, sv=None):
    if c.more() and (c.is_flag(True) or _word(c.peek(), ("angled", "normal"))):
        c.take()
    prof = inline_curve(c)
    path = inline_curve(c)
    if c.more() and (c.is_flag(True) or _word(c.peek(), ("angled", "normal"))):
        c.take()
    c.vec()
    if sv is not None:
        c.vec()
    c.vec()
    x0 = c.vec()
    c.vec()
    z0 = c.vec()
    lo = hi = None
    if c.is_num():
        lo, hi = c.num(), c.num()
        for _ in range(2):
            if c.is_num():
                c.num()
    laws = []
    while c.more() and len(laws) < 3 and (isinstance(c.peek(), Text) or _word(c.peek(), ("null_law",))):
        laws.append(read_law(c))
    rail, draft, scale = (laws + [None, None, None])[:3]
    com = spl_common(c) if c.more() else {"bs": None}
    if com["bs"] is not None:
        return com["bs"]
    if prof is None or path is None:
        return None
    plo, phi, pper = _crange(prof)
    qlo, qhi, _ = _crange(path)
    if lo is not None and hi is not None and hi > lo:
        qlo, qhi = lo, hi
    if qlo is None:
        if isinstance(path, Straight):
            qlo, qhi = 0.0, 1.0
        else:
            return None
    probe = (qlo, 0.5 * (qlo + qhi), qhi)
    if rail is not None:
        _vec3(rail(qlo))
    if scale is not None and all(np.allclose(scale(x), 1.0, rtol=0, atol=1e-14) for x in probe):
        scale = None
    if draft is not None and all(not isinstance(draft(x), np.ndarray) and abs(float(draft(x))) < 1e-15 for x in probe):
        draft = None
    straight = isinstance(path, Straight) and rail is None
    ts, tans, rs = _frames(path, qlo, qhi, x0, z0) if not isinstance(path, Straight) else (None, None, None)
    if isinstance(path, Straight):
        t0 = unit(path.d)
        if float(t0 @ z0) < 0 and float(np.linalg.norm(z0)) > 1e-12:
            t0 = -t0
    else:
        t0 = tans[0]
    r0 = x0 - float(x0 @ t0) * t0
    r0 = unit(r0) if float(np.linalg.norm(r0)) > 1e-12 else perp(t0)
    s0 = np.cross(t0, r0)
    base = path.eval(qlo)
    if ts is not None:
        seg = np.linalg.norm(np.diff(np.array([path.eval(t) for t in ts]), axis=0), axis=1)
        arc = np.concatenate([[0.0], np.cumsum(seg)])
    else:
        arc = None

    def tangent(v):
        if isinstance(path, Straight):
            return t0
        h = (qhi - qlo) * 1e-6
        return unit(path.eval(v + h) - path.eval(v - h))

    def frame(v):
        o = path.eval(v)
        if rail is not None:
            t = tangent(v)
            if float(t @ tans[0] if tans is not None else t @ t0) < 0:
                t = -t
            rv = _vec3(rail(v))
            r = rv - float(rv @ t) * t
            if float(np.linalg.norm(r)) < 1e-12:
                r = perp(t)
            r = unit(r)
            return o, r, np.cross(t, r), t
        if ts is None:
            return o, r0, s0, t0
        k = (v - qlo) / (qhi - qlo) * (len(ts) - 1)
        k0 = int(min(max(math.floor(k), 0), len(ts) - 2))
        f = min(max(k - k0, 0.0), 1.0)
        t = unit(tans[k0] * (1 - f) + tans[k0 + 1] * f)
        r = rs[k0] * (1 - f) + rs[k0 + 1] * f
        r = unit(r - float(r @ t) * t)
        return o, r, np.cross(t, r), t

    ref = frame(qlo)[1:] if rail is not None else (r0, s0, t0)

    def arclen(v):
        if arc is None:
            return float(np.linalg.norm(path.eval(v) - base))
        k = (v - qlo) / (qhi - qlo) * (len(ts) - 1)
        k0 = int(min(max(math.floor(k), 0), len(ts) - 2))
        f = min(max(k - k0, 0.0), 1.0)
        return float(arc[k0] * (1 - f) + arc[k0 + 1] * f)

    def local(u, v):
        q = prof.eval(u) - base
        a, b, cc = float(q @ ref[0]), float(q @ ref[1]), float(q @ ref[2])
        if draft is not None:
            ang = draft(v)
            ang = float(ang if not isinstance(ang, np.ndarray) else ang[0])
            if abs(ang) > 1e-15:
                h = (phi - plo) * 1e-5 if plo is not None else 1e-5
                dq = prof.eval(u + h) - prof.eval(u - h)
                da, db = float(dq @ ref[0]), float(dq @ ref[1])
                ln = math.hypot(da, db)
                if ln > 1e-300:
                    na, nb = db / ln, -da / ln
                    if na * a + nb * b < 0:
                        na, nb = -na, -nb
                    d = math.tan(ang) * arclen(v)
                    a, b = a + d * na, b + d * nb
        if scale is not None:
            sc = scale(v)
            if isinstance(sc, np.ndarray):
                a, b, cc = a * float(sc[0]), b * float(sc[1]), cc * float(sc[2])
            else:
                a, b = a * float(sc), b * float(sc)
        return a, b, cc

    def f(u, v):
        if straight and draft is None and scale is None:
            return prof.eval(u) + (path.eval(v) - base)
        a, b, cc = local(u, v)
        o, r, s, t = frame(v)
        return o + a * r + b * s + cc * t

    def rough(p):
        if straight:
            v = path.param(p)
            u = _cparam(prof, p - (path.eval(v) - base), plo, phi)
            return u, v
        v = _cparam(path, p, qlo, qhi)
        o, r, s, t = frame(v)
        q = p - o
        back = base + float(q @ r) * ref[0] + float(q @ s) * ref[1] + float(q @ t) * ref[2]
        return _cparam(prof, back, plo, phi), v

    ur = (plo, phi) if plo is not None else None
    vr = None if straight else (qlo, qhi)
    return Proc(f, ur, vr, pper if ur is not None else None, None, rough, "sweepsur")


def proc_offsur(c, m, sv=None):
    base = inline_surface(c)
    dist = c.num()
    if m.version < 500:
        for _ in range(4):
            if c.is_num():
                c.num()
    for _ in range(2):
        if c.more() and c.is_flag(True):
            c.flag()
    com = spl_common(c) if c.more() else {"bs": None}
    if com["bs"] is not None:
        return com["bs"]
    if base is None:
        return None
    if isinstance(base, Plane):
        return [Plane(base.root + dist * base.n, base.n, base.e1), Plane(base.root - dist * base.n, base.n, base.e1)]
    if isinstance(base, Sphere) and dist < base.R:
        return [Sphere(base.c, base.uvsign * (base.R + dist), base.e1, base.e3), Sphere(base.c, base.uvsign * (base.R - dist), base.e1, base.e3)]
    out = []
    for sg in (1.0, -1.0):
        out.append(_offset_proc(base, sg * dist))
    return out


def _offset_proc(base, dist):
    fast = isinstance(base, Spline) and "P" in base.__dict__

    def f(u, v):
        if fast:
            p, du, dv = base.eval_d(u, v)
        else:
            p = base.eval(u, v)
            du, dv = base.deriv(u, v)
        n = np.array([du[1] * dv[2] - du[2] * dv[1], du[2] * dv[0] - du[0] * dv[2], du[0] * dv[1] - du[1] * dv[0]])
        ln = math.sqrt(float(n @ n))
        return p + (dist * n / ln if ln > 1e-300 else 0.0)

    def rough(p):
        return base.inv(p)

    ur = (base.u0, base.u1) if isinstance(base, Spline) and getattr(base, "ready", True) and hasattr(base, "u0") else None
    vr = (base.v0, base.v1) if isinstance(base, Spline) and getattr(base, "ready", True) and hasattr(base, "v0") else None
    if base.pu and ur is None:
        ur = (0.0, base.pu)
    if base.pv and vr is None:
        vr = (0.0, base.pv)
    if vr is None and base.vrange[0] is not None and base.vrange[1] is not None:
        vr = base.vrange
    pr = Proc(f, ur, vr, base.pu, base.pv, rough, "offsur")
    pr.uvsign = base.uvsign
    pr.base = base
    return pr


def proc_sumsur(c, m, sv=None):
    c1 = inline_curve(c)
    c2 = inline_curve(c)
    dat = c.vec()
    com = spl_common(c) if c.more() else {"bs": None}
    if com["bs"] is not None:
        return com["bs"]
    if c1 is None or c2 is None:
        return None
    l1, h1, p1 = _crange(c1)
    l2, h2, p2 = _crange(c2)
    ur = _rng(com.get("ur")) or ((l1, h1) if l1 is not None else None)
    vr = _rng(com.get("vr")) or ((l2, h2) if l2 is not None else None)

    def f(u, v):
        return c1.eval(u) + c2.eval(v) - dat

    def rough(p):
        u = _cparam(c1, p - c2.eval(vr[0] if vr else 0.0) + dat, *(ur or (None, None)))
        v = _cparam(c2, p - c1.eval(u) + dat, *(vr or (None, None)))
        return u, v

    return Proc(f, ur, vr, p1 if ur and p1 and abs(ur[1] - ur[0] - p1) < 1e-9 else None, p2 if vr and p2 and abs(vr[1] - vr[0] - p2) < 1e-9 else None, rough, "sumsur")


def proc_skinsur(c, m, sv=None):
    bs = _top_bs3(c.t[c.i:], m, True)
    if bs is not None:
        return bs
    count = None
    curves = []
    knots = []
    last = None
    while c.more():
        v = c.peek()
        if v is OPEN:
            c.sub()
            continue
        if v is CLOSE:
            c.take()
            continue
        if _word(v, APPROX):
            break
        if _word(v, CURVE_IDS):
            cur = inline_curve(c)
            curves.append(cur)
            knots.append(last)
            last = None
            continue
        if _word(v, SURFACE_IDS):
            inline_surface(c)
            continue
        c.take()
        if isinstance(v, (int, float)) and not isinstance(v, (Ptr, Flag)):
            if count is None and isinstance(v, int) and v >= 2 and not curves:
                count = int(v)
            last = float(v)
    secs = [s for s in curves[:count] if s is not None] if count else [s for s in curves if s is not None]
    if len(secs) < 2:
        return None
    ks = knots[:len(secs)]
    if any(k is None for k in ks) or any(b <= a for a, b in zip(ks, ks[1:])):
        ks = [float(i) for i in range(len(secs))]
    rngs = []
    for s in secs:
        lo, hi, per = _crange(s)
        if lo is None:
            return None
        rngs.append((lo, hi, per))
    closed = all(r[2] for r in rngs)
    ks = np.array(ks, dtype=float)

    def pts(u):
        return [s.eval(lo + u * (hi - lo)) for s, (lo, hi, _) in zip(secs, rngs)]

    def f(u, v):
        P = pts(u)
        n = len(P)
        if n == 2:
            w = (v - ks[0]) / (ks[1] - ks[0])
            return P[0] * (1 - w) + P[1] * w
        k = int(np.searchsorted(ks, v) - 1)
        k = min(max(k, 0), n - 2)
        h = ks[k + 1] - ks[k]
        w = (v - ks[k]) / h

        def tan(i):
            if i == 0:
                return (P[1] - P[0]) / (ks[1] - ks[0])
            if i == n - 1:
                return (P[-1] - P[-2]) / (ks[-1] - ks[-2])
            return (P[i + 1] - P[i - 1]) / (ks[i + 1] - ks[i - 1])

        h00, h10, h01, h11 = 2 * w ** 3 - 3 * w ** 2 + 1, w ** 3 - 2 * w ** 2 + w, -2 * w ** 3 + 3 * w ** 2, w ** 3 - w ** 2
        return h00 * P[k] + h10 * h * tan(k) + h01 * P[k + 1] + h11 * h * tan(k + 1)

    return Proc(f, (0.0, 1.0), (float(ks[0]), float(ks[-1])), 1.0 if closed else None, None, None, "skinsur")


def _read_support(c, sv):
    kind = canon(str(c.take()))
    surf = inline_surface(c)
    inline_curve(c)
    read_bs2(c)
    c.vec()
    if sv is not None:
        read_bs2(c)
        c.num()
        read_bs2(c)
    return kind, _surface_obj(surf)


def _foot(s, p):
    u, v = s.inv(p)
    return s.eval(u, v)


def proc_rbblnsur(c, m, sv=None):
    s1 = _read_support(c, sv)[1]
    s2 = _read_support(c, sv)[1]
    spine = inline_curve(c)
    c.num()
    c.num()
    rad = c.take()
    if not (rad == "no_radius" or (isinstance(rad, int) and not isinstance(rad, Ptr) and int(rad) == -1)):
        return None
    iu = c.interval()
    iv = c.interval()
    for _ in range(4):
        c.num()
    com = spl_common(c)
    if com["bs"] is not None:
        return com["bs"]
    if spine is None or s1 is None or s2 is None:
        return None
    lo, hi, per = _crange(spine)
    if iv[0] is not None and iv[1] is not None and iv[1] > iv[0]:
        lo, hi = iv
    if lo is None:
        return None
    u0, u1 = (iu if iu[0] is not None and iu[1] is not None and iu[1] > iu[0] else (0.0, 1.0))
    for s in (s1, s2):
        s.prepare([spine.eval(lo), spine.eval(hi), spine.eval(0.5 * (lo + hi))])

    def f(u, v):
        cpt = spine.eval(v)
        a = _foot(s1, cpt) - cpt
        b = _foot(s2, cpt) - cpt
        ra, rb = float(np.linalg.norm(a)), float(np.linalg.norm(b))
        w = (u - u0) / (u1 - u0)
        if ra < 1e-300 or rb < 1e-300:
            return cpt + a + (b - a) * w
        ea, eb = a / ra, b / rb
        om = math.acos(max(-1.0, min(1.0, float(ea @ eb))))
        r = ra + (rb - ra) * w
        if om < 1e-9:
            return cpt + ea * r
        return cpt + r * (math.sin((1 - w) * om) * ea + math.sin(w * om) * eb) / math.sin(om)

    def rough(p):
        v = _cparam(spine, p, lo, hi)
        cpt = spine.eval(v)
        a = _foot(s1, cpt) - cpt
        b = _foot(s2, cpt) - cpt
        q = p - cpt
        ab = math.atan2(float(np.linalg.norm(np.cross(a, b))), float(a @ b))
        aq = math.atan2(float(np.linalg.norm(np.cross(a, q))), float(a @ q))
        return u0 + (aq / ab if ab > 1e-12 else 0.0) * (u1 - u0), v

    return Proc(f, (u0, u1), (lo, hi), None, None, rough, "rbblnsur")


def _taper_data(c):
    base = _surface_obj(inline_surface(c))
    cur = inline_curve(c)
    read_bs2(c)
    c.num()
    com = spl_common(c)
    rest = []
    while c.more():
        if c.is_num():
            rest.append(c.num())
        elif c.peek() is OPEN:
            break
        else:
            c.take()
    return base, cur, com, rest


def proc_taper(c, m, sv=None, kind="swepttapersur", force=False):
    base, cur, com, rest = _taper_data(c)
    if com["bs"] is not None and not force:
        return com["bs"]
    if base is None or cur is None or len(rest) < 5:
        return None
    D = unit(np.array(rest[-5:-2], dtype=float))
    sa, ca = rest[-2], rest[-1]
    hyp = math.hypot(sa, ca)
    if not hyp > 1e-12 or not float(np.linalg.norm(D)) > 0.5:
        return None
    sa, ca = sa / hyp, ca / hyp
    lo, hi, per = _crange(cur)
    if lo is None and isinstance(cur, Straight):
        lo, hi = -1e300, 1e300
    elif lo is None:
        return None
    if isinstance(base, Surface):
        a, b = (lo, hi) if hi - lo < 1e299 else (0.0, 1.0)
        base.prepare([cur.eval(a), cur.eval(0.5 * (a + b)), cur.eval(b)])
    cache = {}
    h = (hi - lo) * 1e-6 if hi - lo < 1e299 else 1e-6

    def frame(u):
        got = cache.get(u)
        if got is not None:
            return got
        p = cur.eval(u)
        t = unit(cur.eval(min(u + h, hi) if not per else u + h) - cur.eval(max(u - h, lo) if not per else u - h))
        uu, vv = base.inv(p)
        su, sv_ = base.deriv(uu, vv)
        n = unit(np.cross(su, sv_))
        npd = n - float(n @ D) * D
        if float(np.linalg.norm(npd)) < 1e-6:
            npd = np.cross(D, t)
        npd = unit(npd)
        if kind == "ruledtapersur" or kind == "edgetapersur":
            side = np.cross(t, D)
            side = unit(side) if float(np.linalg.norm(side)) > 1e-9 else npd
            if float(side @ npd) < 0:
                side = -side
            npd = side
        got = (p, npd)
        if len(cache) > 50000:
            cache.clear()
        cache[u] = got
        return got

    def make(sg):
        def f(u, v):
            p, npd = frame(u)
            return p + v * (ca * D + sg * sa * npd)

        def rough(p):
            u = _cparam(cur, p, lo, hi) if not per else cur.param(p)
            q, npd = frame(u)
            r = ca * D + sg * sa * npd
            return u, float((p - q) @ r)

        return Proc(f, (lo, hi) if per else None, None, per, None, rough, "taper")

    return [make(1.0), make(-1.0)]


PROCS = {"rotsur": proc_rotsur, "sweepsur": proc_sweepsur, "offsur": proc_offsur, "sumsur": proc_sumsur, "skinsur": proc_skinsur, "loftsur": proc_skinsur,
         "rbblnsur": proc_rbblnsur, "helix_spl_line": proc_helixsur}
for _k in ("swepttapersur", "edgetapersur", "ruledtapersur", "shadowtapersur"):
    PROCS[_k] = (lambda k: lambda c, m, sv=None: proc_taper(c, m, sv, k))(_k)


def spline_from(inner, m, rev):
    if not inner:
        return None
    name = canon(inner[0]) if isinstance(inner[0], str) else ""
    fn = PROCS.get(name)
    c = Cur(inner, m, 1 if name else 0)
    sv = _skip_version(c) if name else None
    if fn is not None:
        try:
            got = fn(c, m, sv)
            if isinstance(got, dict):
                return got, rev
            if got is not None:
                if isinstance(got, list):
                    for g in got:
                        g.uvsign *= -1 if rev else 1
                else:
                    got.uvsign *= -1 if rev else 1
                return got
        except (AcisError, ValueError, TypeError, IndexError, ZeroDivisionError):
            pass
    c = Cur(inner, m, 1 if name else 0)
    if name:
        _skip_version(c)
    com = spl_common(c)
    if com["bs"] is not None:
        return com["bs"], rev
    bs = _top_bs3(inner, m, True)
    return (bs, rev) if bs is not None else None


class Polyline:
    def __init__(self, pts):
        self.P = np.array(pts, dtype=float)
        seg = np.linalg.norm(np.diff(self.P, axis=0), axis=1)
        s = np.concatenate([[0.0], np.cumsum(seg)])
        self.length = float(s[-1])
        self.s = s / self.length if self.length > 0 else np.linspace(0.0, 1.0, len(self.P))

    def at(self, t):
        t = min(max(t, 0.0), 1.0)
        k = int(np.searchsorted(self.s, t, side="right") - 1)
        k = min(max(k, 0), len(self.P) - 2)
        d = self.s[k + 1] - self.s[k]
        w = (t - self.s[k]) / d if d > 0 else 0.0
        return self.P[k] * (1 - w) + self.P[k + 1] * w


def _turns(P):
    n = len(P)
    out = []
    for i in range(n):
        a = P[i] - P[i - 1]
        b = P[(i + 1) % n] - P[i]
        la, lb = float(np.linalg.norm(a)), float(np.linalg.norm(b))
        out.append(math.acos(max(-1.0, min(1.0, float(a @ b) / (la * lb)))) if la > 0 and lb > 0 else 0.0)
    return out


def boundary_patch(rings, corners):
    rings = [np.array(r, dtype=float) for r in rings if len(r) >= 2]
    if not rings:
        raise AcisError("A face has no boundary to draw it from.")
    if len(rings) == 2:
        return _loft_patch(rings[0], rings[1])
    per = [float(np.linalg.norm(np.diff(np.vstack([r, r[:1]]), axis=0), axis=1).sum()) for r in rings]
    k = int(np.argmax(per))
    P = rings[k]
    n = len(P)
    if n < 3:
        raise AcisError("A face boundary is too short to draw it from.")
    turn = _turns(P)
    cand = sorted(i for i in corners[k] if 0 <= i < n) if corners and k < len(corners) else []
    if len(cand) > 4:
        cand = sorted(sorted(cand, key=lambda i: -turn[i])[:4])
    if len(cand) < 3:
        start = cand[0] if cand else 0
        seg = np.linalg.norm(np.diff(np.vstack([P[start:], P[:start], P[start:start + 1]]), axis=0), axis=1)
        s = np.concatenate([[0.0], np.cumsum(seg)])
        cand = sorted({(start + int(np.argmin(np.abs(s[:-1] - q * s[-1])))) % n for q in (0.0, 0.25, 0.5, 0.75)})
        if len(cand) < 3:
            raise AcisError("A face boundary is too short to draw it from.")
    if len(cand) == 3:
        j = int(np.argmin([turn[i] for i in cand]))
        cand = cand[:j + 1] + [cand[j]] + cand[j + 1:]
    sides = []
    for j in range(4):
        a, b = cand[j], cand[(j + 1) % 4]
        idx = [a, a] if a == b else (list(range(a, b + 1)) if b > a else list(range(a, n)) + list(range(0, b + 1)))
        sides.append(Polyline([P[i] for i in idx]))
    B, R = sides[0], sides[1]
    Tp = Polyline(sides[2].P[::-1])
    L = Polyline(sides[3].P[::-1])
    c0, c1, c2, c3 = B.P[0], B.P[-1], Tp.P[-1], Tp.P[0]

    def f(u, v):
        return ((1 - v) * B.at(u) + v * Tp.at(u) + (1 - u) * L.at(v) + u * R.at(v)
                - ((1 - u) * (1 - v) * c0 + u * (1 - v) * c1 + (1 - u) * v * c3 + u * v * c2))

    known = []
    for side, fix in ((B, lambda t: (t, 0.0)), (R, lambda t: (1.0, t)), (Tp, lambda t: (t, 1.0)), (L, lambda t: (0.0, t))):
        for p, t in zip(side.P, side.s):
            known.append((p, fix(float(t))))
    return _patch_proc(f, known, None, "patch")


class _Herm:
    def __init__(self, pts):
        fit = fit_curve_pts(pts)
        self.s = np.array([t for t, _ in fit["knots"]], dtype=float)
        self.C = fit["ctrl"]
        self.L = float(self.s[-1]) or 1.0

    def _span(self, t):
        x = min(max(t, 0.0), 1.0) * self.L
        k = int(np.searchsorted(self.s, x, side="right") - 1)
        k = min(max(k, 0), len(self.s) - 2)
        h = self.s[k + 1] - self.s[k]
        return k, (x - self.s[k]) / h if h > 0 else 0.0, h

    def at(self, t):
        k, w, _ = self._span(t)
        return _bern(w) @ self.C[3 * k:3 * k + 4]

    def d(self, t):
        k, w, h = self._span(t)
        B = self.C[3 * k:3 * k + 4]
        db = 3 * ((1 - w) ** 2 * (B[1] - B[0]) + 2 * w * (1 - w) * (B[2] - B[1]) + w * w * (B[3] - B[2]))
        return db * (self.L / h if h > 0 else 0.0)

    def d2(self, t):
        e = 0.02
        a = min(max(t, e), 1.0 - e)
        return (self.at(a + e) - 2.0 * self.at(a) + self.at(a - e)) / (e * e)


def _surf_normal(s, p):
    u, v = s.inv(p)
    su, sv = s.deriv(u, v)
    return unit(np.cross(su, sv))


def _vbl_plane(CS):
    allp = CS.reshape(-1, 3)
    c = allp.mean(axis=0)
    _, _, vt = np.linalg.svd(allp - c)
    e1, e2 = vt[0], vt[1]
    Q = np.einsum("ijk,lk->ijl", CS - c, np.array([e1, e2]))
    ring = Q[:, :-1].reshape(-1, 2)
    if area2(ring, list(range(len(ring)))) < 0:
        e2 = -e2
        Q[..., 1] = -Q[..., 1]
    return c, e1, e2, Q


def vbl_patch(sides, normals):
    n = len(sides)
    NC = 256
    CS = np.array([[sd.at(k / NC) for k in range(NC + 1)] for sd in sides])
    c0p, e1, e2, Q = _vbl_plane(CS)
    cen = np.mean([sd.at(0.5) for sd in sides], axis=0)
    ribbons = []
    for i in range(n):
        C = sides[i]
        prev, nxt = sides[i - 1], sides[(i + 1) % n]
        t0 = -prev.d(1.0)
        t1 = nxt.d(0.0)
        ns, far = normals[i] if normals[i] is not None else (None, None)
        samples = np.linspace(0.0, 1.0, 33)
        bs = []
        vote = 0.0
        for s in samples:
            p = C.at(s)
            tg = C.d(s)
            try:
                nv = ns(p, s) if ns is not None else None
            except (AcisError, ArithmeticError, ValueError, np.linalg.LinAlgError):
                nv = None
            if nv is None or not float(np.linalg.norm(nv)) > 0.5:
                b = cen - p
                tu = unit(tg)
                b = b - float(b @ tu) * tu
                nv = None
            else:
                b = np.cross(nv, tg)
                vote += float(b @ (p - far)) if far is not None else float(b @ (cen - p))
            bs.append([unit(b), nv])
        if vote < 0:
            for item in bs:
                if item[1] is not None:
                    item[0] = -item[0]
        u0, u1 = unit(t0), unit(t1)
        c0, c1 = u0 - bs[0][0], u1 - bs[-1][0]
        T = []
        K = []
        for k, s in enumerate(samples):
            b, nv = bs[k]
            dvec = b + (1 - s) * c0 + s * c1
            tg = C.d(s)
            if nv is None or not float(np.linalg.norm(nv)) > 0.5:
                nv = unit(np.cross(tg, b))
            dvec = unit(dvec - float(dvec @ nv) * nv)
            t2 = np.array([float(tg @ e1), float(tg @ e2)])
            n2 = unit(np.array([-t2[1], t2[0]]))
            inward = float(dvec @ (n2[0] * e1 + n2[1] * e2))
            g2 = float(tg @ tg)
            kap = float(C.d2(s) @ nv) / g2 if g2 > 1e-300 else 0.0
            T.append(dvec / max(inward, 0.05))
            K.append(kap * nv)
        ribbons.append((np.array(T), np.array(K)))

    RT = np.array([r[0] for r in ribbons])
    RK = np.array([r[1] for r in ribbons])
    QA = Q[:, :-1]
    QD = Q[:, 1:] - Q[:, :-1]
    QL = np.maximum(np.einsum("ijk,ijk->ij", QD, QD), 1e-300)
    idx = np.arange(n)
    left, right = (idx - 1) % n, (idx + 1) % n
    graph = []
    for i in range(n):
        a, b = Q[i, 0], Q[i, -1]
        ln = float(np.linalg.norm(b - a))
        if ln < 1e-12:
            graph.append(None)
            continue
        uu = (b - a) / ln
        nn = np.array([-uu[1], uu[0]])
        sig = (Q[i] - a) @ uu / ln
        if np.any(np.diff(sig) <= 0):
            graph.append(None)
            continue
        graph.append((a, uu, nn, ln, sig, (Q[i] - a) @ nn))

    def table(tab, s, cells):
        x = np.clip(s, 0.0, 1.0) * cells
        k = np.minimum(x.astype(int), cells - 1)
        w = (x - k)[:, None]
        return tab[idx, k] * (1 - w) + tab[idx, k + 1] * w

    def f(u, v):
        q = np.array([u, v], dtype=float)
        d = np.zeros(n)
        poly = [i for i in range(n) if graph[i] is None]
        for i in range(n):
            g = graph[i]
            if g is not None:
                a, uu, nn, ln, sig, hh = g
                r = q - a
                d[i] = float(r @ nn) - float(np.interp(float(r @ uu) / ln, sig, hh))
        if poly:
            rel = q - QA[poly]
            t = np.clip(np.einsum("ijk,ijk->ij", rel, QD[poly]) / QL[poly], 0.0, 1.0)
            foot = QA[poly] + t[..., None] * QD[poly]
            dd = np.einsum("ijk,ijk->ij", q - foot, q - foot)
            d[poly] = np.sqrt(dd.min(axis=1))
        dl, dr = d[left], d[right]
        s = dl / np.maximum(dl + dr, 1e-300)
        C = table(CS, s, NC)
        if np.abs(d).min() < 1e-12:
            return C[int(np.argmin(np.abs(d)))]
        d2 = d * d
        prods = np.prod(d2) / d2
        tot = float(prods.sum())
        Tv = table(RT, s, 32)
        Kv = table(RK, s, 32)
        m = np.linalg.norm(Tv, axis=1)
        kk = np.linalg.norm(Kv, axis=1)
        phi = np.minimum(kk * m * d, math.pi)
        small = phi < 1e-4
        safe_km = np.where(small, 1.0, kk * m)
        safe_kk = np.where(small, 1.0, kk * kk)
        lin = d[:, None] * Tv + (0.5 * d * d * m * m)[:, None] * Kv
        arc = Tv * (np.sin(phi) / safe_km)[:, None] + Kv * ((1.0 - np.cos(phi)) / safe_kk)[:, None]
        R = C + np.where(small[:, None], lin, arc)
        return (prods / tot) @ R

    def rough(p):
        r = np.asarray(p, dtype=float) - c0p
        return float(r @ e1), float(r @ e2)

    flat = Q.reshape(-1, 2)
    lo, hi = flat.min(axis=0), flat.max(axis=0)
    pad = 0.05 * (hi - lo) + 1e-12
    return Proc(f, (float(lo[0] - pad[0]), float(hi[0] + pad[0])), (float(lo[1] - pad[1]), float(hi[1] + pad[1])), None, None, rough, "vbl")


def _coedge_ring(m, li):
    c = m.cur(li)
    c.ptr()
    first = c.ptr()
    out = []
    i = first
    seen = set()
    while i >= 0 and i not in seen and m.kind(i).endswith("coedge"):
        seen.add(i)
        cc = m.cur(i)
        nxt = cc.ptr()
        cc.ptr()
        partner = cc.ptr()
        edge = cc.ptr()
        sense = cc.flag()
        out.append((i, partner, edge, sense == 1))
        i = nxt
    return out


def _owner_face(m, ci):
    if ci < 0 or not m.kind(ci).endswith("coedge"):
        return -1
    c = m.cur(ci)
    for _ in range(4):
        c.ptr()
    c.flag()
    li = c.ptr()
    if li < 0 or not m.kind(li).endswith("loop"):
        return -1
    cl = m.cur(li)
    cl.ptr()
    cl.ptr()
    fi = cl.ptr()
    return fi if m.kind(fi).endswith("face") else -1


def _vbl_count(m, si):
    try:
        c = m.cur(si)
        if c.is_flag(True):
            c.flag()
        inner = c.sub()
    except (AcisError, IndexError):
        return None
    if not inner or not isinstance(inner[0], str) or canon(inner[0]) != "vertexblendsur":
        return None
    k = 1
    if k < len(inner) and isinstance(inner[k], int) and not isinstance(inner[k], Ptr) and inner[k] >= 1000:
        k += 1
    n = inner[k] if k < len(inner) and isinstance(inner[k], int) and not isinstance(inner[k], Ptr) else None
    return n if n is not None and 0 <= n <= 64 else 0


def vbl_face(T, f):
    m = T.m
    if len(f["loops"]) != 1:
        raise AcisError("A vertex blend face has more than one loop.")
    nb = _vbl_count(m, f["surface"])
    if nb is None:
        raise AcisError("A vertex blend face has no boundaries.")
    ring = _coedge_ring(m, f["loops"][0])
    if len(ring) < 3:
        raise AcisError("A vertex blend face boundary is too short.")
    fine = T.tol * 0.02
    pieces = []
    for _ci, partner, ei, rev in ring:
        e = read_edge(m, ei)
        g0, g1 = T.vertex(e["v0"]), T.vertex(e["v1"])
        P0, P1 = T.pool.pts[g0], T.pool.pts[g1]
        cur = read_curve(m, e["curve"]) if e["curve"] >= 0 else None
        pts = [P0]
        if cur is not None:
            saved = T.tol
            T.tol = fine
            try:
                pts += list(T.sample(cur, P0, P1, e["v0"] == e["v1"], -1 if e["reversed"] else 1))
            finally:
                T.tol = saved
        pts.append(P1)
        if rev:
            pts = pts[::-1]
        fa = _owner_face(m, partner)
        skey = read_face(m, fa)["surface"] if fa >= 0 else -1
        pieces.append((pts, fa, skey))
    keys = [p[2] for p in pieces]
    groups = []
    if len(set(keys)) > 1:
        start = next(i for i in range(len(keys)) if keys[i] != keys[i - 1])
        order = pieces[start:] + pieces[:start]
        for pc in order:
            if groups and groups[-1][0][2] == pc[2] and pc[2] >= 0:
                groups[-1].append(pc)
            else:
                groups.append([pc])
    if not 3 <= len(groups) <= 16:
        groups = [[pc] for pc in pieces]
    if not 3 <= len(groups) <= 16:
        raise AcisError("A vertex blend face has an unusual boundary.")
    sides = []
    normals = []
    for grp in groups:
        pts = []
        for pc in grp:
            pts.extend(pc[0] if not pts else pc[0][1:])
        sides.append(_Herm(pts))
        fa = grp[0][1]
        s = None
        if fa >= 0:
            s = T.face_surf.get(fa)
            if s is None:
                try:
                    s = read_surface(m, grp[0][2])
                    if isinstance(s, tuple):
                        s = Spline(s[0], s[1], "u")
                    elif isinstance(s, list):
                        s = s[0]
                    if s is not None:
                        s.prepare([pp for pc in grp for pp in pc[0]])
                except Exception:
                    s = None
        far = None
        if fa >= 0:
            try:
                ring = [T.pool.pts[g] for li in read_face(m, fa)["loops"] for g in T.loop_ids(li)]
                far = np.mean(ring, axis=0) if ring else None
            except (AcisError, IndexError, ValueError, TypeError):
                far = None
        if s is None:
            raise AcisError("A vertex blend boundary has no neighbouring surface.")
        normals.append((lambda p, t, s=s: _surf_normal(s, p), far))
    return vbl_patch(sides, normals)


def _loft_patch(A, B):
    def para(P):
        Q = np.vstack([P, P[:1]])
        seg = np.linalg.norm(np.diff(Q, axis=0), axis=1)
        s = np.concatenate([[0.0], np.cumsum(seg)])
        return Q, s / s[-1] if s[-1] > 0 else np.linspace(0, 1, len(Q))

    B = B[::-1]
    k = int(np.argmin(np.einsum("ij,ij->i", B - A[0], B - A[0])))
    B = np.vstack([B[k:], B[:k]])
    QA, sa = para(A)
    QB, sb = para(B)

    def at(Q, s, t):
        t = t % 1.0
        j = int(np.searchsorted(s, t, side="right") - 1)
        j = min(max(j, 0), len(Q) - 2)
        d = s[j + 1] - s[j]
        w = (t - s[j]) / d if d > 0 else 0.0
        return Q[j] * (1 - w) + Q[j + 1] * w

    def f(u, v):
        return (1 - v) * at(QA, sa, u) + v * at(QB, sb, u)

    known = [(p, (float(t), 0.0)) for p, t in zip(QA[:-1], sa[:-1])] + [(p, (float(t), 1.0)) for p, t in zip(QB[:-1], sb[:-1])]
    return _patch_proc(f, known, 1.0, "loftpatch")


def _patch_proc(f, known, pu, kind):
    pts = np.array([p for p, _ in known])
    uvs = [uv for _, uv in known]

    def rough(p):
        d = np.einsum("ij,ij->i", pts - p, pts - p)
        return uvs[int(np.argmin(d))]

    return Proc(f, (0.0, 1.0), (0.0, 1.0), pu, None, rough, kind)


class Body:
    def __init__(self):
        self.faces = []
        self.transform = None
        self.tr_index = -1
        self.index = -1


def _transform(m, i):
    if i < 0 or m.kind(i) != "transform":
        return None
    c = m.cur(i)
    a = np.array([c.num() for _ in range(9)], dtype=float).reshape(3, 3)
    t = c.vec()
    s = c.num() if c.is_num() else 1.0
    return a, t, s


def _chain(m, first, kind, nxt):
    out = []
    seen = set()
    i = first
    while i >= 0 and i not in seen and m.kind(i).endswith(kind):
        seen.add(i)
        out.append(i)
        i = nxt(i)
    return out


def bodies(m):
    out = []
    for bi, (name, _) in enumerate(m.records):
        if name != "body":
            continue
        c = m.cur(bi)
        if c.is_num() and not isinstance(c.peek(), float):
            c.take()
        lump = c.ptr()
        c.ptr()
        tp = c.ptr() if c.more() and isinstance(c.peek(), Ptr) else -1
        b = Body()
        b.transform = _transform(m, tp)
        b.tr_index = tp if b.transform is not None else -1
        b.index = bi

        def lump_next(i):
            cc = m.cur(i)
            return cc.ptr()

        for li in _chain(m, lump, "lump", lump_next):
            cl = m.cur(li)
            cl.ptr()
            shell = cl.ptr()
            for si in _chain(m, shell, "shell", lump_next):
                _shell_faces(m, si, b.faces, set())
        out.append(b)
    return out


def _shell_faces(m, si, faces, seen):
    if si in seen or si < 0:
        return
    seen.add(si)
    c = m.cur(si)
    c.ptr()
    sub = c.ptr()
    face = c.ptr()

    def face_next(i):
        return m.cur(i).ptr()

    faces.extend(_chain(m, face, "face", face_next))
    if sub >= 0 and m.kind(sub).endswith("subshell"):
        _subshell_faces(m, sub, faces, seen)


def _subshell_faces(m, si, faces, seen):
    while si >= 0 and si not in seen and m.kind(si).endswith("subshell"):
        seen.add(si)
        c = m.cur(si)
        c.ptr()
        sibling = c.ptr()
        child = c.ptr()
        face = c.ptr()
        faces.extend(_chain(m, face, "face", lambda i: m.cur(i).ptr()))
        if child >= 0:
            _subshell_faces(m, child, faces, seen)
        si = sibling


def read_face(m, fi):
    c = m.cur(fi)
    c.ptr()
    loop = c.ptr()
    c.ptr()
    c.ptr()
    surf = c.ptr()
    sense = c.flag()
    double = c.flag() if c.more() and c.is_flag(True) else 0
    loops = _chain(m, loop, "loop", lambda i: m.cur(i).ptr())
    return {"loops": loops, "surface": surf, "reversed": sense == 1, "double": double == 1}


def read_loop(m, li):
    c = m.cur(li)
    c.ptr()
    first = c.ptr()
    out = []
    i = first
    seen = set()
    while i >= 0 and i not in seen and m.kind(i).endswith("coedge"):
        seen.add(i)
        cc = m.cur(i)
        nxt = cc.ptr()
        cc.ptr()
        cc.ptr()
        edge = cc.ptr()
        sense = cc.flag()
        out.append((edge, sense == 1))
        i = nxt
    return out


def read_edge(m, ei):
    c = m.cur(ei)
    v0 = c.ptr()
    t0 = c.num() if c.is_num() else None
    v1 = c.ptr()
    t1 = c.num() if c.is_num() else None
    c.ptr()
    curve = c.ptr()
    sense = c.flag() if c.more() and c.is_flag(True) else 0
    return {"v0": v0, "v1": v1, "t0": t0, "t1": t1, "curve": curve, "reversed": sense == 1}


def read_vertex(m, vi):
    name, toks = m.records[vi]
    ptrs = [int(t) for t in toks if isinstance(t, Ptr)]
    pi = None
    for p in reversed(ptrs):
        if m.kind(p) == "point":
            pi = p
            break
    if pi is None:
        raise AcisError("A vertex has no point.")
    c = m.cur(pi)
    return c.vec()


def read_curve(m, ci):
    if ci in m.cache:
        return m.cache[ci]
    name = m.kind(ci)
    base = name.split("-")[0]
    c = m.cur(ci)
    out = None
    if base == "straight":
        out = Straight(c.vec(), c.vec())
    elif base == "ellipse":
        out = Ellipse(c.vec(), c.vec(), c.vec(), c.num())
    elif base == "intcurve":
        rev = c.flag() == 1 if c.is_flag(True) else False
        out = intcurve_from(c.sub(), m, rev)
    m.cache[ci] = out
    return out


def read_surface(m, si):
    key = ("s", si)
    if key in m.cache:
        return m.cache[key]
    name = m.kind(si)
    base = name.split("-")[0]
    c = m.cur(si)
    out = None
    if base == "plane":
        root, n = c.vec(), c.vec()
        ud = c.vec() if c.is_num() else None
        out = Plane(root, n, ud)
    elif base == "cone":
        cen, n, maj, ratio = c.vec(), c.vec(), c.vec(), c.num()
        if c.is_flag():
            c.interval()
        sine, cosine = c.num(), c.num()
        out = Cone(cen, n, maj, ratio, sine, cosine)
    elif base == "sphere":
        cen, r = c.vec(), c.num()
        o = c.vec() if c.is_num() else None
        p = c.vec() if c.is_num() else None
        out = Sphere(cen, r, o, p)
    elif base == "torus":
        cen, n, R, r = c.vec(), c.vec(), c.num(), c.num()
        o = c.vec() if c.is_num() else None
        out = Torus(cen, n, R, r, o)
    elif base == "spline":
        rev = c.flag() == 1 if c.is_flag(True) else False
        out = spline_from(c.sub(), m, rev)
    m.cache[key] = out
    return out


class Pool:
    def __init__(self):
        self.pts = []

    def add(self, p):
        self.pts.append(np.asarray(p, dtype=float))
        return len(self.pts) - 1


class Tess:
    def __init__(self, m, tol, angle, deadline=None):
        self.m = m
        self.tol = tol
        self.angle = angle
        self.pool = Pool()
        self.vid = {}
        self.edges = {}
        self.face_surf = {}
        self.deadline = deadline

    def check(self):
        if self.deadline is not None and time.monotonic() > self.deadline:
            raise AcisError("The ACIS data took too long to draw; part of it is not shown.")
        if len(self.pool.pts) > POINT_LIMIT:
            raise AcisError("The ACIS data needs too many points to draw; part of it is not shown.")

    def vertex(self, vi):
        g = self.vid.get(vi)
        if g is None:
            g = self.pool.add(read_vertex(self.m, vi))
            self.vid[vi] = g
        return g

    def edge(self, ei):
        got = self.edges.get(ei)
        if got is not None:
            return got
        m = self.m
        e = read_edge(m, ei)
        g0 = self.vertex(e["v0"])
        g1 = self.vertex(e["v1"])
        P0, P1 = self.pool.pts[g0], self.pool.pts[g1]
        same = e["v0"] == e["v1"]
        cur = read_curve(m, e["curve"]) if e["curve"] >= 0 else None
        ids = [g0]
        if cur is not None:
            for p in self.sample(cur, P0, P1, same, -1 if e["reversed"] else 1):
                ids.append(self.pool.add(p))
        if not same:
            ids.append(g1)
        elif len(ids) > 1:
            ids.append(g0)
        else:
            ids.append(g0)
        self.edges[ei] = ids
        return ids

    def steps(self, r):
        if r <= self.tol:
            return self.angle
        return max(1e-3, min(self.angle, 2.0 * math.acos(max(-1.0, 1.0 - self.tol / r))))

    def sample(self, cur, P0, P1, same, dirn):
        if isinstance(cur, Straight):
            return []
        if isinstance(cur, Ellipse):
            t0 = cur.param(P0)
            if same:
                sweep = TWO_PI * dirn
            else:
                t1 = cur.param(P1)
                d = ((t1 - t0) * dirn) % TWO_PI
                if d < 1e-12:
                    d = TWO_PI
                sweep = d * dirn
            n = max(2, int(math.ceil(abs(sweep) / self.steps(cur.r))))
            return [cur.eval(t0 + sweep * k / n) for k in range(1, n)]
        if isinstance(cur, BsCurve):
            d = dirn * (-1 if cur.reverse else 1)
            t0 = cur.param(P0)
            if same:
                if not cur.closed:
                    return []
                t1 = t0 + d * cur.period
            else:
                t1 = cur.param(P1)
                if cur.closed:
                    if d > 0 and t1 <= t0 + 1e-12:
                        t1 += cur.period
                    elif d < 0 and t1 >= t0 - 1e-12:
                        t1 -= cur.period
            return self.adaptive(cur.eval, t0, t1, max(4, 2 * (cur.n + 1 - cur.p)))
        if isinstance(cur, March):
            size = max(float(np.linalg.norm(P1 - P0)), self.tol * 200.0)
            try:
                return cur.trace(np.asarray(P0, dtype=float), np.asarray(P1, dtype=float), same, self.tol, self.angle, size, self.check,
                                 dirn * (-1 if cur.rev else 1))
            except AcisError:
                self.check()
                return []
            except (ArithmeticError, ValueError, TypeError, IndexError, AttributeError, np.linalg.LinAlgError):
                return []
        if isinstance(cur, (Proc1, OnSurf)):
            try:
                if isinstance(cur, OnSurf):
                    cur.pick(P0, P1)
                lo, hi = cur.lo, cur.hi
                if lo is None or hi is None or not hi > lo:
                    return []
                t0 = _cparam(cur, P0, lo, hi)
                if same:
                    t1 = hi if abs(t0 - lo) < abs(t0 - hi) else lo
                    if abs(t1 - t0) < 1e-12 * (1 + abs(hi - lo)):
                        return []
                else:
                    t1 = _cparam(cur, P1, lo, hi)
                gap = 10 * self.tol
                if float(np.linalg.norm(cur.eval(t0) - P0)) > gap or (not same and float(np.linalg.norm(cur.eval(t1) - P1)) > gap):
                    return []
                return self.adaptive(cur.eval, t0, t1, 8)
            except AcisError:
                self.check()
                return []
            except (ArithmeticError, ValueError, TypeError, IndexError, AttributeError):
                return []
        return []

    def adaptive(self, f, t0, t1, n0):
        out = []
        ts = [t0 + (t1 - t0) * k / n0 for k in range(n0 + 1)]
        pts = [f(t) for t in ts]

        def rec(ta, pa, tb, pb, depth):
            tm = 0.5 * (ta + tb)
            pm = f(tm)
            chord = pb - pa
            dev = float(np.linalg.norm(pm - 0.5 * (pa + pb)))
            ln = float(np.linalg.norm(chord))
            ang = 0.0
            if ln > 0:
                a1 = pm - pa
                a2 = pb - pm
                n1, n2 = float(np.linalg.norm(a1)), float(np.linalg.norm(a2))
                if n1 > 0 and n2 > 0:
                    ang = math.acos(max(-1.0, min(1.0, float(a1 @ a2) / (n1 * n2))))
            if depth < 12 and len(out) < EDGE_LIMIT and (dev > self.tol or ang > self.angle):
                self.check()
                rec(ta, pa, tm, pm, depth + 1)
                out.append(pm)
                rec(tm, pm, tb, pb, depth + 1)

        for k in range(n0):
            if k:
                out.append(pts[k])
            rec(ts[k], pts[k], ts[k + 1], pts[k + 1], 0)
        return out

    def loop_ids(self, li):
        ids = []
        for ei, rev in read_loop(self.m, li):
            e = self.edge(ei)
            seq = e[::-1] if rev else e
            if ids and ids[-1] == seq[0]:
                ids.extend(seq[1:])
            else:
                ids.extend(seq)
        if len(ids) > 1 and ids[0] == ids[-1]:
            ids.pop()
        return ids


class UV:
    def __init__(self, s, swap, neg):
        self.s = s
        self.swap = swap
        self.neg = neg
        pu, pv = s.pu, s.pv
        ur, vr = s.urange, s.vrange
        if swap:
            self.pa, self.pb = pv, pu
            ar, br = vr, ur
        else:
            self.pa, self.pb = pu, pv
            ar, br = ur, vr
        self.arange = ar
        self.brange = (None if br[1] is None else -br[1], None if br[0] is None else -br[0]) if neg else br

    def to_raw(self, a, b):
        if self.neg:
            b = -b
        return (b, a) if self.swap else (a, b)

    def from_raw(self, u, v):
        a, b = (v, u) if self.swap else (u, v)
        return a, (-b if self.neg else b)

    def eval(self, a, b):
        u, v = self.to_raw(a, b)
        return self.s.eval(u, v)

    def free_a(self, a, b, size):
        u, v = self.to_raw(a, b)
        du, dv = self.s.deriv(u, v)
        d = dv if self.swap else du
        return float(np.linalg.norm(d)) < 1e-7 * size


def _wrap(d, p):
    return d - p * round(d / p)


def area2(pts, ring):
    s = 0.0
    n = len(ring)
    for k in range(n):
        x0, y0 = pts[ring[k]]
        x1, y1 = pts[ring[(k + 1) % n]]
        s += x0 * y1 - x1 * y0
    return s


def orient(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def inside_ring(pts, ring, p):
    x, y = p
    hit = False
    n = len(ring)
    for k in range(n):
        x0, y0 = pts[ring[k]]
        x1, y1 = pts[ring[(k + 1) % n]]
        if (y0 > y) != (y1 > y):
            if x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
                hit = not hit
    return hit


def _seg_cross(p1, p2, q1, q2):
    d1 = orient(q1, q2, p1)
    d2 = orient(q1, q2, p2)
    d3 = orient(p1, p2, q1)
    d4 = orient(p1, p2, q2)
    return ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)) and d1 != 0 and d2 != 0 and d3 != 0 and d4 != 0


def bridge(pts, poly, hole, rings):
    hm = max(range(len(hole)), key=lambda k: (pts[hole[k]][0], -pts[hole[k]][1]))
    M = pts[hole[hm]]
    cands = sorted(range(len(poly)), key=lambda k: (pts[poly[k]][0] - M[0]) ** 2 + (pts[poly[k]][1] - M[1]) ** 2)
    edges = []
    for r in rings:
        n = len(r)
        for k in range(n):
            edges.append((pts[r[k]], pts[r[(k + 1) % n]]))
    pick = None
    for k in cands:
        V = pts[poly[k]]
        if V == M:
            pick = k
            break
        prv = pts[poly[k - 1]]
        nxt = pts[poly[(k + 1) % len(poly)]]
        if orient(prv, V, nxt) >= 0:
            ok = orient(prv, V, M) >= 0 and orient(V, nxt, M) >= 0
        else:
            ok = not (orient(prv, V, M) < 0 and orient(V, nxt, M) < 0)
        if not ok:
            continue
        if any(_seg_cross(V, M, a, b) for a, b in edges):
            continue
        pick = k
        break
    if pick is None:
        pick = cands[0]
    h = hole[hm:] + hole[:hm]
    return poly[:pick + 1] + h + [h[0], poly[pick]] + poly[pick + 1:]


def _in_tri(a, b, c, p):
    return orient(a, b, p) >= 0 and orient(b, c, p) >= 0 and orient(c, a, p) >= 0


def earcut(pts, outer, holes, check=None):
    if area2(pts, outer) < 0:
        outer = outer[::-1]
    hs = []
    for h in holes:
        if len(h) >= 3:
            hs.append(h[::-1] if area2(pts, h) > 0 else list(h))
    poly = list(outer)
    remaining = list(hs)
    for h in sorted(hs, key=lambda r: -max(pts[i][0] for i in r)):
        remaining.remove(h)
        poly = bridge(pts, poly, h, [poly] + remaining)
    clean = []
    for i in poly:
        if not clean or pts[clean[-1]] != pts[i]:
            clean.append(i)
    while len(clean) > 1 and pts[clean[0]] == pts[clean[-1]]:
        clean.pop()
    poly = clean
    tris = []
    n = len(poly)
    if n < 3:
        return tris
    nxt = list(range(1, n)) + [0]
    prv = [n - 1] + list(range(n - 1))
    alive = n
    k = 0
    stall = 0
    mode = 0
    turns = 0
    while alive > 3:
        turns += 1
        if check is not None and not turns % 512:
            check()
        a, b, c = prv[k], k, nxt[k]
        pa, pb, pc = pts[poly[a]], pts[poly[b]], pts[poly[c]]
        ar = orient(pa, pb, pc)
        ear = ar > 0 if mode == 0 else (ar >= 0 if mode == 1 else True)
        if ear and mode < 2:
            j = nxt[c]
            while j != a:
                p = pts[poly[j]]
                if p != pa and p != pb and p != pc and _in_tri(pa, pb, pc, p):
                    ear = False
                    break
                j = nxt[j]
        if ear:
            tris.append((poly[a], poly[b], poly[c]))
            nxt[a] = c
            prv[c] = a
            alive -= 1
            k = c
            stall = 0
            mode = 0
            continue
        k = nxt[k]
        stall += 1
        if stall > alive:
            mode += 1
            stall = 0
    a = k
    b = nxt[a]
    c = nxt[b]
    tris.append((poly[a], poly[b], poly[c]))
    return tris


def incircle(a, b, c, d):
    ax, ay = a[0] - d[0], a[1] - d[1]
    bx, by = b[0] - d[0], b[1] - d[1]
    cx, cy = c[0] - d[0], c[1] - d[1]
    return (ax * ax + ay * ay) * (bx * cy - cx * by) - (bx * bx + by * by) * (ax * cy - cx * ay) + (cx * cx + cy * cy) * (ax * by - bx * ay)


class Mesh2:
    def __init__(self, ab, xyz, gid, tris, cons, uv, tol, sa, sb, limit):
        self.ab = ab
        self.xyz = xyz
        self.gid = gid
        self.free = set()
        self.deadline = None
        self.tris = []
        self.adj = {}
        self.cons = cons
        self.uv = uv
        self.tol = tol
        self.sa = sa
        self.sb = sb
        self.limit = limit
        for t in tris:
            self.add(t)

    def key(self, i, j):
        return (i, j) if i < j else (j, i)

    def add(self, t):
        k = len(self.tris)
        self.tris.append(t)
        for e in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            self.adj.setdefault(self.key(*e), []).append(k)
        return k

    def drop(self, k):
        t = self.tris[k]
        self.tris[k] = None
        for e in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            lst = self.adj.get(self.key(*e))
            if lst is not None and k in lst:
                lst.remove(k)
                if not lst:
                    del self.adj[self.key(*e)]

    def s(self, i):
        a, b = self.ab[i]
        return (a * self.sa, b * self.sb)

    def other(self, e, k):
        for j in self.adj.get(e, ()):
            if j != k:
                return j
        return None

    def apex(self, t, e):
        for v in t:
            if v != e[0] and v != e[1]:
                return v
        return None

    def legalize(self, stack):
        guard = 0
        while stack and guard < 20000:
            guard += 1
            e = stack.pop()
            if e in self.cons:
                continue
            lst = self.adj.get(e)
            if not lst or len(lst) != 2:
                continue
            t1, t2 = self.tris[lst[0]], self.tris[lst[1]]
            c = self.apex(t1, e)
            d = self.apex(t2, e)
            if c is None or d is None:
                continue
            i = t1.index(c)
            a, b = t1[(i + 1) % 3], t1[(i + 2) % 3]
            pa, pb, pc, pd = self.s(a), self.s(b), self.s(c), self.s(d)
            if incircle(pc, pa, pb, pd) <= 0:
                continue
            if orient(pa, pd, pc) <= 0 or orient(pd, pb, pc) <= 0:
                continue
            if self.gid[c] is not None and self.gid[c] == self.gid[d]:
                continue
            k1, k2 = lst[0], lst[1]
            self.drop(k1)
            self.drop(k2)
            self.add((a, d, c))
            self.add((d, b, c))
            stack.extend([self.key(a, d), self.key(d, b), self.key(b, c), self.key(c, a)])

    def fa(self, v, ref):
        if self.gid[v] is not None and self.gid[v] in self.free and ref:
            return sum(ref) / len(ref)
        return self.ab[v][0]

    def mid(self, i, j):
        fixed = [self.ab[v][0] for v in (i, j) if not (self.gid[v] is not None and self.gid[v] in self.free)]
        a = 0.5 * (self.fa(i, fixed) + self.fa(j, fixed))
        b = 0.5 * (self.ab[i][1] + self.ab[j][1])
        p = self.uv.eval(a, b)
        dev = float(np.linalg.norm(p - 0.5 * (self.xyz[i] + self.xyz[j])))
        plain = 0.5 * (self.ab[i][0] + self.ab[j][0])
        return dev, (plain, b), (p if plain == a else self.uv.eval(plain, b))

    def cent(self, t):
        fixed = [self.ab[v][0] for v in t if not (self.gid[v] is not None and self.gid[v] in self.free)]
        a = sum(self.fa(v, fixed) for v in t) / 3.0
        b = sum(self.ab[v][1] for v in t) / 3.0
        p = self.uv.eval(a, b)
        dev = float(np.linalg.norm(p - (self.xyz[t[0]] + self.xyz[t[1]] + self.xyz[t[2]]) / 3.0))
        plain = sum(self.ab[v][0] for v in t) / 3.0
        return dev, (plain, b), (p if plain == a else self.uv.eval(plain, b))

    def newpt(self, ab, p):
        self.ab.append(ab)
        self.xyz.append(p)
        self.gid.append(None)
        return len(self.ab) - 1

    def split_edge(self, e, ab, p):
        lst = list(self.adj.get(e, ()))
        if len(lst) != 2:
            return False
        m = self.newpt(ab, p)
        stack = []
        for k in lst:
            t = self.tris[k]
            c = self.apex(t, e)
            i = t.index(c)
            a, b = t[(i + 1) % 3], t[(i + 2) % 3]
            self.drop(k)
            self.add((c, a, m))
            self.add((c, m, b))
            stack.extend([self.key(c, a), self.key(b, c)])
        self.legalize(stack)
        return True

    def split_tri(self, k, ab, p):
        t = self.tris[k]
        m = self.newpt(ab, p)
        self.drop(k)
        a, b, c = t
        self.add((a, b, m))
        self.add((b, c, m))
        self.add((c, a, m))
        self.legalize([self.key(a, b), self.key(b, c), self.key(c, a)])

    def locate(self, p, start):
        k = start
        if k is None or k >= len(self.tris) or self.tris[k] is None:
            k = next((i for i in range(len(self.tris) - 1, -1, -1) if self.tris[i] is not None), None)
        seen = 0
        while k is not None and seen < 4 * len(self.tris) + 10:
            seen += 1
            t = self.tris[k]
            moved = False
            for e in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
                if orient(self.ab[e[0]], self.ab[e[1]], p) < 0:
                    nb = self.other(self.key(*e), k)
                    if nb is None:
                        k = None
                    else:
                        k = nb
                    moved = True
                    break
            if not moved:
                return k
        return None

    def seed(self, pts, gap):
        last = None
        g2 = gap * gap
        for a, b in pts:
            k = self.locate((a, b), last)
            if k is None:
                continue
            t = self.tris[k]
            q = (a * self.sa, b * self.sb)
            if any((self.s(v)[0] - q[0]) ** 2 + (self.s(v)[1] - q[1]) ** 2 < g2 for v in t):
                last = k
                continue
            if any(abs(orient(self.ab[e[0]], self.ab[e[1]], (a, b))) < 1e-12 for e in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0]))):
                continue
            X = self.uv.eval(a, b)
            if any(float((self.xyz[v] - X) @ (self.xyz[v] - X)) < g2 for v in t):
                last = k
                continue
            self.split_tri(k, (a, b), X)
            last = len(self.tris) - 1
            if len(self.ab) > self.limit or self.late():
                break

    def late(self):
        return self.deadline is not None and time.monotonic() > self.deadline

    def refine(self):
        self.legalize(list(self.adj.keys()))
        for _ in range(16):
            if len(self.ab) > self.limit or self.late():
                break
            work = 0
            for e in list(self.adj.keys()):
                if e in self.cons or len(self.adj.get(e, ())) != 2:
                    continue
                if self.gid[e[0]] is not None and self.gid[e[0]] == self.gid[e[1]]:
                    continue
                dev, ab, p = self.mid(*e)
                if dev > self.tol:
                    if self.split_edge(e, ab, p):
                        work += 1
                if len(self.ab) > self.limit or self.late():
                    break
            for k in range(len(self.tris)):
                t = self.tris[k]
                if t is None:
                    continue
                if abs(orient(self.ab[t[0]], self.ab[t[1]], self.ab[t[2]])) < 1e-18:
                    continue
                dev, ab, p = self.cent(t)
                if dev > self.tol:
                    self.split_tri(k, ab, p)
                    work += 1
                if len(self.ab) > self.limit or self.late():
                    break
            if not work:
                break


def _fit_score(tris, loops):
    cnt = {}
    for t in tris:
        for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            k = (a, b) if a < b else (b, a)
            cnt[k] = cnt.get(k, 0) + 1
    border = set()
    for lp in loops:
        n = len(lp)
        for i in range(n):
            a, b = lp[i], lp[(i + 1) % n]
            if a != b:
                border.add((a, b) if a < b else (b, a))
    bad = sum(1 for k in border if k not in cnt)
    for k, n in cnt.items():
        bad += n != (1 if k in border else 2)
    return bad


class FaceTess:
    def __init__(self, T, fi):
        self.T = T
        self.fi = fi
        self.pole_ids = set()

    def run(self):
        T = self.T
        m = T.m
        f = read_face(m, self.fi)
        sref = read_surface(m, f["surface"]) if f["surface"] >= 0 else None
        loops = [T.loop_ids(li) for li in f["loops"]]
        loops = [lp for lp in loops if len(set(lp)) >= 2]
        pool = T.pool.pts
        allp = [pool[g] for lp in loops for g in lp]
        if sref is None:
            if not loops or not m.kind(f["surface"]).startswith("spline"):
                raise AcisError("A face has a surface type this reader does not draw (%s)." % m.kind(f["surface"]))
            verts = set(T.vid.values())
            try:
                sref = vbl_face(T, f) if _vbl_count(m, f["surface"]) is not None else None
            except (AcisError, ArithmeticError, ValueError, TypeError, IndexError, np.linalg.LinAlgError):
                sref = None
            if sref is None:
                sref = boundary_patch([[pool[g] for g in lp] for lp in loops], [[i for i, g in enumerate(lp) if g in verts] for lp in loops])
        if isinstance(sref, tuple):
            s = self.pick_spline(sref, loops)
        elif isinstance(sref, list):
            s = self.pick_best(sref, allp)
        else:
            s = sref
        s.prepare(allp)
        T.face_surf[self.fi] = s
        sign = s.uvsign * (-1 if f["reversed"] else 1)
        if s.planar:
            return self.planar(s, loops, sign)
        if isinstance(s, Proc) and loops:
            best = None
            tol = self.T.tol
            self.T.tol = tol * 8.0
            try:
                for sg in (sign, -sign):
                    try:
                        tris = self.curved(s, loops, sg)
                    except AcisError:
                        raise
                    except Exception:
                        continue
                    score = _fit_score(tris, loops)
                    if best is None or score < best[0]:
                        best = (score, sg)
                    if score == 0:
                        break
            finally:
                self.T.tol = tol
            if best is None:
                raise AcisError("A procedural surface could not be drawn.")
            sign = best[1]
        return self.curved(s, loops, sign)

    def pick_spline(self, sref, loops):
        bs, rev = sref
        pool = self.T.pool.pts
        cands = []
        for order in ("u", "v"):
            try:
                cands.append(Spline(bs, rev, order))
            except Exception:
                continue
        if not cands:
            raise AcisError("A spline surface could not be read.")
        if len(cands) == 1 or not loops:
            return cands[0]
        probe = [pool[g] for lp in loops for g in lp[:: max(1, len(lp) // 8)]][:24]

        def score(s):
            g = s.grid.reshape(-1, 3)
            tot = 0.0
            for p in probe:
                d = g - p
                tot += float(np.min(np.einsum("ij,ij->i", d, d)))
            return tot

        su, sv = score(cands[0]), score(cands[1])
        if su * 4.0 < sv or su <= sv * 1.0000001:
            return cands[0]
        if sv * 4.0 < su:
            return cands[1]

        mids = []
        for lp in loops:
            step = max(1, len(lp) // 6)
            for k in range(0, len(lp), step):
                a, b = pool[lp[k]], pool[lp[(k + 1) % len(lp)]]
                mids.append(0.5 * (np.asarray(a) + np.asarray(b)))
        mids = mids[:12]

        def fit(s):
            tot = 0.0
            for p in mids:
                try:
                    tot += float(np.linalg.norm(s.eval(*s.inv(p)) - p))
                except (ArithmeticError, ValueError, np.linalg.LinAlgError):
                    tot += 1e300
            return tot

        fu, fv = fit(cands[0]), fit(cands[1])
        return cands[1] if fv < 0.5 * fu else cands[0]

    def pick_best(self, cands, allp):
        probe = allp[:: max(1, len(allp) // 16)][:24]
        best = None
        for s in cands:
            try:
                s.prepare(allp)
                err = 0.0
                for p in probe:
                    err += float(np.linalg.norm(s.eval(*s.inv(p)) - p))
            except Exception:
                continue
            if best is None or err < best[0]:
                best = (err, s)
        if best is None:
            raise AcisError("A procedural surface could not be evaluated.")
        return best[1]

    def planar(self, s, loops, sign):
        pool = self.T.pool.pts
        uv = UV(s, False, sign < 0)
        ab = []
        gid = []
        rings = []
        for lp in loops:
            ring = []
            for g in lp:
                a, b = uv.from_raw(*s.inv(pool[g]))
                ring.append(len(ab))
                ab.append((a, b))
                gid.append(g)
            rings.append(ring)
        tris = self.assemble(ab, rings, uv)
        return [(gid[a], gid[b], gid[c]) for a, b, c in tris]

    def assemble(self, ab, rings, uv, closed_domain=None):
        outers = []
        holes = []
        for r in rings:
            if len(r) < 3:
                continue
            ar = area2(ab, r)
            (outers if ar > 0 else holes).append(r)
        if not outers and holes and closed_domain is None:
            big = max(holes, key=lambda r: abs(area2(ab, r)))
            holes = [r for r in holes if r is not big]
            outers = [big[::-1]]
            holes = [r[::-1] for r in holes]
        if not outers and closed_domain is not None:
            outers = [closed_domain]
        groups = {id(o): (o, []) for o in outers}
        for h in holes:
            p = ab[h[0]]
            best = None
            for o in outers:
                if inside_ring(ab, o, p):
                    if best is None or abs(area2(ab, o)) < abs(area2(ab, best)):
                        best = o
            if best is None and outers:
                best = max(outers, key=lambda o: abs(area2(ab, o)))
            if best is not None:
                groups[id(best)][1].append(h)
        tris = []
        for o, hs in groups.values():
            tris.extend(earcut(ab, o, hs, self.T.check))
        return tris

    def curved(self, s, loops, sign):
        T = self.T
        pool = T.pool.pts
        size = self.size(s, loops)
        raw = []
        for lp in loops:
            T.check()
            pts = []
            hint = None
            for k, g in enumerate(lp):
                if not k % 32:
                    T.check()
                u, v = s.inv(pool[g], hint)
                hint = (u, v) if isinstance(s, Spline) else None
                du, dv = s.deriv(u, v)
                fu = float(np.linalg.norm(du)) < 1e-7 * size
                fv = float(np.linalg.norm(dv)) < 1e-7 * size
                pts.append([u, v, fu, fv])
            raw.append(pts)
        wraps = []
        for pts in raw:
            wraps.append((self.unwrap(pts, 0, s.pu, 2), self.unwrap(pts, 1, s.pv, 3)))
        swap = any(kv for ku, kv in wraps) and not any(ku for ku, kv in wraps)
        neg = sign < 0
        if swap:
            neg = not neg
        uv = UV(s, swap, neg)
        ab = []
        xyz = []
        gid = []
        rings = []
        bands = []
        for lp, pts in zip(loops, raw):
            seq = []
            for g, (u, v, fu, fv) in zip(lp, pts):
                a, b = uv.from_raw(u, v)
                free = fv if swap else fu
                seq.append([a, b, g, free])
            seq = self.poles(seq, uv.pa)
            ring = []
            for a, b, g, _ in seq:
                ring.append(len(ab))
                ab.append((a, b))
                xyz.append(pool[g])
                gid.append(g)
            ka = self.net(ab, ring, uv.pa)
            if uv.pa and ka:
                bands.append((ring, ka))
            else:
                rings.append(ring)
        cons = set()
        polys = []
        for r in rings:
            n = len(r)
            for i in range(n):
                cons.add(self.key(r[i], r[(i + 1) % n]))
        if bands:
            polys = self.band_polys(uv, bands, ab, xyz, gid, cons, size)
            for r in rings:
                self.shift_into(ab, r, polys, uv.pa)
            tris = self.assemble_bands(ab, polys, rings)
        else:
            dom = None
            closed = uv.pa and (uv.pb or (uv.brange[0] is not None and uv.brange[1] is not None))
            if closed and not any(len(r) >= 3 and area2(ab, r) > 0 for r in rings):
                dom = self.domain(uv, ab, xyz, gid, cons, size, rings)
            tris = self.assemble(ab, rings, uv, dom)
        sa, sb = self.metric(uv, ab)
        M = Mesh2(ab, xyz, gid, [tuple(t) for t in tris], cons, uv, T.tol, sa, sb, 40000)
        M.free = self.pole_ids
        M.deadline = T.deadline
        used = {v for t in tris for v in t}
        if used:
            box = (min(ab[i][0] for i in used), max(ab[i][0] for i in used), min(ab[i][1] for i in used), max(ab[i][1] for i in used))
            pts, gap = self.grid(uv, box, sa, sb)
            M.legalize(list(M.adj.keys()))
            M.seed(pts, gap)
        M.refine()
        out = []
        for t in M.tris:
            if t is None:
                continue
            ids = []
            for v in t:
                if M.gid[v] is None:
                    M.gid[v] = T.pool.add(M.xyz[v])
                ids.append(M.gid[v])
            out.append(tuple(ids))
        return out

    def key(self, i, j):
        return (i, j) if i < j else (j, i)

    def grid(self, uv, box, sa, sb):
        a0, a1, b0, b1 = box
        ra, rb = a1 - a0, b1 - b0
        if ra <= 0 or rb <= 0:
            return [], 0.0
        tol = self.T.tol
        sta, stb = ra, rb
        for i in range(5):
            for j in range(5):
                a = a0 + (i + 0.5) * ra / 5
                b = b0 + (j + 0.5) * rb / 5
                for axis in (0, 1):
                    h = (ra if axis == 0 else rb) / 8.0
                    if axis == 0:
                        p, q, mm = uv.eval(a - h / 2, b), uv.eval(a + h / 2, b), uv.eval(a, b)
                    else:
                        p, q, mm = uv.eval(a, b - h / 2), uv.eval(a, b + h / 2), uv.eval(a, b)
                    dev = float(np.linalg.norm(mm - 0.5 * (p + q)))
                    ln = float(np.linalg.norm(q - p))
                    st = h * math.sqrt(tol / dev) if dev > 1e-14 * (1.0 + ln) else (ra if axis == 0 else rb)
                    if ln > 0 and dev > 1e-14:
                        bend = 8.0 * dev / ln
                        st = min(st, h * self.T.angle / max(bend, 1e-12))
                    if axis == 0:
                        sta = min(sta, st)
                    else:
                        stb = min(stb, st)
        sta = max(sta, ra / 150.0)
        stb = max(stb, rb / 150.0)
        na = max(1, int(math.ceil(ra / sta)))
        nb = max(1, int(math.ceil(rb / stb)))
        pts = []
        for j in range(1, nb):
            b = b0 + rb * j / nb
            row = [(a0 + ra * i / na, b) for i in range(1, na)]
            pts.extend(row if j % 2 else row[::-1])
        gap = 0.45 * min(ra / na * sa, rb / nb * sb)
        return pts, gap

    def size(self, s, loops):
        pool = self.T.pool.pts
        pts = [pool[g] for lp in loops for g in lp]
        if len(pts) >= 2:
            a = np.array(pts)
            d = float(np.linalg.norm(a.max(axis=0) - a.min(axis=0)))
            if d > 0:
                return d
        return float(getattr(s, "R", getattr(s, "r", getattr(s, "hstep", 1.0)))) or 1.0

    def unwrap(self, pts, k, period, fk):
        if not period:
            return 0
        idx = [i for i, p in enumerate(pts) if not p[fk]]
        if not idx:
            return 0
        prev = pts[idx[0]][k]
        total = 0.0
        for i in idx[1:]:
            d = _wrap(pts[i][k] - prev, period)
            pts[i][k] = prev + d
            total += d
            prev = pts[i][k]
        total += _wrap(pts[idx[0]][k] - prev, period)
        n = len(pts)
        for i, p in enumerate(pts):
            if p[fk]:
                j = i - 1
                while j >= -n and pts[j][fk]:
                    j -= 1
                p[k] = pts[j][k] if not pts[j][fk] else p[k]
        return int(round(total / period))

    def poles(self, seq, pa):
        n = len(seq)
        if not any(x[3] for x in seq) or n < 2:
            return seq
        out = []
        for i, x in enumerate(seq):
            if not x[3]:
                out.append(x)
                continue
            j = (i - 1) % n
            while seq[j][3] and j != i:
                j = (j - 1) % n
            k = (i + 1) % n
            while seq[k][3] and k != i:
                k = (k + 1) % n
            ap = out[-1][0] if out and not out[-1][3] else seq[j][0]
            an = seq[k][0]
            if pa:
                an = ap + _wrap(an - ap, pa) if k != i else ap
            self.pole_ids.add(x[2])
            out.append([ap, x[1], x[2], True])
            if abs(an - ap) > 1e-12:
                out.append([an, x[1], x[2], True])
        return out

    def net(self, ab, ring, pa):
        if not pa or len(ring) < 2:
            return 0
        tot = 0.0
        n = len(ring)
        for i in range(n):
            tot += ab[ring[(i + 1) % n]][0] - ab[ring[i]][0] if i < n - 1 else 0.0
        last = ab[ring[-1]][0]
        first = ab[ring[0]][0]
        tot += _wrap(first - last, pa)
        return int(round(tot / pa))

    def seg_ts(self, uv, p, q, pole):
        if pole is not None:
            n = max(1, int(math.ceil(abs(q[0] - p[0]) / self.T.angle)))
            return [k / n for k in range(1, n)]

        def f(t):
            return uv.eval(p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t)

        out = []
        tol = self.T.tol
        lim = self.T.angle

        def rec(ta, pa, tb, pb, depth):
            tm = 0.5 * (ta + tb)
            pm = f(tm)
            dev = float(np.linalg.norm(pm - 0.5 * (pa + pb)))
            a1, a2 = pm - pa, pb - pm
            n1, n2 = float(np.linalg.norm(a1)), float(np.linalg.norm(a2))
            ang = math.acos(max(-1.0, min(1.0, float(a1 @ a2) / (n1 * n2)))) if n1 > 0 and n2 > 0 else 0.0
            if depth < 10 and (dev > tol or ang > lim):
                rec(ta, pa, tm, pm, depth + 1)
                out.append(tm)
                rec(tm, pm, tb, pb, depth + 1)

        rec(0.0, f(0.0), 1.0, f(1.0), 0)
        return out

    def seg(self, uv, p, q, size, ab, xyz, gid, reuse=None, pole=None):
        gs = None
        if reuse is not None:
            ts = [1.0 - t for t in reversed(reuse[0])]
            gs = list(reversed(reuse[1]))
        else:
            ts = self.seg_ts(uv, p, q, pole)
        idx = []
        for k, t in enumerate(ts):
            a = p[0] + (q[0] - p[0]) * t
            b = p[1] + (q[1] - p[1]) * t
            ab.append((a, b))
            if gs is not None:
                g = gs[k]
                xyz.append(self.T.pool.pts[g])
            elif pole is not None:
                g = pole
                xyz.append(self.T.pool.pts[pole])
            else:
                X = uv.eval(a, b)
                g = self.T.pool.add(X)
                xyz.append(X)
            gid.append(g)
            idx.append(len(ab) - 1)
        self.last = (ts, [gid[i] for i in idx])
        return idx

    def point(self, uv, a, b, ab, xyz, gid, g):
        ab.append((a, b))
        xyz.append(self.T.pool.pts[g])
        gid.append(g)
        return len(ab) - 1

    def pole_gid(self, uv, b, ab, gid, size):
        X = uv.eval(0.0, b)
        got = None
        for i, (pa, pb) in enumerate(ab):
            if abs(pb - b) < 1e-9 * max(1.0, abs(b)) + 1e-12:
                got = gid[i]
                break
        if got is None:
            best = None
            pool = self.T.pool.pts
            for g in set(gid):
                d = float(np.linalg.norm(pool[g] - X))
                if d < 1e-7 * size and (best is None or d < best[0]):
                    best = (d, g)
            got = best[1] if best is not None else self.T.pool.add(X)
        self.pole_ids.add(got)
        return got

    def is_pole(self, uv, b, size):
        P = uv.eval(0.0, b)
        Q = uv.eval(2.0, b)
        return float(np.linalg.norm(P - Q)) < 1e-7 * size

    def band_polys(self, uv, bands, ab, xyz, gid, cons, size):
        ups = []
        downs = []
        for ring, k in bands:
            mb = sum(ab[i][1] for i in ring) / len(ring)
            (ups if k > 0 else downs).append((mb, ring))
        ups.sort(key=lambda x: x[0])
        downs.sort(key=lambda x: x[0])
        polys = []
        used = set()
        for mb, A in ups:
            partner = None
            for j, (mb2, B) in enumerate(downs):
                if j not in used and mb2 > mb:
                    partner = j
                    break
            if partner is not None:
                used.add(partner)
                polys.append(self.band(uv, A, downs[partner][1], ab, xyz, gid, cons, size))
            elif uv.pb:
                polys.append(self.self_band(uv, A, ab, xyz, gid, cons, size))
            elif uv.brange[1] is not None:
                polys.append(self.cap(uv, A, uv.brange[1], ab, xyz, gid, cons, size, True))
        for j, (mb, B) in enumerate(downs):
            if j in used:
                continue
            if uv.pb:
                polys.append(self.self_band(uv, B, ab, xyz, gid, cons, size))
            elif uv.brange[0] is not None:
                polys.append(self.cap(uv, B, uv.brange[0], ab, xyz, gid, cons, size, False))
        return polys

    def open_path(self, ring, ab, xyz, gid, pa, start, dirsign):
        r = ring[start:] + ring[:start]
        seq = list(r)
        for k in range(1, len(r)):
            pa_, pb_ = ab[r[k - 1]]
            ca, cb = ab[r[k]]
            ab[r[k]] = (pa_ + _wrap(ca - pa_, pa), cb)
        a0, b0 = ab[r[0]]
        endu = a0 + dirsign * pa
        ab.append((endu, b0))
        xyz.append(xyz[r[0]])
        gid.append(gid[r[0]])
        seq.append(len(ab) - 1)
        return seq

    def chain_cons(self, seq, cons, closed=False):
        for i in range(len(seq) - 1):
            cons.add(self.key(seq[i], seq[i + 1]))
        if closed and len(seq) > 1:
            cons.add(self.key(seq[-1], seq[0]))

    def band(self, uv, A, B, ab, xyz, gid, cons, size):
        pa = uv.pa
        sA = 0
        a0 = ab[A[sA]][0]
        sB = min(range(len(B)), key=lambda i: abs(_wrap(ab[B[i]][0] - a0, pa)))
        pathA = self.open_path(A, ab, xyz, gid, pa, sA, 1)
        pathB = self.open_path(B, ab, xyz, gid, pa, sB, -1)
        endA = ab[pathA[-1]][0]
        shift = endA - ab[pathB[0]][0]
        shift = pa * round(shift / pa)
        if shift:
            nb = []
            for i in pathB:
                ab.append((ab[i][0] + shift, ab[i][1]))
                xyz.append(xyz[i])
                gid.append(gid[i])
                nb.append(len(ab) - 1)
            pathB = nb
        return self.close_band(uv, pathA, pathB, ab, xyz, gid, cons, size)

    def close_band(self, uv, pathA, pathB, ab, xyz, gid, cons, size):
        right = self.seg(uv, ab[pathA[-1]], ab[pathB[0]], size, ab, xyz, gid)
        left = self.seg(uv, ab[pathB[-1]], ab[pathA[0]], size, ab, xyz, gid, reuse=self.last)
        poly = pathA + right + pathB + left
        self.chain_cons(poly, cons, True)
        return poly

    def self_band(self, uv, A, ab, xyz, gid, cons, size):
        pa, pb = uv.pa, uv.pb
        k = self.net(ab, A, pa)
        pathA = self.open_path(A, ab, xyz, gid, pa, 0, 1 if k > 0 else -1)
        if k < 0:
            pathB = pathA
            top = []
            for i in pathA[::-1]:
                ab.append((ab[i][0], ab[i][1] - pb))
                xyz.append(xyz[i])
                gid.append(gid[i])
                top.append(len(ab) - 1)
            return self.close_band(uv, pathB, top, ab, xyz, gid, cons, size)
        top = []
        for i in pathA[::-1]:
            ab.append((ab[i][0], ab[i][1] + pb))
            xyz.append(xyz[i])
            gid.append(gid[i])
            top.append(len(ab) - 1)
        return self.close_band(uv, pathA, top, ab, xyz, gid, cons, size)

    def cap(self, uv, A, blim, ab, xyz, gid, cons, size, up):
        pa = uv.pa
        path = self.open_path(A, ab, xyz, gid, pa, 0, 1 if up else -1)
        e = ab[path[-1]]
        s = ab[path[0]]
        pole = self.is_pole(uv, blim, size)
        pg = self.pole_gid(uv, blim, ab, gid, size) if pole else None
        c1 = (e[0], blim)
        c2 = (s[0], blim)
        side1 = self.seg(uv, e, c1, size, ab, xyz, gid)
        mirror = self.last
        if pole:
            i1 = self.point(uv, c1[0], c1[1], ab, xyz, gid, pg)
            mid = self.seg(uv, c1, c2, size, ab, xyz, gid, pole=pg)
            i2 = self.point(uv, c2[0], c2[1], ab, xyz, gid, pg)
        else:
            g1 = self.T.pool.add(uv.eval(*c1))
            i1 = self.point(uv, c1[0], c1[1], ab, xyz, gid, g1)
            mid = self.seg(uv, c1, c2, size, ab, xyz, gid)
            i2 = self.point(uv, c2[0], c2[1], ab, xyz, gid, g1)
        side2 = self.seg(uv, c2, s, size, ab, xyz, gid, reuse=mirror)
        poly = path + side1 + [i1] + mid + [i2] + side2
        self.chain_cons(poly, cons, True)
        return poly

    def domain(self, uv, ab, xyz, gid, cons, size, rings):
        pa = uv.pa
        if rings:
            a0 = min(ab[i][0] for r in rings for i in r) - 0.25 * pa
        else:
            a0 = 0.0
        a1 = a0 + pa
        if uv.pb:
            b0 = 0.0 if not rings else min(ab[i][1] for r in rings for i in r) - 0.25 * uv.pb
            b1 = b0 + uv.pb
        else:
            b0, b1 = uv.brange
        poleb = [self.is_pole(uv, b0, size), self.is_pole(uv, b1, size)]
        corner = {}

        def cgid(a, b):
            key = (round((a - a0) / pa) % 1 if pa else a, b)
            P = uv.eval(a, b)
            for g in corner.values():
                if float(np.linalg.norm(self.T.pool.pts[g] - P)) < 1e-9 * size:
                    return g
            g = self.T.pool.add(P)
            corner[key] = g
            return g

        bot_g = self.pole_gid(uv, b0, ab, gid, size) if poleb[0] else None
        top_g = self.pole_gid(uv, b1, ab, gid, size) if poleb[1] else None
        c00 = self.point(uv, a0, b0, ab, xyz, gid, bot_g if poleb[0] else cgid(a0, b0))
        bottom = self.seg(uv, (a0, b0), (a1, b0), size, ab, xyz, gid, pole=bot_g)
        below = self.last
        c10 = self.point(uv, a1, b0, ab, xyz, gid, bot_g if poleb[0] else gid[c00])
        right = self.seg(uv, (a1, b0), (a1, b1), size, ab, xyz, gid)
        side = self.last
        c11 = self.point(uv, a1, b1, ab, xyz, gid, top_g if poleb[1] else (gid[c00] if uv.pb else cgid(a1, b1)))
        if poleb[1]:
            top = self.seg(uv, (a1, b1), (a0, b1), size, ab, xyz, gid, pole=top_g)
        elif uv.pb:
            top = self.seg(uv, (a1, b1), (a0, b1), size, ab, xyz, gid, reuse=below)
        else:
            top = self.seg(uv, (a1, b1), (a0, b1), size, ab, xyz, gid)
        c01 = self.point(uv, a0, b1, ab, xyz, gid, gid[c11])
        left = self.seg(uv, (a0, b1), (a0, b0), size, ab, xyz, gid, reuse=side)
        poly = [c00] + bottom + [c10] + right + [c11] + top + [c01] + left
        self.chain_cons(poly, cons, True)
        for r in rings:
            self.shift_into(ab, r, [poly], pa)
        return poly

    def shift_into(self, ab, ring, polys, pa):
        if not pa or not polys:
            return
        p = ab[ring[0]]
        for k in (0, 1, -1, 2, -2):
            q = (p[0] + k * pa, p[1])
            if any(inside_ring(ab, poly, q) for poly in polys):
                if k:
                    for i in ring:
                        ab[i] = (ab[i][0] + k * pa, ab[i][1])
                return

    def assemble_bands(self, ab, polys, rings):
        holes = [r for r in rings if area2(ab, r) < 0]
        outers = [r for r in rings if area2(ab, r) > 0]
        tris = []
        groups = [(p, []) for p in polys] + [(o, []) for o in outers]
        for h in holes:
            p = ab[h[0]]
            for poly, lst in groups:
                if inside_ring(ab, poly, p):
                    lst.append(h)
                    break
        for poly, hs in groups:
            tris.extend(earcut(ab, poly, hs, self.T.check))
        return tris

    def metric(self, uv, ab):
        if not ab:
            return 1.0, 1.0
        a = sum(p[0] for p in ab) / len(ab)
        b = sum(p[1] for p in ab) / len(ab)
        try:
            h = 1e-5
            P = uv.eval(a, b)
            sa = float(np.linalg.norm(uv.eval(a + h, b) - P)) / h
            sb = float(np.linalg.norm(uv.eval(a, b + h) - P)) / h
        except Exception:
            return 1.0, 1.0
        if not sa or not math.isfinite(sa):
            sa = 1.0
        if not sb or not math.isfinite(sb):
            sb = 1.0
        return sa, sb


class Result:
    def __init__(self):
        self.vertices = np.zeros((0, 3))
        self.triangles = np.zeros((0, 3), dtype=np.int64)
        self.tri_face = np.zeros(0, dtype=np.int64)
        self.edges = []
        self.faces = 0
        self.drawn = 0
        self.warnings = []
        self.flipped = 0
        self.closed = False
        self.volume = 0.0
        self.area = 0.0
        self.version = 0
        self.snap_p = np.zeros((0, 3))
        self.snap_k = np.zeros(0, dtype=np.int64)

    def bbox(self):
        if not len(self.vertices):
            return None
        return [float(x) for x in (*self.vertices.min(axis=0), *self.vertices.max(axis=0))]


def _apply(tr, pts):
    if tr is None or not len(pts):
        return pts, False
    a, t, s = tr
    out = (pts @ a) * s + t
    return out, float(np.linalg.det(a)) * s < 0


def model_size(m):
    pts = []
    for i, (name, toks) in enumerate(m.records):
        base = name.split("-")[0]
        try:
            if name == "point":
                pts.append(m.cur(i).vec())
            elif base in ("sphere", "cone", "torus", "ellipse") and name.split("-")[-1] in ("surface", "curve"):
                c = m.cur(i)
                cen = c.vec()
                if base == "sphere":
                    r = abs(c.num())
                elif base == "torus":
                    c.vec()
                    r = abs(c.num()) + abs(c.num())
                else:
                    c.vec()
                    r = float(np.linalg.norm(c.vec()))
                pts.append(cen - r)
                pts.append(cen + r)
        except AcisError:
            continue
    if len(pts) < 2:
        return 1.0
    a = np.array(pts)
    return float(np.linalg.norm(a.max(axis=0) - a.min(axis=0))) or 1.0


def isolines(m, faces, count=4, steps=48):
    out = []
    for fi in faces:
        try:
            f = read_face(m, fi)
            if f["loops"] or f["surface"] < 0:
                continue
            s = read_surface(m, f["surface"])
            if isinstance(s, tuple):
                s = Spline(*s)
            elif isinstance(s, list):
                s = s[0]
            if s is None or s.planar or (isinstance(s, Proc) and not s.ready):
                continue
            ur = (0.0, s.pu) if s.pu else s.urange
            vr = (0.0, s.pv) if s.pv else s.vrange
            if None in ur or None in vr:
                continue
            for k in range(count):
                u = ur[0] + (ur[1] - ur[0]) * k / count
                out.append(np.array([s.eval(u, vr[0] + (vr[1] - vr[0]) * j / steps) for j in range(steps + 1)]))
            for v in ((vr[0], vr[0] + (vr[1] - vr[0]) / 2) if s.pv else (vr[0] + (vr[1] - vr[0]) / 2,)):
                out.append(np.array([s.eval(ur[0] + (ur[1] - ur[0]) * j / steps, v) for j in range(steps + 1)]))
        except Exception:
            continue
    return out


def orient_faces(groups):
    owner = {}
    for k, tris in enumerate(groups):
        for t in tris:
            for e in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
                owner.setdefault(e, set()).add(k)
    flips = [False] * len(groups)
    for _ in range(3):
        changed = False
        for k, tris in enumerate(groups):
            good = bad = 0
            for t in tris:
                for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
                    if any(j != k for j in owner.get((b, a), ())):
                        good += 1
                    if any(j != k for j in owner.get((a, b), ())):
                        bad += 1
            if bad > good:
                for t in tris:
                    for e in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
                        owner[e].discard(k)
                groups[k] = [(t[0], t[2], t[1]) for t in tris]
                for t in groups[k]:
                    for e in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
                        owner.setdefault(e, set()).add(k)
                flips[k] = not flips[k]
                changed = True
        if not changed:
            break
    return flips


class Local:
    def __init__(self):
        self.parts = []
        self.faces = 0
        self.drawn = 0
        self.warnings = []
        self.flipped = 0
        self.closed = False
        self.version = 0
        self.trs = {}


def _edge_mid(pl):
    if len(pl) < 2:
        return None
    seg = np.linalg.norm(np.diff(pl, axis=0), axis=1)
    tot = float(seg.sum())
    if tot <= 0:
        return None
    acc = np.concatenate([[0.0], np.cumsum(seg)])
    k = int(np.searchsorted(acc, tot / 2.0))
    k = min(max(k, 1), len(pl) - 1)
    f = (tot / 2.0 - acc[k - 1]) / (seg[k - 1] or 1.0)
    return pl[k - 1] + f * (pl[k] - pl[k - 1])


def _body_snaps(m, T, pts):
    sp, sk = [], []
    for g in T.vid.values():
        sp.append(pts[g])
        sk.append(0)
    seen = set()
    for ei, ids in T.edges.items():
        if len(ids) < 2:
            continue
        pl = pts[ids]
        cur = None
        try:
            ci = read_edge(m, ei)["curve"]
            cur = read_curve(m, ci) if ci >= 0 else None
        except Exception:
            cur = None
        if ids[0] != ids[-1] or len(ids) > 2:
            p = _edge_mid(pl)
            if p is not None:
                if isinstance(cur, (Ellipse, BsCurve)):
                    try:
                        p = cur.eval(cur.param(p))
                    except Exception:
                        pass
                sp.append(p)
                sk.append(1)
        if isinstance(cur, Ellipse):
            key = tuple(np.round(cur.c, 9))
            if key not in seen:
                seen.add(key)
                sp.append(cur.c)
                sk.append(2)
    return np.array(sp, dtype=float).reshape(-1, 3), np.array(sk, dtype=np.int64)


def _closed(t):
    if not len(t):
        return False
    e = np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]])
    fwd = {}
    for i, j in e.tolist():
        fwd[(i, j)] = fwd.get((i, j), 0) + 1
    for (i, j), n in fwd.items():
        if n != 1 or fwd.get((j, i), 0) != 1:
            return False
    return True


def tess_local(data, tol=None, rel=0.002, angle=math.radians(10.0), budget=BUDGET, surfaces=True):
    deadline = time.monotonic() + budget if budget else None
    m = parse(data)
    size = model_size(m)
    if tol is None or tol <= 0:
        tol = max(size * rel, 1e-9)
    loc = Local()
    loc.version = m.version
    for b in bodies(m):
        T = Tess(m, tol, angle, deadline)
        groups = []
        for fi in b.faces:
            loc.faces += 1
            try:
                if not surfaces:
                    for li in read_face(m, fi)["loops"]:
                        T.loop_ids(li)
                    continue
                ft = FaceTess(T, fi).run()
            except Exception as err:
                loc.warnings.append(str(err) or type(err).__name__)
                try:
                    for li in read_face(m, fi)["loops"]:
                        T.loop_ids(li)
                except Exception:
                    pass
                continue
            loc.drawn += 1
            groups.append([t for t in ft if t[0] != t[1] and t[1] != t[2] and t[0] != t[2]])
        flips = orient_faces(groups)
        loc.flipped += sum(flips)
        tris = [t for g in groups for t in g]
        tri_face = np.array([k for k, g in enumerate(groups) for _ in g], dtype=np.int64)
        pts = np.array(T.pool.pts, dtype=float).reshape(-1, 3)
        tri = np.array(tris, dtype=np.int64).reshape(-1, 3)
        edges = [pts[ids] for ids in T.edges.values() if len(ids) >= 2]
        edges.extend(isolines(m, b.faces))
        snap_p, snap_k = _body_snaps(m, T, pts)
        used = np.unique(tri) if len(tri) else np.zeros(0, dtype=np.int64)
        remap = np.full(len(pts), -1, dtype=np.int64)
        remap[used] = np.arange(len(used))
        pts = pts[used]
        tri = remap[tri] if len(tri) else tri
        loc.parts.append({"tr": b.tr_index, "pts": pts, "tri": tri, "tri_face": tri_face, "groups": len(groups), "edges": edges, "snap_p": snap_p, "snap_k": snap_k})
        if b.tr_index >= 0:
            loc.trs[b.tr_index] = b.transform
    tri_all = []
    base = 0
    for p in loc.parts:
        tri_all.append(p["tri"] + base)
        base += len(p["pts"])
    loc.closed = _closed(np.concatenate(tri_all)) if tri_all else False
    return loc


def compose(loc, trs):
    res = Result()
    res.version = loc.version
    res.faces, res.drawn, res.flipped, res.closed = loc.faces, loc.drawn, loc.flipped, loc.closed
    res.warnings = list(loc.warnings)
    allv, allt, allf, alle, sp, sk = [], [], [], [], [], []
    base = fbase = 0
    for p in loc.parts:
        tr = trs.get(p["tr"]) if p["tr"] >= 0 else None
        pts, mirror = _apply(tr, p["pts"])
        tri = p["tri"][:, ::-1] if mirror and len(p["tri"]) else p["tri"]
        allv.append(pts)
        allt.append(tri + base)
        base += len(pts)
        allf.append(p["tri_face"] + fbase)
        fbase += p["groups"]
        alle.extend(_apply(tr, e)[0] for e in p["edges"])
        sp.append(_apply(tr, p["snap_p"])[0])
        sk.append(p["snap_k"])
    if allv:
        res.vertices = np.concatenate(allv)
        res.triangles = np.concatenate(allt).astype(np.int64)
        res.tri_face = np.concatenate(allf).astype(np.int64)
    res.edges = alle
    res.snap_p = np.concatenate(sp) if sp else np.zeros((0, 3))
    res.snap_k = np.concatenate(sk) if sk else np.zeros(0, dtype=np.int64)
    v, t = res.vertices, res.triangles
    if len(t):
        a, b, c = v[t[:, 0]], v[t[:, 1]], v[t[:, 2]]
        res.area = float(np.linalg.norm(np.cross(b - a, c - a), axis=1).sum() / 2.0)
        res.volume = float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6.0)
    return res


def tessellate(data, tol=None, rel=0.002, angle=math.radians(10.0), budget=BUDGET, surfaces=True):
    loc = tess_local(data, tol, rel, angle, budget, surfaces)
    return compose(loc, loc.trs)


def finish(res):
    v, t = res.vertices, res.triangles
    if not len(t):
        return
    a, b, c = v[t[:, 0]], v[t[:, 1]], v[t[:, 2]]
    cr = np.cross(b - a, c - a)
    res.area = float(np.linalg.norm(cr, axis=1).sum() / 2.0)
    res.volume = float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6.0)
    res.closed = _closed(t)


_cache = OrderedDict()
_local = OrderedDict()


def _lru(store, key, value, size):
    store[key] = value
    store.move_to_end(key)
    while len(store) > size:
        store.popitem(last=False)


def cached(data, tol=None, surfaces=True):
    raw = data if isinstance(data, (bytes, bytearray)) else str(data).encode("utf-8", "replace")
    digest = hashlib.sha1(raw).hexdigest()
    full = digest + "|" + repr(tol)
    key = full + ("" if surfaces else "|wire")
    got = _cache.get(key) or (None if surfaces else _cache.get(full))
    if got is not None:
        _cache.move_to_end(key if key in _cache else full)
        return got
    try:
        try:
            lay = layout(data, digest)
        except Exception:
            lay = None
        loc = None
        if lay is not None:
            lfull = lay.local_key + "|" + repr(tol)
            lkey = lfull + ("" if surfaces else "|wire")
            loc = _local.get(lkey) or (None if surfaces else _local.get(lfull))
        if loc is None:
            loc = tess_local(data, tol, surfaces=surfaces)
            if lay is not None:
                _lru(_local, lkey, loc, 64)
        trs = loc.trs
        if lay is not None and set(lay.transforms) >= set(loc.trs):
            trs = lay.transforms
        res = compose(loc, trs)
    except Exception as err:
        res = Result()
        res.warnings.append(str(err) or type(err).__name__)
    _lru(_cache, key, res, 128)
    return res


SENSE = ("forward", "reversed")
IFIN = ("I", "F")
VSENSE = ("forward_v", "reverse_v")
SCHEMA = {
    "asmheader": ["T"],
    "face": ["P", "P", "P", "P", "P", ("B",) + SENSE, ("B", "single", "double"), ("?B", "out", "in"), "*"],
    "coedge": ["P", "P", "P", "P", ("B",) + SENSE, "*"],
    "edge": ["P", "?D", "P", "?D", "P", "P", ("B",) + SENSE, "*"],
    "point": ["S"],
    "wire": ["P", "P", "P", "P", ("?B", "out", "in"), "*"],
    "transform": ["V", "V", "V", "V", "D", ("B", "no_rotate", "rotate"), ("B", "no_reflect", "reflect"), ("B", "no_shear", "shear")],
    "plane-surface": ["S", "V", "V", ("B",) + VSENSE, "N", "N", "N", "N"],
    "cone-surface": ["S", "V", "V", "D", "N", "N", "D", "D", "?D", ("B",) + SENSE, "N", "N", "N", "N"],
    "sphere-surface": ["S", "D", "V", "V", ("B",) + VSENSE, "N", "N", "N", "N"],
    "torus-surface": ["S", "V", "D", "D", "V", ("B",) + VSENSE, "N", "N", "N", "N"],
    "straight-curve": ["S", "V", "N", "N"],
    "ellipse-curve": ["S", "V", "V", "D", "N", "N"],
}
GENERIC = ("body", "lump", "shell", "subshell", "wire", "loop", "vertex")


REAL_FIELDS = ("stol", "ntol", "dsil", "flatness", "pixarea", "hmax", "gridar")
SCHEMA_EXTRA = {"color-adesk-attrib": ["I*"], "truecolor-adesk-attrib": ["I*"], "attrib_edge_convexity-kcp-attrib": ["I*"], "loop_type-twe-attrib": ["I*"],
                "materialmapper-adesk-attrib": ["I3R"], "rgb_color-st-attrib": ["I*3"], "vertex_template": ["I*"],
                "persubent-acadSolidHistory-attrib": ["I*"], "eye_refinement": ["EYE"]}
GEN_VALUE = {"integer_attrib": "I", "string_attrib": "T", "int64_attrib": "Q", "real_attrib": "D", "position_attrib": "S", "vector_attrib": "V",
             "entity_attrib": "P"}
NO_OWNER = ("transform", "asmheader", "eye_refinement", "vertex_template")


def schema_of(name):
    if name in SCHEMA:
        return SCHEMA[name]
    if name in SCHEMA_EXTRA:
        return SCHEMA_EXTRA[name]
    parts = name.split("-")
    base = parts[-1]
    if name.endswith("name_attrib-gen-attrib"):
        return [("GEN", GEN_VALUE.get(parts[0]))]
    if base in SCHEMA and base in ("face", "coedge", "edge", "point", "transform"):
        return SCHEMA[base]
    if base in GENERIC or base == "attrib":
        return ["*"]
    raise AcisError("The ACIS record %s cannot be converted between text and binary form." % name)


def _spelled_transform(text: str):
    """Some writers put a transform into the binary form as one text of numbers and words."""
    words = text.split()
    if len(words) != 16 or words[13] not in ("rotate", "no_rotate"):
        return None
    try:
        n = [float(x) for x in words[:13]]
    except ValueError:
        return None
    return [(0x14, tuple(n[0:3])), (0x14, tuple(n[3:6])), (0x14, tuple(n[6:9])), (0x13, tuple(n[9:12])), (0x06, n[12])] + [
        (0x0B if w.startswith("no_") else 0x0A, None) for w in words[13:]
    ]


def _sab_tag_list(b):
    if b[:15] not in SAB_MAGIC or b[:15] == b"ASM BinaryFile8":
        raise AcisError("The ACIS binary data has an unknown header.")
    i = 15
    head = struct.unpack_from("<4i", b, i)
    i += 16
    out = []
    n = len(b)
    while i < n:
        t = b[i]
        i += 1
        if t in (0x07, 0x0D, 0x0E):
            k = b[i]
            v = b[i + 1:i + 1 + k].decode("utf-8", "replace")
            i += 1 + k
        elif t == 0x08:
            k = struct.unpack_from("<H", b, i)[0]
            v = b[i + 2:i + 2 + k].decode("utf-8", "replace")
            i += 2 + k
        elif t in (0x09, 0x12):
            k = struct.unpack_from("<I", b, i)[0]
            v = b[i + 4:i + 4 + k].decode("utf-8", "replace")
            i += 4 + k
            spelled = _spelled_transform(v) if t == 0x12 else None
            if spelled:
                out += spelled
                continue
        elif t in (0x04, 0x0C, 0x15):
            v = struct.unpack_from("<i", b, i)[0]
            i += 4
        elif t == 0x17:
            v = struct.unpack_from("<q", b, i)[0]
            i += 8
        elif t == 0x06:
            v = struct.unpack_from("<d", b, i)[0]
            i += 8
        elif t in (0x13, 0x14):
            v = struct.unpack_from("<3d", b, i)
            i += 24
        elif t in (0x0A, 0x0B, 0x11, 0x0F, 0x10):
            v = None
        else:
            raise AcisError("The ACIS binary tag 0x%02X cannot be converted to text." % t)
        out.append((t, v))
    return b[:15], head, out


def _fmt(x):
    if isinstance(x, float):
        r = repr(x)
        return r[:-2] if r.endswith(".0") else r
    return str(x)


APPROX_INT = {"full": 0, "summary": 1, "none": 2}
CLOSE_NAMES = ("OPEN", "CLOSED", "PERIODIC", "CLOSURE_UNSET")
SING_NAMES = ("NON_SINGULAR", "SINGULAR_LOW", "SINGULAR_HIGH", "SINGULAR_BOTH", "SINGULARITY_UNKNOWN")
BS_CLOSE = ("open", "closed", "periodic")
BS_SING = ("none", "low", "high", "both")
BS_RAT = ("u", "v", "both")
EXT_NAMES = ("UNEXTENDED", "EXTENDED")
RAD_NAMES = {-1: "no_radius"}
SPLIT_NAMES = {2: "keep"}
MERGE_NAMES = {4: "keep_kept"}
TRANS_NAMES = {1: "ignore"}
COPY_NAMES = {2: "copy"}
LONG_NAMES = {"exact_spl_sur": "exactsur", "rot_spl_sur": "rotsur", "sweep_spl_sur": "sweepsur", "off_spl_sur": "offsur", "sum_spl_sur": "sumsur",
              "skin_spl_sur": "skinsur", "loft_spl_sur": "loftsur", "rb_blend_spl_sur": "rbblnsur", "VBL_SURF": "vertexblendsur",
              "swept_taper_spl_sur": "swepttapersur", "edge_taper_spl_sur": "edgetapersur", "ruled_taper_spl_sur": "ruledtapersur",
              "shadow_taper_spl_sur": "shadowtapersur", "ortho_spl_sur": "orthosur", "cyl_spl_sur": "cylsur", "exact_int_cur": "exactcur",
              "surf_int_cur": "surfintcur", "par_int_cur": "parcur", "off_int_cur": "offintcur", "blend_int_cur": "bldcur", "law_int_cur": "lawintcur",
              "int_int_cur": "intintcur", "exp_par_cur": "exppc", "blend_support_surface": "blendsupsur", "blend_support_curve": "blendsupcur",
              "blend_support_zero_rad": "blendsupzro"}


def canon(name):
    return LONG_NAMES.get(name, name)


def _sab_id(s):
    e = str(s).encode("utf-8")
    return bytes([0x0D, len(e)]) + e


class SubConv:
    def __init__(self, items, from_sab, subs, version, state=None):
        self.state = state if state is not None else {}
        self.expand = bool(self.state.get("expand"))
        self.items = items
        self.i = 0
        self.sab = from_sab
        self.subs = subs
        self.version = version
        self.out = [] if from_sab else bytearray()
        self.depth = 0
        self.nest = 0
        self.sv = None
        self.size = 0

    def peek(self, k=0):
        j = self.i + k
        return self.items[j] if j < len(self.items) else None

    def take(self):
        if self.i >= len(self.items):
            raise AcisError("An ACIS subtype ended early.")
        self.i += 1
        return self.items[self.i - 1]

    def bad(self, what):
        raise AcisError("An ACIS subtype does not have the expected layout (%s)." % what)

    def is_word(self, names=None, k=0):
        v = self.peek(k)
        if v is None:
            return False
        w = v[1] if self.sab and v[0] == 0x0D else (v if not self.sab and isinstance(v, str) and not isinstance(v, Text) else None)
        return w is not None and (names is None or w in names)

    def is_text(self):
        v = self.peek()
        if self.sab:
            return v is not None and v[0] in (0x07, 0x08, 0x09, 0x12)
        return isinstance(v, Text)

    def is_logical(self, k=0):
        v = self.peek(k)
        if v is None:
            return False
        if self.sab:
            return v[0] in (0x0A, 0x0B)
        return isinstance(v, str) and not isinstance(v, Text) and v in WORDS

    def is_pair(self, f, t):
        v = self.peek()
        if self.sab:
            return v is not None and v[0] in (0x0A, 0x0B)
        return isinstance(v, str) and not isinstance(v, Text) and v in (f, t)

    def is_number(self, k=0, ints=False):
        v = self.peek(k)
        if v is None:
            return False
        if self.sab:
            return v[0] == 0x04 if ints else v[0] in (0x04, 0x06)
        return isinstance(v, (int, float)) and not isinstance(v, (Ptr, Flag, Mark)) and (not ints or isinstance(v, int))

    def text(self):
        v = self.take()
        if self.sab:
            if v[0] not in (0x07, 0x08, 0x09, 0x12):
                self.bad("string")
            self.out.append("@%d %s" % (len(v[1].encode("utf-8")), v[1]))
            return v[1]
        if not isinstance(v, Text):
            self.bad("string")
        self.out += _sab_str(v)
        return str(v)

    def name(self):
        if self.is_text():
            return self.text()
        return self.word()

    def word(self):
        v = self.take()
        if self.sab:
            if v[0] != 0x0D:
                self.bad("identifier")
            self.out.append(v[1])
            return v[1]
        if not isinstance(v, str) or isinstance(v, Text):
            self.bad("identifier")
        self.out += _sab_id(v)
        return v

    def _num(self, v):
        if isinstance(v, (Ptr, Flag, Mark)) or not isinstance(v, (int, float)):
            self.bad("number")
        return v

    def real(self):
        v = self.take()
        if self.sab:
            if v[0] not in (0x06, 0x04):
                self.bad("real")
            self.out.append(_fmt(float(v[1])))
            return float(v[1])
        x = float(self._num(v))
        self.out += b"\x06" + struct.pack("<d", x)
        return x

    def int(self):
        v = self.take()
        if self.sab:
            if v[0] not in (0x04, 0x17):
                self.bad("integer")
            self.out.append(str(int(v[1])))
            return int(v[1])
        x = self._num(v)
        if float(x) != int(x) or not -2 ** 31 <= x < 2 ** 31:
            self.bad("integer")
        self.out += b"\x04" + struct.pack("<i", int(x))
        return int(x)

    def int64(self):
        v = self.take()
        if self.sab:
            if v[0] not in (0x04, 0x17):
                self.bad("integer")
            self.out.append(str(int(v[1])))
            return int(v[1])
        x = self._num(v)
        if float(x) != int(x) or not -2 ** 63 <= x < 2 ** 63:
            self.bad("integer")
        self.out += b"\x17" + struct.pack("<q", int(x))
        return int(x)

    def triple(self, tag):
        if self.sab:
            v = self.take()
            if v[0] not in (0x13, 0x14):
                self.bad("position")
            self.out.extend(_fmt(float(x)) for x in v[1])
            return tuple(float(x) for x in v[1])
        xs = [float(self._num(self.take())) for _ in range(3)]
        self.out += bytes([tag]) + struct.pack("<3d", *xs)
        return tuple(xs)

    def pos(self):
        return self.triple(0x13)

    def vec(self):
        return self.triple(0x14)

    def reals(self, n):
        for _ in range(n):
            self.real()

    def logical(self, f=None, t=None):
        v = self.take()
        if self.sab:
            if v[0] not in (0x0A, 0x0B):
                self.bad("logical")
            val = v[0] == 0x0A
            self.out.append((t if val else f) if f is not None else ("1" if val else "0"))
            return val
        if isinstance(v, str) and not isinstance(v, Text) and f is not None:
            if v == t:
                val = True
            elif v == f:
                val = False
            else:
                self.bad("logical %s" % v)
        elif isinstance(v, int) and not isinstance(v, (Ptr, Flag)) and v in (0, 1):
            val = bool(v)
        else:
            self.bad("logical")
        self.out.append(0x0A if val else 0x0B)
        return val

    def enum(self, names):
        table = names if isinstance(names, dict) else dict(enumerate(names))
        v = self.take()
        if self.sab:
            if v[0] in (0x15, 0x04):
                k = int(v[1])
                self.out.append(table.get(k, str(k)))
                return k
            if v[0] == 0x0D:
                low = {str(n).lower(): k for k, n in table.items()}
                if v[1].lower() not in low:
                    self.bad("enumeration %s" % v[1])
                self.out.append(v[1])
                return low[v[1].lower()]
            self.bad("enumeration")
        if isinstance(v, str) and not isinstance(v, Text):
            low = {str(n).lower(): k for k, n in table.items()}
            if v.lower() not in low:
                self.bad("enumeration %s" % v)
            k = low[v.lower()]
        else:
            k = int(self._num(v))
            if not -2 ** 31 <= k < 2 ** 31:
                self.bad("enumeration")
        self.out += b"\x15" + struct.pack("<i", k)
        return k

    def interval(self):
        out = []
        for _ in range(2):
            out.append(self.real() if self.logical("I", "F") else None)
        return tuple(out)

    def mark(self, which):
        v = self.take()
        if self.sab:
            if v[0] != (0x0F if which == "{" else 0x10):
                self.bad("brace")
            self.out.append(which)
        else:
            if v is not (OPEN if which == "{" else CLOSE):
                self.bad("brace")
            self.out.append(0x0F if which == "{" else 0x10)

    def opt_version(self):
        v = self.peek()
        if v is None:
            return None
        n = v[1] if self.sab and v[0] == 0x04 else (v if not self.sab and isinstance(v, int) and not isinstance(v, (Ptr, Flag)) else None)
        if n is None or n < 1000:
            return None
        return self.int()

    def grow(self, n):
        self.size += n
        if self.size > 20_000_000:
            raise AcisError("An ACIS subtype is too large to convert.")

    def enter_ref(self):
        self.take()
        v = self.take()
        k = int(v[1] if self.sab else self._num(v))
        self.mark("}")
        if not 0 <= k < len(self.subs) or self.depth > 64:
            self.bad("reference")
        self.out.pop()
        self.grow(len(self.subs[k]))
        return k

    def literal_ref(self):
        self.take()
        v = self.take()
        k = int(v[1] if self.sab else self._num(v))
        if self.sab:
            self.out += ["ref", str(k)]
        else:
            self.out += _sab_id("ref") + b"\x04" + struct.pack("<i", k)
        self.mark("}")

    def sub(self, kinds):
        self.mark("{")
        if self.is_word(("ref",)) and not self.expand:
            self.literal_ref()
            return
        if self.is_word(("ref",)):
            k = self.enter_ref()
            saved = (self.items, self.i, self.sv)
            self.items, self.i = self.subs[k], 0
            self.depth += 1
            self.body(kinds)
            self.depth -= 1
            if self.i != len(self.items):
                self.bad("shared subtype")
            self.items, self.i, self.sv = saved
            self.out.append("}" if self.sab else 0x10)
            return
        self.nest += 1
        try:
            self.body(kinds)
        finally:
            self.nest -= 1
        self.mark("}")

    def body(self, kinds):
        start = (self.i, len(self.out))
        name = self.word()
        fn = kinds.get(canon(name))
        saved = self.sv
        self.sv = own = self.opt_version()
        try:
            if fn is None:
                self.bad("subtype %s" % name)
            fn(self)
        except AcisError:
            self.sv = saved
            if self.sab or (kinds is not SPL_KINDS and kinds is not INT_KINDS):
                raise
            self.i, n = start
            del self.out[n:]
            _exact_instead(self, kinds is SPL_KINDS, own)
            self.state["replaced"] = True
            return
        self.sv = saved

    def generic(self):
        depth = 0
        while self.i < len(self.items):
            t, v = self.items[self.i]
            if t == 0x10 and depth == 0:
                return
            if t == 0x0F and self.peek(1) == (0x0D, "ref") and self.expand:
                self.mark("{")
                k = self.enter_ref()
                saved = (self.items, self.i)
                self.items, self.i = self.subs[k], 0
                self.depth += 1
                self.generic()
                self.depth -= 1
                self.items, self.i = saved
                self.out.append("}")
                continue
            self.i += 1
            if t == 0x0F:
                depth += 1
                self.out.append("{")
            elif t == 0x10:
                depth -= 1
                self.out.append("}")
            else:
                self.out.append(_generic_tok(t, v))


def _generic_tok(t, v):
    if t in (0x04, 0x17, 0x02, 0x03, 0x15):
        return str(int(v))
    if t in (0x05, 0x06):
        return _fmt(float(v))
    if t in (0x13, 0x14, 0x16):
        return " ".join(_fmt(float(x)) for x in v)
    if t in (0x0A, 0x0B):
        return "1" if t == 0x0A else "0"
    if t in (0x07, 0x08, 0x09, 0x12):
        return "@%d %s" % (len(v.encode("utf-8")), v)
    if t == 0x0C:
        return "$%d" % v
    if t == 0x0D:
        return v
    if t == 0x0E:
        return v + "-"
    raise AcisError("The ACIS binary tag 0x%02X cannot be converted to text." % t)


def _exact_instead(g, surface, own):
    depth = 0
    j = g.i
    full = None
    while j < len(g.items):
        w = g.items[j]
        if w is OPEN:
            depth += 1
        elif w is CLOSE:
            if depth == 0:
                break
            depth -= 1
        elif depth == 0 and full is None and isinstance(w, str) and not isinstance(w, Text) and w == "full" and j + 1 < len(g.items) and g.items[j + 1] in ("nubs", "nurbs"):
            full = j
        j += 1
    if full is None or own is not None:
        m = g.state.get("model")
        got = None
        ri = g.state.get("rec")
        if m is not None and (g.nest > 1 or g.depth):
            ri = _same_sub(m, g.items[g.i:j])
        if m is not None and ri is not None:
            key = ("fit", ri)
            if key not in m.cache:
                try:
                    m.cache[key] = _fit_record(m, key[1], surface, g.state.get("deadline") or time.monotonic() + BUDGET)
                except (AcisError, ArithmeticError, ValueError, TypeError, IndexError, np.linalg.LinAlgError):
                    m.cache[key] = None
            got = m.cache[key]
        if got is None:
            g.bad("subtype without a full approximation")
        toks, err, rng = got
        h = SubConv(_typed(_sub_toks(surface, toks, max(err, 1e-10), own, rng)), False, g.subs, g.version, {})
        h.body(SPL_KINDS if surface else INT_KINDS)
        if h.i != len(h.items):
            g.bad("fitted approximation")
        g.out += h.out
        while j < len(g.items) and g.items[j] is not CLOSE:
            j += 1
        g.i = j
        return
    h = SubConv(g.items[full + 1:j], False, g.subs, g.version, g.state)
    dims = _g_bs(h, "s" if surface else "c")
    fit = float(h.items[h.i]) if h.is_number() else 0.0
    g.out += _sab_id("exactsur" if surface else "exactcur") + b"\x15" + struct.pack("<i", APPROX_INT["full"]) + bytes(h.out) + b"\x06" + struct.pack("<d", fit)
    zero = b"\x04" + struct.pack("<i", 0)
    if surface:
        if g.version >= 300:
            g.out += zero * 6
    else:
        g.out += _sab_id("null_surface") * 2 + _sab_id("nullbs") * 2 + b"\x0b\x0b"
        if g.version >= 300:
            g.out += zero * 3
        g.out += b"\x0a\x06" + struct.pack("<d", dims[0]) + b"\x0a\x06" + struct.pack("<d", dims[1])
    g.i = j


def _g_bs(g, dim):
    k = g.word()
    if k == "nullbs":
        return None
    if k not in ("nubs", "nurbs"):
        g.bad(k)
    if dim == "s":
        du, dv = g.int(), g.int()
        if k == "nurbs":
            if g.is_word(("u", "v", "both")):
                g.word()
            elif g.sab and all(g.peek(j) is not None and g.peek(j)[0] == 0x15 for j in range(5)):
                g.enum(BS_RAT)
        g.enum(BS_CLOSE)
        g.enum(BS_CLOSE)
        g.enum(BS_SING)
        g.enum(BS_SING)
        nku, nkv = g.int(), g.int()
        mu = mv = 0
        for _ in range(nku):
            g.real()
            mu += max(1, g.int())
        for _ in range(nkv):
            g.real()
            mv += max(1, g.int())
        n = (mu - du + 1) * (mv - dv + 1)
        if n < 0 or n > 10_000_000 or nku < 0 or nkv < 0:
            g.bad("control points")
        g.grow(n * 4)
        for _ in range(n * (4 if k == "nurbs" else 3)):
            g.real()
        return None
    deg = g.int()
    g.enum(BS_CLOSE)
    nk = g.int()
    mult = 0
    knots = []
    for _ in range(nk):
        knots.append(g.real())
        mult += max(1, g.int())
    n = mult - deg + 1
    if n < 0 or n > 10_000_000 or nk < 0:
        g.bad("control points")
    g.grow(n * 4)
    for _ in range(n * ((3 if dim == "c" else 2) + (k == "nurbs"))):
        g.real()
    return (knots[0], knots[-1]) if knots else (0.0, 1.0)


def _g_disc(g, sets):
    for _ in range(sets * 3):
        n = g.int()
        if n < 0 or n > 1_000_000:
            g.bad("discontinuities")
        for _ in range(n):
            g.real()


def _g_approx(g):
    v = g.peek()
    if v is None:
        return None
    if g.sab:
        if v[0] == 0x15:
            nxt = g.items[g.i + 1] if g.i + 1 < len(g.items) else (None, None)
            if nxt[0] == 0x0D and nxt[1] in ("nubs", "nurbs", "nullbs"):
                name = "full"
            elif nxt[0] in (0x0A, 0x0B):
                name = "none"
            else:
                name = "summary"
            g.take()
            g.out.append(name)
            return name
        if v[0] == 0x0D and v[1] in APPROX:
            g.take()
            g.out.append(v[1])
            return v[1]
        return None
    if isinstance(v, str) and v in APPROX:
        g.take()
        g.out += b"\x15" + struct.pack("<i", APPROX_INT[v])
        return v
    return None


def _is_bound(g, k):
    v = g.peek(k)
    if v is None:
        return 0
    if g.sab:
        if v[0] == 0x0B:
            return 1
        return 2 if v[0] == 0x0A and g.is_number(k + 1) else 0
    if v == "I":
        return 1
    return 2 if v == "F" and g.is_number(k + 1) else 0


def _is_interval(g):
    a = _is_bound(g, 0)
    return bool(a and _is_bound(g, a))


def _g_knots(g):
    n = g.int()
    if n < 0 or n > 1_000_000:
        g.bad("summary approximation")
    g.reals(n)


def _g_spl_common(g):
    lvl = _g_approx(g)
    if lvl is None or lvl == "full":
        _g_bs(g, "s")
        if lvl == "full" or g.is_number():
            g.real()
    elif lvl == "none":
        g.interval()
        g.interval()
        g.enum(CLOSE_NAMES)
        g.enum(CLOSE_NAMES)
        g.enum(SING_NAMES)
        g.enum(SING_NAMES)
    else:
        _g_knots(g)
        _g_knots(g)
        g.real()
        g.enum(CLOSE_NAMES)
        g.enum(CLOSE_NAMES)
        g.enum(SING_NAMES)
        g.enum(SING_NAMES)
    if g.version >= 300 or g.sv is not None:
        _g_disc(g, 2)
    if g.sv is not None:
        if g.is_pair("F", "T"):
            g.logical("F", "T")
        return
    while _is_interval(g):
        g.interval()


def _g_int_common(g):
    lvl = _g_approx(g)
    if lvl is None or lvl == "full":
        _g_bs(g, "c")
        g.real()
    elif lvl == "none":
        g.interval()
        g.enum(CLOSE_NAMES)
    else:
        _g_knots(g)
        g.real()
        g.enum(CLOSE_NAMES)
    _g_surface(g)
    _g_surface(g)
    _g_bs(g, "2")
    _g_bs(g, "2")
    g.interval()
    if g.version >= 300 or g.sv is not None:
        _g_disc(g, 1)
    if g.sv is not None:
        g.int()


def _g_curve(g):
    w = g.word()
    if w == "null_curve":
        return
    if w == "straight":
        g.pos()
        g.vec()
    elif w == "ellipse":
        g.pos()
        g.vec()
        g.vec()
        g.real()
    elif w == "intcurve":
        g.logical("forward", "reversed")
        g.sub(INT_KINDS)
    else:
        g.bad(w)
    g.interval()


def _g_surface(g):
    w = g.word()
    if w == "null_surface":
        return
    if w == "plane":
        g.pos()
        g.vec()
        g.vec()
        g.logical("forward_v", "reverse_v")
    elif w == "cone":
        g.pos()
        g.vec()
        g.vec()
        g.real()
        g.interval()
        g.real()
        g.real()
        g.real()
        g.logical("forward", "reversed")
    elif w == "sphere":
        g.pos()
        g.real()
        g.vec()
        g.vec()
        g.logical("forward_v", "reverse_v")
    elif w == "torus":
        g.pos()
        g.vec()
        g.real()
        g.real()
        g.vec()
        g.logical("forward_v", "reverse_v")
    elif w == "spline":
        g.logical("forward", "reversed")
        g.sub(SPL_KINDS)
    else:
        g.bad(w)
    g.interval()
    g.interval()


def _g_law(g):
    if g.is_word(("null_law",)):
        g.word()
        return
    s = g.text()
    if s == "null_law":
        return
    n = g.int()
    if n < 0 or n > 1000:
        g.bad("law data")
    for _ in range(n):
        kind = g.text()
        if kind == "EDGE":
            _g_curve(g)
            g.real()
            g.real()
        elif kind == "TRANS":
            for _ in range(4):
                g.vec()
            g.real()
            g.logical("no_rotate", "rotate")
            g.logical("no_reflect", "reflect")
            g.logical("no_shear", "shear")
        else:
            g.bad("law data %s" % kind)


def _g_rotsur(g):
    _g_curve(g)
    g.pos()
    g.vec()
    _g_spl_common(g)


def _g_cylsur(g):
    _g_curve(g)
    g.vec()
    g.pos()
    _g_spl_common(g)


def _g_sweepsur(g):
    g.logical("angled", "normal")
    _g_curve(g)
    _g_curve(g)
    g.logical("angled", "normal")
    g.vec()
    if g.sv is not None:
        g.vec()
    g.pos()
    g.vec()
    g.vec()
    g.vec()
    for _ in range(4):
        g.real()
    if g.version >= 202 or g.sv is not None:
        for _ in range(3):
            _g_law(g)
    _g_spl_common(g)


def _g_offsur(g):
    _g_surface(g)
    g.real()
    if g.version < 500 and g.sv is None:
        g.reals(4)
    g.logical("forward", "reversed")
    if g.is_pair("forward", "reversed"):
        g.logical("forward", "reversed")
    if g.sv is not None and (g.is_logical() if g.sab else g.peek() in (0, 1) and type(g.peek()) is int):
        g.logical()
    if g.version >= 500 or g.sv is not None:
        _g_spl_common(g)


def _g_sumsur(g):
    _g_curve(g)
    _g_curve(g)
    g.pos()
    _g_spl_common(g)


def _g_skinsur(g):
    g.logical("FALSE", "TRUE")
    g.logical("ISO", "ARC")
    g.logical("SKIN", "PERPENDICULAR")
    n = g.int()
    if n < 0 or n > 100000:
        g.bad("section count")
    for _ in range(n):
        g.reals(5)
        if g.sv is not None:
            g.int()
            g.int()
            _g_curve(g)
            _g_surface(g)
            _g_bs(g, "2")
            g.logical()
            g.int()
            g.int()
            g.int()
            g.reals(4)
            g.logical()
            _g_curve(g)
            g.int()
            g.int()
            g.vec()
            g.real()
        else:
            _g_curve(g)
            g.vec()
            _g_surface(g)
            g.real()
        if g.version >= 400 or g.sv is not None:
            _g_law(g)
        if g.version >= 600 or g.sv is not None:
            if not g.is_word(("null_pcurve",)):
                g.bad("inline pcurve")
            g.word()
    if g.version >= 400 or g.sv is not None:
        k = g.int()
        if k < 0 or k > 100000:
            g.bad("path count")
        for _ in range(k):
            _g_curve(g)
    _g_spl_common(g)


def _g_support(g):
    kind = canon(g.name())
    if kind not in ("blendsupsur", "blendsupcur", "blendsupzro"):
        g.bad("blend support %s" % kind)
    _g_surface(g)
    _g_curve(g)
    _g_bs(g, "2")
    g.pos()
    if g.sv is not None:
        _g_bs(g, "2")
        g.int()
        _g_bs(g, "2")


def _g_rbblnsur(g):
    _g_support(g)
    _g_support(g)
    _g_curve(g)
    g.real()
    g.real()
    if g.enum(RAD_NAMES) != -1:
        g.bad("blend radius")
    g.interval()
    g.interval()
    g.int()
    g.real()
    g.real()
    g.int()
    _g_spl_common(g)
    if g.sv is not None:
        while g.is_number(ints=True):
            g.int()


def _g_vbl(g):
    n = g.int()
    if n < 0 or n > 1000:
        g.bad("vertex blend boundaries")
    for _ in range(n):
        kind = g.word()
        g.logical()
        g.vec()
        g.logical()
        g.logical()
        g.real()
        if kind == "pcurve":
            _g_surface(g)
            _g_bs(g, "2")
            g.logical()
            g.real()
        elif kind == "circle":
            _g_curve(g)
            g.enum(())
            g.vec()
            g.vec()
            g.real()
            g.real()
            g.logical()
        else:
            g.bad("vertex blend boundary %s" % kind)
    g.int()
    g.real()


def _g_sweep2(g):
    g.logical()
    g.int()
    _g_curve(g)
    g.interval()
    g.logical()
    g.pos()
    g.vec()
    g.pos()
    g.vec()
    g.vec()
    g.vec()
    if g.int() != 2:
        g.bad("sweep")
    g.logical()
    _g_curve(g)
    g.interval()
    g.real()
    g.logical()
    g.logical()
    _g_curve(g)
    g.interval()
    a, b = g.int(), g.int()
    if not 0 <= a + b <= 64:
        g.bad("sweep")
    g.reals(a + b)
    for _ in range(3):
        g.logical()
    _g_spl_common(g)


def _g_taper(g):
    _g_surface(g)
    _g_curve(g)
    _g_bs(g, "2")
    g.real()
    _g_spl_common(g)
    if g.is_number() or (g.sab and g.peek() is not None and g.peek()[0] in (0x13, 0x14)):
        g.vec()
        g.real()
        g.real()
    elif g.is_pair("F", "T"):
        g.logical("F", "T")


def _g_exactcur(g):
    _g_int_common(g)
    if g.is_pair("I", "F"):
        g.interval()
        if g.sv is not None:
            g.enum(EXT_NAMES)
            g.enum(EXT_NAMES)


def _g_side(g):
    _g_int_common(g)
    if g.is_pair("surf2", "surf1"):
        g.logical("surf2", "surf1")


def _g_offintcur(g):
    _g_int_common(g)
    g.real()
    g.real()


def _g_offsurfint(g):
    _g_int_common(g)
    g.interval()
    g.interval()
    _g_curve(g)
    g.interval()
    g.reals(3)


def _g_lawintcur(g):
    _g_int_common(g)
    _g_law(g)
    if g.is_number(ints=True):
        k = g.int()
        if k < 0 or k > 1000:
            g.bad("law count")
        for _ in range(k):
            _g_law(g)


def _g_exppc(g):
    _g_bs(g, "2")
    g.real()
    _g_surface(g)


SPL_KINDS = {"exactsur": _g_spl_common, "rotsur": _g_rotsur, "sweepsur": _g_sweepsur, "offsur": _g_offsur, "sumsur": _g_sumsur, "skinsur": _g_skinsur,
             "loftsur": _g_skinsur, "rbblnsur": _g_rbblnsur, "vertexblendsur": _g_vbl, "swepttapersur": _g_taper, "edgetapersur": _g_taper,
             "ruledtapersur": _g_taper, "shadowtapersur": _g_taper, "orthosur": _g_taper, "cylsur": _g_cylsur, "sweep_sur": _g_sweep2}
INT_KINDS = {"exactcur": _g_exactcur, "surfintcur": _g_side, "parcur": _g_side, "bldcur": _g_side, "intintcur": _g_int_common,
             "offintcur": _g_offintcur, "lawintcur": _g_lawintcur, "off_surf_int_cur": _g_offsurfint}
PC_KINDS = {"exppc": _g_exppc}


def _conv_geom(name, g):
    base = name.split("-")[0]
    if base == "spline":
        g.logical("forward", "reversed")
        g.sub(SPL_KINDS)
        g.interval()
        g.interval()
    elif base == "intcurve":
        g.logical("forward", "reversed")
        g.sub(INT_KINDS)
        g.interval()
    elif name == "pcurve":
        t = g.int()
        if t == 0:
            g.logical("forward", "reversed")
            g.sub(PC_KINDS)
        else:
            v = g.take()
            if g.sab:
                if v[0] != 0x0C:
                    g.bad("pointer")
                g.out.append("$%d" % v[1])
            else:
                if not isinstance(v, Ptr):
                    g.bad("pointer")
                g.out += b"\x0c" + struct.pack("<i", int(v))
        g.real()
        g.real()
    else:
        return False
    if g.i != len(g.items):
        g.bad("trailing data")
    return True


def _sab_subs(records):
    subs = []
    for rec in records:
        stack = []
        for i, (t, v) in enumerate(rec):
            if t == 0x0F:
                if i + 1 < len(rec) and rec[i + 1] == (0x0D, "ref"):
                    stack.append(None)
                    continue
                stack.append(len(subs))
                subs.append(i + 1)
            elif t == 0x10 and stack:
                k = stack.pop()
                if k is not None:
                    subs[k] = rec[subs[k]:i]
    return [s if isinstance(s, list) else [] for s in subs]


GEOM_BASES = ("spline", "intcurve", "pcurve")


def to_sat(data):
    try:
        return _to_sat(data)
    except AcisError:
        raise
    except (struct.error, IndexError, ValueError, TypeError, KeyError, UnicodeError) as err:
        raise AcisError("The ACIS binary data is damaged: %s" % err)


def to_sab(text):
    end = time.monotonic() + BUDGET
    try:
        return _to_sab(text)
    except AcisError as err:
        first = err
    except (struct.error, IndexError, ValueError, TypeError, KeyError, UnicodeError, OverflowError) as err:
        first = AcisError("The ACIS text data is damaged: %s" % err)
    try:
        return _to_sab(normalize(text, max(end, time.monotonic() + 2.0)))
    except Exception:
        raise first


def _to_sat(data):
    b = bytes(data)
    magic, head, tags = _sab_tag_list(b)
    version = head[0]
    k = 0
    hs = []
    while k < len(tags) and len(hs) < 6:
        hs.append(tags[k][1])
        k += 1
    if len(hs) < 6:
        raise AcisError("The ACIS binary header is truncated.")
    lines = ["%d %d %d %d " % head]
    lines.append(" ".join("%d %s" % (len(str(s).encode("utf-8")), s) for s in hs[:3]) + " ")
    lines.append("%s %s %s " % (_fmt(float(hs[3])), _fmt(float(hs[4])), _fmt(float(hs[5]))))
    end = None
    recs = []
    while k < len(tags):
        parts = []
        while k < len(tags) and tags[k][0] == 0x0E:
            parts.append(tags[k][1])
            k += 1
        if k >= len(tags) or tags[k][0] != 0x0D:
            raise AcisError("An ACIS binary record has no name.")
        parts.append(tags[k][1])
        k += 1
        name = "-".join(parts)
        if _end_name(name):
            end = name
            break
        rec = []
        while k < len(tags) and tags[k][0] != 0x11:
            rec.append(tags[k])
            k += 1
        k += 1
        recs.append((name, rec))
    subs = _sab_subs([rec for _, rec in recs])
    for name, rec in recs:
        lines.append(name + " " + " ".join(_rec_text(name, rec, version, subs)) + " #")
    lines.append(end or "End-of-ACIS-data")
    return lines


def _generic_rec(rec, subs, version):
    g = SubConv(rec, True, subs, version)
    g.generic()
    if g.i != len(rec):
        raise AcisError("An ACIS binary record has unbalanced braces.")
    return g.out


def _rec_text(name, rec, version, subs=()):
    try:
        return _rec_text_typed(name, rec, version, subs)
    except AcisError:
        return _generic_rec(rec, subs, version)


def _rec_text_typed(name, rec, version, subs=()):
    if name.split("-")[0] in GEOM_BASES:
        j = 0
        out = []
        if j < len(rec) and rec[j][0] == 0x0C:
            out.append("$%d" % rec[j][1])
            j += 1
        if version >= 700 and j + 1 < len(rec) and rec[j][0] == 0x04 and rec[j + 1][0] == 0x0C:
            out += [str(rec[j][1]), "$%d" % rec[j + 1][1]]
            j += 2
        g = SubConv(rec[j:], True, subs, version)
        _conv_geom(name, g)
        return out + g.out
    sch = schema_of(name)
    out = []
    j = 0

    def take(tags):
        nonlocal j
        if j >= len(rec) or rec[j][0] not in tags:
            raise AcisError("The ACIS record %s does not have the expected layout." % name)
        j += 1
        return rec[j - 1]

    out.append("$%d" % take((0x0C,))[1])
    if version >= 700:
        out.append(str(take((0x04,))[1]))
        if name not in NO_OWNER:
            out.append("$%d" % take((0x0C,))[1])
    for f in sch:
        kind = f if isinstance(f, str) else f[0]
        opt = kind.startswith("?")
        kind = kind.lstrip("?")
        if kind in ("*", "I*", "I3R", "I*3", "EYE", "GEN"):
            g = SubConv(rec[j:], True, subs, version)
            if kind == "GEN":
                while g.peek() is not None and g.peek()[0] == 0x0C:
                    g.out.append("$%d" % g.take()[1])
                g.enum(SPLIT_NAMES)
                g.enum(MERGE_NAMES)
                g.enum(TRANS_NAMES)
                g.enum(COPY_NAMES)
                g.text()
            while g.i < len(g.items):
                t, v = g.take()
                if t in (0x0C, 0x04, 0x06, 0x07, 0x08, 0x09, 0x12, 0x13, 0x14, 0x17) or (t == 0x15 and kind == "GEN"):
                    g.out.append(_generic_tok(t, v))
                else:
                    raise AcisError("The ACIS record %s holds data this converter does not know." % name)
            out += g.out
            j = len(rec)
            break
        if opt:
            need = {"D": (0x06,), "I": (0x04,), "B": (0x0A, 0x0B), "P": (0x0C,)}[kind]
            if j >= len(rec) or rec[j][0] not in need:
                continue
        if kind == "P":
            out.append("$%d" % take((0x0C,))[1])
        elif kind == "D":
            out.append(_fmt(take((0x06,))[1]))
        elif kind == "I":
            out.append(str(take((0x04,))[1]))
        elif kind in ("S", "V"):
            out.extend(_fmt(float(x)) for x in take((0x13, 0x14))[1])
        elif kind == "T":
            v = take((0x07, 0x08, 0x09, 0x12))[1]
            out.append("@%d %s" % (len(v.encode("utf-8")), v))
        elif kind == "B":
            t = take((0x0A, 0x0B))[0]
            out.append(f[1] if t == 0x0B else f[2])
        elif kind == "N":
            t = take((0x0A, 0x0B))[0]
            if t == 0x0B:
                out.append("I")
            else:
                out.append("F")
                out.append(_fmt(take((0x06,))[1]))
    if j != len(rec):
        raise AcisError("The ACIS record %s has more data than this converter knows." % name)
    return out


def _to_sab(text):
    m = parse_sat(text)
    src = text if isinstance(text, str) else "\n".join(text)
    state = {"deadline": time.monotonic() + BUDGET}
    try:
        return _sab_records(m, src, state)
    except AcisError:
        if not state.get("replaced"):
            raise
    return _sab_records(m, src, {"expand": True, "deadline": state["deadline"]})


def _sab_records(m, src, state):
    h = m.header
    version = m.version
    b = bytearray(b"ASM BinaryFile4" if version >= 22300 else b"ACIS BinaryFile")
    b += struct.pack("<4i", version, h.get("records", 0), h.get("bodies", 0), h.get("flags", 0))
    for s in (h.get("product", ""), h.get("acis", ""), h.get("date", "")):
        b += _sab_str(s)
    for d in (h.get("units", 1.0), h.get("resabs", 1e-06), h.get("resnor", 1e-10)):
        b += b"\x06" + struct.pack("<d", d)
    state["model"] = m
    for ri, (name, toks) in enumerate(m.records):
        state["rec"] = ri
        b += _sab_name(name)
        b += _rec_bin(name, toks, m.extras, m.subs, version, state)
        b += b"\x11"
    if state.get("replaced") and not state.get("expand"):
        raise AcisError("A subtype was replaced by its approximation.")
    end = "End-of-ASM-data" if "End-of-ASM-data" in src[-64:] else "End-of-ACIS-data"
    b += _sab_name(end)
    return bytes(b)


def _sab_str(s):
    e = str(s).encode("utf-8")
    if len(e) < 256:
        return bytes([0x07, len(e)]) + e
    if len(e) < 65536:
        return b"\x08" + struct.pack("<H", len(e)) + e
    return b"\x09" + struct.pack("<I", len(e)) + e


def _sab_name(name):
    parts = name.split("-")
    out = bytearray()
    for p in parts[:-1]:
        e = p.encode("utf-8")
        out += bytes([0x0E, len(e)]) + e
    e = parts[-1].encode("utf-8")
    out += bytes([0x0D, len(e)]) + e
    return bytes(out)


def _rec_bin(name, toks, extras, subs=(), version=700, state=None):
    if name.split("-")[0] in GEOM_BASES:
        out = bytearray()
        j = 0
        if j < len(toks) and isinstance(toks[j], Ptr):
            out += b"\x0c" + struct.pack("<i", int(toks[j]))
            j += 1
        if extras and j + 1 < len(toks) and not isinstance(toks[j], Ptr) and isinstance(toks[j + 1], Ptr):
            out += b"\x04" + struct.pack("<i", int(toks[j])) + b"\x0c" + struct.pack("<i", int(toks[j + 1]))
            j += 2
        g = SubConv(toks[j:], False, subs, version, state)
        _conv_geom(name, g)
        return bytes(out + g.out)
    sch = schema_of(name)
    out = bytearray()
    j = 0

    def take():
        nonlocal j
        if j >= len(toks):
            raise AcisError("The ACIS record %s ended early." % name)
        j += 1
        return toks[j - 1]

    def ptr(v):
        if not isinstance(v, Ptr):
            raise AcisError("The ACIS record %s does not have the expected layout." % name)
        return b"\x0c" + struct.pack("<i", int(v))

    def num(v):
        if isinstance(v, (Ptr, Flag)) or not isinstance(v, (int, float)):
            raise AcisError("The ACIS record %s does not have the expected layout." % name)
        return float(v)

    def whole(v):
        x = num(v)
        if x != int(x) or not -2 ** 31 <= x < 2 ** 31:
            raise AcisError("The ACIS record %s does not have the expected layout." % name)
        return b"\x04" + struct.pack("<i", int(x))

    out += ptr(take())
    if extras:
        out += whole(take())
        if name not in NO_OWNER:
            out += ptr(take())
    for f in sch:
        kind = f if isinstance(f, str) else f[0]
        opt = kind.startswith("?")
        kind = kind.lstrip("?")
        if kind == "GEN":
            g = SubConv(toks[j:], False, subs, version, state)
            while isinstance(g.peek(), Ptr):
                g.out += b"\x0c" + struct.pack("<i", int(g.take()))
            g.enum(SPLIT_NAMES)
            g.enum(MERGE_NAMES)
            g.enum(TRANS_NAMES)
            g.enum(COPY_NAMES)
            g.text()
            val = f[1]
            if val is None:
                raise AcisError("The ACIS record %s holds data this converter does not know." % name)
            if val == "P":
                v = g.take()
                if not isinstance(v, Ptr):
                    raise AcisError("The ACIS record %s does not have the expected layout." % name)
                g.out += b"\x0c" + struct.pack("<i", int(v))
            else:
                {"I": g.int, "T": g.text, "Q": g.int64, "D": g.real, "S": g.pos, "V": g.vec}[val]()
            out += g.out
            j += g.i
            break
        if kind == "EYE":
            while j < len(toks):
                key = take()
                if not isinstance(key, Text):
                    raise AcisError("The ACIS record %s does not have the expected layout." % name)
                out += _sab_str(key)
                if str(key) == "end_fields":
                    continue
                v = take()
                out += (b"\x06" + struct.pack("<d", num(v))) if str(key).strip() in REAL_FIELDS else whole(v)
            break
        if kind in ("*", "I*", "I3R", "I*3"):
            rest = toks[j:]
            nums = [k for k, v in enumerate(rest) if isinstance(v, (int, float)) and not isinstance(v, (Ptr, Flag, bool))]
            reals = set(nums[3:]) if kind == "I3R" else (set(nums[-3:]) if kind == "I*3" else set())
            for k, v in enumerate(rest):
                if isinstance(v, Ptr):
                    out += ptr(v)
                elif isinstance(v, Text):
                    out += _sab_str(v)
                elif isinstance(v, bool) or isinstance(v, Flag):
                    raise AcisError("The ACIS record %s holds data this converter does not know." % name)
                elif k in reals:
                    out += b"\x06" + struct.pack("<d", float(v))
                elif isinstance(v, int) and not -2 ** 31 <= v < 2 ** 31:
                    if not -2 ** 63 <= v < 2 ** 63:
                        raise AcisError("The ACIS record %s does not have the expected layout." % name)
                    out += b"\x17" + struct.pack("<q", v)
                elif isinstance(v, int) or kind == "I*":
                    out += whole(v)
                elif isinstance(v, float):
                    out += b"\x06" + struct.pack("<d", v)
                else:
                    raise AcisError("The ACIS record %s holds data this converter does not know." % name)
            j = len(toks)
            break
        nxt = toks[j] if j < len(toks) else None
        if opt:
            if kind == "B" and not (isinstance(nxt, str) and nxt in f[1:]):
                continue
            if kind in ("D", "I") and (nxt is None or isinstance(nxt, (Ptr, Flag, str))):
                continue
        if kind == "P":
            out += ptr(take())
        elif kind == "D":
            out += b"\x06" + struct.pack("<d", num(take()))
        elif kind == "I":
            out += whole(take())
        elif kind in ("S", "V"):
            out += (b"\x13" if kind == "S" else b"\x14") + struct.pack("<3d", num(take()), num(take()), num(take()))
        elif kind == "T":
            v = take()
            if not isinstance(v, Text):
                raise AcisError("The ACIS record %s does not have the expected layout." % name)
            out += _sab_str(v)
        elif kind == "B":
            v = take()
            if isinstance(v, int) and not isinstance(v, Ptr) and v in (0, 1):
                v = f[1 + int(v)]
            if v == f[1]:
                out += b"\x0b"
            elif v == f[2]:
                out += b"\x0a"
            else:
                raise AcisError("The ACIS record %s has the unknown word %r." % (name, v))
        elif kind == "N":
            v = take()
            if v == "I":
                out += b"\x0b"
            elif v == "F":
                out += b"\x0a" + b"\x06" + struct.pack("<d", num(take()))
            else:
                raise AcisError("The ACIS record %s has a damaged interval." % name)
    if j != len(toks):
        raise AcisError("The ACIS record %s has more data than this converter knows." % name)
    return bytes(out)


FIT_REL = 1e-5
FIT_SPANS = 256
FIT_NODES = 4400


def _lag_d(ss, PP, x):
    n = len(ss)
    out = np.zeros(3)
    for i in range(n):
        tot = 0.0
        for j in range(n):
            if j == i:
                continue
            prod = 1.0 / (ss[i] - ss[j])
            for k in range(n):
                if k != i and k != j:
                    prod *= (x - ss[k]) / (ss[i] - ss[k])
            tot += prod
        out = out + tot * PP[i]
    return out


def _node_d(s, P):
    n = len(s)
    D = np.zeros((n, 3))
    if n == 2:
        D[0] = D[1] = (P[1] - P[0]) / (s[1] - s[0])
        return D
    w = 5 if n >= 5 else 3
    for k in range(n):
        a = min(max(k - w // 2, 0), n - w)
        D[k] = _lag_d(s[a:a + w], P[a:a + w], s[k])
    return D


def _hermite_ctrl(s, P, D):
    out = [P[0]]
    for k in range(len(s) - 1):
        h = s[k + 1] - s[k]
        out += [P[k] + D[k] * h / 3.0, P[k + 1] - D[k + 1] * h / 3.0, P[k + 1]]
    return np.array(out)


def _bs_curve_fit(s, P):
    s = np.asarray(s, dtype=float)
    P = np.asarray(P, dtype=float)
    return {"knots": [(float(t), 3) for t in s], "ctrl": _hermite_ctrl(s, P, _node_d(s, P))}


def fit_curve_fn(f, t0, t1, tol, deadline=None):
    cache = {}

    def F(t):
        got = cache.get(t)
        if got is None:
            got = np.asarray(f(t), dtype=float)
            if got.shape != (3,) or not np.all(np.isfinite(got)):
                raise AcisError("A curve could not be evaluated for its spline approximation.")
            cache[t] = got
        return got

    n = 4
    while True:
        s = [t0 + (t1 - t0) * k / n for k in range(n + 1)]
        P = np.array([F(t) for t in s])
        fit = _bs_curve_fit(s, P)
        C = fit["ctrl"]
        err = 0.0
        for k in range(n):
            tm = 0.5 * (s[k] + s[k + 1])
            b = (C[3 * k] + 3 * C[3 * k + 1] + 3 * C[3 * k + 2] + C[3 * k + 3]) / 8.0
            err = max(err, float(np.linalg.norm(b - F(tm))))
        if err <= tol or n >= FIT_SPANS * 4 or (deadline is not None and time.monotonic() > deadline):
            fit["err"] = err
            return fit
        n *= 2


def fit_curve_pts(P):
    P = np.asarray(P, dtype=float)
    keep = [0]
    for k in range(1, len(P)):
        if float(np.linalg.norm(P[k] - P[keep[-1]])) > 1e-12 * (1.0 + float(np.abs(P).max())):
            keep.append(k)
    P = P[keep]
    if len(P) < 2:
        raise AcisError("A curve is too short for a spline approximation.")
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    fit = _bs_curve_fit(s, P)
    fit["err"] = 0.0
    return fit


def fit_surface_fn(f, u0, u1, v0, v1, tol, deadline=None):
    cache = {}

    def F(u, v):
        key = (u, v)
        got = cache.get(key)
        if got is None:
            got = np.asarray(f(u, v), dtype=float)
            if got.shape != (3,) or not np.all(np.isfinite(got)):
                raise AcisError("A surface could not be evaluated for its spline approximation.")
            cache[key] = got
        return got

    nu = nv = 4
    while True:
        us = [u0 + (u1 - u0) * k / nu for k in range(nu + 1)]
        vs = [v0 + (v1 - v0) * k / nv for k in range(nv + 1)]
        G = np.array([[F(a, b) for b in vs] for a in us])
        net = _hermite_net(us, vs, G)
        eu = ev = 0.0
        for i in range(nu):
            for j in range(nv + 1):
                b = _net_at(net, i, j, 0.5, 0.0)
                eu = max(eu, float(np.linalg.norm(b - F(0.5 * (us[i] + us[i + 1]), vs[j]))))
        for i in range(nu + 1):
            for j in range(nv):
                b = _net_at(net, i, j, 0.0, 0.5)
                ev = max(ev, float(np.linalg.norm(b - F(us[i], 0.5 * (vs[j] + vs[j + 1])))))
        ec = 0.0
        for i in range(nu):
            for j in range(nv):
                b = _net_at(net, i, j, 0.5, 0.5)
                ec = max(ec, float(np.linalg.norm(b - F(0.5 * (us[i] + us[i + 1]), 0.5 * (vs[j] + vs[j + 1])))))
        err = max(eu, ev, ec)
        late = deadline is not None and time.monotonic() > deadline
        need_u, need_v = eu > tol, ev > tol
        if ec > tol and not (need_u or need_v):
            need_u = need_v = True
        grow_u = need_u and nu < FIT_SPANS and (2 * nu + 1) * (nv + 1) <= FIT_NODES
        grow_v = need_v and nv < FIT_SPANS and (nu + 1) * (2 * nv + 1) <= FIT_NODES
        if err <= tol or late or not (grow_u or grow_v):
            return {"ku": [(float(t), 3) for t in us], "kv": [(float(t), 3) for t in vs], "net": net, "err": err}
        if grow_u:
            nu *= 2
        if grow_v:
            nv *= 2


def _hermite_net(us, vs, G):
    us = np.asarray(us, dtype=float)
    vs = np.asarray(vs, dtype=float)
    nu, nv = len(us), len(vs)
    Su = np.array([_node_d(us, G[:, j]) for j in range(nv)]).transpose(1, 0, 2)
    Sv = np.array([_node_d(vs, G[i, :]) for i in range(nu)])
    Suv = np.array([_node_d(vs, Su[i, :]) for i in range(nu)])
    net = np.zeros((3 * (nu - 1) + 1, 3 * (nv - 1) + 1, 3))
    for i in range(nu):
        for a in (-1, 0, 1):
            ii = 3 * i + a
            if ii < 0 or ii >= net.shape[0]:
                continue
            hu = (us[i + a] - us[i]) if a else 0.0
            for j in range(nv):
                for b in (-1, 0, 1):
                    jj = 3 * j + b
                    if jj < 0 or jj >= net.shape[1]:
                        continue
                    hv = (vs[j + b] - vs[j]) if b else 0.0
                    net[ii, jj] = G[i, j] + Su[i, j] * hu / 3.0 + Sv[i, j] * hv / 3.0 + Suv[i, j] * hu * hv / 9.0
    return net


def _bern(w):
    return np.array([(1 - w) ** 3, 3 * w * (1 - w) ** 2, 3 * w * w * (1 - w), w ** 3])


def _net_at(net, i, j, a, b):
    if a == 0.0:
        rows = net[3 * i:3 * i + 1, 3 * j:3 * j + 4]
        return _bern(b) @ rows[0]
    if b == 0.0:
        cols = net[3 * i:3 * i + 4, 3 * j]
        return _bern(a) @ cols
    patch = net[3 * i:3 * i + 4, 3 * j:3 * j + 4]
    return np.einsum("i,j,ijk->k", _bern(a), _bern(b), patch)


def _ftxt(x):
    return _fmt(float(x))


def _bs3c_toks(fit, closed=False):
    C = fit["ctrl"]
    out = ["nubs", "3", "closed" if closed else "open", str(len(fit["knots"]))]
    for t, k in fit["knots"]:
        out += [_ftxt(t), str(k)]
    for p in C:
        out += [_ftxt(p[0]), _ftxt(p[1]), _ftxt(p[2])]
    return out


def _bs3s_toks(fit, cu="open", cv="open"):
    net = fit["net"]
    out = ["nubs", "3", "3", cu, cv, "none", "none", str(len(fit["ku"])), str(len(fit["kv"]))]
    for t, k in fit["ku"]:
        out += [_ftxt(t), str(k)]
    for t, k in fit["kv"]:
        out += [_ftxt(t), str(k)]
    for j in range(net.shape[1]):
        for i in range(net.shape[0]):
            p = net[i, j]
            out += [_ftxt(p[0]), _ftxt(p[1]), _ftxt(p[2])]
    return out


def _bs_orig_toks(bs, surface):
    rat = bool(bs.get("rational"))
    out = ["nurbs" if rat else "nubs"]
    if surface:
        out += [str(bs["du"]), str(bs["dv"]), bs["cu"], bs["cv"], str(bs.get("su", "none")), str(bs.get("sv", "none")), str(len(bs["ku"])), str(len(bs["kv"]))]
        for t, k in list(bs["ku"]) + list(bs["kv"]):
            out += [_ftxt(t), str(int(k))]
    else:
        out += [str(bs["deg"]), bs["closure"], str(len(bs["ks"]))]
        for t, k in bs["ks"]:
            out += [_ftxt(t), str(int(k))]
    for p in bs["pts"]:
        out += [_ftxt(p[0]), _ftxt(p[1]), _ftxt(p[2])] + ([_ftxt(p[3])] if rat else [])
    return out


def _sub_toks(surface, bs_toks, fit, sv=None, rng=None):
    if surface:
        head = ["exact_spl_sur", str(sv)] if sv is not None else ["exactsur"]
        tail = ["0"] * 6 + (["F"] if sv is not None else [])
        return head + ["full"] + bs_toks + [_ftxt(fit)] + tail
    head = ["exact_int_cur", str(sv)] if sv is not None else ["exactcur"]
    mid = ["null_surface", "null_surface", "nullbs", "nullbs", "I", "I", "0", "0", "0"] + (["0"] if sv is not None else [])
    if rng is None:
        return head + ["full"] + bs_toks + [_ftxt(fit)] + mid
    end = ["F", _ftxt(rng[0]), "F", _ftxt(rng[1])] + (["UNEXTENDED", "UNEXTENDED"] if sv is not None else [])
    return head + ["full"] + bs_toks + [_ftxt(fit)] + mid + end


def _typed(words):
    out = []
    for w in words:
        if w == "{":
            out.append(OPEN)
        elif w == "}":
            out.append(CLOSE)
        else:
            v = _num(w)
            out.append(w if v is None else v)
    return out


FIT_KINDS = ("rotsur", "sweepsur", "offsur", "sumsur", "skinsur", "rbblnsur", "helixsur")


def _same_sub(m, items):
    idx = m.cache.get("subidx")
    if idx is None:
        idx = {}
        for ri, (name, toks) in enumerate(m.records):
            if not name.startswith(("spline", "intcurve")):
                continue
            try:
                k = toks.index(OPEN)
                c = Cur(toks, m, k)
                inner = c.sub()
                idx.setdefault(tuple(inner), ri)
            except (ValueError, AcisError, IndexError, TypeError):
                continue
        m.cache["subidx"] = idx
    try:
        return idx.get(tuple(items))
    except TypeError:
        return None


def _fit_record(m, ri, surface, deadline=None):
    size = model_size(m)
    tol = max(size * FIT_REL, 1e-10)
    if surface:
        s = read_surface(m, ri)
        if not isinstance(s, Proc) or s.kind not in FIT_KINDS:
            return None
        T = Tess(m, size * 0.002, math.radians(10.0), deadline)
        for b in bodies(m):
            for fi in b.faces:
                try:
                    if read_face(m, fi)["surface"] == ri:
                        FaceTess(T, fi).run()
                except Exception:
                    continue
        if not s.ready:
            return None
        fit = fit_surface_fn(s.f, s.u0, s.u1, s.v0, s.v1, tol, deadline)
        cu = "closed" if s.pu else "open"
        cv = "closed" if s.pv else "open"
        return _bs3s_toks(fit, cu, cv), fit["err"], None
    cur = read_curve(m, ri)
    if not isinstance(cur, Proc1) or cur.lo is None or cur.hi is None or not cur.hi > cur.lo:
        return None
    fit = fit_curve_fn(cur.eval, cur.lo, cur.hi, tol, deadline)
    return _bs3c_toks(fit), fit["err"], (cur.lo, cur.hi)


class _Norm:
    def __init__(self, m):
        self.m = m
        self.recs = []
        self.map = {}

    def ref(self, key):
        k = self.map.get(key)
        if k is None:
            k = len(self.recs)
            self.map[key] = k
            self.recs.append(None)
        return k

    def put(self, key, name, toks):
        self.recs[self.ref(key)] = (name, toks)


def _ptrs_from(c):
    out = []
    while c.more() and isinstance(c.peek(), Ptr):
        out.append(int(c.take()))
    return out


def _skip_ints(c):
    while c.more() and c.is_num() and not isinstance(c.peek(), float):
        c.take()


def _flag_word(c, words, default=0):
    if c.more() and c.is_flag(True):
        return words[c.flag()]
    return words[default]


def _vtxt(v):
    return [_ftxt(x) for x in v]


def normalize(data, deadline=None):
    m = parse(data)
    now = time.monotonic()
    if deadline is None:
        deadline = now + BUDGET
    half = now + max(0.0, deadline - now) * 0.5
    size = model_size(m)
    tol = max(size * FIT_REL, 1e-10)
    N = _Norm(m)
    nb = 0
    for b in bodies(m):
        nb += 1
        T = Tess(m, size * 0.002, math.radians(10.0), half)
        groups = {}
        for fi in b.faces:
            try:
                groups[fi] = [t for t in FaceTess(T, fi).run() if t[0] != t[1] and t[1] != t[2] and t[0] != t[2]]
            except Exception:
                continue
        keys = list(groups)
        gl = [groups[k] for k in keys]
        orient_faces(gl)
        pts = np.array(T.pool.pts, dtype=float).reshape(-1, 3)
        vol = 0.0
        for g in gl:
            for t in g:
                vol += float(np.dot(pts[t[0]], np.cross(pts[t[1]], pts[t[2]])))
        groups = dict(zip(keys, gl))
        T.deadline = deadline
        _norm_body(N, m, b, T, groups, vol < 0, tol, T.deadline)
    h = m.header
    lines = ["700 0 %d 0 " % nb]
    prod = str(h.get("product") or "formCAD")
    lines.append("%d %s %d %s %d %s " % (len(prod.encode("utf-8")), prod, 11, "ACIS 7.0 NT", len(str(h.get("date", "")).encode("utf-8")), h.get("date", "")))
    lines.append("%s %s %s " % (_fmt(float(h.get("units", 1.0))), _fmt(float(h.get("resabs", 1e-6))), _fmt(float(h.get("resnor", 1e-10)))))
    _norm_links(N)
    for rec in N.recs:
        if rec is None:
            raise AcisError("The ACIS data could not be rewritten.")
        name, toks = rec
        out = []
        for t in toks:
            if isinstance(t, tuple):
                k = N.map.get(t)
                out.append("$%d" % (k if k is not None and N.recs[k] is not None else -1))
            else:
                out.append(t)
        pre = ["$-1", "-1"] if name == "transform" else ["$-1", "-1", "$-1"]
        lines.append(name + " " + " ".join(pre + out) + " #")
    lines.append("End-of-ACIS-data")
    return lines


def _norm_links(N):
    live = lambda t: isinstance(t, tuple) and N.map.get(t) is not None and N.recs[N.map[t]] is not None
    users = {}
    for key, k in N.map.items():
        rec = N.recs[k]
        if rec is not None and rec[0] == "coedge" and live(rec[1][3]):
            users.setdefault(rec[1][3], []).append(key)
    for key, k in N.map.items():
        rec = N.recs[k]
        if rec is None:
            continue
        if rec[0] == "coedge":
            ring = users.get(rec[1][3], [])
            if len(ring) > 1:
                rec[1][2] = ring[(ring.index(key) + 1) % len(ring)]
            else:
                rec[1][2] = ("r", -1)
        elif rec[0] == "edge" and rec[1] and not live(rec[1][4]):
            ring = users.get(key, [])
            rec[1][4] = ring[0] if ring else ("r", -1)


def _norm_body(N, m, b, T, groups, flip, tol, deadline):
    bi = b.index
    c = m.cur(bi)
    _skip_ints(c)
    lp = _ptrs_from(c)
    lump = lp[0] if lp else -1
    wire = lp[1] if len(lp) > 1 else -1
    tr = b.tr_index
    N.put(("r", bi), "body", [("r", lump), ("r", wire), ("r", tr)])
    if tr >= 0:
        a, t, s = b.transform
        cc = m.cur(tr)
        for _ in range(13):
            cc.num()
        fl = []
        for words in (("no_rotate", "rotate"), ("no_reflect", "reflect"), ("no_shear", "shear")):
            v = cc.take() if cc.more() else 0
            if isinstance(v, str) and v in words:
                fl.append(v)
            else:
                fl.append(words[1] if (isinstance(v, (int, Flag)) and int(v) == 1) else words[0])
        N.put(("r", tr), "transform", _vtxt(a.reshape(-1)) + _vtxt(t) + [_ftxt(s)] + fl)
    seen = set()
    li = lump
    while li >= 0 and li not in seen and m.kind(li).endswith("lump"):
        seen.add(li)
        cl = m.cur(li)
        p = _ptrs_from(cl)
        nxt, shell = (p + [-1, -1])[:2]
        N.put(("r", li), "lump", [("r", nxt), ("r", shell), ("r", bi)])
        si = shell
        while si >= 0 and si not in seen and m.kind(si).endswith("shell"):
            seen.add(si)
            cs = m.cur(si)
            p = _ptrs_from(cs)
            snext = p[0] if p else -1
            swire = p[3] if len(p) >= 5 else -1
            faces = []
            _shell_faces(m, si, faces, set())
            keep = []
            for fi in faces:
                try:
                    sk = _norm_surface(N, m, fi, _ptrs_from(m.cur(fi))[4], T, tol, deadline)
                except (AcisError, IndexError, ValueError, TypeError, ArithmeticError, np.linalg.LinAlgError):
                    sk = None
                if sk is not None:
                    keep.append((fi, sk))
            N.put(("r", si), "shell", [("r", snext), ("r", -1), ("r", keep[0][0] if keep else -1), ("r", swire), ("r", li)])
            for k, (fi, sk) in enumerate(keep):
                _norm_face(N, m, fi, keep[k + 1][0] if k + 1 < len(keep) else -1, si, sk, T, groups, flip, tol)
            if swire >= 0:
                _norm_wire(N, m, swire, si, T, tol)
            si = snext
        li = nxt
    if wire >= 0:
        _norm_wire(N, m, wire, bi, T, tol)


def _norm_wire(N, m, wi, owner, T, tol):
    seen = set()
    while wi >= 0 and wi not in seen and m.kind(wi).endswith("wire"):
        seen.add(wi)
        c = m.cur(wi)
        p = _ptrs_from(c)
        nxt = p[0] if p else -1
        co = p[1] if len(p) > 1 else -1
        N.put(("r", wi), "wire", [("r", nxt), ("r", co), ("r", owner), ("r", -1), "out"])
        stack = [co]
        done = set()
        while stack:
            ci = stack.pop()
            if ci < 0 or ci in done or not m.kind(ci).endswith("coedge"):
                continue
            done.add(ci)
            cc = m.cur(ci)
            q = _ptrs_from(cc)
            if len(q) < 4:
                continue
            sense = _flag_word(cc, SENSE)
            N.put(("r", ci), "coedge", [("r", q[0]), ("r", q[1]), ("r", q[2]), ("r", q[3]), sense, ("r", wi), ("r", -1)])
            stack += [q[0], q[1], q[2]]
            _norm_edge(N, m, q[3], T, tol)
        wi = nxt


def _norm_face(N, m, fi, nxt, shell, skey, T, groups, flip, tol):
    c = m.cur(fi)
    p = _ptrs_from(c)
    loop = p[1]
    sense = c.flag() if c.more() and c.is_flag(True) else 0
    double = c.flag() if c.more() and c.is_flag(True) else 0
    cont = c.flag() if double and c.more() and c.is_flag(True) else 0
    if isinstance(skey, tuple) and skey[0] == "fit":
        sense = _fit_sense(T, fi, groups.get(fi), flip)
    toks = [("r", nxt), ("r", loop), ("r", shell), ("r", -1), skey, SENSE[sense], "double" if double else "single"]
    if double:
        toks.append("in" if cont else "out")
    N.put(("r", fi), "face", toks)
    seen = set()
    li = loop
    while li >= 0 and li not in seen and m.kind(li).endswith("loop"):
        seen.add(li)
        cl = m.cur(li)
        q = _ptrs_from(cl)
        lnext = q[0] if q else -1
        first = q[1] if len(q) > 1 else -1
        N.put(("r", li), "loop", [("r", lnext), ("r", first), ("r", fi)])
        ci = first
        cseen = set()
        while ci >= 0 and ci not in cseen and m.kind(ci).endswith("coedge"):
            cseen.add(ci)
            cc = m.cur(ci)
            r = _ptrs_from(cc)
            if len(r) < 4:
                break
            cs = _flag_word(cc, SENSE)
            N.put(("r", ci), "coedge", [("r", r[0]), ("r", r[1]), ("r", r[2]), ("r", r[3]), cs, ("r", li), ("r", -1)])
            _norm_edge(N, m, r[3], T, tol)
            ci = r[0]
        li = lnext


def _fit_sense(T, fi, tris, flip):
    s = T.face_surf.get(fi)
    if s is None or not tris:
        return 0
    pts = T.pool.pts
    tot = 0.0
    for t in tris[:: max(1, len(tris) // 12)][:12]:
        a, b, cc = (np.asarray(pts[k], dtype=float) for k in t)
        n = np.cross(b - a, cc - a)
        try:
            u, v = s.inv((a + b + cc) / 3.0)
            su, sv = s.deriv(u, v)
        except Exception:
            continue
        tot += float(np.dot(np.cross(su, sv), n))
    if flip:
        tot = -tot
    return 0 if tot >= 0 else 1


def _norm_surface(N, m, fi, si, T, tol, deadline):
    name = m.kind(si)
    base = name.split("-")[0]
    key = ("r", si)
    if base in ("plane", "cone", "sphere", "torus") and name.endswith("surface"):
        if key in N.map and N.recs[N.map[key]] is not None:
            return key
        c = m.cur(si)
        if base == "plane":
            root, n = c.vec(), c.vec()
            ud = c.vec() if c.is_num() else perp(unit(n))
            rv = _flag_word(c, VSENSE)
            toks = _vtxt(root) + _vtxt(n) + _vtxt(ud) + [rv, "I", "I", "I", "I"]
        elif base == "cone":
            cen, n, maj, ratio = c.vec(), c.vec(), c.vec(), c.num()
            if c.is_flag():
                c.interval()
            sine, cosine = c.num(), c.num()
            rest = []
            while c.more() and len(rest) < 2 and (c.is_num() or c.is_flag(True)):
                rest.append(c.take())
            us = float(np.linalg.norm(maj))
            sense = "forward"
            if rest and isinstance(rest[0], (int, float)) and not isinstance(rest[0], Flag) and not (len(rest) == 1 and m.version < 400 and rest[0] in (0, 1)):
                us = float(rest[0]) or us
                rest = rest[1:]
            if rest:
                v = rest[0]
                sense = v if isinstance(v, str) and v in SENSE else SENSE[1 if (isinstance(v, (int, float)) and int(v) == 1) else 0]
            toks = _vtxt(cen) + _vtxt(n) + _vtxt(maj) + [_ftxt(ratio), "I", "I", _ftxt(sine), _ftxt(cosine), _ftxt(us), sense, "I", "I", "I", "I"]
        elif base == "sphere":
            cen, r = c.vec(), c.num()
            o = c.vec() if c.is_num() else np.array([1.0, 0.0, 0.0])
            pole = c.vec() if c.is_num() else np.array([0.0, 0.0, 1.0])
            rv = _flag_word(c, VSENSE)
            toks = _vtxt(cen) + [_ftxt(r)] + _vtxt(o) + _vtxt(pole) + [rv, "I", "I", "I", "I"]
        else:
            cen, n, R, r = c.vec(), c.vec(), c.num(), c.num()
            o = c.vec() if c.is_num() else perp(unit(n))
            rv = _flag_word(c, VSENSE)
            toks = _vtxt(cen) + _vtxt(n) + [_ftxt(R), _ftxt(r)] + _vtxt(o) + [rv, "I", "I", "I", "I"]
        N.put(key, base + "-surface", toks)
        return key
    s = T.face_surf.get(fi)
    sref = read_surface(m, si) if base == "spline" else None
    if isinstance(sref, tuple) and (s is None or (isinstance(s, Spline) and not isinstance(s, Proc))):
        if key in N.map and N.recs[N.map[key]] is not None:
            return key
        bs, rev = sref
        sub = ["{"] + _sub_toks(True, _bs_orig_toks(bs, True), 0.0) + ["}"]
        N.put(key, "spline-surface", [SENSE[1 if rev else 0]] + sub + ["I", "I", "I", "I"])
        return key
    if not isinstance(s, Proc) or not s.ready:
        return None
    fit = fit_surface_fn(s.f, s.u0, s.u1, s.v0, s.v1, tol, deadline)
    sub = ["{"] + _sub_toks(True, _bs3s_toks(fit, "closed" if s.pu else "open", "closed" if s.pv else "open"), max(fit["err"], 1e-10)) + ["}"]
    fkey = ("fit", fi)
    N.put(fkey, "spline-surface", ["forward"] + sub + ["I", "I", "I", "I"])
    return fkey


def _vparam(cur, p):
    if isinstance(cur, BsCurve):
        t = cur.param(p)
        return -t if cur.reverse else t
    return cur.param(p)


def _norm_edge(N, m, ei, T, tol):
    key = ("r", ei)
    if key in N.map and N.recs[N.map[key]] is not None:
        return
    c = m.cur(ei)
    v0 = c.ptr()
    t0 = c.num() if c.is_num() else None
    v1 = c.ptr()
    t1 = c.num() if c.is_num() else None
    co = c.ptr()
    ci = c.ptr()
    sense = c.flag() if c.more() and c.is_flag(True) else 0
    N.put(key, "edge", [])
    P0, P1 = read_vertex(m, v0), read_vertex(m, v1)
    for vi, p in ((v0, P0), (v1, P1)):
        vk = ("r", vi)
        if vk not in N.map or N.recs[N.map[vk]] is None:
            N.put(vk, "vertex", [key, ("pt", vi)])
            N.put(("pt", vi), "point", _vtxt(p))
    name = m.kind(ci) if ci >= 0 else ""
    base = name.split("-")[0]
    cur = None
    try:
        cur = read_curve(m, ci) if ci >= 0 else None
    except Exception:
        cur = None
    ckey = ("r", ci)
    if base == "straight" and isinstance(cur, Straight):
        if ckey not in N.map:
            N.put(ckey, "straight-curve", _vtxt(cur.root) + _vtxt(cur.d) + ["I", "I"])
    elif base == "ellipse" and isinstance(cur, Ellipse):
        if ckey not in N.map:
            cc = m.cur(ci)
            cen, n, maj, ratio = cc.vec(), cc.vec(), cc.vec(), cc.num()
            N.put(ckey, "ellipse-curve", _vtxt(cen) + _vtxt(n) + _vtxt(maj) + [_ftxt(ratio), "I", "I"])
    elif base == "intcurve" and isinstance(cur, BsCurve):
        if ckey not in N.map:
            sub = ["{"] + _sub_toks(False, _bs_orig_toks(cur.bs, False), 0.0) + ["}"]
            N.put(ckey, "intcurve-curve", [SENSE[1 if cur.reverse else 0]] + sub + ["I", "I"])
    elif ci >= 0 and P0 is not None:
        same = v0 == v1
        pts = [P0]
        if cur is not None:
            saved = T.tol
            T.tol = tol
            try:
                pts += list(T.sample(cur, P0, P1, same, -1 if sense else 1))
            except Exception:
                pts = [P0]
            finally:
                T.tol = saved
        pts.append(P1)
        if len(pts) == 2 and not same:
            d = P1 - P0
            ckey = ("line", ei)
            N.put(ckey, "straight-curve", _vtxt(P0) + _vtxt(d) + ["I", "I"])
            N.put(key, "edge", [("r", v0), "0", ("r", v1), "1", ("r", co), ckey, "forward", "@7 unknown"])
            return
        if len(pts) < 3:
            N.put(key, "edge", [("r", v0), "0", ("r", v1), "0", ("r", co), ("r", -1), "forward", "@7 unknown"])
            return
        fit = fit_curve_pts(pts)
        ckey = ("fitc", ei)
        sub = ["{"] + _sub_toks(False, _bs3c_toks(fit, same), max(tol, 1e-10)) + ["}"]
        N.put(ckey, "intcurve-curve", ["forward"] + sub + ["I", "I"])
        L = fit["knots"][-1][0]
        N.put(key, "edge", [("r", v0), "0", ("r", v1), _ftxt(L), ("r", co), ckey, "forward", "@7 unknown"])
        return
    else:
        ckey = ("r", -1)
    if t0 is None or t1 is None:
        t0, t1 = _edge_params(cur, P0, P1, v0 == v1, sense)
    N.put(key, "edge", [("r", v0), _ftxt(t0), ("r", v1), _ftxt(t1), ("r", co), ckey, SENSE[sense], "@7 unknown"])


def _edge_params(cur, P0, P1, same, sense):
    if cur is None:
        return 0.0, 1.0
    a = _vparam(cur, P0)
    b = _vparam(cur, P1)
    if sense:
        a, b = -a, -b
    per = TWO_PI if isinstance(cur, Ellipse) else (cur.period if isinstance(cur, BsCurve) and cur.closed else None)
    if per:
        if same:
            b = a + per
        else:
            while b <= a + 1e-12:
                b += per
    return a, b


def raw_data(raw):
    acis = (raw or {}).get("acis") or {}
    if acis.get("sab"):
        try:
            return base64.b64decode(acis["sab"])
        except (ValueError, TypeError):
            return None
    if acis.get("sat"):
        return acis["sat"]
    return None


class Layout:
    def __init__(self):
        self.binary = False
        self.version = 0
        self.extras = False
        self.count = None
        self.nrec = 0
        self.insert_at = 0
        self.seq = False
        self.bodies = []
        self.spans = {}
        self.styles = {}
        self.transforms = {}
        self.local_key = ""


_layouts = OrderedDict()
_SAT_TOK = re.compile(r"@(\d+) |(?<=\s)#(?=\s|$)")
_WORD = re.compile(r"\S+")


def layout(data, digest=None):
    if digest is None:
        raw = data if isinstance(data, (bytes, bytearray)) else str(data).encode("utf-8", "replace")
        digest = hashlib.sha1(raw).hexdigest()
    got = _layouts.get(digest)
    if got is None:
        got = _sab_layout(bytes(data)) if is_sab(data) else _sat_layout(data if isinstance(data, str) else bytes(data).decode("latin-1"))
        _lru(_layouts, digest, got, 64)
    return got


def _sat_head(text):
    words = []
    for w in _WORD.finditer(text, 0):
        words.append(w)
        if len(words) == 4:
            break
    if len(words) < 4:
        raise AcisError("The SAT header is damaged.")
    head = [int(w.group()) for w in words[:4]]
    pos = words[3].end()
    count = (words[1].start(), words[1].end(), head[1])
    nxt = _WORD.search(text, pos)
    if nxt is None or _num(nxt.group().lstrip("@")) is None:
        return head, count, pos
    i = pos
    for _ in range(3):
        w = _WORD.search(text, i)
        k = int(w.group().lstrip("@"))
        i = w.end() + 1 + k
    for _ in range(3):
        w = _WORD.search(text, i)
        float(w.group())
        i = w.end()
    w = _WORD.search(text, i)
    if w is not None and w.group() in ("T", "F"):
        s = _WORD.search(text, w.end())
        if s is not None and s.group().startswith("@") and s.group()[1:].isdigit():
            i = s.end() + 1 + int(s.group()[1:])
    return head, count, i


def _sat_layout(text):
    lay = Layout()
    head, count, pos = _sat_head(text)
    lay.version = head[0]
    lay.count = count
    lay.bodies = []
    ends = []
    skip = -1
    for mt in _SAT_TOK.finditer(text, pos):
        if mt.start() < skip:
            continue
        if mt.group(1) is not None:
            skip = mt.end() + int(mt.group(1))
            continue
        ends.append(mt.end())
    starts = [pos] + ends
    trs = {}
    blank = []
    k = 0
    lay.insert_at = len(text)
    for k in range(len(starts)):
        s = starts[k]
        w = _WORD.search(text, s)
        if w is None:
            lay.insert_at = len(text)
            break
        first = w
        name = w.group()
        if name.startswith("-") and name[1:].isdigit():
            lay.seq = True
            w = _WORD.search(text, w.end())
            name = w.group() if w is not None else ""
        if k >= len(ends) or name.startswith(("End-of-", "Begin-of-")):
            lay.insert_at = first.start()
            break
        if name == "body":
            toks = list(_WORD.finditer(text, w.end(), ends[k] - 1))
            ex = len(toks) > 2 and not toks[1].group().startswith("$") and _num(toks[1].group()) is not None
            lay.extras = ex
            ptrs = [t for t in toks[1:] if t.group().startswith("$")]
            j = 3 if ex else 2
            if j < len(ptrs):
                tk = ptrs[j]
                lay.bodies.append((k, (tk.start(), tk.end()), int(tk.group()[1:])))
            else:
                lay.bodies.append((k, None, -1))
        elif name == "transform":
            toks = [t.group() for t in _WORD.finditer(text, w.end(), ends[k] - 1)]
            ex = len(toks) > 1 and not toks[1].startswith("$") and lay.version >= 700
            j = 2 if ex else 1
            nums = [float(x) for x in toks[j:j + 13]]
            if len(nums) == 13:
                a = np.array(nums[:9], dtype=float).reshape(3, 3)
                trs[k] = (a, np.array(nums[9:12], dtype=float), nums[12])
                lay.spans[k] = (first.start(), ends[k])
                lay.styles[k] = (toks[:j], toks[j + 13:], first.group() if lay.seq else None)
                blank.append((first.start(), ends[k]))
    else:
        k = len(starts)
    lay.nrec = k
    lay.transforms = trs
    parts = []
    last = 0
    for s, e in blank:
        parts.append(text[last:s])
        parts.append("transform#")
        last = e
    parts.append(text[last:])
    lay.local_key = hashlib.sha1("".join(parts).encode("utf-8", "replace")).hexdigest()
    return lay


def _sab_tag(b, i, wide=False):
    t = b[i]
    i += 1
    if t in (0x07, 0x0D, 0x0E):
        k = b[i]
        return t, b[i + 1:i + 1 + k].decode("utf-8", "replace"), i + 1 + k
    if t == 0x08:
        k = struct.unpack_from("<H", b, i)[0]
        return t, b[i + 2:i + 2 + k].decode("utf-8", "replace"), i + 2 + k
    if t in (0x09, 0x12):
        k = struct.unpack_from("<I", b, i)[0]
        return t, b[i + 4:i + 4 + k].decode("utf-8", "replace"), i + 4 + k
    if t == 0x04:
        if wide:
            return t, struct.unpack_from("<q", b, i)[0], i + 8
        return t, struct.unpack_from("<i", b, i)[0], i + 4
    if t in (0x0C, 0x15):
        return t, struct.unpack_from("<i", b, i)[0], i + 4
    if t == 0x17:
        return t, struct.unpack_from("<q", b, i)[0], i + 8
    if t == 0x02:
        return t, b[i], i + 1
    if t == 0x03:
        return t, struct.unpack_from("<h", b, i)[0], i + 2
    if t == 0x05:
        return t, struct.unpack_from("<f", b, i)[0], i + 4
    if t == 0x06:
        return t, struct.unpack_from("<d", b, i)[0], i + 8
    if t in (0x13, 0x14):
        return t, struct.unpack_from("<3d", b, i), i + 24
    if t == 0x16:
        return t, struct.unpack_from("<2d", b, i), i + 16
    if t in (0x0A, 0x0B, 0x0F, 0x10, 0x11):
        return t, None, i
    raise AcisError("Unknown ACIS binary tag 0x%02X at byte %d." % (t, i - 1))


def _sab_layout(b):
    lay = Layout()
    lay.binary = True
    if b[:15] not in SAB_MAGIC:
        raise AcisError("The ACIS binary data has an unknown header.")
    wide = b[:15] == b"ASM BinaryFile8"
    lay.version = struct.unpack_from("<i", b, 15)[0]
    lay.count = (19, 23, struct.unpack_from("<i", b, 19)[0])
    i = 31
    for _ in range(6):
        _, _, i = _sab_tag(b, i, wide)
    n = len(b)
    k = 0
    trs = {}
    blank = []
    lay.insert_at = n
    while i < n:
        s = i
        parts = []
        t, v, i = _sab_tag(b, i, wide)
        while t == 0x0E:
            parts.append(v)
            t, v, i = _sab_tag(b, i, wide)
        if t != 0x0D:
            raise AcisError("An ACIS binary record has no name.")
        parts.append(v)
        name = "-".join(parts)
        if _end_name(name) or name.startswith("Begin-of-"):
            lay.insert_at = s
            break
        body = name in ("body", "transform")
        rec = []
        while True:
            p = i
            t, v, i = _sab_tag(b, i, wide)
            if t == 0x11:
                break
            if body:
                rec.append((t, v, p))
        if name == "body":
            ex = len(rec) > 2 and rec[1][0] == 0x04
            lay.extras = ex
            j = 5 if ex else 3
            if j < len(rec) and rec[j][0] == 0x0C:
                lay.bodies.append((k, (rec[j][2], rec[j][2] + 5), rec[j][1]))
            else:
                lay.bodies.append((k, None, -1))
        elif name == "transform":
            j = 2 if len(rec) > 1 and rec[1][0] == 0x04 else 1
            vec = [r for r in rec[j:j + 4] if r[0] in (0x13, 0x14)]
            if len(vec) == 4 and j + 4 < len(rec) and rec[j + 4][0] in (0x05, 0x06):
                a = np.array([vec[0][1], vec[1][1], vec[2][1]], dtype=float)
                trs[k] = (a, np.array(vec[3][1], dtype=float), float(rec[j + 4][1]))
                lay.spans[k] = (s, i)
                body_start = rec[0][2]
                lay.styles[k] = (b[body_start:rec[j][2]], b[rec[j + 5][2] if j + 5 < len(rec) else i - 1:i - 1], [r[0] for r in rec[j:j + 4]], b[s:body_start])
                blank.append((s, i))
        k += 1
    lay.nrec = k
    lay.transforms = trs
    h = hashlib.sha1()
    last = 0
    for s, e in blank:
        h.update(b[last:s])
        h.update(b"transform#")
        last = e
    h.update(b[last:])
    lay.local_key = h.hexdigest()
    return lay


def _compose_tr(tr, M, c):
    if tr is None:
        a, t, s = np.eye(3), np.zeros(3), 1.0
    else:
        a, t, s = tr
    det = float(np.linalg.det(M))
    k = abs(det) ** (1.0 / 3.0)
    if not k > 0 or not math.isfinite(k):
        raise AcisError("The transformation is degenerate.")
    R = M / k
    a2 = a @ R.T
    a2[np.abs(a2) < 1e-15] = 0.0
    return a2, M @ t + c, s * k


def _tr_flags(a):
    rot = not np.allclose(a, np.eye(3), atol=1e-14)
    refl = float(np.linalg.det(a)) < 0
    return rot, refl


def _num_text(x):
    x = float(x)
    if x == 0.0:
        return "0"
    return _fmt(x)


def _sat_tr_text(lay, k, tr):
    a, t, s = tr
    rot, refl = _tr_flags(a)
    nums = " ".join(_num_text(x) for x in list(a.reshape(-1)) + list(t) + [s])
    if k in lay.styles:
        head, tail, seq = lay.styles[k]
    else:
        head, tail, seq = (["$-1", "-1"] if lay.extras else ["$-1"]), None, None
        if lay.seq:
            seq = "-%d" % k
    shear = False
    ints = lay.version < 200
    if tail:
        ints = all(_num(x) is not None for x in tail[:3])
        if len(tail) >= 3:
            shear = tail[2] in ("shear", "1")
    if ints:
        flags = ["1" if rot else "0", "1" if refl else "0", "1" if shear else "0"]
    else:
        flags = ["rotate" if rot else "no_rotate", "reflect" if refl else "no_reflect", "shear" if shear else "no_shear"]
    n = len(tail) if tail else 3
    flags = flags[:min(n, 3)] + (list(tail[3:]) if tail else [])
    out = ("%s " % seq if seq else "") + "transform " + " ".join(head) + " " + nums
    if flags:
        out += " " + " ".join(flags)
    return out + " #"


def _sab_tr_bytes(lay, k, tr):
    a, t, s = tr
    rot, refl = _tr_flags(a)
    if k in lay.styles:
        head, tail, tags, name = lay.styles[k]
        shear = len(tail) >= 3 and tail[2] == 0x0A
        rest = tail[3:] if len(tail) >= 3 else b""
        n = min(len(tail), 3)
    else:
        name = b"\x0d\x09transform"
        head = b"\x0c" + struct.pack("<i", -1) + (b"\x04" + struct.pack("<i", -1) if lay.extras else b"")
        tags = [0x14, 0x14, 0x14, 0x14]
        shear = False
        rest = b""
        n = 3
    out = bytearray(name) + head
    for tag, row in zip(tags, [a[0], a[1], a[2], t]):
        out += bytes([tag]) + struct.pack("<3d", *(float(x) for x in row))
    out += b"\x06" + struct.pack("<d", float(s))
    out += bytes([0x0A if rot else 0x0B, 0x0A if refl else 0x0B, 0x0A if shear else 0x0B][:n])
    out += rest + b"\x11"
    return bytes(out)


def retransform(data, M, c):
    M = np.asarray(M, dtype=float).reshape(3, 3)
    c = np.asarray(c, dtype=float).reshape(3)
    if not np.all(np.isfinite(M)) or not np.all(np.isfinite(c)):
        raise AcisError("The transformation is not finite.")
    binary = is_sab(data)
    if not binary and not isinstance(data, str):
        data = bytes(data).decode("latin-1")
    try:
        lay = layout(data)
    except AcisError:
        raise
    except Exception as err:
        raise AcisError("The ACIS data is damaged: %s" % err)
    if not lay.bodies:
        raise AcisError("The ACIS data has no body to transform.")
    edits = []
    done = set()
    adds = []
    for bi, span, tk in lay.bodies:
        if tk >= 0 and tk in lay.transforms:
            if tk in done:
                continue
            done.add(tk)
            tr = _compose_tr(lay.transforms[tk], M, c)
            s, e = lay.spans[tk]
            edits.append((s, e, _sab_tr_bytes(lay, tk, tr) if binary else _sat_tr_text(lay, tk, tr)))
        else:
            if span is None:
                raise AcisError("A body record has no transform field.")
            nk = lay.nrec + len(adds)
            tr = _compose_tr(None, M, c)
            adds.append(_sab_tr_bytes(lay, nk, tr) if binary else _sat_tr_text(lay, nk, tr))
            s, e = span
            edits.append((s, e, (b"\x0c" + struct.pack("<i", nk)) if binary else "$%d" % nk))
    if adds:
        sep = b"" if binary else "\n"
        edits.append((lay.insert_at, lay.insert_at, (b"" if binary else "") + sep.join(adds) + sep))
        cs, ce, cnt = lay.count
        if cnt:
            edits.append((cs, ce, struct.pack("<i", cnt + len(adds)) if binary else str(cnt + len(adds))))
    edits.sort(key=lambda x: (x[0], x[1]))
    out = [] if not binary else bytearray()
    last = 0
    for s, e, rep in edits:
        if binary:
            out += data[last:s]
            out += rep
        else:
            out.append(data[last:s])
            out.append(rep)
        last = e
    if binary:
        out += data[last:]
        return bytes(out)
    out.append(data[last:])
    return "".join(out)


def transform_raw(acis_raw, M, c):
    raw = dict(acis_raw or {})
    if raw.get("sab"):
        b = base64.b64decode(raw["sab"])
        raw["sab"] = base64.b64encode(retransform(b, M, c)).decode("ascii")
    elif raw.get("sat"):
        raw["sat"] = retransform(str(raw["sat"]), M, c)
    else:
        raise AcisError("The object has no ACIS data.")
    return raw


def snaps(data):
    res = cached(data, surfaces=False)
    names = ("end", "mid", "cen")
    return [(names[int(k)] if 0 <= int(k) < 3 else "nod", [float(p[0]), float(p[1]), float(p[2])]) for p, k in zip(res.snap_p, res.snap_k)]
