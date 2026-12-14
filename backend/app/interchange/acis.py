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
        for name, toks in records:
            if name == "body":
                self.extras = len(toks) > 2 and not isinstance(toks[1], Ptr) and isinstance(toks[1], int)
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
            c.i += 1 if name == "transform" else 2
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
        k = int(word())
        if i < n and text[i] == " ":
            i += 1
        s = text[i:i + k]
        i += k
        return s

    head = [int(word()) for _ in range(4)]
    version = head[0]
    header = {"version": version, "records": head[1], "bodies": head[2], "flags": head[3]}
    mark = i
    probe = word()
    i = mark
    if _num(probe) is not None:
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
        c.word()
        c.word()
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
        return {"du": du, "dv": dv, "U": Uk, "V": Vk, "nu": nu, "nv": nv, "pts": pts, "cu": str(cu), "cv": str(cv)}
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
    return {"deg": deg, "U": Uk, "n": n, "pts": pts, "closure": str(closure)}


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
        n = 12
        self.gu = np.linspace(self.u0, self.u1, n + 1)
        self.gv = np.linspace(self.v0, self.v1, n + 1)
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
        Nu = np.array(basis(su, u, self.du, self.U))
        Nv = np.array(basis(sv, v, self.dv, self.V))
        f = np.outer(Nu, Nv)
        bp = self.P[su - self.du:su + 1, sv - self.dv:sv + 1]
        a = np.tensordot(f, bp, axes=([0, 1], [0, 1]))
        w = float((f * self.w[su - self.du:su + 1, sv - self.dv:sv + 1]).sum())
        return a / w if w else a

    def deriv(self, u, v):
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
        return best[1], best[2]


CURVE_IDS = ("straight", "ellipse", "intcurve", "null_curve")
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
    return None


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
        if per is None or sub[1] - sub[0] < per - 1e-9:
            lo, hi, per = sub[0], sub[1], None
    return lo, hi, per


def _with_sub(cur, sub):
    if cur is not None:
        cur.sub = sub
    return cur


def intcurve_from(inner, m, rev):
    c = Cur(inner, m)
    if not inner:
        return None
    if isinstance(inner[0], str) and not _word(inner[0], ("nubs", "nurbs", "nullbs")):
        c.take()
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


def proc_rotsur(c, m):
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


def proc_sweepsur(c, m):
    if c.more() and (c.is_flag(True) or _word(c.peek(), ("angled", "normal"))):
        c.take()
    prof = inline_curve(c)
    path = inline_curve(c)
    if c.more() and (c.is_flag(True) or _word(c.peek(), ("angled", "normal"))):
        c.take()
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
    while c.more() and isinstance(c.peek(), str) and c.peek().endswith("law"):
        c.take()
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
    straight = isinstance(path, Straight)
    if straight:
        t0 = unit(path.d)
        r0 = x0 - float(x0 @ t0) * t0
        r0 = unit(r0) if float(np.linalg.norm(r0)) > 1e-12 else perp(t0)
        ts = None
    else:
        ts, tans, rs = _frames(path, qlo, qhi, x0, z0)
        t0, r0 = tans[0], rs[0]
    s0 = np.cross(t0, r0)
    base = path.eval(qlo)

    def frame(v):
        if straight:
            return path.eval(v), r0, s0, t0
        k = (v - qlo) / (qhi - qlo) * (len(ts) - 1)
        k0 = int(min(max(math.floor(k), 0), len(ts) - 2))
        f = min(max(k - k0, 0.0), 1.0)
        t = unit(tans[k0] * (1 - f) + tans[k0 + 1] * f)
        r = rs[k0] * (1 - f) + rs[k0 + 1] * f
        r = unit(r - float(r @ t) * t)
        return path.eval(v), r, np.cross(t, r), t

    def f(u, v):
        if straight:
            return prof.eval(u) + (path.eval(v) - base)
        q = prof.eval(u) - base
        o, r, s, t = frame(v)
        return o + float(q @ r0) * r + float(q @ s0) * s + float(q @ t0) * t

    def rough(p):
        if straight:
            v = path.param(p)
            u = _cparam(prof, p - (path.eval(v) - base), plo, phi)
            return u, v
        v = _cparam(path, p, qlo, qhi)
        o, r, s, t = frame(v)
        q = p - o
        back = base + float(q @ r) * r0 + float(q @ s) * s0 + float(q @ t) * t0
        return _cparam(prof, back, plo, phi), v

    ur = (plo, phi) if plo is not None else None
    vr = None if straight else (qlo, qhi)
    return Proc(f, ur, vr, pper if ur is not None else None, None, rough, "sweepsur")


def proc_offsur(c, m):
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
    def f(u, v):
        du, dv = base.deriv(u, v)
        n = np.cross(du, dv)
        ln = float(np.linalg.norm(n))
        return base.eval(u, v) + (dist * n / ln if ln > 1e-300 else 0.0)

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


def proc_sumsur(c, m):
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


def proc_skinsur(c, m):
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


PROCS = {"rotsur": proc_rotsur, "sweepsur": proc_sweepsur, "offsur": proc_offsur, "sumsur": proc_sumsur, "skinsur": proc_skinsur, "loftsur": proc_skinsur}


def spline_from(inner, m, rev):
    if not inner:
        return None
    name = inner[0] if isinstance(inner[0], str) else ""
    fn = PROCS.get(name)
    if fn is not None:
        try:
            got = fn(Cur(inner, m, 1), m)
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
    com = spl_common(c)
    if com["bs"] is not None:
        return com["bs"], rev
    bs = _top_bs3(inner, m, True)
    return (bs, rev) if bs is not None else None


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


def earcut(pts, outer, holes):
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
    while alive > 3:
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
        if sref is None:
            raise AcisError("A face has a surface type this reader does not draw (%s)." % m.kind(f["surface"]))
        loops = [T.loop_ids(li) for li in f["loops"]]
        loops = [lp for lp in loops if len(set(lp)) >= 2]
        pool = T.pool.pts
        allp = [pool[g] for lp in loops for g in lp]
        if isinstance(sref, tuple):
            s = self.pick_spline(sref, loops)
        elif isinstance(sref, list):
            s = self.pick_best(sref, allp)
        else:
            s = sref
        s.prepare(allp)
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

        return min(cands, key=score)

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
            tris.extend(earcut(ab, o, hs))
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
            for g in lp:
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
            tris.extend(earcut(ab, poly, hs))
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
    "transform": ["V", "V", "V", "V", "D", ("B", "no_rotate", "rotate"), ("B", "no_reflect", "reflect"), ("B", "no_shear", "shear")],
    "plane-surface": ["S", "V", "V", ("B",) + VSENSE, "N", "N", "N", "N"],
    "cone-surface": ["S", "V", "V", "D", "N", "N", "D", "D", "?D", ("B",) + SENSE, "N", "N", "N", "N"],
    "sphere-surface": ["S", "D", "V", "V", ("B",) + VSENSE, "N", "N", "N", "N"],
    "torus-surface": ["S", "V", "D", "D", "V", ("B",) + VSENSE, "N", "N", "N", "N"],
    "straight-curve": ["S", "V", "N", "N"],
    "ellipse-curve": ["S", "V", "V", "D", "N", "N"],
}
GENERIC = ("body", "lump", "shell", "subshell", "wire", "loop", "vertex")


def schema_of(name):
    if name in SCHEMA:
        return SCHEMA[name]
    base = name.split("-")[-1]
    if base in SCHEMA and base in ("face", "coedge", "edge", "point", "transform"):
        return SCHEMA[base]
    if base in GENERIC or base == "attrib":
        return ["*"]
    raise AcisError("The ACIS record %s cannot be converted between text and binary form." % name)


class Conv:
    def __init__(self, toks, typed):
        self.t = toks
        self.i = 0
        self.typed = typed

    def more(self):
        return self.i < len(self.t)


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
        elif t in (0x04, 0x0C, 0x15):
            v = struct.unpack_from("<i", b, i)[0]
            i += 4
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


APPROX_INT = {"none": 0, "summary": 1, "full": 2}
CLOSE_NAMES = ("OPEN", "CLOSED", "PERIODIC")
SING_NAMES = ("NON_SINGULAR", "SINGULAR_LOW", "SINGULAR_HIGH", "SINGULAR_BOTH")
BS_CLOSE = ("open", "closed", "periodic")
BS_SING = ("none", "low", "high", "both")


def _sab_id(s):
    e = str(s).encode("utf-8")
    return bytes([0x0D, len(e)]) + e


class SubConv:
    def __init__(self, items, from_sab, subs, version):
        self.items = items
        self.i = 0
        self.sab = from_sab
        self.subs = subs
        self.version = version
        self.out = [] if from_sab else bytearray()
        self.depth = 0

    def peek(self):
        return self.items[self.i] if self.i < len(self.items) else None

    def take(self):
        if self.i >= len(self.items):
            raise AcisError("An ACIS subtype ended early.")
        self.i += 1
        return self.items[self.i - 1]

    def bad(self, what):
        raise AcisError("An ACIS subtype does not have the expected layout (%s)." % what)

    def is_word(self, names=None):
        v = self.peek()
        if v is None:
            return False
        w = v[1] if self.sab and v[0] == 0x0D else (v if not self.sab and isinstance(v, str) and not isinstance(v, Text) else None)
        return w is not None and (names is None or w in names)

    def is_logical(self):
        v = self.peek()
        if v is None:
            return False
        if self.sab:
            return v[0] in (0x0A, 0x0B)
        return isinstance(v, str) and not isinstance(v, Text) and v in WORDS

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
            if v[0] != 0x04:
                self.bad("integer")
            self.out.append(str(int(v[1])))
            return int(v[1])
        x = self._num(v)
        if float(x) != int(x):
            self.bad("integer")
        self.out += b"\x04" + struct.pack("<i", int(x))
        return int(x)

    def triple(self, tag):
        if self.sab:
            v = self.take()
            if v[0] not in (0x13, 0x14):
                self.bad("position")
            self.out.extend(_fmt(float(x)) for x in v[1])
            return
        xs = [float(self._num(self.take())) for _ in range(3)]
        self.out += bytes([tag]) + struct.pack("<3d", *xs)

    def pos(self):
        self.triple(0x13)

    def vec(self):
        self.triple(0x14)

    def reals(self, n):
        if self.sab and self.peek() is not None and self.peek()[0] in (0x13, 0x14) and n == 3:
            self.triple(0x13)
            return
        for _ in range(n):
            self.real()

    def logical(self, f, t):
        v = self.take()
        if self.sab:
            if v[0] not in (0x0A, 0x0B):
                self.bad("logical")
            val = v[0] == 0x0A
            self.out.append(t if val else f)
            return val
        if isinstance(v, str) and not isinstance(v, Text):
            if v == t:
                val = True
            elif v == f:
                val = False
            else:
                self.bad("logical %s" % v)
        elif isinstance(v, int) and not isinstance(v, Ptr) and v in (0, 1):
            val = bool(v)
        else:
            self.bad("logical")
        self.out.append(0x0A if val else 0x0B)
        return val

    def enum(self, names):
        v = self.take()
        if self.sab:
            if v[0] == 0x15:
                k = int(v[1])
                self.out.append(names[k] if 0 <= k < len(names) else str(k))
                return k
            if v[0] == 0x0D:
                self.out.append(v[1])
                return v[1]
            self.bad("enumeration")
        if isinstance(v, str) and not isinstance(v, Text):
            low = [n.lower() for n in names]
            if v.lower() not in low:
                self.bad("enumeration %s" % v)
            k = low.index(v.lower())
        else:
            k = int(self._num(v))
        self.out += b"\x15" + struct.pack("<i", k)
        return k

    def ident(self, names):
        if self.sab and self.peek() is not None and self.peek()[0] == 0x15:
            return self.enum(names)
        return self.word()

    def interval(self):
        for _ in range(2):
            if self.logical("I", "F"):
                self.real()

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

    def sub(self, kinds):
        self.mark("{")
        if self.is_word(("ref",)):
            self.take()
            v = self.take()
            k = int(v[1] if self.sab else v)
            self.mark("}")
            if not 0 <= k < len(self.subs) or self.depth > 64:
                self.bad("reference")
            if self.sab:
                self.out.pop()
            else:
                self.out.pop()
            saved = (self.items, self.i)
            self.items, self.i = self.subs[k], 0
            self.depth += 1
            self.body(kinds)
            self.depth -= 1
            if self.i != len(self.items):
                self.bad("shared subtype")
            self.items, self.i = saved
            if self.sab:
                self.out.append("}")
            else:
                self.out.append(0x10)
            return
        self.body(kinds)
        self.mark("}")

    def body(self, kinds):
        name = self.word()
        fn = kinds.get(name)
        if fn is None:
            self.bad("subtype %s" % name)
        fn(self)


def _g_bs(g, dim):
    k = g.word()
    if k == "nullbs":
        return
    if k not in ("nubs", "nurbs"):
        g.bad(k)
    if dim == "s":
        du, dv = g.int(), g.int()
        if k == "nurbs" and g.is_word(("u", "v", "both")):
            g.word()
        g.ident(BS_CLOSE)
        g.ident(BS_CLOSE)
        g.ident(BS_SING)
        g.ident(BS_SING)
        nku, nkv = g.int(), g.int()
        mu = mv = 0
        for _ in range(nku):
            g.real()
            mu += max(1, g.int())
        for _ in range(nkv):
            g.real()
            mv += max(1, g.int())
        n = (mu - du + 1) * (mv - dv + 1)
        if n < 0 or n > 10_000_000:
            g.bad("control points")
        for _ in range(n):
            g.reals(3)
            if k == "nurbs":
                g.real()
        return
    deg = g.int()
    g.ident(BS_CLOSE)
    nk = g.int()
    mult = 0
    for _ in range(nk):
        g.real()
        mult += max(1, g.int())
    n = mult - deg + 1
    if n < 0 or n > 10_000_000:
        g.bad("control points")
    for _ in range(n):
        g.reals(3 if dim == "c" else 2)
        if k == "nurbs":
            g.real()


def _g_disc(g, sets):
    for _ in range(sets * 3):
        for _ in range(g.int()):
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


def _g_spl_common(g):
    lvl = _g_approx(g)
    if lvl is None or lvl == "full":
        _g_bs(g, "s")
        v = g.peek()
        num = v is not None and ((g.sab and v[0] in (0x06, 0x04)) or (not g.sab and isinstance(v, (int, float)) and not isinstance(v, (Ptr, Flag))))
        if lvl == "full" or num:
            g.real()
    elif lvl == "none":
        g.interval()
        g.interval()
        g.enum(CLOSE_NAMES)
        g.enum(CLOSE_NAMES)
        g.enum(SING_NAMES)
        g.enum(SING_NAMES)
    else:
        g.bad("summary approximation")
    if g.version >= 300:
        _g_disc(g, 2)
    while g.is_logical() and (g.sab or g.peek() in ("I", "F")):
        if g.logical("I", "F"):
            g.real()


def _g_int_common(g):
    lvl = _g_approx(g)
    if lvl is None or lvl == "full":
        _g_bs(g, "c")
        g.real()
    elif lvl == "none":
        g.interval()
        g.enum(CLOSE_NAMES)
    else:
        g.bad("summary approximation")
    _g_surface(g)
    _g_surface(g)
    _g_bs(g, "2")
    _g_bs(g, "2")
    g.interval()
    if g.version >= 300:
        _g_disc(g, 1)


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


def _g_rotsur(g):
    _g_curve(g)
    g.pos()
    g.vec()
    _g_spl_common(g)


def _g_sweepsur(g):
    g.logical("angled", "normal")
    _g_curve(g)
    _g_curve(g)
    g.logical("angled", "normal")
    g.vec()
    g.pos()
    g.vec()
    g.vec()
    g.vec()
    for _ in range(4):
        g.real()
    for _ in range(3):
        if not g.is_word(("null_law",)):
            g.bad("law")
        g.word()
    _g_spl_common(g)


def _g_offsur(g):
    _g_surface(g)
    g.real()
    g.logical("forward", "reversed")
    g.logical("forward", "reversed")
    _g_spl_common(g)


def _g_sumsur(g):
    _g_curve(g)
    _g_curve(g)
    g.pos()
    _g_spl_common(g)


def _g_exactcur(g):
    _g_int_common(g)
    g.interval()


def _g_exppc(g):
    _g_bs(g, "2")
    g.real()
    _g_surface(g)


SPL_KINDS = {"exactsur": _g_spl_common, "rotsur": _g_rotsur, "sweepsur": _g_sweepsur, "offsur": _g_offsur, "sumsur": _g_sumsur}
INT_KINDS = {"exactcur": _g_exactcur, "surfintcur": _g_int_common}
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
    try:
        return _to_sab(text)
    except AcisError:
        raise
    except (struct.error, IndexError, ValueError, TypeError, KeyError, UnicodeError, OverflowError) as err:
        raise AcisError("The ACIS text data is damaged: %s" % err)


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


def _rec_text(name, rec, version, subs=()):
    if name.split("-")[0] in GEOM_BASES:
        j = 0
        out = []
        if j < len(rec) and rec[j][0] == 0x0C:
            out.append("$%d" % rec[j][1])
            j += 1
        if version >= 700 and j + 1 < len(rec) and rec[j][0] == 0x04 and rec[j + 1][0] == 0x0C:
            out += [str(rec[j][1]), "$%d" % rec[j + 1][1]]
            j += 2
        g = SubConv(rec[j:], True, list(subs), version)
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
        if name not in ("transform", "asmheader"):
            out.append("$%d" % take((0x0C,))[1])
    for f in sch:
        kind = f if isinstance(f, str) else f[0]
        opt = kind.startswith("?")
        kind = kind.lstrip("?")
        if kind == "*":
            while j < len(rec):
                t, v = rec[j]
                if t == 0x0C:
                    out.append("$%d" % v)
                elif t == 0x04:
                    out.append(str(v))
                elif t == 0x06:
                    out.append(_fmt(v))
                elif t in (0x07, 0x08, 0x09, 0x12):
                    out.append("@%d %s" % (len(v.encode("utf-8")), v))
                else:
                    raise AcisError("The ACIS record %s holds data this converter does not know." % name)
                j += 1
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
    h = m.header
    version = m.version
    b = bytearray(b"ASM BinaryFile4" if version >= 22300 else b"ACIS BinaryFile")
    b += struct.pack("<4i", version, h.get("records", 0), h.get("bodies", 0), h.get("flags", 0))
    for s in (h.get("product", ""), h.get("acis", ""), h.get("date", "")):
        b += _sab_str(s)
    src = text if isinstance(text, str) else "\n".join(text)
    for d in (h.get("units", 1.0), h.get("resabs", 1e-06), h.get("resnor", 1e-10)):
        b += b"\x06" + struct.pack("<d", d)
    for name, toks in m.records:
        b += _sab_name(name)
        b += _rec_bin(name, toks, m.extras, m.subs, version)
        b += b"\x11"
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


def _rec_bin(name, toks, extras, subs=(), version=700):
    if name.split("-")[0] in GEOM_BASES:
        out = bytearray()
        j = 0
        if j < len(toks) and isinstance(toks[j], Ptr):
            out += b"\x0c" + struct.pack("<i", int(toks[j]))
            j += 1
        if extras and j + 1 < len(toks) and not isinstance(toks[j], Ptr) and isinstance(toks[j + 1], Ptr):
            out += b"\x04" + struct.pack("<i", int(toks[j])) + b"\x0c" + struct.pack("<i", int(toks[j + 1]))
            j += 2
        g = SubConv(toks[j:], False, list(subs), version)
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

    out += ptr(take())
    if extras:
        v = take()
        out += b"\x04" + struct.pack("<i", int(v))
        if name not in ("transform", "asmheader"):
            out += ptr(take())
    for f in sch:
        kind = f if isinstance(f, str) else f[0]
        opt = kind.startswith("?")
        kind = kind.lstrip("?")
        if kind == "*":
            while j < len(toks):
                v = take()
                if isinstance(v, Ptr):
                    out += ptr(v)
                elif isinstance(v, Text):
                    out += _sab_str(v)
                elif isinstance(v, bool) or isinstance(v, Flag):
                    raise AcisError("The ACIS record %s holds data this converter does not know." % name)
                elif isinstance(v, int):
                    out += b"\x04" + struct.pack("<i", v)
                elif isinstance(v, float):
                    out += b"\x06" + struct.pack("<d", v)
                else:
                    raise AcisError("The ACIS record %s holds data this converter does not know." % name)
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
            out += b"\x04" + struct.pack("<i", int(num(take())))
        elif kind in ("S", "V"):
            out += (b"\x13" if kind == "S" else b"\x14") + struct.pack("<3d", num(take()), num(take()), num(take()))
        elif kind == "T":
            out += _sab_str(take())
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
    words = list(_WORD.finditer(text, 0))
    if len(words) < 4:
        raise AcisError("The SAT header is damaged.")
    head = [int(w.group()) for w in words[:4]]
    pos = words[3].end()
    count = (words[1].start(), words[1].end(), head[1])
    nxt = _WORD.search(text, pos)
    if nxt is None or _num(nxt.group()) is None:
        return head, count, pos
    i = pos
    for _ in range(3):
        w = _WORD.search(text, i)
        k = int(w.group())
        i = w.end() + 1 + k
    for _ in range(3):
        w = _WORD.search(text, i)
        float(w.group())
        i = w.end()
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
            j = 5 if ex else 3
            if j < len(toks) and toks[j].group().startswith("$"):
                tk = toks[j]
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
