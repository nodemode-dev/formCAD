import struct

from app.interchange.dwgcodec.bits import TEXT_CODEC, BitReader, BitWriter, crc8, mc_bytes, ms_bytes, read_mc, read_ms
from app.interchange.dwgcodec.dual import REGISTRY, Codec, is_entity, type_name

CRC_SEED = 0xC0C1
DECODE_ERRORS = (IndexError, ValueError, KeyError, TypeError, struct.error, OverflowError, UnicodeDecodeError)


def _hmin(v: int) -> int:
    return (v.bit_length() + 7) // 8


def _string_stream(data, endbit: int) -> tuple:
    r = BitReader(data, 0, endbit)
    r.pos = endbit - 1
    if not r.b():
        return None, endbit - 1, 0
    p = endbit - 17
    r.pos = p
    size = struct.unpack("<H", r.raw(2))[0]
    if size & 0x8000:
        p -= 16
        r.pos = p
        hi = struct.unpack("<H", r.raw(2))[0]
        size = (size & 0x7FFF) | (hi << 15)
    start = p - size
    if start < 0:
        raise ValueError("string stream size out of range")
    return BitReader(data, start, p), start, 1


def _tail(r: BitReader):
    n = r.end - r.pos
    if n <= 0:
        return None
    return r.rawbits(n)


def _common_entity(c: Codec, rec: dict) -> None:
    ver = c.ver
    c.BB(rec, "entmode")
    if not c.reading:
        rec["reactors"] = len(rec.get("reactor_handles") or ())
    c.BL(rec, "reactors")
    if ver >= 2004:
        if not c.reading:
            rec["xdic_missing"] = 0 if rec.get("xdic") else 1
        c.B(rec, "xdic_missing")
    if ver >= 2013:
        rec.setdefault("ds_binary", 0)
        c.B(rec, "ds_binary")
    if ver < 2000:
        if c.reading:
            rec["ltype_flags"] = 0 if c.m.b() else 3
        else:
            c.m.b(rec.get("ltype_flags", 0) != 3)
    if ver < 2004:
        rec.setdefault("nolinks", 1)
        c.B(rec, "nolinks")
    rec.setdefault("color", {"index": 256})
    c.ENC(rec, "color")
    rec.setdefault("ltype_scale", 1.0)
    c.BD(rec, "ltype_scale")
    if ver >= 2000:
        rec.setdefault("ltype_flags", 0)
        rec.setdefault("plotstyle_flags", 0)
        c.BB(rec, "ltype_flags")
    if ver >= 2007:
        rec.setdefault("material_flags", 0)
        rec.setdefault("shadow", 0)
        c.BB(rec, "material_flags")
        c.BB(rec, "plotstyle_flags")
        c.RC(rec, "shadow")
    elif ver >= 2000:
        c.BB(rec, "plotstyle_flags")
    if ver >= 2010:
        if c.reading:
            rec["vs_flags"] = [c.m.b(), c.m.b(), c.m.b()]
        else:
            for v in rec.setdefault("vs_flags", [0, 0, 0]):
                c.m.b(v)
    rec.setdefault("invisible", 0)
    c.BS(rec, "invisible")
    if ver >= 2000:
        rec.setdefault("lineweight", 29)
        c.RC(rec, "lineweight")


def _common_object(c: Codec, rec: dict) -> None:
    if not c.reading:
        rec["reactors"] = len(rec.get("reactor_handles") or ())
    c.BL(rec, "reactors")
    if c.ver >= 2004:
        if not c.reading:
            rec["xdic_missing"] = 0 if rec.get("xdic") else 1
        c.B(rec, "xdic_missing")
    if c.ver >= 2013:
        rec.setdefault("ds_binary", 0)
        c.B(rec, "ds_binary")


def _opt_h(c: Codec, rec: dict, name: str, present: bool, code: int) -> None:
    if present:
        c.H(rec, name, code)
    elif c.reading:
        rec[name] = None


def _common_handles(c: Codec, rec: dict, entity: bool) -> None:
    ver = c.ver
    if not entity or rec["entmode"] == 0:
        if not c.reading:
            rec.setdefault("owner", 0)
        c.H(rec, "owner", 4)
    elif c.reading:
        rec["owner"] = None
    c.Hs(rec, "reactor_handles", rec["reactors"], 4)
    if ver < 2004:
        if not c.reading and not rec.get("xdic"):
            rec["xdic"] = {"code": 3, "ref": 0}
        c.H(rec, "xdic", 3)
    else:
        _opt_h(c, rec, "xdic", not rec["xdic_missing"], 3)
    if not entity:
        return
    links = ver < 2004 and not rec["nolinks"]
    if ver < 2000:
        c.H(rec, "layer", 5)
        _opt_h(c, rec, "ltype", rec["ltype_flags"] == 3, 5)
        _opt_h(c, rec, "prev", links, 4)
        _opt_h(c, rec, "next", links, 4)
        return
    _opt_h(c, rec, "prev", links, 4)
    _opt_h(c, rec, "next", links, 4)
    if ver >= 2004:
        _opt_h(c, rec, "color_book", bool(rec["color"].get("flags", 0) & 0x4000), 5)
    c.H(rec, "layer", 5)
    _opt_h(c, rec, "ltype", rec["ltype_flags"] == 3, 5)
    if ver >= 2007:
        _opt_h(c, rec, "material", rec["material_flags"] == 3, 5)
    _opt_h(c, rec, "plotstyle", rec["plotstyle_flags"] == 3, 5)
    if ver >= 2010:
        flags = rec["vs_flags"]
        if c.reading:
            rec["vs_handles"] = [c.read_handle() if f else None for f in flags]
        else:
            hl = rec.get("vs_handles") or [None, None, None]
            for f, h in zip(flags, hl):
                if f:
                    c.write_handle(h, 5)


def decode_object(buf, ver: int, classes: dict | None = None, offset: int = 0, codec: str = TEXT_CODEC) -> dict:
    size, p = read_ms(buf, offset)
    hbits = 0
    if ver >= 2010:
        hbits, p = read_mc(buf, p, False)
    data = bytes(buf[p:p + size])
    if len(data) < size:
        raise ValueError("object runs past the end of the section")
    rec = {}
    nbits = size * 8
    r = BitReader(data, 0, nbits)
    if codec != TEXT_CODEC:
        r.codec = codec
    rec["type"] = t = r.ot(ver)
    rec["_name"] = type_name(t, classes)
    entity = is_entity(t, classes)
    rec["_entity"] = entity
    endbit = 0
    if 2000 <= ver < 2010:
        endbit = r.rl()
    elif ver >= 2010:
        endbit = nbits - hbits
    code, n, h = r.h()
    rec["handle"] = h
    if code or n != _hmin(h):
        rec["_hraw"] = (code, n)
    c = Codec("r", ver, r, None, None, h)
    eed = []
    while True:
        k = r.bs()
        if k == 0:
            break
        if k < 0:
            raise ValueError("negative EED size")
        app = c.read_handle(r)
        eed.append({"app": app, "data": r.raw(k)})
    rec["eed"] = eed
    if entity:
        rec["graphics"] = None
        if r.b():
            gsize = r.rl() if ver < 2010 else r.bll()
            rec["graphics"] = r.raw(gsize)
    if ver < 2000:
        endbit = r.rl()
    rec["size_bits"] = endbit
    if not 0 < endbit <= nbits:
        raise ValueError("object end bit out of range")
    strings = None
    main_end = endbit
    if ver >= 2007:
        strings, main_end, flag = _string_stream(data, endbit)
        rec["_strflag"] = flag
    r.end = main_end
    hs = BitReader(data, endbit, nbits)
    c.hs = hs
    c.ss = strings
    if ver >= 2007:
        r.strings = strings
    if entity:
        _common_entity(c, rec)
    else:
        _common_object(c, rec)
    _common_handles(c, rec, entity)
    fn = REGISTRY.get(rec["_name"])
    if fn is not None:
        mpos, hpos, spos = r.pos, hs.pos, strings.pos if strings else 0
        try:
            fn(c, rec)
        except DECODE_ERRORS as err:
            rec["_error"] = "%s: %s" % (type(err).__name__, err)
            r.pos, hs.pos = mpos, hpos
            if strings:
                strings.pos = spos
    else:
        rec["_raw"] = True
    rec["_mtail"] = _tail(r)
    rec["_stail"] = _tail(strings) if strings else None
    rest = nbits - hs.pos
    if rest < 8 and (rest == 0 or hs.bits(rest) == (1 << rest) - 1):
        rec["_htail"] = None
    else:
        hs.pos = nbits - rest
        rec["_htail"] = _tail(hs)
    return rec


def _body_partial(rec: dict) -> bool:
    return bool(rec.get("_raw") or rec.get("_error"))


HEAD_KEYS = ("entmode", "nolinks", "ltype_scale", "ltype_flags", "plotstyle_flags", "material_flags", "shadow", "ds_binary", "invisible", "lineweight",
             "layer", "ltype", "material", "plotstyle")


def _head_key(rec: dict):
    if not rec["entmode"] or rec.get("reactor_handles") or rec.get("xdic") or rec.get("vs_flags") or rec.get("color_book") or not rec.get("nolinks", 1):
        return None
    key = (*[rec.get(k) for k in HEAD_KEYS], *(rec.get("color") or {"index": 256}).items())
    try:
        hash(key)
    except TypeError:
        return None
    return key


def _entity_head(rec: dict, ver: int, w: BitWriter, hw: BitWriter, heads: dict) -> None:
    key = _head_key(rec)
    if key is None:
        c = Codec("w", ver, w, hw, w.strings, rec["handle"])
        _common_entity(c, rec)
        _common_handles(c, rec, True)
        return
    parts = heads.get(key)
    if parts is None:
        a, b = BitWriter(), BitWriter()
        c = Codec("w", ver, a, b, None, 0)
        _common_entity(c, rec)
        _common_handles(c, rec, True)
        parts = heads[key] = tuple((int.from_bytes(x.buf, "big") << x.nacc | x.acc, x.pos) for x in (a, b))
    w.bits(*parts[0])
    hw.bits(*parts[1])


def encode_object(rec: dict, ver: int, classes: dict | None = None, heads: dict | None = None) -> bytes:
    t = rec["type"]
    entity = rec.get("_entity")
    if entity is None:
        entity = is_entity(t, classes)
    h = rec["handle"]
    w = BitWriter()
    hw = BitWriter()
    sflag = rec.get("_strflag")
    sw = BitWriter() if ver >= 2007 and sflag != 0 else None
    c = Codec("w", ver, w, hw, sw, h)
    w.ot(t, ver)
    rl_pos = None
    if 2000 <= ver < 2010:
        rl_pos = w.pos
        w.rl(0)
    hr = rec.get("_hraw")
    if hr:
        w.h(hr[0], h, hr[1])
    else:
        w.h(0, h)
    for e in rec.get("eed") or ():
        data = e["data"]
        w.bs(len(data))
        c.write_handle(e["app"], 5, w)
        w.raw(data)
    w.bs(0)
    if entity:
        g = rec.get("graphics")
        w.b(g is not None)
        if g is not None:
            if ver < 2010:
                w.rl(len(g))
            else:
                w.bll(len(g))
            w.raw(g)
    if ver < 2000:
        rl_pos = w.pos
        w.rl(0)
    if entity and heads is not None:
        _entity_head(rec, ver, w, hw, heads)
    else:
        (_common_entity if entity else _common_object)(c, rec)
        _common_handles(c, rec, entity)
    fn = REGISTRY.get(rec.get("_name") or type_name(t, classes))
    if fn is not None and not _body_partial(rec):
        fn(c, rec)
    mt = rec.get("_mtail")
    if mt:
        w.rawbits(*mt)
    if ver >= 2007:
        st = rec.get("_stail")
        if sw is not None and st:
            sw.rawbits(*st)
        if sw is not None and (sflag == 1 or sw.pos > 0):
            size = sw.pos
            w.append(sw)
            if size >= 0x8000:
                w.rs(size >> 15)
                w.rs((size & 0x7FFF) | 0x8000)
            else:
                w.rs(size)
            w.b(1)
        else:
            w.b(0)
    endbit = w.pos
    if rl_pos is not None:
        w.rl_at(rl_pos, endbit)
    rec["size_bits"] = endbit
    w.append(hw)
    ht = rec.get("_htail")
    if ht:
        w.rawbits(*ht)
    if w.pos & 7:
        w.bits(0xFF, 8 - (w.pos & 7))
    data = w.getvalue()
    head = ms_bytes(len(data))
    if ver >= 2010:
        head += mc_bytes(len(data) * 8 - endbit, False)
    out = head + data
    return out + struct.pack("<H", crc8(CRC_SEED, out))


def object_span(buf, ver: int, offset: int = 0) -> int:
    size, p = read_ms(buf, offset)
    if ver >= 2010:
        _, p = read_mc(buf, p, False)
    return p + size + 2 - offset
