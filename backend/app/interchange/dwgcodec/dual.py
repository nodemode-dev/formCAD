from app.interchange.dwgcodec.bits import BitReader, BitWriter

VERSIONS = (13, 14, 2000, 2004, 2007, 2010, 2013, 2018)

FIXED_TYPES = {
    1: "TEXT", 2: "ATTRIB", 3: "ATTDEF", 4: "BLOCK", 5: "ENDBLK", 6: "SEQEND", 7: "INSERT", 8: "MINSERT",
    10: "VERTEX_2D", 11: "VERTEX_3D", 12: "VERTEX_MESH", 13: "VERTEX_PFACE", 14: "VERTEX_PFACE_FACE",
    15: "POLYLINE_2D", 16: "POLYLINE_3D", 17: "ARC", 18: "CIRCLE", 19: "LINE",
    20: "DIMENSION_ORDINATE", 21: "DIMENSION_LINEAR", 22: "DIMENSION_ALIGNED", 23: "DIMENSION_ANG3PT",
    24: "DIMENSION_ANG2LN", 25: "DIMENSION_RADIUS", 26: "DIMENSION_DIAMETER",
    27: "POINT", 28: "3DFACE", 29: "POLYLINE_PFACE", 30: "POLYLINE_MESH", 31: "SOLID", 32: "TRACE", 33: "SHAPE",
    34: "VIEWPORT", 35: "ELLIPSE", 36: "SPLINE", 37: "REGION", 38: "3DSOLID", 39: "BODY", 40: "RAY", 41: "XLINE",
    42: "DICTIONARY", 43: "OLEFRAME", 44: "MTEXT", 45: "LEADER", 46: "TOLERANCE", 47: "MLINE",
    48: "BLOCK_CONTROL", 49: "BLOCK_HEADER", 50: "LAYER_CONTROL", 51: "LAYER", 52: "STYLE_CONTROL", 53: "STYLE",
    56: "LTYPE_CONTROL", 57: "LTYPE", 60: "VIEW_CONTROL", 61: "VIEW", 62: "UCS_CONTROL", 63: "UCS",
    64: "VPORT_CONTROL", 65: "VPORT", 66: "APPID_CONTROL", 67: "APPID", 68: "DIMSTYLE_CONTROL", 69: "DIMSTYLE",
    70: "VX_CONTROL", 71: "VX", 72: "GROUP", 73: "MLINESTYLE", 74: "OLE2FRAME", 75: "DUMMY", 76: "LONG_TRANSACTION",
    77: "LWPOLYLINE", 78: "HATCH", 79: "XRECORD", 80: "PLACEHOLDER", 81: "VBA_PROJECT", 82: "LAYOUT",
    0x1F2: "PROXY_ENTITY", 0x1F3: "PROXY_OBJECT",
}
FIXED_ENTITIES = set(range(1, 42)) - {9} | {43, 44, 45, 46, 47, 74, 77, 78, 0x1F2}

REGISTRY = {}


def codes(*names):
    def deco(fn):
        for n in names:
            REGISTRY[n] = fn
        return fn
    return deco


def type_name(num: int, classes: dict | None) -> str:
    if num in FIXED_TYPES:
        return FIXED_TYPES[num]
    cls = (classes or {}).get(num)
    if cls and cls.get("dxf"):
        return cls["dxf"]
    return "TYPE_%d" % num


def is_entity(num: int, classes: dict | None) -> bool:
    if num < 500:
        return num in FIXED_ENTITIES
    cls = (classes or {}).get(num)
    return bool(cls and cls.get("entity"))


def _hmin(v: int) -> int:
    return (v.bit_length() + 7) // 8


class Codec:
    def __init__(self, mode: str, ver: int, main, handles=None, strings=None, owner_handle: int = 0):
        self.mode = mode
        self.reading = mode == "r"
        self.ver = ver
        self.m = main
        self.hs = handles
        self.ss = strings
        self.owner = owner_handle
        if main is not None and ver >= 2007:
            main.strings = strings

    def _rw(self, rec, name, rd, wr):
        if self.reading:
            v = rd()
            rec[name] = v
            return v
        v = rec[name]
        wr(v)
        return v

    def B(self, rec, name):
        return self._rw(rec, name, self.m.b, self.m.b)

    def BB(self, rec, name):
        return self._rw(rec, name, self.m.bb, self.m.bb)

    def B3(self, rec, name):
        return self._rw(rec, name, self.m.b3, self.m.b3)

    def BITS(self, rec, name, n):
        return self._rw(rec, name, lambda: self.m.bits(n), lambda v: self.m.bits(v, n))

    def BS(self, rec, name):
        return self._rw(rec, name, self.m.bs, self.m.bs)

    def BL(self, rec, name):
        return self._rw(rec, name, self.m.bl, self.m.bl)

    def BLL(self, rec, name):
        return self._rw(rec, name, self.m.bll, self.m.bll)

    def BD(self, rec, name):
        return self._rw(rec, name, self.m.bd, self.m.bd)

    def RC(self, rec, name):
        return self._rw(rec, name, self.m.rc, self.m.rc)

    def RS(self, rec, name):
        return self._rw(rec, name, self.m.rs, self.m.rs)

    def RL(self, rec, name):
        return self._rw(rec, name, self.m.rl, self.m.rl)

    def RLL(self, rec, name):
        return self._rw(rec, name, self.m.rll, self.m.rll)

    def RD(self, rec, name):
        return self._rw(rec, name, self.m.rd, self.m.rd)

    def DD(self, rec, name, default):
        return self._rw(rec, name, lambda: self.m.dd(default), lambda v: self.m.dd(v, default))

    def MC(self, rec, name):
        return self._rw(rec, name, self.m.mc, self.m.mc)

    def UMC(self, rec, name):
        return self._rw(rec, name, self.m.umc, self.m.umc)

    def MS(self, rec, name):
        return self._rw(rec, name, self.m.ms, self.m.ms)

    def P2RD(self, rec, name):
        m = self.m
        return self._rw(rec, name, lambda: (m.rd(), m.rd()), lambda v: (m.rd(v[0]), m.rd(v[1])))

    def P3RD(self, rec, name):
        m = self.m
        return self._rw(rec, name, lambda: (m.rd(), m.rd(), m.rd()), lambda v: (m.rd(v[0]), m.rd(v[1]), m.rd(v[2])))

    def P2BD(self, rec, name):
        m = self.m
        return self._rw(rec, name, lambda: (m.bd(), m.bd()), lambda v: (m.bd(v[0]), m.bd(v[1])))

    def P3BD(self, rec, name):
        m = self.m
        return self._rw(rec, name, lambda: (m.bd(), m.bd(), m.bd()), lambda v: (m.bd(v[0]), m.bd(v[1]), m.bd(v[2])))

    def P2DD(self, rec, name, default):
        m = self.m
        return self._rw(rec, name, lambda: (m.dd(default[0]), m.dd(default[1])),
                        lambda v: (m.dd(v[0], default[0]), m.dd(v[1], default[1])))

    def P3DD(self, rec, name, default):
        m = self.m
        return self._rw(rec, name, lambda: (m.dd(default[0]), m.dd(default[1]), m.dd(default[2])),
                        lambda v: (m.dd(v[0], default[0]), m.dd(v[1], default[1]), m.dd(v[2], default[2])))

    def BE(self, rec, name):
        return self._rw(rec, name, lambda: self.m.be(self.ver), lambda v: self.m.be(v, self.ver))

    def BT(self, rec, name):
        return self._rw(rec, name, lambda: self.m.bt(self.ver), lambda v: self.m.bt(v, self.ver))

    def T(self, rec, name):
        if self.ver < 2007:
            return self._rw(rec, name, self.m.t, self.m.t)
        s = self.ss
        if s is None:
            if self.reading:
                rec[name] = ""
            elif rec.get(name):
                raise ValueError("text %s needs a string stream" % name)
            return rec[name]
        return self._rw(rec, name, s.tu, s.tu)

    TV = T

    def TU(self, rec, name):
        if self.ver >= 2007:
            return self.T(rec, name)
        return self._rw(rec, name, self.m.tu, self.m.tu)

    def CMC(self, rec, name):
        return self._rw(rec, name, lambda: self.m.cmc(self.ver), lambda v: self.m.cmc(v, self.ver))

    def ENC(self, rec, name):
        return self._rw(rec, name, lambda: self.m.enc(self.ver), lambda v: self.m.enc(v, self.ver))

    def OT(self, rec, name):
        return self._rw(rec, name, lambda: self.m.ot(self.ver), lambda v: self.m.ot(v, self.ver))

    def RAW(self, rec, name, nbytes):
        return self._rw(rec, name, lambda: self.m.raw(nbytes), self.m.raw)

    def RAWBITS(self, rec, name, nbits):
        return self._rw(rec, name, lambda: self.m.rawbits(nbits), lambda v: self.m.rawbits(*v))

    def REST(self, rec, name):
        if self.reading:
            v = self.m.rawbits(self.m.end - self.m.pos)
            rec[name] = v
            return v
        v = rec[name]
        self.m.rawbits(*v)
        return v

    def read_handle(self, stream=None) -> dict:
        code, n, v = (stream or self.hs).h()
        o = self.owner
        if code == 6:
            ref = o + 1
        elif code == 8:
            ref = o - 1
        elif code == 0xA:
            ref = o + v
        elif code == 0xC:
            ref = o - v
        else:
            ref = v
        out = {"code": code, "ref": ref}
        if code in (6, 8):
            if n or v:
                out["n"] = n
                out["v"] = v
        elif n != _hmin(v):
            out["n"] = n
        return out

    def write_handle(self, h, expected_code=None, stream=None) -> None:
        w = stream or self.hs
        if isinstance(h, int):
            h = {"code": 5 if expected_code is None else expected_code, "ref": h}
        code = h["code"]
        ref = h["ref"]
        o = self.owner
        if code == 6 and ref == o + 1 or code == 8 and ref == o - 1:
            w.h(code, h.get("v", 0), h.get("n", 0))
            return
        if code == 0xA and ref > o:
            v = ref - o
        elif code == 0xC and ref < o:
            v = o - ref
        elif code in (6, 8, 0xA, 0xC):
            code = 4 if expected_code is None else expected_code
            v = ref
        else:
            v = ref
        n = h.get("n")
        if n is not None and n < _hmin(v):
            n = None
        w.h(code, v, n)

    def H(self, rec, name, expected_code=None):
        if self.reading:
            v = self.read_handle()
            rec[name] = v
            return v
        v = rec[name]
        self.write_handle(v, expected_code)
        return v

    def Hs(self, rec, name, n, expected_code=None):
        if self.reading:
            v = [self.read_handle() for _ in range(n)]
            rec[name] = v
            return v
        v = rec[name]
        for h in v:
            self.write_handle(h, expected_code)
        return v

    def item(self, rec, listname, i):
        lst = rec.get(listname)
        if lst is None:
            lst = rec[listname] = []
        if self.reading and len(lst) <= i:
            d = {}
            lst.append(d)
            return d
        return lst[i]

    def count(self, rec, name, kind, listname=None):
        if not self.reading and listname is not None and listname in rec:
            rec[name] = len(rec[listname])
        return getattr(self, kind)(rec, name)


def reader(ver: int, main: BitReader, handles: BitReader | None = None, strings: BitReader | None = None, owner_handle: int = 0) -> Codec:
    return Codec("r", ver, main, handles, strings, owner_handle)


def writer(ver: int, owner_handle: int = 0) -> Codec:
    return Codec("w", ver, BitWriter(), BitWriter(), BitWriter() if ver >= 2007 else None, owner_handle)
