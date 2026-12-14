import struct
import zlib

from . import header as hdr
from .bits import BitWriter, crc8, mc_bytes

TAGS = {13: b"AC1012", 14: b"AC1014", 2000: b"AC1015", 2004: b"AC1018", 2007: b"AC1021", 2010: b"AC1024", 2013: b"AC1027", 2018: b"AC1032"}
MAINT = {13: 0, 14: 0x0A, 2000: 0x0F, 2004: 0x68, 2010: 0xE2, 2013: 0x7D, 2018: 0}
AUX_VERSION = {2000: 23, 2004: 25, 2007: 27, 2010: 29, 2013: 31, 2018: 33}

SN_FILE = bytes.fromhex("95a04e2899821ae55e41e05f9d3a4d00")
SN_SECOND = bytes.fromhex("d47b21ce28939fbf53244009123caa01")
SN_SECOND_END = bytes.fromhex("2b84de31d76c6040acdbbff6edc355fe")
SN_PREVIEW = bytes.fromhex("1f256d07d43628289d57ca3f9d44102b")
SN_PREVIEW_END = bytes.fromhex("e0da92f82bc9d7d762a835c062bbefd4")
LOCATOR_XOR = {3: 0xA598, 4: 0x8101, 5: 0x3CC4, 6: 0x8461}
OBJECTS_LEAD = struct.pack("<I", 0x0DCA)
MAP_CUT = 2032

PAGE_MAP = 0x41630E3B
SECTION_MAP = 0x4163003B
DATA_PAGE = 0x4163043B
PAGE_SIZE = 0x7400


def _magic(n):
    seed = 1
    out = bytearray()
    for _ in range(n):
        seed = (seed * 0x343FD + 0x269EC3) & 0xFFFFFFFF
        out.append((seed >> 16) & 0xFF)
    return bytes(out)


MAGIC = _magic(0x100)


def checksum(seed, data):
    return zlib.adler32(data, seed & 0xFFFFFFFF) & 0xFFFFFFFF


def _litlen(out, n):
    if n <= 18:
        out.append(n - 3)
        return
    out.append(0)
    r = n - 18
    while r > 0xFF:
        out.append(0)
        r -= 0xFF
    out.append(r)


def _longlen(out, v):
    if v <= 0xFF:
        out.append(v)
        return
    out.append(0)
    r = v - 0xFF
    while r > 0xFF:
        out.append(0)
        r -= 0xFF
    out.append(r)


def _insert(table, key, pos):
    c = table.get(key)
    if c is None:
        table[key] = [pos]
    else:
        c.append(pos)
        if len(c) > 64:
            del c[:32]


def _matches(data):
    n = len(data)
    table = {}
    tokens = []
    i = 0
    end = n - 3
    while i <= end:
        key = data[i:i + 3]
        cands = table.get(key)
        best_l = 0
        best_d = 0
        if cands is not None and i >= 4:
            maxl = n - i
            for a in reversed(cands[-12:]):
                d = i - a
                if d > 0x7FFF:
                    break
                ln = 3
                while ln + 32 <= maxl and data[a + ln:a + ln + 32] == data[i + ln:i + ln + 32]:
                    ln += 32
                while ln < maxl and data[a + ln] == data[i + ln]:
                    ln += 1
                if ln > best_l and (d <= 0x4000 or ln >= 4):
                    best_l = ln
                    best_d = d
                    if ln >= 0x100:
                        break
        _insert(table, key, i)
        if best_l > 3 or best_l == 3 and best_d <= 0x400:
            tokens.append((i, best_d, best_l))
            stop = i + best_l
            for j in range(i + 1, min(stop, end + 1)):
                _insert(table, data[j:j + 3], j)
            i = stop
        else:
            i += 1
    return tokens


def compress(data):
    data = bytes(data)
    n = len(data)
    if n < 4:
        data = data + bytes(4 - n)
        n = 4
    tokens = _matches(data)
    out = bytearray()
    first = tokens[0][0] if tokens else n
    _litlen(out, first)
    out += data[:first]
    for t, (ms, d, ln) in enumerate(tokens):
        ls = ms + ln
        le = tokens[t + 1][0] if t + 1 < len(tokens) else n
        nlit = le - ls
        lb = nlit if nlit <= 3 else 0
        off = d - 1
        if ln <= 14 and off <= 0x3FF:
            out.append(((ln + 1) << 4) | ((off & 3) << 2) | lb)
            out.append(off >> 2)
        else:
            if off <= 0x3FFF:
                if ln <= 0x21:
                    out.append(ln + 0x1E)
                else:
                    out.append(0x20)
                    _longlen(out, ln - 0x21)
            else:
                off -= 0x3FFF
                if ln <= 9:
                    out.append(0x10 | (ln - 2))
                else:
                    out.append(0x10)
                    _longlen(out, ln - 9)
            out.append(((off & 0x3F) << 2) | lb)
            out.append(off >> 6)
        if nlit > 3:
            _litlen(out, nlit)
        out += data[ls:le]
    out += b"\x11\x00\x00"
    return bytes(out)


def object_map(entries):
    out = bytearray()
    sec = bytearray(b"\0\0")
    last_h = 0
    last_loc = 0
    for h, loc in sorted(entries):
        if len(sec) >= MAP_CUT:
            out += _map_section(sec)
            sec = bytearray(b"\0\0")
            last_h = 0
            last_loc = 0
        sec += mc_bytes(h - last_h, False)
        sec += mc_bytes(loc - last_loc, True)
        last_h = h
        last_loc = loc
    if len(sec) > 2:
        out += _map_section(sec)
    out += _map_section(bytearray(b"\0\0"))
    return bytes(out)


def _map_section(sec):
    sec[0] = (len(sec) >> 8) & 0xFF
    sec[1] = len(sec) & 0xFF
    crc = crc8(0xC0C1, sec)
    return bytes(sec) + bytes([crc >> 8, crc & 0xFF])


def _objects_blob(objects, base):
    blob = bytearray(OBJECTS_LEAD)
    entries = []
    for h, data in objects:
        entries.append((h, base + len(blob)))
        blob += data
    return bytes(blob), entries


def _href(rec, name):
    v = rec.get(name)
    if isinstance(v, dict):
        return v.get("ref", 0)
    return v or 0


def _julian(rec, name):
    return struct.pack("<II", rec.get(name + "_DAY", 0) & 0xFFFFFFFF, rec.get(name + "_MS", 0) & 0xFFFFFFFF)


def bmp8(width, height, pixels, palette):
    stride = (width + 3) & ~3
    rows = bytearray()
    for y in range(height - 1, -1, -1):
        rows += pixels[y * width:(y + 1) * width] + bytes(stride - width)
    pal = b"".join(bytes((b, g, r, 0)) for r, g, b in palette)
    head = struct.pack("<IiiHHIIiiII", 40, width, height, 1, 8, 0, len(rows), 0, 0, 256, 0)
    return head + pal + bytes(rows)


def png8(width, height, pixels, palette):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    raw = bytearray()
    for y in range(height):
        raw.append(0)
        raw += pixels[y * width:(y + 1) * width]
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 3, 0, 0, 0))
            + chunk(b"PLTE", b"".join(bytes(c) for c in palette)) + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b""))


def preview_blob(images=None, base=0):
    body = bytearray()
    images = images or []
    body.append(len(images))
    start = base + 16 + 4 + 1 + 9 * len(images)
    data = bytearray()
    for code, raw in images:
        body.append(code)
        body += struct.pack("<II", start + len(data), len(raw))
        data += raw
    body += data
    return SN_PREVIEW + struct.pack("<I", len(body)) + bytes(body) + SN_PREVIEW_END


def template_blob(ver, measurement=0):
    if ver >= 2007:
        return struct.pack("<HHH", 1, 0, measurement)
    return struct.pack("<HH", 0, measurement)


def aux_header(ver, maint, rec, saves=1):
    v = AUX_VERSION.get(ver, 23)
    seed = _href(rec, "HANDSEED")
    out = bytearray(b"\xff\x77\x01")
    out += struct.pack("<HH", v, maint)
    if ver >= 2018:
        out += struct.pack("<H", 0)
    out += struct.pack("<IiHHI", saves, -1, saves, 0, 0)
    for _ in range(2):
        out += struct.pack("<HH", v, maint)
        if ver >= 2018:
            out += struct.pack("<H", 0)
    out += struct.pack("<HHHHHH", 5, 0x893, 5, 0x893, 0, 1)
    out += bytes(20)
    out += _julian(rec, "TDCREATE") + _julian(rec, "TDUPDATE")
    out += struct.pack("<iIHHIIIIIIII", seed if seed < 0x7FFFFFFF else -1, 0, 0, saves, 0, 0, 0, saves, 0, 0, 0, 0)
    return bytes(out)


def free_space(ver, rec, nobjects, objects_at=0):
    if ver >= 2007:
        return struct.pack("<QQ", 0, nobjects) + _julian(rec, "TDUPDATE") + b"\x04" + struct.pack("<8Q", 0x32, 0, 0x64, 0, 0x200, 0, 0xFFFFFFFF, 0)
    return struct.pack("<II", 0, nobjects) + _julian(rec, "TDUPDATE") + struct.pack("<IB", objects_at, 4) + struct.pack("<8I", 0x32, 0, 0x64, 0, 0x200, 0, 0xFFFFFFFF, 0)


def _str8(s):
    b = s.encode("cp1252", "replace") + b"\0"
    return struct.pack("<H", len(b)) + b


def _str16(s):
    b = (s + "\0").encode("utf-16-le")
    return struct.pack("<H", len(b) // 2) + b


def summary_info(ver, rec, fields=None):
    fields = fields or {}
    st = _str16 if ver >= 2007 else _str8
    out = bytearray()
    for k in ("title", "subject", "author", "keywords", "comments", "lastsavedby", "revision", "hyperlinkbase"):
        out += st(fields.get(k, ""))
    out += bytes(8)
    out += _julian(rec, "TDCREATE") + _julian(rec, "TDUPDATE")
    out += struct.pack("<H", 0) + bytes(8)
    return bytes(out)


def app_info(ver, product="formCAD", version="1.0"):
    def s16(s):
        b = (s + "\0").encode("utf-16-le")
        return struct.pack("<H", len(b) // 2) + b
    out = bytearray(struct.pack("<I", 3))
    out += s16("AppInfoDataList")
    out += struct.pack("<I", 3)
    out += bytes(16) + s16(version)
    out += bytes(16) + s16("")
    out += bytes(16) + s16('<ProductInformation name ="%s" build_version="%s" registry_version="1.0" install_id_string="formCAD" registry_localeID="1033"/>' % (product, version))
    out += s16(version)
    return bytes(out)


DS_SCHDAT_A = bytes.fromhex(
    "0800000001000000080000000100000008000000010000000800000000000000020000000000000000000100000000000000020000000000000000000a00"
    "000002000200000000000000030000000000000000000000010000000f00000000000000010000000000020000000100000000000000010000000000030000"
    "000100000000000000010000000000040000000100000000000000010008000000050000000700000001000000010000737373060000004163446244733a3a"
    "4944005468756d626e61696c5f44617461004163446244733a3a5472656174656441734f626a65637444617461004163446244733a3a4c656761637900416344"
    "733a496e64657861626c65004163446244733a3a48616e646c6541747472696275746500")
DS_SCHIDX = bytes.fromhex(
    "06000000555555550000000005000000200000000100000005000000600000000200000005000000720000000300000005000000840000000400000005000000"
    "960000000500000077020000200000000cf10a000000000008000000000000000500000000000000010000000500000008000000020000000500000010000000"
    "0300000005000000180000000400000077020000000000000200000077020000080000000400000077020000100000000100000077020000180000000300000006"
    "000000416344625f5468756d626e61696c5f536368656d61004163446244733a3a5472656174656441734f626a65637444617461536368656d61004163446244"
    "733a3a4c6567616379536368656d61004163446244733a3a496e646578656450726f7065727479536368656d61004163446244733a3a48616e646c654174747269"
    "62757465536368656d6100416344623344536f6c69645f41534d5f4461746100")
DS_SCHDAT_B = bytes.fromhex(
    "0800000001000000080000000000000008000000010000000800000001000000020006000000000000000400000000000000020000000000000000000a000000"
    "02000700000000000000050000000000000000000000010000000f0000000000020000004163446244733a3a49440041534d5f4461746100")
DS_ASM_SCHEMA = 5
DS_RECORD_MAX = 0x40000
DS_BLOB_PAGE = 0xFFFB0


def _ds_segment(name, idx, body, sys_align=0, obj_align=0, unknown1=0, revision=1):
    size = (48 + len(body) + 0x7F) & ~0x7F
    head = struct.pack("<H6siiiiiiii8s", 0xD5AC, name, idx, unknown1, size, 0, revision, 0, sys_align, obj_align, b"U" * 8)
    return head + body + b"\x70" * (size - 48 - len(body))


def acds_section(store):
    items = sorted(store.items())
    A, IDX, B, DAT, DATA, SEARCH, PRV, SEGS = 1, 2, 3, 4, 5, 6, 7, 8
    schidx = bytearray(DS_SCHIDX)
    for k in range(6):
        p = 12 + 12 * k
        struct.pack_into("<I", schidx, p, A if struct.unpack_from("<I", schidx, p)[0] == 5 else B)
    for k in range(struct.unpack_from("<I", schidx, 88)[0]):
        p = 96 + 12 * k
        struct.pack_into("<I", schidx, p, A if struct.unpack_from("<I", schidx, p)[0] == 5 else B)
    blobs = []
    heads = bytearray()
    recs = bytearray()
    next_idx = SEGS + 1
    for h, data in items:
        heads += struct.pack("<IIQI", 0x14, 1, h, len(recs))
        if len(data) <= DS_RECORD_MAX:
            recs += struct.pack("<I", len(data)) + data
            continue
        pages = [data[i:i + DS_BLOB_PAGE] for i in range(0, len(data), DS_BLOB_PAGE)]
        ref = struct.pack("<QIIIIII", len(data), len(pages), 28 + 8 * len(pages), DS_BLOB_PAGE, len(pages[-1]), 0, 0)
        for k, pg in enumerate(pages):
            body = struct.pack("<QQiiQ", len(data), k * DS_BLOB_PAGE, k, len(pages), len(pg)) + pg
            blobs.append((next_idx, body))
            ref += struct.pack("<II", next_idx, len(pg))
            next_idx += 1
        recs += struct.pack("<I", 0xBB106BB1) + ref
    lead = 48 + len(heads)
    obj_align = (lead + 15) >> 4
    heads += b"\x70" * ((obj_align << 4) - lead)
    datidx = struct.pack("<ii", len(items), 0) + b"".join(struct.pack("<III", DATA, 20 * k, DS_ASM_SCHEMA) for k in range(len(items)))
    search = struct.pack("<IIQ", 1, DS_ASM_SCHEMA, len(items)) + b"".join(struct.pack("<Q", k) for k in range(len(items)))
    if items:
        search += struct.pack("<III", 1, 0, len(items)) + b"".join(struct.pack("<QQQ", h, 1, k) for k, (h, _d) in enumerate(items))
    else:
        search += struct.pack("<I", 0)
    segs = [(DAT, _ds_segment(b"datidx", DAT, datidx)),
            (DATA, _ds_segment(b"_data_", DATA, bytes(heads) + bytes(recs), obj_align=obj_align)),
            (IDX, _ds_segment(b"schidx", IDX, bytes(schidx), sys_align=15)),
            (A, _ds_segment(b"schdat", A, DS_SCHDAT_A, sys_align=14)),
            (B, _ds_segment(b"schdat", B, DS_SCHDAT_B, sys_align=9)),
            (SEARCH, _ds_segment(b"search", SEARCH, search))]
    segs += [(i, _ds_segment(b"blob01", i, body, unknown1=1)) for i, body in blobs]
    count = next_idx
    pos = 0x80
    table = {}
    blob = bytearray()
    for i, seg in segs:
        table[i] = (pos, len(seg))
        blob += seg
        pos += len(seg)
    prv_at = pos
    seg_at = prv_at + 0x80
    table[PRV] = (prv_at, 0x80)
    table[SEGS] = (seg_at, (48 + 12 * count + 0x7F) & ~0x7F)
    segidx = b"".join(struct.pack("<QI", *table.get(i, (0, 0))) for i in range(count))
    segidx_seg = _ds_segment(b"segidx", SEGS, segidx)
    total = seg_at + len(segidx_seg)
    head_fields = struct.pack("<IHHiiiiiiiiiiiiiii", 0x6472616A, 0x80, 1, 8, 2, 0, 1, seg_at, 0, count, IDX, DAT, SEARCH, PRV, total, 0, 0, 1)
    header = head_fields.ljust(0x80, b"\0")
    prv = _ds_segment(b"prvsav", PRV, header[:0x50])
    return header + bytes(blob) + prv + segidx_seg


def _encode_header(header_rec, ver, maint):
    if isinstance(header_rec, (bytes, bytearray)):
        return bytes(header_rec)
    return hdr.encode_header(header_rec, ver, maint)


def _encode_classes(classes, ver, maint):
    if isinstance(classes, (bytes, bytearray)):
        return bytes(classes)
    if isinstance(classes, list):
        classes = {"items": classes}
    return hdr.encode_classes(classes, ver, maint)


def _second_header(ver, maint, loc, records, rec, extras):
    w = BitWriter()
    w.bl(loc)
    w.raw(TAGS[ver])
    w.raw(bytes(5))
    w.rc(maint)
    w.bits(0, 4)
    w.raw(bytes([0x10, 0x87, 0xFC, 0x78, 0x01]))
    w.rc(len(records))
    for num, seek, size in records:
        w.rc(num)
        w.bl(seek)
        w.bl(size)
    names = ("HANDSEED", "BLOCK_CONTROL", "LAYER_CONTROL", "STYLE_CONTROL", "LTYPE_CONTROL", "VIEW_CONTROL", "UCS_CONTROL",
             "VPORT_CONTROL", "APPID_CONTROL", "DIMSTYLE_CONTROL", "VX_CONTROL", "DICT_NAMED_OBJECTS", "DICT_ACAD_MLINESTYLE",
             "DICT_ACAD_GROUP")
    w.bs(len(names))
    for i, name in enumerate(names):
        h = _href(rec, name)
        n = max(1, (h.bit_length() + 7) // 8)
        w.rc(n)
        w.rc(i)
        w.raw(h.to_bytes(n, "big"))
    pad = extras.get("second_pad")
    if w.pos & 7:
        k = 8 - (w.pos & 7)
        w.bits(pad if pad is not None else 0, k)
    data = w.getvalue()
    junk = extras.get("second_junk", bytes(8))
    size = 4 + len(data) + 2 + len(junk)
    head = struct.pack("<I", size) + data
    return SN_SECOND + head + struct.pack("<H", crc8(0xC0C1, head)) + junk + SN_SECOND_END


def _write_r2000(ver, header_rec, classes, objects, extras):
    maint = extras.get("maint", MAINT[ver])
    codepage = extras.get("codepage", 30)
    hbytes = _encode_header(header_rec, ver, maint)
    cbytes = _encode_classes(classes, ver, maint)
    rec = header_rec if isinstance(header_rec, dict) else extras.get("header_rec", {})
    nrec = 6 if ver >= 2000 else 5
    top = 0x19 + 9 * nrec + 2 + 16
    pos = top
    aux = b""
    if ver >= 2000:
        aux = extras.get("aux") or aux_header(ver, maint, rec)
        aux_at = pos
        pos += len(aux)
    preview = extras.get("preview")
    if preview is None:
        preview = preview_blob(extras.get("preview_images"), pos)
    preview_at = pos
    pos += len(preview)
    header_at = pos
    pos += len(hbytes)
    classes_at = pos
    pos += len(cbytes)
    blob, entries = _objects_blob(objects, pos)
    pos += len(blob)
    omap = object_map(entries)
    map_at = pos
    pos += len(omap)
    second_at = pos
    template = extras.get("template")
    if template is None:
        template = template_blob(ver, extras.get("measurement", 0))
    records = [(0, header_at, len(hbytes)), (1, classes_at, len(cbytes)), (2, map_at, len(omap)), (3, 0, 0)]
    tail = [(5, aux_at, len(aux))] if ver >= 2000 else []
    second = _second_header(ver, maint, second_at, records + [(4, 0, 0)] + tail, rec, extras)
    template_at = second_at + len(second)
    records = records + [(4, template_at, len(template))] + tail
    head = bytearray(TAGS[ver])
    head += bytes(5)
    head.append(maint & 0xFF)
    head.append(1)
    head += struct.pack("<I", preview_at)
    head += bytes(extras.get("app_bytes", b"\x21\xff"))
    head += struct.pack("<H", codepage)
    head += struct.pack("<i", len(records))
    for num, seek, size in records:
        head += struct.pack("<Bii", num, seek, size)
    head += struct.pack("<H", crc8(0, head) ^ LOCATOR_XOR[len(records)])
    head += SN_FILE
    out = bytearray(head)
    out += aux
    out += preview
    out += hbytes
    out += cbytes
    out += blob
    out += omap
    out += second
    out += template
    return bytes(out)


class _Stream:
    def __init__(self):
        self.buf = bytearray(MAGIC)
        self.pages = []

    def put(self, num, data):
        addr = len(self.buf)
        size = (len(data) + 0x1F) & ~0x1F
        self.buf += data
        self.buf += MAGIC[:size - len(data)]
        self.pages.append((num, size, addr))
        return addr


def _data_pages(stream, sec, next_page):
    name, data, maxsize, comp, sid = sec
    refs = []
    for start in range(0, len(data), maxsize):
        chunk = data[start:start + maxsize]
        if len(chunk) < maxsize:
            chunk = chunk + bytes(maxsize - len(chunk))
        body = compress(chunk) if comp == 2 else chunk
        num = next_page
        next_page += 1
        addr = len(stream.buf)
        psize = (32 + len(body) + 0x1F) & ~0x1F
        dsum = checksum(0, body)
        h = struct.pack("<IIIIQII", DATA_PAGE, sid, len(body), psize, start, 0, dsum)
        hsum = checksum(dsum, h)
        h = struct.pack("<IIIIQII", DATA_PAGE, sid, len(body), psize, start, hsum, dsum)
        mask = (0x4164536B ^ addr) & 0xFFFFFFFF
        mb = struct.pack("<I", mask)
        masked = bytes(b ^ mb[k & 3] for k, b in enumerate(h))
        stream.put(num, masked + body)
        refs.append((num, len(body), start))
    return refs, next_page


def _system_page(kind, data):
    body = compress(data)
    h = struct.pack("<IIIII", kind, len(data), len(body), 2, 0)
    s = checksum(checksum(0, h), body)
    h = struct.pack("<IIIII", kind, len(data), len(body), 2, s)
    return h + body + struct.pack("<IIIII", kind, 0, 0, 2, 0)


def _write_r2004(ver, header_rec, classes, objects, extras):
    maint = extras.get("maint", MAINT[ver])
    codepage = extras.get("codepage", 30)
    rec = header_rec if isinstance(header_rec, dict) else extras.get("header_rec", {})
    hbytes = _encode_header(header_rec, ver, maint)
    cbytes = _encode_classes(classes, ver, maint)
    blob, entries = _objects_blob(objects, 0)
    omap = object_map(entries)
    given = extras.get("sections", {})

    def pick(name, make):
        v = given.get(name)
        return v if v is not None else make()

    plain = []
    at = len(MAGIC)
    for name, make in (("AcDb:SummaryInfo", lambda: summary_info(ver, rec, extras.get("summary"))),
                       ("AcDb:Preview", lambda: extras.get("preview") or preview_blob(extras.get("preview_images"), at + 32)),
                       ("AcDb:AppInfo", lambda: app_info(ver)),
                       ("AcDb:AppInfoHistory", lambda: None)):
        data = pick(name, make)
        if data is None:
            continue
        if name == "AcDb:Preview":
            maxsize = max(0x400, (len(data) + 0x1F) & ~0x1F)
        else:
            maxsize = max(0x80, (len(data) + 0x7F) & ~0x7F)
        plain.append((name, data, maxsize, 1))
        at += ((len(data) + maxsize - 1) // maxsize) * ((32 + maxsize + 0x1F) & ~0x1F)
    packed = []
    fixed = {"AcDb:AcDbObjects": blob, "AcDb:Handles": omap, "AcDb:Classes": cbytes, "AcDb:Header": hbytes}
    for name, make in (("AcDb:RevHistory", lambda: None),
                       ("AcDb:AcDsPrototype_1b", lambda: None),
                       ("AcDb:AcDbObjects", None),
                       ("AcDb:ObjFreeSpace", lambda: free_space(ver, rec, len(objects))),
                       ("AcDb:Template", lambda: template_blob(ver, extras.get("measurement", 0))),
                       ("AcDb:Handles", None),
                       ("AcDb:Classes", None),
                       ("AcDb:AuxHeader", lambda: aux_header(ver, maint, rec)),
                       ("AcDb:Header", None)):
        data = fixed[name] if make is None else pick(name, make)
        if data is None:
            continue
        packed.append((name, data, PAGE_SIZE, 2))
    map_order = ["AcDb:AcDsPrototype_1b", "AcDb:AppInfoHistory", "AcDb:AppInfo", "AcDb:Preview", "AcDb:SummaryInfo", "AcDb:RevHistory",
                 "AcDb:AcDbObjects", "AcDb:ObjFreeSpace", "AcDb:Template", "AcDb:Handles", "AcDb:Classes", "AcDb:AuxHeader", "AcDb:Header"]
    present = {s[0]: s for s in plain + packed}
    ordered = [n for n in map_order if n in present]
    sid = {n: len(ordered) - k for k, n in enumerate(ordered)}
    stream = _Stream()
    refs = {}
    addrs = {}
    next_page = 1
    stream_order = ["AcDb:SummaryInfo", "AcDb:Preview", "AcDb:AppInfo", "AcDb:AppInfoHistory", "AcDb:RevHistory", "AcDb:AcDsPrototype_1b",
                    "AcDb:AcDbObjects", "AcDb:ObjFreeSpace", "AcDb:Template", "AcDb:Handles", "AcDb:Classes", "AcDb:AuxHeader", "AcDb:Header"]
    for name in stream_order:
        if name not in present:
            continue
        _, data, maxsize, comp = present[name]
        first_addr = len(stream.buf)
        r, next_page = _data_pages(stream, (name, data, maxsize, comp, sid[name]), next_page)
        refs[name] = r
        addrs[name] = first_addr if r else 0
    smap = bytearray(struct.pack("<IIIII", len(ordered) + 1, 2, PAGE_SIZE, 0, len(ordered) + 1))
    smap += struct.pack("<QIIIIII", 0, 0, PAGE_SIZE, 1, 2, 0, 0) + bytes(64)
    for name in ordered:
        _, data, maxsize, comp = present[name]
        smap += struct.pack("<QIIIIII", len(data), len(refs[name]), maxsize, 1, comp, sid[name], 0)
        smap += name.encode("ascii").ljust(64, b"\0")
        for num, dsize, start in refs[name]:
            smap += struct.pack("<IIQ", num, dsize, start)
    smap_id = next_page + 2
    pmap_id = smap_id + 1
    smap_addr = stream.put(smap_id, _system_page(SECTION_MAP, bytes(smap)))
    entries_pm = [(num, size) for num, size, _ in stream.pages] + [(pmap_id, 0)]
    pm_data = b"".join(struct.pack("<ii", n, s) for n, s in entries_pm)
    for _ in range(4):
        page = _system_page(PAGE_MAP, pm_data)
        psize = (len(page) + 0x1F) & ~0x1F
        entries_pm[-1] = (pmap_id, psize)
        new = b"".join(struct.pack("<ii", n, s) for n, s in entries_pm)
        if new == pm_data:
            break
        pm_data = new
    pmap_addr = stream.put(pmap_id, _system_page(PAGE_MAP, pm_data))
    second_addr = len(stream.buf)
    fh = bytearray(b"AcFssFcAJMB\0")
    fh += struct.pack("<IIIIIII", 0, 0x6C, 4, 0, 0, 0, 1)
    fh += struct.pack("<IQQ", pmap_id, second_addr - 0x100, second_addr)
    fh += struct.pack("<IIIIII", 0, len(stream.pages), 0x20, 0x80, 0x40, pmap_id)
    fh += struct.pack("<QIII", pmap_addr - 0x100, smap_id, pmap_id, 0)
    fh += struct.pack("<I", zlib.crc32(bytes(fh) + bytes(4)) & 0xFFFFFFFF)
    enc = bytes(a ^ b for a, b in zip(fh, MAGIC))
    out = stream.buf
    head = bytearray(TAGS[ver])
    head += bytes(5)
    head.append(maint & 0xFF)
    head.append(3)
    head += struct.pack("<I", addrs.get("AcDb:Preview", 0) + 0x20 if addrs.get("AcDb:Preview") else 0)
    app = extras.get("app_bytes", b"\x21\x00" if ver >= 2018 else b"\x21\xff")
    head += app
    head += struct.pack("<H", codepage)
    head += b"\x00" + (b"\x00\x00" if ver >= 2018 else b"\x21\xff")
    head += struct.pack("<II", 0, 0)
    head += struct.pack("<I", addrs["AcDb:SummaryInfo"] + 0x20 if addrs.get("AcDb:SummaryInfo") else 0)
    head += struct.pack("<II", 0, 0x80)
    head += struct.pack("<I", addrs["AcDb:AppInfo"] + 0x20 if addrs.get("AcDb:AppInfo") else 0)
    head += struct.pack("<I", addrs["AcDb:AppInfoHistory"] + 0x20 if addrs.get("AcDb:AppInfoHistory") else 0)
    head += struct.pack("<II", 0x202, 0x17B)
    if ver >= 2018:
        head += struct.pack("<II", 0x149, 0x149)
    head = head.ljust(0x80, b"\0")
    out[0:0x80] = head
    out[0x80:0xEC] = enc
    out[0xEC:0x100] = MAGIC[0xEC:0x100]
    out += enc
    return bytes(out)


def write_file(ver, header_rec, classes, objects, extras=None):
    extras = extras or {}
    if ver <= 2000:
        return _write_r2000(ver, header_rec, classes, objects, extras)
    if ver == 2007:
        from . import r2007
        if isinstance(classes, list):
            classes = {"items": classes}
        sections = extras.get("sections")
        if extras.get("preview_images"):
            sections = dict(sections or {})
            sections.setdefault("AcDb:Preview", preview_blob(extras["preview_images"]))
        return r2007.write_file_2007(ver, header_rec, classes, objects, maint=extras.get("maint"), extras=sections)
    return _write_r2004(ver, header_rec, classes, objects, extras)
