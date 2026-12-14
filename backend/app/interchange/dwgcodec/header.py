import struct

from .bits import BitReader, BitWriter, crc8

SN_HEADER = bytes.fromhex("cf7b1f23fdde38a95f7c68b84e6d335f")
SN_HEADER_END = bytes.fromhex("3084e0dc0221c756a0839747b192cca0")
SN_CLASSES = bytes.fromhex("8da1c4b8c4a9f8c5c0dcf45fe7cfb68a")
SN_CLASSES_END = bytes.fromhex("725e3b473b56073a3f230ba018304975")

ZERO3 = (0.0, 0.0, 0.0)

DEFAULTS = {
    "UNKNOWN_BD1": 412148564080.0, "UNKNOWN_BD2": 1.0, "UNKNOWN_BD3": 1.0, "UNKNOWN_BD4": 1.0, "UNKNOWN_BL1": 24,
    "REGENMODE": 1, "FILLMODE": 1, "PSLTSCALE": 1, "USRTIMER": 1, "SPLFRAME": 0, "MIRRTEXT": 0, "WORLDVIEW": 1,
    "TILEMODE": 1, "VISRETAIN": 1, "PROXYGRAPHICS": 1, "TREEDEPTH": 3020, "LUNITS": 2, "LUPREC": 4, "AUPREC": 0, "ATTMODE": 1,
    "SPLINESEGS": 8, "SURFU": 6, "SURFV": 6, "SURFTYPE": 6, "SURFTAB1": 6, "SURFTAB2": 6, "SPLINETYPE": 6, "SHADEDGE": 3,
    "SHADEDIF": 70, "MAXACTVP": 64, "ISOLINES": 4, "TEXTQLTY": 50, "LTSCALE": 1.0, "TEXTSIZE": 2.5, "TRACEWID": 1.0,
    "SKETCHINC": 1.0, "CHAMFERA": 0.0, "FACETRES": 0.5, "CMLSCALE": 1.0, "CELTSCALE": 1.0, "MENUNAME": "acad",
    "CECOLOR": {"index": 256, "rgb": 0xC0000000, "flag": 0}, "PSVPSCALE": 0.0,
    "PUCSXDIR": (1.0, 0.0, 0.0), "PUCSYDIR": (0.0, 1.0, 0.0), "UCSXDIR": (1.0, 0.0, 0.0), "UCSYDIR": (0.0, 1.0, 0.0),
    "PEXTMIN": (1e20, 1e20, 1e20), "PEXTMAX": (-1e20, -1e20, -1e20), "EXTMIN": (1e20, 1e20, 1e20), "EXTMAX": (-1e20, -1e20, -1e20),
    "PLIMMAX": (12.0, 9.0), "LIMMAX": (420.0, 297.0), "PLIMMIN": (0.0, 0.0), "LIMMIN": (0.0, 0.0),
    "DIMASO": 1, "DIMSCALE": 1.0, "DIMASZ": 2.5, "DIMEXO": 0.625, "DIMDLI": 3.75, "DIMEXE": 1.25, "DIMTXT": 2.5, "DIMCEN": 2.5,
    "DIMALTF": 25.4, "DIMLFAC": 1.0, "DIMTFAC": 1.0, "DIMGAP": 0.625, "DIMTOFL": 1, "DIMTIH": 0, "DIMTOH": 0, "DIMTAD": 1,
    "DIMZIN": 8, "DIMAZIN": 0, "DIMALTD": 2, "DIMDEC": 2, "DIMTDEC": 2, "DIMALTU": 2, "DIMALTTD": 2, "DIMLUNIT": 2,
    "DIMDSEP": 44, "DIMATFIT": 3, "DIMADEC": 0, "DIMLWD": -2, "DIMLWE": -2, "DIMJOGANG": 0.7853981633974483, "DIMFXL": 1.0,
    "DIMCLRD": {"index": 0, "rgb": 0xC1000000, "flag": 0}, "DIMCLRE": {"index": 0, "rgb": 0xC1000000, "flag": 0},
    "DIMCLRT": {"index": 0, "rgb": 0xC1000000, "flag": 0}, "DIMTFILLCLR": {"index": 0, "rgb": 0xC1000000, "flag": 0},
    "DIMALTMZF": 100.0, "DIMMZF": 100.0, "DIMARCSYM": 0,
    "TSTACKALIGN": 1, "TSTACKSIZE": 70, "FLAGS": 0x2A1D, "INSUNITS": 4, "CEPSNTYPE": 0,
    "SORTENTS": 127, "INDEXCTL": 0, "HIDETEXT": 1, "XCLIPFRAME": 0, "DIMASSOC": 2, "HALOGAP": 0,
    "OBSCUREDCOLOR": 257, "INTERSECTIONCOLOR": 257, "OBSCUREDLTYPE": 0, "INTERSECTIONDISPLAY": 0,
    "CAMERADISPLAY": 0, "UNKNOWN_BL20": 0, "UNKNOWN_BL21": 0, "UNKNOWN_BD20": 0.0, "STEPSPERSEC": 2.0, "STEPSIZE": 6.0,
    "3DDWFPREC": 2.0, "LENSLENGTH": 50.0, "CAMERAHEIGHT": 0.0, "SOLIDHIST": 0, "SHOWHIST": 1, "PSOLWIDTH": 5.0,
    "PSOLHEIGHT": 80.0, "LOFTANG1": 1.5707963267948966, "LOFTANG2": 1.5707963267948966, "LOFTMAG1": 0.0, "LOFTMAG2": 0.0,
    "LOFTPARAM": 7, "LOFTNORMALS": 1, "LATITUDE": 37.795, "LONGITUDE": -122.394, "NORTHDIRECTION": 0.0, "TIMEZONE": -8000,
    "LIGHTGLYPHDISPLAY": 1, "TILEMODELIGHTSYNCH": 1, "DWFFRAME": 2, "DGNFRAME": 2, "UNKNOWN_B20": 0,
    "INTERFERECOLOR": {"index": 1, "rgb": 0xC3000001, "flag": 0}, "CSHADOW": 0, "UNKNOWN_BD21": 0.0,
}


def _blank(kind):
    if kind in ("BD", "RD"):
        return 0.0
    if kind == "TV":
        return ""
    if kind == "P3":
        return ZERO3
    if kind == "P2":
        return (0.0, 0.0)
    if kind == "CMC":
        return {"index": 256}
    if kind in ("H", "HS"):
        return {"code": 5, "ref": 0}
    return 0


class HCodec:
    def __init__(self, mode, ver, main, strings=None, handles=None):
        self.mode = mode
        self.ver = ver
        self.m = main
        self.s = strings if strings is not None else main
        self.hs = handles if handles is not None else main
        main.strings = strings

    def _get(self, r, name, kind):
        if name in r:
            return r[name]
        v = DEFAULTS.get(name)
        if v is None:
            v = _blank(kind)
        r[name] = v
        return v

    def _num(self, r, name, kind, rd, wr):
        if self.mode == "r":
            v = rd()
            r[name] = v
            return v
        v = self._get(r, name, kind)
        wr(v)
        return v

    def B(self, r, name):
        return self._num(r, name, "B", self.m.b, self.m.b)

    def BS(self, r, name):
        return self._num(r, name, "BS", self.m.bs, self.m.bs)

    def BL(self, r, name):
        return self._num(r, name, "BL", self.m.bl, self.m.bl)

    def BLL(self, r, name):
        return self._num(r, name, "BLL", self.m.bll, self.m.bll)

    def BD(self, r, name):
        return self._num(r, name, "BD", self.m.bd, self.m.bd)

    def RC(self, r, name):
        return self._num(r, name, "RC", self.m.rc, self.m.rc)

    def RD(self, r, name):
        return self._num(r, name, "RD", self.m.rd, self.m.rd)

    def TV(self, r, name):
        ver = self.ver
        if self.mode == "r":
            v = self.m.tv(ver)
            r[name] = v
            return v
        v = self._get(r, name, "TV")
        self.m.tv(v, ver)
        return v

    def CMC(self, r, name):
        ver = self.ver
        if self.mode == "r":
            v = self.m.cmc(ver)
            r[name] = v
            return v
        v = self._get(r, name, "CMC")
        if ver >= 2004 and "rgb" not in v:
            v = dict(v)
            idx = v.get("index", 256)
            v["rgb"] = 0xC0000000 if idx >= 256 else 0xC1000000 if idx == 0 else 0xC3000000 | (idx & 0xFF)
            v.setdefault("flag", 0)
        self.m.cmc(v, ver)
        return v

    def P2(self, r, name):
        if self.mode == "r":
            v = (self.m.rd(), self.m.rd())
            r[name] = v
            return v
        v = self._get(r, name, "P2")
        self.m.rd(v[0])
        self.m.rd(v[1])
        return v

    def P3(self, r, name):
        if self.mode == "r":
            v = (self.m.bd(), self.m.bd(), self.m.bd())
            r[name] = v
            return v
        v = self._get(r, name, "P3")
        for x in v:
            self.m.bd(x)
        return v

    def _handle(self, stream, r, name):
        if self.mode == "r":
            code, n, val = stream.h()
            v = {"code": code, "ref": val}
            if n != (val.bit_length() + 7) // 8:
                v["n"] = n
            r[name] = v
            return v
        v = self._get(r, name, "H")
        if isinstance(v, int):
            v = {"code": 5, "ref": v}
        stream.h(v.get("code", 5), v.get("ref", 0), v.get("n"))
        return v

    def H(self, r, name):
        return self._handle(self.hs, r, name)

    def HS(self, r, name):
        return self._handle(self.m, r, name)


def header_vars(c, r):
    v = c.ver
    if v >= 2013:
        c.BLL(r, "REQUIREDVERSIONS")
    for k in (1, 2, 3, 4):
        c.BD(r, "UNKNOWN_BD%d" % k)
    for k in (1, 2, 3, 4):
        c.TV(r, "UNKNOWN_TV%d" % k)
    c.BL(r, "UNKNOWN_BL1")
    c.BL(r, "UNKNOWN_BL2")
    if v <= 14:
        c.BS(r, "UNKNOWN_BS1")
    if v < 2004:
        c.H(r, "VPORT_ENTITY_HEADER")
    c.B(r, "DIMASO")
    c.B(r, "DIMSHO")
    if v <= 14:
        c.B(r, "DIMSAV")
    for k in ("PLINEGEN", "ORTHOMODE", "REGENMODE", "FILLMODE", "QTEXTMODE", "PSLTSCALE", "LIMCHECK"):
        c.B(r, k)
    if v <= 14:
        c.B(r, "BLIPMODE")
    if v >= 2004:
        c.B(r, "UNKNOWN_B1")
    for k in ("USRTIMER", "SKPOLY", "ANGDIR", "SPLFRAME"):
        c.B(r, k)
    if v <= 14:
        c.B(r, "ATTREQ")
        c.B(r, "ATTDIA")
    c.B(r, "MIRRTEXT")
    c.B(r, "WORLDVIEW")
    if v <= 14:
        c.B(r, "WIREFRAME")
    for k in ("TILEMODE", "PLIMCHECK", "VISRETAIN"):
        c.B(r, k)
    if v <= 14:
        c.B(r, "DELOBJ")
    c.B(r, "DISPSILH")
    c.B(r, "PELLIPSE")
    c.BS(r, "PROXYGRAPHICS")
    if v <= 14:
        c.BS(r, "DRAGMODE")
    for k in ("TREEDEPTH", "LUNITS", "LUPREC", "AUNITS", "AUPREC"):
        c.BS(r, k)
    if v <= 14:
        c.BS(r, "OSMODE")
    c.BS(r, "ATTMODE")
    if v <= 14:
        c.BS(r, "COORDS")
    c.BS(r, "PDMODE")
    if v <= 14:
        c.BS(r, "PICKSTYLE")
    if v >= 2004:
        for k in (1, 2, 3):
            c.BL(r, "UNKNOWN_BL1%d" % k)
    for k in ("USERI1", "USERI2", "USERI3", "USERI4", "USERI5", "SPLINESEGS", "SURFU", "SURFV", "SURFTYPE", "SURFTAB1",
              "SURFTAB2", "SPLINETYPE", "SHADEDGE", "SHADEDIF", "UNITMODE", "MAXACTVP", "ISOLINES", "CMLJUST", "TEXTQLTY"):
        c.BS(r, k)
    for k in ("LTSCALE", "TEXTSIZE", "TRACEWID", "SKETCHINC", "FILLETRAD", "THICKNESS", "ANGBASE", "PDSIZE", "PLINEWID",
              "USERR1", "USERR2", "USERR3", "USERR4", "USERR5", "CHAMFERA", "CHAMFERB", "CHAMFERC", "CHAMFERD", "FACETRES",
              "CMLSCALE", "CELTSCALE"):
        c.BD(r, k)
    c.TV(r, "MENUNAME")
    for k in ("TDCREATE_DAY", "TDCREATE_MS", "TDUPDATE_DAY", "TDUPDATE_MS"):
        c.BL(r, k)
    if v >= 2004:
        for k in (4, 5, 6):
            c.BL(r, "UNKNOWN_BL1%d" % k)
    for k in ("TDINDWG_DAY", "TDINDWG_MS", "TDUSRTIMER_DAY", "TDUSRTIMER_MS"):
        c.BL(r, k)
    c.CMC(r, "CECOLOR")
    c.HS(r, "HANDSEED")
    c.H(r, "CLAYER")
    c.H(r, "TEXTSTYLE")
    c.H(r, "CELTYPE")
    if v >= 2007:
        c.H(r, "CMATERIAL")
    c.H(r, "DIMSTYLE")
    c.H(r, "CMLSTYLE")
    if v >= 2000:
        c.BD(r, "PSVPSCALE")
    for p in ("P", ""):
        c.P3(r, p + "INSBASE")
        c.P3(r, p + "EXTMIN")
        c.P3(r, p + "EXTMAX")
        c.P2(r, p + "LIMMIN")
        c.P2(r, p + "LIMMAX")
        c.BD(r, p + "ELEVATION")
        c.P3(r, p + "UCSORG")
        c.P3(r, p + "UCSXDIR")
        c.P3(r, p + "UCSYDIR")
        c.H(r, p + "UCSNAME")
        if v >= 2000:
            c.H(r, p + "UCSORTHOREF")
            c.BS(r, p + "UCSORTHOVIEW")
            c.H(r, p + "UCSBASE")
            for k in ("TOP", "BOTTOM", "LEFT", "RIGHT", "FRONT", "BACK"):
                c.P3(r, p + "UCSORG" + k)
    if v >= 2000:
        c.TV(r, "DIMPOST")
        c.TV(r, "DIMAPOST")
    if v <= 14:
        for k in ("DIMTOL", "DIMLIM", "DIMTIH", "DIMTOH", "DIMSE1", "DIMSE2", "DIMALT", "DIMTOFL", "DIMSAH", "DIMTIX", "DIMSOXD"):
            c.B(r, k)
        c.RC(r, "DIMALTD")
        c.RC(r, "DIMZIN")
        c.B(r, "DIMSD1")
        c.B(r, "DIMSD2")
        for k in ("DIMTOLJ", "DIMJUST", "DIMFIT"):
            c.RC(r, k)
        c.B(r, "DIMUPT")
        for k in ("DIMTZIN", "DIMALTZ", "DIMALTTZ", "DIMTAD"):
            c.RC(r, k)
        for k in ("DIMUNIT", "DIMAUNIT", "DIMDEC", "DIMTDEC", "DIMALTU", "DIMALTTD"):
            c.BS(r, k)
        c.H(r, "DIMTXSTY")
    for k in ("DIMSCALE", "DIMASZ", "DIMEXO", "DIMDLI", "DIMEXE", "DIMRND", "DIMDLE", "DIMTP", "DIMTM"):
        c.BD(r, k)
    if v >= 2007:
        c.BD(r, "DIMFXL")
        c.BD(r, "DIMJOGANG")
        c.BS(r, "DIMTFILL")
        c.CMC(r, "DIMTFILLCLR")
    if v >= 2000:
        for k in ("DIMTOL", "DIMLIM", "DIMTIH", "DIMTOH", "DIMSE1", "DIMSE2"):
            c.B(r, k)
        for k in ("DIMTAD", "DIMZIN", "DIMAZIN"):
            c.BS(r, k)
    if v >= 2007:
        c.BS(r, "DIMARCSYM")
    for k in ("DIMTXT", "DIMCEN", "DIMTSZ", "DIMALTF", "DIMLFAC", "DIMTVP", "DIMTFAC", "DIMGAP"):
        c.BD(r, k)
    if v <= 14:
        for k in ("DIMPOST", "DIMAPOST", "DIMBLK_T", "DIMBLK1_T", "DIMBLK2_T"):
            c.TV(r, k)
    if v >= 2000:
        c.BD(r, "DIMALTRND")
        c.B(r, "DIMALT")
        c.BS(r, "DIMALTD")
        for k in ("DIMTOFL", "DIMSAH", "DIMTIX", "DIMSOXD"):
            c.B(r, k)
    for k in ("DIMCLRD", "DIMCLRE", "DIMCLRT"):
        c.CMC(r, k)
    if v >= 2000:
        for k in ("DIMADEC", "DIMDEC", "DIMTDEC", "DIMALTU", "DIMALTTD", "DIMAUNIT", "DIMFRAC", "DIMLUNIT", "DIMDSEP",
                  "DIMTMOVE", "DIMJUST"):
            c.BS(r, k)
        c.B(r, "DIMSD1")
        c.B(r, "DIMSD2")
        for k in ("DIMTOLJ", "DIMTZIN", "DIMALTZ", "DIMALTTZ"):
            c.BS(r, k)
        c.B(r, "DIMUPT")
        c.BS(r, "DIMATFIT")
    if v >= 2007:
        c.B(r, "DIMFXLON")
    if v >= 2010:
        c.B(r, "DIMTXTDIRECTION")
        c.BD(r, "DIMALTMZF")
        c.TV(r, "DIMALTMZS")
        c.BD(r, "DIMMZF")
        c.TV(r, "DIMMZS")
    if v >= 2000:
        for k in ("DIMTXSTY", "DIMLDRBLK", "DIMBLK", "DIMBLK1", "DIMBLK2"):
            c.H(r, k)
    if v >= 2007:
        for k in ("DIMLTYPE", "DIMLTEX1", "DIMLTEX2"):
            c.H(r, k)
    if v >= 2000:
        c.BS(r, "DIMLWD")
        c.BS(r, "DIMLWE")
    for k in ("BLOCK_CONTROL", "LAYER_CONTROL", "STYLE_CONTROL", "LTYPE_CONTROL", "VIEW_CONTROL", "UCS_CONTROL",
              "VPORT_CONTROL", "APPID_CONTROL", "DIMSTYLE_CONTROL"):
        c.H(r, k)
    if v <= 2000:
        c.H(r, "VX_CONTROL")
    for k in ("DICT_ACAD_GROUP", "DICT_ACAD_MLINESTYLE", "DICT_NAMED_OBJECTS"):
        c.H(r, k)
    if v >= 2000:
        c.BS(r, "TSTACKALIGN")
        c.BS(r, "TSTACKSIZE")
        c.TV(r, "HYPERLINKBASE")
        c.TV(r, "STYLESHEET")
        for k in ("DICT_LAYOUTS", "DICT_PLOTSETTINGS", "DICT_PLOTSTYLES"):
            c.H(r, k)
    if v >= 2004:
        c.H(r, "DICT_MATERIALS")
        c.H(r, "DICT_COLORS")
    if v >= 2007:
        c.H(r, "DICT_VISUALSTYLE")
    if v >= 2013:
        c.H(r, "UNKNOWN_H1")
    if v >= 2000:
        c.BL(r, "FLAGS")
        c.BS(r, "INSUNITS")
        if c.BS(r, "CEPSNTYPE") == 3:
            c.H(r, "CPSNID")
        c.TV(r, "FINGERPRINTGUID")
        c.TV(r, "VERSIONGUID")
    if v >= 2004:
        for k in ("SORTENTS", "INDEXCTL", "HIDETEXT", "XCLIPFRAME", "DIMASSOC", "HALOGAP"):
            c.RC(r, k)
        c.BS(r, "OBSCUREDCOLOR")
        c.BS(r, "INTERSECTIONCOLOR")
        c.RC(r, "OBSCUREDLTYPE")
        c.RC(r, "INTERSECTIONDISPLAY")
        c.TV(r, "PROJECTNAME")
    for k in ("BLOCK_PAPER_SPACE", "BLOCK_MODEL_SPACE", "LTYPE_BYLAYER", "LTYPE_BYBLOCK", "LTYPE_CONTINUOUS"):
        c.H(r, k)
    if v >= 2007:
        c.B(r, "CAMERADISPLAY")
        c.BL(r, "UNKNOWN_BL20")
        c.BL(r, "UNKNOWN_BL21")
        c.BD(r, "UNKNOWN_BD20")
        for k in ("STEPSPERSEC", "STEPSIZE", "3DDWFPREC", "LENSLENGTH", "CAMERAHEIGHT"):
            c.BD(r, k)
        c.RC(r, "SOLIDHIST")
        c.RC(r, "SHOWHIST")
        for k in ("PSOLWIDTH", "PSOLHEIGHT", "LOFTANG1", "LOFTANG2", "LOFTMAG1", "LOFTMAG2"):
            c.BD(r, k)
        c.BS(r, "LOFTPARAM")
        c.RC(r, "LOFTNORMALS")
        for k in ("LATITUDE", "LONGITUDE", "NORTHDIRECTION"):
            c.BD(r, k)
        c.BL(r, "TIMEZONE")
        for k in ("LIGHTGLYPHDISPLAY", "TILEMODELIGHTSYNCH", "DWFFRAME", "DGNFRAME"):
            c.RC(r, k)
        c.B(r, "UNKNOWN_B20")
        c.CMC(r, "INTERFERECOLOR")
        for k in ("INTERFEREOBJVS", "INTERFEREVPVS", "DRAGVS"):
            c.H(r, k)
        c.RC(r, "CSHADOW")
        c.BD(r, "UNKNOWN_BD21")


def _extra_long(ver, maint):
    return ver >= 2018 or ver >= 2010 and maint > 3


def _rest(rd):
    n = rd.end - rd.pos
    if n <= 0:
        return None
    return list(rd.rawbits(n))


def _put_rest(w, rest):
    if rest:
        w.rawbits(rest[0], rest[1])


def _string_stream(data, endbit):
    rd = BitReader(data, endbit - 1, endbit)
    if not rd.b():
        return None, endbit - 1, False
    p = endbit - 17
    size = struct.unpack("<H", BitReader(data, p, p + 16).raw(2))[0]
    big = False
    if size & 0x8000:
        p -= 16
        hi = struct.unpack("<H", BitReader(data, p, p + 16).raw(2))[0]
        size = (size & 0x7FFF) | (hi << 15)
        big = True
    return BitReader(data, p - size, p), p - size, big


def _put_strings(w, sw, big=False):
    sbits = sw.pos
    data = sw.getvalue()
    w.rawbits(sbits, data)
    if sbits >= 0x8000 or big:
        w.rs((sbits >> 15) & 0xFFFF)
        w.rs((sbits & 0x7FFF) | 0x8000)
    else:
        w.rs(sbits)
    w.b(1)


def _split_read(data, ver, body):
    bitsize = struct.unpack_from("<I", data, 0)[0]
    strings, sstart, big = _string_stream(data, bitsize)
    main = BitReader(data, 32, sstart)
    handles = BitReader(data, bitsize, len(data) * 8)
    rec = {}
    if strings is not None:
        main.strings = strings
    body(main, strings, handles, rec)
    rec["_main_rest"] = _rest(main)
    if strings is not None:
        rec["_str_rest"] = _rest(strings)
        if big:
            rec["_str_big"] = True
    else:
        rec["_nostrings"] = True
    rec["_hdl_rest"] = _rest(handles)
    return rec


def _split_write(rec, ver, body):
    main = BitWriter()
    sw = BitWriter()
    hw = BitWriter()
    main.rl(0)
    body(main, sw, hw, rec)
    _put_rest(main, rec.get("_main_rest"))
    if rec.get("_nostrings"):
        main.b(0)
    else:
        _put_rest(sw, rec.get("_str_rest"))
        _put_strings(main, sw, rec.get("_str_big", False))
    bitsize = main.pos
    main.rl_at(0, bitsize)
    main.append(hw)
    rest = rec.get("_hdl_rest")
    if rest:
        main.rawbits(rest[0], rest[1])
    else:
        main.align()
    return main.getvalue()


def _frame_read(buf, ver, maint, sentinel):
    if buf[:16] != sentinel:
        raise ValueError("section sentinel missing")
    size = struct.unpack_from("<I", buf, 16)[0]
    p = 20
    hi = None
    if _extra_long(ver, maint):
        hi = struct.unpack_from("<I", buf, p)[0]
        p += 4
    data = buf[p:p + size]
    crc = struct.unpack_from("<H", buf, p + size)[0]
    tail = buf[p + size + 18:]
    return data, hi, crc, crc8(0xC0C1, buf[16:p + size]) == crc, tail


def _frame_write(data, ver, maint, sentinel, end_sentinel, hi=None, tail=b""):
    out = bytearray(sentinel)
    out += struct.pack("<I", len(data))
    if _extra_long(ver, maint):
        out += struct.pack("<I", hi or 0)
    out += data
    out += struct.pack("<H", crc8(0xC0C1, out[16:]))
    out += end_sentinel
    if ver >= 2004 and tail is None:
        tail = bytes(8)
    out += tail or b""
    return bytes(out)


def decode_header(buf, ver, maint=0):
    data, hi, crc, ok, tail = _frame_read(buf, ver, maint, SN_HEADER)
    if ver >= 2007:
        def body(m, s, h, rec):
            header_vars(HCodec("r", ver, m, s, h), rec)
        rec = _split_read(data, ver, body)
    else:
        rd = BitReader(data)
        rec = {}
        header_vars(HCodec("r", ver, rd), rec)
        rec["_main_rest"] = _rest(rd)
    rec["_hi"] = hi
    rec["_tail"] = tail
    if not ok:
        rec["_crc"] = crc
    return rec


def encode_header(rec, ver, maint=0):
    if ver >= 2007:
        def body(m, s, h, r):
            header_vars(HCodec("w", ver, m, s, h), r)
        data = _split_write(rec, ver, body)
    else:
        w = BitWriter()
        header_vars(HCodec("w", ver, w), rec)
        rest = rec.get("_main_rest")
        if rest:
            w.rawbits(rest[0], rest[1])
        else:
            w.align()
        data = w.getvalue()
    return _frame_write(data, ver, maint, SN_HEADER, SN_HEADER_END, rec.get("_hi"), rec.get("_tail", b""))


def class_item(c, r):
    v = c.ver
    c.BS(r, "num")
    c.BS(r, "proxy")
    c.TV(r, "app")
    c.TV(r, "cpp")
    c.TV(r, "dxf")
    c.B(r, "zombie")
    c.BS(r, "itemclass")
    if v >= 2004:
        c.BL(r, "count")
        c.BL(r, "dwgver")
        c.BL(r, "maint")
        c.BL(r, "unk1")
        c.BL(r, "unk2")


def classes_body(c, r):
    if c.ver >= 2004:
        c.BS(r, "maxnum")
        c.RC(r, "rc1")
        c.RC(r, "rc2")
        c.B(r, "flag")
    if c.mode == "r":
        items = []
        r["items"] = items
        m = c.m
        while True:
            if c.ver >= 2004 and items and items[-1]["num"] >= r["maxnum"]:
                break
            if m.remaining() < 8:
                break
            save = m.pos
            item = {}
            try:
                class_item(c, item)
            except (IndexError, ValueError):
                m.pos = save
                break
            items.append(item)
    else:
        for item in r.get("items", []):
            class_item(c, item)


def decode_classes(buf, ver, maint=0):
    data, hi, crc, ok, tail = _frame_read(buf, ver, maint, SN_CLASSES)
    if ver >= 2007:
        def body(m, s, h, rec):
            classes_body(HCodec("r", ver, m, s, h), rec)
        rec = _split_read(data, ver, body)
    else:
        rd = BitReader(data)
        rec = {}
        classes_body(HCodec("r", ver, rd), rec)
        rec["_main_rest"] = _rest(rd)
    rec["_hi"] = hi
    rec["_tail"] = tail
    if not ok:
        rec["_crc"] = crc
    return rec


def encode_classes(rec, ver, maint=0):
    if ver >= 2004 and "maxnum" not in rec:
        rec["maxnum"] = max([it["num"] for it in rec.get("items", [])] or [499])
        rec.setdefault("rc1", 0)
        rec.setdefault("rc2", 0)
        rec.setdefault("flag", 1)
    if ver >= 2007:
        def body(m, s, h, r):
            classes_body(HCodec("w", ver, m, s, h), r)
        data = _split_write(rec, ver, body)
    else:
        w = BitWriter()
        classes_body(HCodec("w", ver, w), rec)
        rest = rec.get("_main_rest")
        if rest:
            w.rawbits(rest[0], rest[1])
        else:
            w.align()
        data = w.getvalue()
    tail = rec.get("_tail")
    return _frame_write(data, ver, maint, SN_CLASSES, SN_CLASSES_END, rec.get("_hi"), tail if "_tail" in rec else None)


DXF_INTS = ("LUNITS", "LUPREC", "AUNITS", "AUPREC", "ANGDIR", "PDMODE", "FILLMODE", "MIRRTEXT", "ATTMODE", "PLINEGEN", "SPLINESEGS",
            "LIMCHECK", "PLIMCHECK", "PSLTSCALE", "TILEMODE", "ORTHOMODE", "QTEXTMODE", "REGENMODE", "USRTIMER", "SKPOLY", "SPLFRAME",
            "WORLDVIEW", "VISRETAIN", "SURFU", "SURFV", "SURFTYPE", "SURFTAB1", "SURFTAB2", "SPLINETYPE", "SHADEDGE", "SHADEDIF",
            "UNITMODE", "MAXACTVP", "ISOLINES", "CMLJUST", "TREEDEPTH", "USERI1", "USERI2", "USERI3", "USERI4", "USERI5", "ATTREQ",
            "ATTDIA", "BLIPMODE", "DRAGMODE", "OSMODE", "COORDS", "PICKSTYLE", "DELOBJ", "DISPSILH", "PELLIPSE", "PROXYGRAPHICS",
            "DIMASO", "DIMSHO", "DIMTOL", "DIMLIM", "DIMTIH", "DIMTOH", "DIMSE1", "DIMSE2", "DIMTAD", "DIMZIN", "DIMAZIN", "DIMALT",
            "DIMALTD", "DIMTOFL", "DIMSAH", "DIMTIX", "DIMSOXD", "DIMSD1", "DIMSD2", "DIMTOLJ", "DIMJUST", "DIMUPT", "DIMTZIN",
            "DIMALTZ", "DIMALTTZ", "DIMAUNIT", "DIMDEC", "DIMTDEC", "DIMALTU", "DIMALTTD", "DIMADEC", "DIMFRAC", "DIMLUNIT",
            "DIMDSEP", "DIMTMOVE", "DIMATFIT", "INSUNITS")
DXF_REALS = ("LTSCALE", "TEXTSIZE", "TRACEWID", "SKETCHINC", "FILLETRAD", "THICKNESS", "ANGBASE", "PDSIZE", "PLINEWID", "USERR1",
             "USERR2", "USERR3", "USERR4", "USERR5", "CHAMFERA", "CHAMFERB", "CHAMFERC", "CHAMFERD", "FACETRES", "CMLSCALE",
             "CELTSCALE", "ELEVATION", "PELEVATION", "PSVPSCALE", "DIMSCALE", "DIMASZ", "DIMEXO", "DIMDLI", "DIMEXE", "DIMRND",
             "DIMDLE", "DIMTP", "DIMTM", "DIMTXT", "DIMCEN", "DIMTSZ", "DIMALTF", "DIMLFAC", "DIMTVP", "DIMTFAC", "DIMGAP",
             "DIMALTRND")
DXF_POINTS = ("INSBASE", "EXTMIN", "EXTMAX", "LIMMIN", "LIMMAX", "UCSORG", "UCSXDIR", "UCSYDIR", "PINSBASE", "PEXTMIN", "PEXTMAX",
              "PLIMMIN", "PLIMMAX", "PUCSORG", "PUCSXDIR", "PUCSYDIR")
DXF_TEXTS = ("MENUNAME", "DIMPOST", "DIMAPOST")
DXF_NAMES = (("CLAYER", "LAYER"), ("TEXTSTYLE", "STYLE"), ("CELTYPE", "LTYPE"), ("DIMSTYLE", "DIMSTYLE"), ("CMLSTYLE", "MLINESTYLE"),
             ("UCSNAME", "UCS"), ("PUCSNAME", "UCS"), ("DIMTXSTY", "STYLE"))
DXF_COLORS = ("CECOLOR", "DIMCLRD", "DIMCLRE", "DIMCLRT")
OLD_DIMUNIT = {1: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 4, 7: 5, 8: 6}


def _plain(v):
    if isinstance(v, bool):
        return int(v)
    return v


def dxf_values(rec, name_of=None) -> dict:
    out = {}
    for k in DXF_INTS:
        v = rec.get(k)
        if isinstance(v, (int, bool)):
            out["$" + k] = int(v)
    for k in DXF_REALS:
        v = rec.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) < 1e20:
            out["$" + k] = float(v)
    for k in DXF_POINTS:
        v = rec.get(k)
        if isinstance(v, (tuple, list)) and len(v) in (2, 3) and all(isinstance(x, (int, float)) and abs(x) < 1e20 for x in v):
            out["$" + k] = tuple(float(x) for x in v)
    if "$EXTMIN" in out and "$EXTMAX" not in out or "$EXTMAX" in out and "$EXTMIN" not in out:
        out.pop("$EXTMIN", None)
        out.pop("$EXTMAX", None)
    for k in DXF_TEXTS:
        v = rec.get(k)
        if isinstance(v, str):
            out["$MENU" if k == "MENUNAME" else "$" + k] = v
    for k in DXF_COLORS:
        v = rec.get(k)
        idx = v.get("index") if isinstance(v, dict) else v
        rgb = v.get("rgb") if isinstance(v, dict) else None
        if isinstance(rgb, int) and rgb >> 24 in (0xC0, 0xC1, 0xC3):
            idx = {0xC0: 256, 0xC1: 0}.get(rgb >> 24, rgb & 0xFF)
        elif isinstance(rgb, int) and rgb >> 24 == 0xC2 and not idx:
            continue
        if isinstance(idx, int) and 0 <= idx <= 257:
            out["$" + k] = idx
    if "DIMUNIT" in rec and "DIMLUNIT" not in rec and rec["DIMUNIT"] in OLD_DIMUNIT:
        out["$DIMLUNIT"] = OLD_DIMUNIT[rec["DIMUNIT"]]
    if "DIMFIT" in rec and "DIMATFIT" not in rec and isinstance(rec["DIMFIT"], int):
        fit = rec["DIMFIT"]
        out["$DIMATFIT"] = min(fit, 3)
        out["$DIMTMOVE"] = {4: 1, 5: 2}.get(fit, 0)
    if name_of is not None:
        for k, table in DXF_NAMES:
            if k in rec:
                name = name_of(rec[k], table)
                if name:
                    out["$" + k] = name
    return {k: _plain(v) for k, v in out.items()}
