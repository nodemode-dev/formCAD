import collections
import math

from ezdxf.math import OCS, Vec3

from app.interchange.dwgcodec import header as HD
from app.interchange.dwgcodec import tables as TB
from app.interchange.dwgcodec.bits import BitWriter
from app.interchange.dwgcodec.dual import FIXED_TYPES

VERSIONS = (2000, 2004, 2007, 2010, 2013, 2018)
NUM = {}
for _k, _v in sorted(FIXED_TYPES.items()):
    NUM.setdefault(_v, _k)
LWEIGHTS = (0, 5, 9, 13, 15, 18, 20, 25, 30, 35, 40, 50, 53, 60, 70, 80, 90, 100, 106, 120, 140, 158, 200, 211)
ODBX = "ObjectDBX Classes"
CLASSES = {
    "ACDBDICTIONARYWDFLT": ("AcDbDictionaryWithDefault", ODBX, 0, False, 22, 42),
    "ACDBPLACEHOLDER": ("AcDbPlaceHolder", ODBX, 0, False, 22, 42),
    "LAYOUT": ("AcDbLayout", ODBX, 0, False, 22, 42),
    "DICTIONARYVAR": ("AcDbDictionaryVar", ODBX, 0, False, 20, 0),
    "TABLESTYLE": ("AcDbTableStyle", ODBX, 4095, False, 25, 20),
    "MATERIAL": ("AcDbMaterial", ODBX, 1153, False, 23, 14),
    "VISUALSTYLE": ("AcDbVisualStyle", ODBX, 4095, False, 26, 0),
    "SCALE": ("AcDbScale", ODBX, 1153, False, 27, 1),
    "MLEADERSTYLE": ("AcDbMLeaderStyle", "ACDB_MLEADERSTYLE_CLASS", 4095, False, 33, 329),
    "CELLSTYLEMAP": ("AcDbCellStyleMap", ODBX, 1152, False, 27, 1),
    "SORTENTSTABLE": ("AcDbSortentsTable", ODBX, 0, False, 20, 0),
    "WIPEOUT": ("AcDbWipeout", "WipeOut", 2175, True, 33, 329),
    "WIPEOUTVARIABLES": ("AcDbWipeoutVariables", "WipeOut", 0, False, 25, 0),
    "MULTILEADER": ("AcDbMLeader", "ACDB_MLEADER_CLASS", 1025, True, 33, 329),
    "RASTERVARIABLES": ("AcDbRasterVariables", "ISM", 0, False, 20, 0),
    "IMAGEDEF": ("AcDbRasterImageDef", "ISM", 0, False, 20, 0),
    "IMAGEDEF_REACTOR": ("AcDbRasterImageDefReactor", "ISM", 1, False, 20, 0),
    "IMAGE": ("AcDbRasterImage", "ISM", 2175, True, 20, 0),
    "DBCOLOR": ("AcDbColor", ODBX, 0, False, 23, 14),
    "PDFDEFINITION": ("AcDbPdfDefinition", ODBX, 1153, False, 26, 0),
    "PDFUNDERLAY": ("AcDbPdfReference", ODBX, 4095, True, 26, 0),
    "SPATIAL_FILTER": ("AcDbSpatialFilter", ODBX, 0, False, 20, 0),
    "MESH": ("AcDbSubDMesh", ODBX, 0, True, 29, 0),
    "ARC_DIMENSION": ("AcDbArcDimension", ODBX, 1025, True, 25, 0),
    "LARGE_RADIAL_DIMENSION": ("AcDbRadialDimensionLarge", ODBX, 1025, True, 25, 0),
    "GEODATA": ("AcDbGeoData", ODBX, 4095, False, 27, 0),
}
ALWAYS = ("ACDBDICTIONARYWDFLT", "ACDBPLACEHOLDER", "LAYOUT")
DIMS = {0: "DIMENSION_LINEAR", 1: "DIMENSION_ALIGNED", 2: "DIMENSION_ANG2LN", 3: "DIMENSION_DIAMETER", 4: "DIMENSION_RADIUS",
        5: "DIMENSION_ANG3PT", 6: "DIMENSION_ORDINATE"}
TABLES = (("BLOCK_CONTROL", "block_records", "BLOCK_HEADER"), ("LAYER_CONTROL", "layers", "LAYER"), ("STYLE_CONTROL", "styles", "STYLE"),
          ("LTYPE_CONTROL", "linetypes", "LTYPE"), ("VIEW_CONTROL", "views", "VIEW"), ("UCS_CONTROL", "ucs", "UCS"),
          ("VPORT_CONTROL", "viewports", "VPORT"), ("APPID_CONTROL", "appids", "APPID"), ("DIMSTYLE_CONTROL", "dimstyles", "DIMSTYLE"))


def _hx(v) -> int:
    if v is None or v == "":
        return 0
    if isinstance(v, int):
        return v
    try:
        return int(str(v), 16)
    except ValueError:
        return 0


def _g(e, key, dv=None):
    try:
        v = e.dxf.get(key)
    except AttributeError:
        return dv
    return dv if v is None else v


class _D:
    def __init__(self, e):
        self.e = e
        self.n = e.dxf

    def get(self, key, dv=None):
        return _g(self.e, key, dv)

    def is_supported(self, key) -> bool:
        return self.n.is_supported(key)

    def hasattr(self, key) -> bool:
        try:
            return self.n.hasattr(key)
        except AttributeError:
            return False

    def __getattr__(self, key):
        return getattr(self.n, key)


def _caret(s) -> str:
    s = str(s or "")
    if "^" not in s:
        return s
    out = []
    i = 0
    while i < len(s):
        ch = s[i]
        if ch == "^" and i + 1 < len(s):
            nx = s[i + 1]
            if nx == " ":
                out.append("^")
                i += 2
                continue
            if "@" <= nx <= "_":
                out.append(chr(ord(nx) - 64))
                i += 2
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def _p3(v) -> tuple:
    v = tuple(v) if v is not None else (0.0, 0.0, 0.0)
    return (float(v[0]), float(v[1]), float(v[2]) if len(v) > 2 else 0.0)


def _p2(v) -> tuple:
    return (float(v[0]), float(v[1]))


def _rad(deg) -> float:
    return math.radians(float(deg or 0.0))


def _lw(v) -> int:
    v = int(v if v is not None else -1)
    if v == -1:
        return 29
    if v == -2:
        return 30
    if v == -3 or v < 0:
        return 31
    best = min(range(len(LWEIGHTS)), key=lambda i: abs(LWEIGHTS[i] - v))
    return best


def _soft(own: int, ref: int) -> dict:
    if ref and ref == own + 1:
        return {"code": 6, "ref": ref}
    if ref and ref == own - 1:
        return {"code": 8, "ref": ref}
    return {"code": 4, "ref": ref}


class Graph:
    def __init__(self, ver):
        self.ver = ver
        self.recs = {}
        self.header = {}
        self.classes = {"items": []}
        self.classmap = {}
        self.skipped = collections.Counter()

    def objects(self) -> list:
        return [self.recs[h] for h in sorted(self.recs)]


class Builder:
    def __init__(self, doc, ver: int):
        if ver not in VERSIONS:
            raise ValueError("DWG version %s is not written" % ver)
        self.doc = doc
        self.ver = ver
        self.g = Graph(ver)
        self.recs = self.g.recs
        self.db = doc.entitydb
        top = 0
        for h in self.db.keys():
            top = max(top, _hx(h))
        self.seed = max(top + 1, _hx(doc.header.get("$HANDSEED", "0")))
        self.cnum = {}
        self.ccount = collections.Counter()
        self.names = {"layers": {}, "linetypes": {}, "styles": {}, "dimstyles": {}, "appids": {}, "block_records": {}}
        self.controls = {}
        self.model = 0
        self.paper = 0
        self.inserts = collections.defaultdict(list)

    def new_handle(self) -> int:
        h = self.seed
        self.seed += 1
        return h

    def tnum(self, name: str) -> int:
        if name in NUM and not (name in ("LAYOUT", "PLACEHOLDER") and self.ver < 2004):
            self.ccount[name] += 1
            return NUM[name]
        if name == "PLACEHOLDER":
            name = "ACDBPLACEHOLDER"
        if name not in self.cnum:
            self.cnum[name] = 500 + len(self.cnum)
        self.ccount[name] += 1
        return self.cnum[name]

    def base(self, name: str, h: int, owner: int, entity: bool = False, e=None) -> dict:
        rec = {"type": self.tnum(name), "_name": name, "_entity": entity, "handle": h, "eed": [], "reactor_handles": [], "xdic": 0}
        if not entity:
            rec["owner"] = {"code": 4, "ref": owner}
        if e is not None:
            self.extras(rec, e)
        return rec

    def extras(self, rec: dict, e) -> None:
        h = rec["handle"]
        try:
            rs = e.get_reactors()
        except AttributeError:
            rs = []
        rec["reactor_handles"] = [{"code": 4, "ref": _hx(r)} for r in rs if _hx(r) in self.db_handles]
        if getattr(e, "has_extension_dict", False):
            try:
                xd = _hx(e.get_extension_dict().dictionary.dxf.handle)
            except AttributeError:
                xd = 0
            if xd in self.db_handles:
                rec["xdic"] = {"code": 3, "ref": xd}
        rec["eed"] = self.eed(e)
        rec["handle"] = h

    def eed(self, e) -> list:
        xd = getattr(e, "xdata", None)
        if not xd or not getattr(xd, "data", None):
            return []
        out = []
        for app, tags in xd.data.items():
            ah = self.names["appids"].get(str(app).upper())
            if not ah:
                continue
            data = self.eed_bytes(tags)
            if data is None or len(data) > 0x7FFF:
                continue
            out.append({"app": {"code": 5, "ref": ah}, "data": data})
        return out

    def eed_bytes(self, tags):
        import struct

        out = bytearray()
        for t in tags:
            code, v = t.code, t.value
            if code == 1001:
                continue
            k = code - 1000
            if not 0 <= k <= 71:
                return None
            out.append(k)
            if code == 1000:
                s = str(v)
                if self.ver >= 2007:
                    out += struct.pack("<H", len(s)) + s.encode("utf-16-le")
                else:
                    b = s.encode("cp1252", "replace")[:255]
                    out += bytes([len(b)]) + struct.pack("<H", 30) + b
            elif code == 1002:
                out.append(1 if str(v).strip() == "}" else 0)
            elif code in (1003, 1005):
                hv = _hx(v) if code == 1005 else self.names["layers"].get(str(v).upper(), self.names["layers"].get("0", 0))
                out += hv.to_bytes(8, "big")
            elif code == 1004:
                b = bytes(v) if not isinstance(v, str) else bytes.fromhex(v)
                out += bytes([len(b)]) + b
            elif 1010 <= code <= 1013:
                out += struct.pack("<3d", *_p3(v))
            elif 1040 <= code <= 1042:
                out += struct.pack("<d", float(v))
            elif code == 1070:
                out += struct.pack("<h", int(v))
            elif code == 1071:
                out += struct.pack("<i", int(v))
            else:
                return None
        return bytes(out)

    def entity(self, e, name: str, owner: int) -> dict:
        h = _hx(e.dxf.handle)
        rec = self.base(name, h, owner, True, e)
        if owner == self.model and name not in ("ATTRIB", "VERTEX", "SEQEND"):
            rec["entmode"] = 2
        elif owner == self.paper and self.paper:
            rec["entmode"] = 1
        else:
            rec["entmode"] = 0
            rec["owner"] = {"code": 4, "ref": owner}
        d = _D(e)
        rec["layer"] = self.layer_h(d.get("layer", "0"))
        lt = str(d.get("linetype", "BYLAYER") or "BYLAYER")
        u = lt.upper()
        if u == "BYLAYER":
            rec["ltype_flags"] = 0
        elif u == "BYBLOCK":
            rec["ltype_flags"] = 1
        elif u == "CONTINUOUS":
            rec["ltype_flags"] = 2
        else:
            hlt = self.names["linetypes"].get(u)
            if hlt:
                rec["ltype_flags"] = 3
                rec["ltype"] = hlt
            else:
                rec["ltype_flags"] = 0
        rec["color"] = self.enc(d.get("color", 256), d.get("true_color"), d.get("transparency"))
        rec["ltype_scale"] = float(d.get("ltscale", 1.0))
        rec["invisible"] = 1 if d.get("invisible", 0) else 0
        rec["lineweight"] = _lw(d.get("lineweight", -1))
        ps = _hx(d.get("plotstyle_handle", "0"))
        pe = int(d.get("plotstyle_enum", 0) or 0)
        if ps in self.db_handles:
            pe = 3
        rec["plotstyle_flags"] = pe if pe in (0, 1, 2) else 3 if ps in self.db_handles else 0
        if rec["plotstyle_flags"] == 3:
            rec["plotstyle"] = ps
        mat = _hx(d.get("material_handle", "0"))
        mf = 0
        if mat in self.db_handles and self.ver >= 2007:
            mname = self.material_names().get(mat, "")
            mf = 0 if mname == "BYLAYER" else 1 if mname == "BYBLOCK" else 3
        rec["material_flags"] = mf
        if mf == 3:
            rec["material"] = mat
        rec["shadow"] = int(d.get("shadow_mode", 0)) if d.is_supported("shadow_mode") else 0
        if self.ver < 2004:
            rec["nolinks"] = 1
        return rec

    def material_names(self) -> dict:
        m = getattr(self, "_mat", None)
        if m is None:
            m = self._mat = {}
            for e in self.db.values():
                if e.dxftype() == "MATERIAL":
                    m[_hx(e.dxf.handle)] = str(_g(e, "name", "")).upper()
        return m

    def enc(self, aci, rgb=None, alpha=None) -> dict:
        aci = int(aci if aci is not None else 256)
        if self.ver < 2004:
            return {"index": aci}
        out = {"flags": 0, "index": aci & 0x1FF}
        if rgb is not None:
            out["flags"] |= 0x8000
            out["rgb"] = 0xC2000000 | (int(rgb) & 0xFFFFFF)
        if alpha is not None:
            out["flags"] |= 0x2000
            out["alpha"] = int(alpha)
        return out

    def layer_h(self, name) -> int:
        key = str(name or "0").upper()
        h = self.names["layers"].get(key)
        if h:
            return h
        h = self.new_handle()
        rec = TB.new_record("LAYER", self.ver, name=str(name or "0"))
        rec.update(self.base("LAYER", h, self.controls["LAYER_CONTROL"]))
        rec["color"] = TB.color(self.ver, 7)
        rec["ltype"] = self.names["linetypes"].get("CONTINUOUS", 0)
        rec["plotstyle"] = self.placeholder
        self.recs[h] = rec
        self.recs[self.controls["LAYER_CONTROL"]]["entries"].append({"code": 2, "ref": h})
        self.names["layers"][key] = h
        return h

    def style_h(self, name) -> int:
        n = self.names["styles"]
        return n.get(str(name or "STANDARD").upper()) or n.get("STANDARD") or next(iter(n.values()), 0)

    def dimstyle_h(self, name) -> int:
        n = self.names["dimstyles"]
        return n.get(str(name or "STANDARD").upper()) or n.get("STANDARD") or next(iter(n.values()), 0)

    def build(self) -> Graph:
        doc = self.doc
        self.db_handles = {_hx(h) for h in self.db.keys()}
        for ctrl, attr, rname in TABLES:
            tbl = getattr(doc, attr)
            for e in tbl:
                self.names.setdefault(attr, {})[str(e.dxf.name).upper()] = _hx(e.dxf.handle)
        self.model = _hx(doc.modelspace().block_record_handle)
        self.paper = _hx(doc.paperspace().block_record_handle) if self.has_paper() else 0
        self.placeholder = self.find_placeholder()
        self.mlinestyle = self.find_mlinestyle()
        self.tables()
        if self.ver <= 2000:
            h = self.new_handle()
            self.controls["VX_CONTROL"] = h
            rec = TB.new_record("VX_CONTROL", self.ver)
            rec.update(self.base("VX_CONTROL", h, 0))
            self.recs[h] = rec
        for layout in doc.blocks:
            self.block(layout)
        if self.ver <= 2000:
            self.vx_table()
        self.objects()
        self.link_inserts()
        self.prune()
        self.header()
        self.class_section()
        return self.g

    def vx_table(self) -> None:
        ctrl = self.recs[self.controls["VX_CONTROL"]]
        vps = sorted(h for h, r in self.recs.items() if r["_name"] == "VIEWPORT")
        hs = [self.new_handle() for _ in range(len(vps) + 1)]
        for i, h in enumerate(hs):
            rec = TB.new_record("VX", self.ver, name="")
            rec.update(self.base("VX", h, ctrl["handle"]))
            vp = vps[i - 1] if i else 0
            rec["viewport"] = {"code": 4, "ref": vp}
            rec["prev_vx"] = {"code": 5, "ref": hs[i + 1] if i and i + 1 < len(hs) else 0}
            self.recs[h] = rec
            ctrl["entries"].append({"code": 2, "ref": h})
            if vp:
                self.recs[vp]["vp_header"] = {"code": 5, "ref": h}

    def has_paper(self) -> bool:
        try:
            self.doc.paperspace()
            return True
        except Exception:
            return False

    def find_mlinestyle(self) -> int:
        try:
            mls = self.doc.rootdict.get("ACAD_MLINESTYLE")
            if mls is not None:
                st = mls.get(str(self.doc.header.get("$CMLSTYLE", "Standard"))) or mls.get("Standard") or next(iter(mls.values()), None)
                if st is not None:
                    return _hx(st.dxf.handle)
        except Exception:
            pass
        return 0

    def find_placeholder(self) -> int:
        try:
            d = self.doc.rootdict.get("ACAD_PLOTSTYLENAME")
            if d is not None:
                dflt = _hx(d.dxf.get("default", "0"))
                if dflt:
                    return dflt
                for _k, v in d.items():
                    return _hx(v.dxf.handle if hasattr(v, "dxf") else v)
        except Exception:
            pass
        return 0

    def tables(self) -> None:
        doc = self.doc
        for ctrl, attr, rname in TABLES:
            tbl = getattr(doc, attr)
            hh = _hx(tbl.head.dxf.handle) if getattr(tbl, "head", None) is not None else 0
            if not hh:
                hh = self.new_handle()
            self.controls[ctrl] = hh
            rec = TB.new_record(ctrl, self.ver)
            rec.update(self.base(ctrl, hh, 0, False, tbl.head if getattr(tbl, "head", None) is not None else None))
            self.recs[hh] = rec
        for ctrl, attr, rname in TABLES:
            if rname == "BLOCK_HEADER":
                continue
            tbl = getattr(doc, attr)
            for e in tbl:
                r = getattr(self, "t_" + rname.lower())(e)
                if r is None:
                    continue
                self.recs[r["handle"]] = r
                cr = self.recs[self.controls[ctrl]]
                if rname == "LTYPE" and r["name"].upper() in ("BYLAYER", "BYBLOCK"):
                    slots = TB._CONTROL_EXTRA["LTYPE_CONTROL"]
                    cr[slots[0 if r["name"].upper() == "BYBLOCK" else 1]] = {"code": 3, "ref": r["handle"]}
                else:
                    cr["entries"].append({"code": 2, "ref": r["handle"]})

    def entry(self, rname: str, e, **fields) -> dict:
        h = _hx(e.dxf.handle)
        rec = TB.new_record(rname, self.ver, **fields)
        rec.update(self.base(rname, h, self.controls[[c for c, _a, r in TABLES if r == rname][0]], False, e))
        flags = int(e.dxf.get("flags", 0) or 0)
        rec["name"] = str(e.dxf.name)
        rec["flag64"] = 1
        rec["xdep"] = 1 if flags & 16 else 0
        return rec

    def t_layer(self, e) -> dict:
        d = _D(e)
        col = int(d.get("color", 7))
        flags = int(d.get("flags", 0))
        lw = int(d.get("lineweight", -3))
        values = (1 if flags & 1 else 0) | (2 if col < 0 else 0) | (4 if flags & 2 else 0) | (8 if flags & 4 else 0)
        values |= 16 if d.get("plot", 1) else 0
        values |= (_lw(lw) & 0x1F) << 5
        rgb = d.get("true_color")
        rec = self.entry("LAYER", e, values=values, frozen=1 if flags & 1 else 0, off=1 if col < 0 else 0,
                         frozen_new=1 if flags & 2 else 0, locked=1 if flags & 4 else 0)
        rec["color"] = TB.color(self.ver, abs(col) or 7, rgb)
        if self.ver < 2004 and col < 0:
            rec["color"] = {"index": col}
        rec["ltype"] = self.names["linetypes"].get(str(d.get("linetype", "Continuous")).upper(), self.names["linetypes"].get("CONTINUOUS", 0))
        ps = _hx(d.get("plotstyle_handle"))
        rec["plotstyle"] = ps if ps in self.db_handles else self.placeholder
        mat = _hx(d.get("material_handle"))
        rec["material"] = mat if mat in self.db_handles else 0
        return rec

    def t_style(self, e) -> dict:
        d = _D(e)
        flags = int(d.get("flags", 0))
        rec = self.entry("STYLE", e, vertical=1 if flags & 4 else 0, shapefile=1 if flags & 1 else 0,
                         fixed_height=float(d.get("height", 0.0)), width_factor=float(d.get("width", 1.0) or 1.0),
                         oblique=_rad(d.get("oblique", 0.0)), generation=int(d.get("generation_flags", 0)),
                         last_height=float(d.get("last_height", 2.5) or 2.5), font=str(d.get("font", "txt") or ""),
                         bigfont=str(d.get("bigfont", "") or ""))
        return rec

    def t_ltype(self, e) -> dict:
        d = _D(e)
        dashes = []
        total = 0.0
        texts = []
        pt = getattr(e, "pattern_tags", None)
        tags = list(pt.tags) if pt is not None and getattr(pt, "tags", None) else []
        cur = None
        for t in tags:
            if t.code == 40:
                total = float(t.value)
            elif t.code == 49:
                cur = {"length": float(t.value), "shape_code": 0, "x_offset": 0.0, "y_offset": 0.0, "scale": 1.0, "rotation": 0.0,
                       "shape_flag": 0, "shapefile": 0}
                dashes.append(cur)
            elif cur is None:
                continue
            elif t.code == 74:
                cur["shape_flag"] = int(t.value)
            elif t.code == 75:
                cur["shape_code"] = int(t.value)
            elif t.code == 340:
                cur["shapefile"] = _hx(t.value)
            elif t.code == 46:
                cur["scale"] = float(t.value)
            elif t.code == 50:
                cur["rotation"] = _rad(t.value)
            elif t.code == 44:
                cur["x_offset"] = float(t.value)
            elif t.code == 45:
                cur["y_offset"] = float(t.value)
            elif t.code == 9:
                texts.append((cur, str(t.value)))
        area = bytearray(512 if self.ver >= 2007 else 256)
        pos = 0
        for dash, s in texts:
            raw = s.encode("utf-16-le") + b"\0\0" if self.ver >= 2007 else s.encode("cp1252", "replace") + b"\0"
            if pos + len(raw) > len(area):
                dash["shape_flag"] &= ~2
                continue
            dash["shape_code"] = pos
            area[pos:pos + len(raw)] = raw
            pos += len(raw)
        if not total:
            total = sum(abs(x["length"]) for x in dashes)
        for x in dashes:
            if x["shapefile"] not in self.db_handles:
                x["shapefile"] = 0
        rec = self.entry("LTYPE", e, description=str(d.get("description", "") or ""), pattern_length=float(total),
                         alignment=65, dashes=dashes, text_area=bytes(area) if texts or self.ver < 2007 else b"")
        return rec

    def t_view(self, e) -> dict:
        d = _D(e)
        return self.entry("VIEW", e, height=float(d.get("height", 1.0)), width=float(d.get("width", 1.0)), center=_p2(d.get("center", (0, 0))),
                          target=_p3(d.get("target", (0, 0, 0))), direction=_p3(d.get("direction", (0, 0, 1))),
                          twist=_rad(d.get("view_twist", 0.0)), lens_length=float(d.get("focal_length", 50.0)),
                          front_clip=float(d.get("front_clipping", 0.0)), back_clip=float(d.get("back_clipping", 0.0)))

    def t_ucs(self, e) -> dict:
        d = _D(e)
        return self.entry("UCS", e, origin=_p3(d.get("origin", (0, 0, 0))), x_dir=_p3(d.get("xaxis", (1, 0, 0))), y_dir=_p3(d.get("yaxis", (0, 1, 0))))

    def t_vport(self, e) -> dict:
        d = _D(e)
        vm = int(d.get("view_mode", 0))
        ucsicon = int(d.get("ucs_icon", 3))
        rec = self.entry("VPORT", e, height=float(d.get("height", 1000.0)), aspect=float(d.get("aspect_ratio", 1.0)) * float(d.get("height", 1000.0)),
                         center=_p2(d.get("center", (0, 0))), target=_p3(d.get("target", (0, 0, 0))), direction=_p3(d.get("direction", (0, 0, 1))),
                         twist=_rad(d.get("view_twist", 0.0)), lens_length=float(d.get("focal_length", 50.0)),
                         front_clip=float(d.get("front_clipping", 0.0)), back_clip=float(d.get("back_clipping", 0.0)),
                         vm_1=1 if vm & 1 else 0, vm_2=1 if vm & 2 else 0, vm_4=1 if vm & 4 else 0, vm_16_off=0 if vm & 16 else 1,
                         lower_left=_p2(d.get("lower_left", (0, 0))), upper_right=_p2(d.get("upper_right", (1, 1))),
                         ucsfollow=1 if vm & 8 else 0, circle_zoom=int(d.get("circle_sides", 1000)), fast_zoom=1,
                         ucsicon_1=1 if ucsicon & 1 else 0, ucsicon_2=1 if ucsicon & 2 else 0,
                         grid_on=int(d.get("grid_on", 0)), grid_spacing=_p2(d.get("grid_spacing", (0.5, 0.5))),
                         snap_on=int(d.get("snap_on", 0)), snap_style=int(d.get("snap_style", 0)), snap_isopair=int(d.get("snap_isopair", 0)),
                         snap_rotation=_rad(d.get("snap_rotation", 0.0)), snap_base=_p2(d.get("snap_base", (0, 0))),
                         snap_spacing=_p2(d.get("snap_spacing", (0.5, 0.5))))
        rec["name"] = str(d.get("name", "*Active"))
        return rec

    def t_appid(self, e) -> dict:
        return self.entry("APPID", e)

    def t_dimstyle(self, e) -> dict:
        d = _D(e)
        rec = self.entry("DIMSTYLE", e)
        for k in list(rec):
            if not k.startswith("dim") or k.endswith("_h") or k in ("dimtxsty", "dimldrblk", "dimltype", "dimltex1", "dimltex2", "dimfit", "dimblk",
                                                                        "dimblk1", "dimblk2"):
                continue
            if not d.is_supported(k):
                continue
            v = d.get(k)
            if v is None:
                continue
            if k in ("dimclrd", "dimclre", "dimclrt", "dimtfillclr"):
                rec[k] = TB.color(self.ver, int(v)) if self.ver >= 2004 else int(v)
            elif isinstance(rec[k], float):
                rec[k] = float(v)
            elif isinstance(rec[k], str):
                rec[k] = str(v)
            else:
                rec[k] = int(v)
        if d.is_supported("dimatfit") and d.get("dimatfit") is not None:
            rec["dimfit"] = int(d.get("dimatfit"))
        if self.ver < 2000 and d.get("dimfit") is not None:
            rec["dimfit"] = int(d.get("dimfit"))
        if d.get("dimjogang") is not None:
            rec["dimjogang"] = _rad(d.get("dimjogang"))
        for src, dst in (("dimtxsty_handle", "dimtxsty"), ("dimldrblk_handle", "dimldrblk"), ("dimblk_handle", "dimblk_h"),
                         ("dimblk1_handle", "dimblk1_h"), ("dimblk2_handle", "dimblk2_h"), ("dimltype_handle", "dimltype"),
                         ("dimltex1_handle", "dimltex1"), ("dimltex2_handle", "dimltex2")):
            v = _hx(d.get(src, "0"))
            if v not in self.db_handles:
                nm = str(d.get(src[:-7], "") or "").upper()
                tbl = "linetypes" if "ltype" in src or "ltex" in src else "styles" if "txsty" in src else "block_records"
                v = self.names[tbl].get(nm, 0) if nm else 0
            rec[dst] = v
        if not rec["dimtxsty"]:
            st = d.get("dimtxsty") if d.is_supported("dimtxsty") else None
            rec["dimtxsty"] = self.style_h(st)
        return rec

    def block(self, layout) -> None:
        br = layout.block_record
        bh = _hx(br.dxf.handle)
        blk = layout.block
        end = layout.endblk
        name = str(br.dxf.name)
        flags = int(blk.dxf.get("flags", 0)) if blk is not None else 0
        ents = []
        for e in layout:
            ents.append(e)
        rec = TB.new_record("BLOCK_HEADER", self.ver)
        rec.update(self.base("BLOCK_HEADER", bh, self.controls["BLOCK_CONTROL"], False, br))
        if name[:1] == "*" and name[1:].rstrip("0123456789") != name[1:] and name[1:].rstrip("0123456789").upper() in ("D", "U", "T", "X", "E", "A",
                                                                                                                      "PAPER_SPACE"):
            name = name.rstrip("0123456789")
        rec["name"] = name
        rec["flag64"] = 1
        rec["anonymous"] = 1 if flags & 1 else 0
        rec["hasattrs"] = 1 if any(x.dxftype() == "ATTDEF" for x in ents) else 0
        rec["xref"] = 1 if flags & 4 else 0
        rec["overlaid"] = 1 if flags & 8 else 0
        rec["base"] = _p3(blk.dxf.get("base_point", (0, 0, 0))) if blk is not None else (0.0, 0.0, 0.0)
        rec["xref_path"] = str(blk.dxf.get("xref_path", "") or "") if blk is not None else ""
        rec["description"] = str(blk.dxf.get("description", "") or "") if blk is not None and blk.dxf.is_supported("description") else ""
        rec["insunits"] = int(br.dxf.get("units", 0) or 0)
        rec["explodable"] = int(br.dxf.get("explode", 1))
        rec["block_scaling"] = int(br.dxf.get("scale", 0))
        lay = _hx(br.dxf.get("layout", "0"))
        rec["layout"] = lay if lay in self.db_handles else 0
        self.recs[bh] = rec
        if bh == self.model:
            self.recs[self.controls["BLOCK_CONTROL"]]["model_space"] = {"code": 3, "ref": bh}
        elif bh == self.paper:
            self.recs[self.controls["BLOCK_CONTROL"]]["paper_space"] = {"code": 3, "ref": bh}
        else:
            self.recs[self.controls["BLOCK_CONTROL"]]["entries"].append({"code": 2, "ref": bh})
        hb = _hx(blk.dxf.handle) if blk is not None else self.new_handle()
        he = _hx(end.dxf.handle) if end is not None else self.new_handle()
        b = self.base("BLOCK", hb, bh, True, blk)
        self.place(b, bh)
        b["layer"] = self.layer_h(blk.dxf.get("layer", "0") if blk is not None else "0")
        b["name"] = str(br.dxf.name)
        b["nolinks"] = 0
        b["prev"] = b["next"] = 0
        self.recs[hb] = b
        x = self.base("ENDBLK", he, bh, True, end)
        self.place(x, bh)
        x["layer"] = self.layer_h(end.dxf.get("layer", "0") if end is not None else "0")
        x["nolinks"] = 0
        x["prev"] = x["next"] = 0
        self.recs[he] = x
        rec["block_entity"] = hb
        rec["endblk_entity"] = he
        top = []
        for e in ents:
            r = self.convert(e, bh)
            if r is not None:
                top.append(r["handle"])
        self.chain(top)
        rec["owned"] = [{"code": 3, "ref": h} for h in top]
        rec["first_entity"] = top[0] if top else 0
        rec["last_entity"] = top[-1] if top else 0

    def place(self, rec: dict, owner: int) -> None:
        if owner == self.model:
            rec["entmode"] = 2
        elif owner == self.paper and self.paper:
            rec["entmode"] = 1
        else:
            rec["entmode"] = 0
            rec["owner"] = {"code": 4, "ref": owner}

    def chain(self, hs: list) -> None:
        if self.ver >= 2004:
            return
        for i, h in enumerate(hs):
            r = self.recs[h]
            p = hs[i - 1] if i else 0
            n = hs[i + 1] if i + 1 < len(hs) else 0
            if p == h - 1 and n == h + 1:
                r["nolinks"] = 1
                r.pop("prev", None)
                r.pop("next", None)
            else:
                r["nolinks"] = 0
                r["prev"] = _soft(h, p)
                r["next"] = _soft(h, n)

    def convert(self, e, owner: int):
        t = e.dxftype()
        fn = getattr(self, "e_" + t.lower(), None)
        if fn is None:
            self.g.skipped[t] += 1
            return None
        try:
            rec = fn(e, owner)
        except (ValueError, TypeError, KeyError, AttributeError, IndexError, ZeroDivisionError) as err:
            self.g.skipped["%s (%s)" % (t, str(err)[:40])] += 1
            return None
        if rec is None:
            self.g.skipped[t] += 1
            return None
        self.recs[rec["handle"]] = rec
        return rec

    def e_line(self, e, owner):
        r = self.entity(e, "LINE", owner)
        d = _D(e)
        r["start"] = _p3(d.start)
        r["end"] = _p3(d.end)
        r["z_zero"] = 1 if r["start"][2] == 0.0 and r["end"][2] == 0.0 else 0
        r["thickness"] = float(d.get("thickness", 0.0))
        r["extrusion"] = _p3(d.get("extrusion", (0, 0, 1)))
        return r

    def e_point(self, e, owner):
        r = self.entity(e, "POINT", owner)
        d = _D(e)
        r["point"] = _p3(d.location)
        r["thickness"] = float(d.get("thickness", 0.0))
        r["extrusion"] = _p3(d.get("extrusion", (0, 0, 1)))
        r["x_angle"] = _rad(d.get("angle", 0.0))
        return r

    def e_circle(self, e, owner, name="CIRCLE"):
        r = self.entity(e, name, owner)
        d = _D(e)
        r["center"] = _p3(d.center)
        r["radius"] = float(d.radius)
        r["thickness"] = float(d.get("thickness", 0.0))
        r["extrusion"] = _p3(d.get("extrusion", (0, 0, 1)))
        return r

    def e_arc(self, e, owner):
        r = self.e_circle(e, owner, "ARC")
        r["start_angle"] = _rad(e.dxf.start_angle)
        r["end_angle"] = _rad(e.dxf.end_angle)
        return r

    def e_ellipse(self, e, owner):
        r = self.entity(e, "ELLIPSE", owner)
        d = _D(e)
        r["center"] = _p3(d.center)
        r["major_axis"] = _p3(d.major_axis)
        r["extrusion"] = _p3(d.get("extrusion", (0, 0, 1)))
        r["axis_ratio"] = float(d.ratio)
        r["start_angle"] = float(d.get("start_param", 0.0))
        r["end_angle"] = float(d.get("end_param", math.tau))
        return r

    def e_ray(self, e, owner, name="RAY"):
        r = self.entity(e, name, owner)
        r["point"] = _p3(e.dxf.start)
        r["vector"] = _p3(e.dxf.unit_vector)
        return r

    def e_xline(self, e, owner):
        return self.e_ray(e, owner, "XLINE")

    def e_3dface(self, e, owner):
        r = self.entity(e, "3DFACE", owner)
        d = _D(e)
        for k, src in (("p1", "vtx0"), ("p2", "vtx1"), ("p3", "vtx2"), ("p4", "vtx3")):
            r[k] = _p3(d.get(src, d.get("vtx2")))
        inv = int(d.get("invisible_edges", 0) or 0)
        r["invis_flags"] = inv
        r["no_flags"] = 0 if inv else 1
        r["z_zero"] = 1 if r["p1"][2] == 0.0 else 0
        return r

    def e_solid(self, e, owner, name="SOLID"):
        r = self.entity(e, name, owner)
        d = _D(e)
        v0 = _p3(d.vtx0)
        r["thickness"] = float(d.get("thickness", 0.0))
        r["elevation"] = v0[2]
        r["p1"] = v0[:2]
        r["p2"] = _p2(d.vtx1)
        r["p3"] = _p2(d.vtx2)
        r["p4"] = _p2(d.get("vtx3", d.vtx2))
        r["extrusion"] = _p3(d.get("extrusion", (0, 0, 1)))
        return r

    def e_trace(self, e, owner):
        return self.e_solid(e, owner, "TRACE")

    def e_lwpolyline(self, e, owner):
        r = self.entity(e, "LWPOLYLINE", owner)
        d = _D(e)
        rows = list(e.get_points("xyseb"))
        flag = 0
        cw = float(d.get("const_width", 0.0) or 0.0)
        el = float(d.get("elevation", 0.0) or 0.0)
        th = float(d.get("thickness", 0.0) or 0.0)
        ex = _p3(d.get("extrusion", (0, 0, 1)))
        if cw:
            flag |= 4
            r["const_width"] = cw
        if el:
            flag |= 8
            r["elevation"] = el
        if th:
            flag |= 2
            r["thickness"] = th
        if ex != (0.0, 0.0, 1.0):
            flag |= 1
            r["extrusion"] = ex
        if e.closed:
            flag |= 512
        if int(d.get("flags", 0)) & 128:
            flag |= 256
        r["points"] = [(float(p[0]), float(p[1])) for p in rows]
        bul = [float(p[4]) for p in rows]
        if any(bul):
            flag |= 16
            r["bulges"] = bul
        wid = [(float(p[2]), float(p[3])) for p in rows]
        if any(a or b for a, b in wid):
            flag |= 32
            r["widths"] = wid
        r["flag"] = flag
        return r

    def e_spline(self, e, owner):
        r = self.entity(e, "SPLINE", owner)
        d = _D(e)
        flags = int(d.get("flags", 0))
        ctrl = [_p3(p) for p in e.control_points]
        fit = [_p3(p) for p in e.fit_points]
        r["degree"] = int(d.get("degree", 3))
        if ctrl:
            r["scenario"] = 1
            r["spline_flags"] = ((flags >> 7) & ~1 & 0xFF) | (4 if flags & 1 else 0)
            r["knot_param"] = 15
            w = [float(x) for x in e.weights] if len(e.weights) == len(ctrl) else []
            r["rational"] = 1 if flags & 4 or w else 0
            r["closed"] = 1 if flags & 1 else 0
            r["periodic"] = 1 if flags & 2 else 0
            r["knot_tol"] = float(d.get("knot_tolerance", 1e-10))
            r["ctrl_tol"] = float(d.get("control_point_tolerance", 1e-10))
            r["knots"] = [float(k) for k in e.knots]
            r["ctrl_points"] = ctrl
            r["weighted"] = 1 if w else 0
            if w:
                r["weights"] = w
            r["fit_points"] = []
        elif len(fit) >= 2:
            r["scenario"] = 2
            r["spline_flags"] = ((flags >> 7) & 0xFF) | 1 | (4 if flags & 1 else 0)
            r["knot_param"] = 0
            r["fit_tol"] = float(d.get("fit_tolerance", 1e-10))
            r["start_tangent"] = _p3(d.get("start_tangent", (0, 0, 0)))
            r["end_tangent"] = _p3(d.get("end_tangent", (0, 0, 0)))
            r["fit_points"] = fit
        else:
            return None
        return r

    def text_common(self, r, e) -> None:
        d = _D(e)
        ins = _p3(d.insert)
        r["elevation"] = ins[2]
        r["insert"] = ins[:2]
        ha = int(d.get("halign", 0))
        va = int(d.get("valign", 0))
        r["align"] = _p3(d.get("align_point", ins))[:2] if (ha or va) else ins[:2]
        r["extrusion"] = _p3(d.get("extrusion", (0, 0, 1)))
        r["thickness"] = float(d.get("thickness", 0.0))
        r["oblique"] = _rad(d.get("oblique", 0.0))
        r["rotation"] = _rad(d.get("rotation", 0.0))
        r["height"] = float(d.get("height", 2.5))
        r["width"] = float(d.get("width", 1.0))
        r["text"] = _caret(d.get("text", ""))
        r["generation"] = int(d.get("text_generation_flag", 0))
        r["halign"] = ha
        r["valign"] = va
        r["style"] = self.style_h(d.get("style", "Standard"))

    def e_text(self, e, owner):
        r = self.entity(e, "TEXT", owner)
        self.text_common(r, e)
        return r

    def attr_common(self, r, e) -> None:
        d = _D(e)
        self.text_common(r, e)
        r["tag"] = str(d.get("tag", "") or "")
        r["field_length"] = int(d.get("field_length", 0))
        r["flags"] = int(d.get("flags", 0))
        r["lock_position"] = int(d.get("lock_position", 0))
        r["version"] = 0
        r["attr_type"] = 1

    def e_attrib(self, e, owner):
        r = self.entity(e, "ATTRIB", owner)
        self.attr_common(r, e)
        return r

    def e_attdef(self, e, owner):
        r = self.entity(e, "ATTDEF", owner)
        self.attr_common(r, e)
        r["prompt"] = str(e.dxf.get("prompt", "") or "")
        r["def_version"] = 0
        return r

    def e_mtext(self, e, owner):
        r = self.entity(e, "MTEXT", owner)
        d = _D(e)
        ex = _p3(d.get("extrusion", (0, 0, 1)))
        r["insert"] = _p3(d.insert)
        r["extrusion"] = ex
        if d.hasattr("text_direction"):
            xd = _p3(d.text_direction)
        else:
            xd = _p3(OCS(ex).to_wcs(Vec3.from_deg_angle(float(d.get("rotation", 0.0)))))
        r["xdir"] = xd
        r["rect_width"] = float(d.get("width", 0.0) or 0.0)
        r["rect_height"] = float(d.get("defined_height", 0.0) or 0.0)
        r["height"] = float(d.get("char_height", 2.5))
        r["attach"] = int(d.get("attachment_point", 1))
        r["direction"] = int(d.get("flow_direction", 1)) or 1
        r["ext_height"] = float(d.get("rect_height", 0.0) or 0.0) if d.is_supported("rect_height") else 0.0
        r["ext_width"] = float(d.get("rect_width", 0.0) or 0.0) if d.is_supported("rect_width") else 0.0
        r["text"] = _caret(e.text)
        r["style"] = self.style_h(d.get("style", "Standard"))
        r["ls_style"] = int(d.get("line_spacing_style", 1))
        r["ls_factor"] = float(d.get("line_spacing_factor", 1.0))
        r["unknown_bit"] = 0
        bg = int(d.get("bg_fill", 0) or 0)
        r["bg_flags"] = bg if self.ver >= 2018 else bg & 3
        if bg & 1 or self.ver >= 2018 and bg & 0x10:
            r["bg_scale"] = float(d.get("box_fill_scale", 1.5))
            if d.get("bg_fill_true_color") is not None:
                r["bg_color"] = TB.color(self.ver, int(d.get("bg_fill_color", 7)), int(d.get("bg_fill_true_color")))
            else:
                r["bg_color"] = TB.color(self.ver, int(d.get("bg_fill_color", 256)))
            r["bg_transparency"] = int(d.get("bg_fill_transparency", 0) or 0)
        r["not_annotative"] = 1 if self.ver >= 2018 else 0
        if r["not_annotative"]:
            r.update(ann_version=4, ann_default=1, ann_appid=0, ann_attach=r["attach"], ann_xdir=r["xdir"], ann_insert=r["insert"],
                     ann_rect_width=r["rect_width"], ann_rect_height=r["rect_height"], ann_ext_width=r["ext_width"],
                     ann_ext_height=r["ext_height"], col_type=0)
        return r

    def e_insert(self, e, owner):
        d = _D(e)
        minsert = int(d.get("row_count", 1)) > 1 or int(d.get("column_count", 1)) > 1
        r = self.entity(e, "MINSERT" if minsert else "INSERT", owner)
        bh = self.names["block_records"].get(str(d.name).upper())
        if not bh:
            return None
        r["block"] = bh
        r["insert"] = _p3(d.insert)
        r["scale"] = (float(d.get("xscale", 1.0)), float(d.get("yscale", 1.0)), float(d.get("zscale", 1.0)))
        r["rotation"] = _rad(d.get("rotation", 0.0))
        r["extrusion"] = _p3(d.get("extrusion", (0, 0, 1)))
        if minsert:
            r["cols"] = int(d.get("column_count", 1))
            r["rows"] = int(d.get("row_count", 1))
            r["col_spacing"] = float(d.get("column_spacing", 0.0))
            r["row_spacing"] = float(d.get("row_spacing", 0.0))
        h = r["handle"]
        subs = []
        for a in e.attribs:
            ar = self.convert(a, h)
            if ar is not None:
                subs.append(ar["handle"])
        self.subs(r, subs, e.seqend if subs else None, h, "attribs", "first_attrib", "last_attrib")
        r["has_attribs"] = 1 if subs else 0
        self.inserts[bh].append(h)
        return r

    def subs(self, r, subs, seqend, h, listname, first, last) -> None:
        if not subs:
            return
        sh = _hx(seqend.dxf.handle) if seqend is not None else self.new_handle()
        s = self.base("SEQEND", sh, h, True, seqend)
        s["entmode"] = 0
        s["owner"] = {"code": 4, "ref": h}
        s["layer"] = r["layer"]
        if self.ver < 2004:
            s["nolinks"] = 0
            s["prev"] = s["next"] = 0
        self.recs[sh] = s
        self.chain(subs)
        r[listname] = [{"code": 3, "ref": x} for x in subs]
        r[first] = subs[0]
        r[last] = subs[-1]
        r["seqend"] = sh

    def e_polyline(self, e, owner):
        d = _D(e)
        flags = int(d.get("flags", 0))
        if flags & 64:
            name, vname = "POLYLINE_PFACE", "VERTEX_PFACE"
        elif flags & 16:
            name, vname = "POLYLINE_MESH", "VERTEX_MESH"
        elif flags & 8:
            name, vname = "POLYLINE_3D", "VERTEX_3D"
        else:
            name, vname = "POLYLINE_2D", "VERTEX_2D"
        r = self.entity(e, name, owner)
        h = r["handle"]
        if name == "POLYLINE_2D":
            el = _p3(d.get("elevation", (0, 0, 0)))
            r.update(flags=flags, curve_type=int(d.get("smooth_type", 0)), start_width=float(d.get("default_start_width", 0.0)),
                     end_width=float(d.get("default_end_width", 0.0)), thickness=float(d.get("thickness", 0.0)), elevation=el[2],
                     extrusion=_p3(d.get("extrusion", (0, 0, 1))))
        elif name == "POLYLINE_3D":
            st = int(d.get("smooth_type", 0))
            r["spline_flags"] = (1 if st == 5 else 2 if st == 6 else 0) if flags & 4 else 0
            r["closed_flags"] = 1 if flags & 1 else 0
        elif name == "POLYLINE_PFACE":
            r["n_verts"] = int(d.get("m_count", 0))
            r["n_faces"] = int(d.get("n_count", 0))
        else:
            r.update(flags=flags, curve_type=int(d.get("smooth_type", 0)), m_count=int(d.get("m_count", 0)), n_count=int(d.get("n_count", 0)),
                     m_density=int(d.get("m_smooth_density", 0)), n_density=int(d.get("n_smooth_density", 0)))
        subs = []
        for v in e.vertices:
            vf = int(v.dxf.get("flags", 0))
            kind = vname
            if name == "POLYLINE_PFACE" and not vf & 64:
                kind = "VERTEX_PFACE_FACE"
            vr = self.entity(v, kind, h)
            if kind == "VERTEX_PFACE_FACE":
                vr["i1"] = int(v.dxf.get("vtx0", 0))
                vr["i2"] = int(v.dxf.get("vtx1", 0))
                vr["i3"] = int(v.dxf.get("vtx2", 0))
                vr["i4"] = int(v.dxf.get("vtx3", 0))
            else:
                vr["flags"] = vf & 0xFF
                vr["point"] = _p3(v.dxf.location)
                if kind == "VERTEX_2D":
                    sw = float(v.dxf.get("start_width", 0.0))
                    ew = float(v.dxf.get("end_width", 0.0))
                    if sw == ew and sw > 0:
                        vr["start_width"] = -sw
                        vr["end_width"] = sw
                    else:
                        vr["start_width"] = sw
                        vr["end_width"] = ew
                    vr["bulge"] = float(v.dxf.get("bulge", 0.0))
                    vr["vertex_id"] = int(_g(v, "vertex_identifier", 0))
                    vr["tangent_dir"] = _rad(_g(v, "tangent", 0.0))
            self.recs[vr["handle"]] = vr
            subs.append(vr["handle"])
        if not subs:
            return None
        self.subs(r, subs, e.seqend, h, "vertices", "first_vertex", "last_vertex")
        return r

    def dim_common(self, r, e) -> None:
        d = _D(e)
        dt = int(d.get("dimtype", 0))
        tm = _p3(d.get("text_midpoint", (0, 0, 0)))
        r["dim_version"] = 0
        r["extrusion"] = _p3(d.get("extrusion", (0, 0, 1)))
        r["text_mid"] = tm[:2]
        r["elevation"] = tm[2]
        r["flags1"] = (0 if dt & 128 else 1) | (2 if dt & 32 else 0) | 8
        r["user_text"] = str(d.get("text", "") or "")
        r["text_rotation"] = _rad(d.get("text_rotation", 0.0))
        r["horiz_dir"] = _rad(d.get("horizontal_direction", 0.0))
        r["ins_scale"] = (1.0, 1.0, 1.0)
        r["ins_rotation"] = 0.0
        r["attach"] = int(d.get("attachment_point", 5))
        r["ls_style"] = int(d.get("line_spacing_style", 1))
        r["ls_factor"] = float(d.get("line_spacing_factor", 1.0))
        r["measurement"] = float(d.get("actual_measurement", 0.0) or 0.0)
        r["unknown73"] = 0
        r["flip_arrow1"] = int(d.get("flip_arrow_1", 0) or 0) if d.is_supported("flip_arrow_1") else 0
        r["flip_arrow2"] = int(d.get("flip_arrow_2", 0) or 0) if d.is_supported("flip_arrow_2") else 0
        r["pt12"] = _p3(d.get("insert", (0, 0, 0)))[:2]
        r["dimstyle"] = self.dimstyle_h(d.get("dimstyle", "Standard"))
        bh = self.names["block_records"].get(str(d.get("geometry", "") or "").upper(), 0)
        r["block"] = bh

    def e_dimension(self, e, owner):
        d = _D(e)
        dt = int(d.get("dimtype", 0))
        name = DIMS.get(dt & 15)
        if name is None:
            return None
        r = self.entity(e, name, owner)
        self.dim_common(r, e)
        g = lambda k: _p3(d.get(k, (0, 0, 0)))
        r["pt10"] = g("defpoint")
        r["pt13"] = g("defpoint2")
        r["pt14"] = g("defpoint3")
        r["pt15"] = g("defpoint4")
        r["pt16"] = g("defpoint5")[:2]
        if name == "DIMENSION_ORDINATE":
            r["flags2"] = 1 if dt & 64 else 0
        if name in ("DIMENSION_LINEAR", "DIMENSION_ALIGNED"):
            r["ext_rotation"] = _rad(d.get("oblique_angle", 0.0))
        if name == "DIMENSION_LINEAR":
            r["dim_rotation"] = _rad(d.get("angle", 0.0))
        if name in ("DIMENSION_RADIUS", "DIMENSION_DIAMETER"):
            r["leader_len"] = float(d.get("leader_length", 0.0) or 0.0)
        return r

    def e_arc_dimension(self, e, owner):
        d = _D(e)
        r = self.entity(e, "ARC_DIMENSION", owner)
        self.dim_common(r, e)
        g = lambda k: _p3(d.get(k, (0, 0, 0)))
        r["pt10"] = g("defpoint")
        r["pt13"] = g("defpoint2")
        r["pt14"] = g("defpoint3")
        r["pt15"] = g("defpoint4")
        r["is_partial"] = int(d.get("is_partial", 0))
        r["start_angle"] = float(d.get("start_angle", 0.0))
        r["end_angle"] = float(d.get("end_angle", 0.0))
        r["has_leader"] = int(d.get("has_leader", 0))
        r["pt16"] = g("leader_point1")
        r["pt17"] = g("leader_point2")
        return r

    def e_leader(self, e, owner):
        d = _D(e)
        r = self.entity(e, "LEADER", owner)
        pts = [_p3(p) for p in e.vertices]
        if int(d.get("has_hookline", 0)) and len(pts) >= 3:
            pts = pts[:-2] + pts[-1:]
        if len(pts) < 2:
            return None
        r["points"] = pts
        r["unknown_bit"] = 0
        r["annot_type"] = int(d.get("annotation_type", 3))
        r["path_type"] = int(d.get("path_type", 0))
        r["origin"] = pts[0]
        r["extrusion"] = _p3(d.get("normal_vector", (0, 0, 1)))
        r["xdir"] = _p3(d.get("horizontal_direction", (1, 0, 0)))
        r["offset_block"] = _p3(d.get("leader_offset_block_ref", (0, 0, 0)))
        r["endpt_proj"] = _p3(d.get("leader_offset_annotation_placement", (0, 0, 0)))
        r["box_height"] = float(d.get("text_height", 0.0) or 0.0)
        r["box_width"] = float(d.get("text_width", 0.0) or 0.0)
        r["hook_xdir"] = int(d.get("hookline_direction", 0))
        r["arrow_on"] = int(d.get("has_arrowhead", 1))
        r["unknown_s1"] = 0
        r["unknown_b3"] = 0
        r["unknown_b4"] = 0
        ann = _hx(d.get("annotation_handle", "0"))
        r["annotation"] = ann if ann in self.db_handles else 0
        r["dimstyle"] = self.dimstyle_h(d.get("dimstyle", "Standard"))
        return r

    def e_tolerance(self, e, owner):
        d = _D(e)
        r = self.entity(e, "TOLERANCE", owner)
        r["insert"] = _p3(d.get("insert", (0, 0, 0)))
        r["xdir"] = _p3(d.get("x_axis_vector", (1, 0, 0)))
        r["extrusion"] = _p3(d.get("extrusion", (0, 0, 1)))
        r["text"] = _caret(d.get("content", ""))
        r["dimstyle"] = self.dimstyle_h(d.get("dimstyle", "Standard"))
        return r

    def e_mline(self, e, owner):
        d = _D(e)
        r = self.entity(e, "MLINE", owner)
        verts = list(e.vertices)
        if not verts:
            return None
        r["scale"] = float(d.get("scale_factor", 1.0))
        r["just"] = int(d.get("justification", 0))
        r["base"] = _p3(d.get("start_location", verts[0].location))
        r["extrusion"] = _p3(d.get("extrusion", (0, 0, 1)))
        r["open_closed"] = int(d.get("flags", 1)) | 1
        nl = max(len(v.line_params) for v in verts)
        r["nlines"] = nl
        out = []
        for v in verts:
            lines = []
            for k in range(nl):
                seg = [float(x) for x in v.line_params[k]] if k < len(v.line_params) else []
                fill = [float(x) for x in v.fill_params[k]] if k < len(v.fill_params) else []
                lines.append({"seg": seg, "fill": fill})
            out.append({"point": _p3(v.location), "dir": _p3(v.line_direction), "miter": _p3(v.miter_direction), "lines": lines})
        r["verts"] = out
        st = _hx(d.get("style_handle", "0"))
        if st not in self.db_handles:
            st = self.mlinestyle
        r["mlinestyle"] = st
        return r

    def e_hatch(self, e, owner, name="HATCH"):
        d = _D(e)
        r = self.entity(e, name, owner)
        if self.ver >= 2004:
            grad = getattr(e, "gradient", None)
            if grad is not None and int(d.get("solid_fill", 0)):
                r["gradient"] = 1
                r["reserved"] = 0
                r["gradient_angle"] = _rad(grad.rotation)
                r["gradient_shift"] = 1.0 if grad.centered else 0.0
                r["gradient_single"] = 1 if grad.number_of_colors == 1 else 0
                r["gradient_tint"] = float(grad.tint)
                cols = [grad.color1, grad.color2][:max(1, grad.number_of_colors)]
                r["gradient_colors"] = [{"value": float(i), "unknown": 0, "rgb": 0xC2000000 | ((c[0] << 16) | (c[1] << 8) | c[2]), "ignored": 0}
                                        for i, c in enumerate(cols)]
                r["gradient_name"] = str(grad.name or "LINEAR")
            else:
                r.update(gradient=0, reserved=0, gradient_angle=0.0, gradient_shift=0.0, gradient_single=0, gradient_tint=0.0,
                         gradient_colors=[{"value": 0.0, "unknown": 0, "rgb": 0xC20000FF, "ignored": 0},
                                          {"value": 1.0, "unknown": 0, "rgb": 0xC2FFFF00, "ignored": 0}], gradient_name="LINEAR")
        r["elevation"] = _p3(d.get("elevation", (0, 0, 0)))[2]
        r["extrusion"] = _p3(d.get("extrusion", (0, 0, 1)))
        r["name"] = str(d.get("pattern_name", "SOLID") or "SOLID")
        solid = int(d.get("solid_fill", 0))
        r["solid"] = 1 if solid else 0
        assoc = int(d.get("associative", 0))
        paths = []
        bound = []
        pixel = False
        for p in e.paths:
            flag = int(p.path_type_flags)
            src = [_hx(x) for x in getattr(p, "source_boundary_objects", [])] if assoc else []
            src = [x for x in src if x in self.db_handles]
            item = {"flag": flag, "nboundary": len(src)}
            bound += src
            if p.type.name == "POLYLINE_PATH" or flag & 2:
                item["flag"] = flag | 2
                vs = list(p.vertices)
                bul = any(float(v[2]) for v in vs)
                item["has_bulges"] = 1 if bul else 0
                item["closed"] = 1 if p.is_closed else 0
                item["verts"] = [dict({"point": (float(v[0]), float(v[1]))}, **({"bulge": float(v[2])} if bul else {})) for v in vs]
            else:
                edges = []
                for ed in p.edges:
                    edges.append(self.hatch_edge(ed))
                item["edges"] = edges
            pixel = pixel or bool(item["flag"] & 4)
            paths.append(item)
        r["associative"] = 1 if assoc else 0
        r["paths"] = paths
        r["style"] = int(d.get("hatch_style", 0))
        r["pattern_type"] = int(d.get("pattern_type", 1))
        if not solid:
            r["angle"] = _rad(d.get("pattern_angle", 0.0))
            r["scale"] = float(d.get("pattern_scale", 1.0))
            r["double"] = int(d.get("pattern_double", 0))
            lines = []
            pat = getattr(e, "pattern", None)
            for ln in (pat.lines if pat is not None else []):
                lines.append({"angle": _rad(ln.angle), "base": _p2(ln.base_point), "offset": _p2(ln.offset),
                              "dashes": [float(x) for x in ln.dash_length_items]})
            r["lines"] = lines
        if pixel:
            r["pixel_size"] = float(d.get("pixel_size", 1.0)) if d.is_supported("pixel_size") else 1.0
        r["seeds"] = [_p2(s) for s in (e.seeds or [])]
        r["boundary"] = bound
        return r

    def hatch_edge(self, ed) -> dict:
        k = ed.type.name
        if k == "LINE":
            return {"kind": 1, "start": _p2(ed.start), "end": _p2(ed.end)}
        if k == "ARC":
            return {"kind": 2, "center": _p2(ed.center), "radius": float(ed.radius), "start_angle": _rad(ed.start_angle),
                    "end_angle": _rad(ed.end_angle), "ccw": 1 if ed.ccw else 0}
        if k == "ELLIPSE":
            return {"kind": 3, "center": _p2(ed.center), "major": _p2(ed.major_axis), "ratio": float(ed.ratio),
                    "start_angle": _rad(ed.start_angle), "end_angle": _rad(ed.end_angle), "ccw": 1 if ed.ccw else 0}
        if k == "SPLINE":
            w = [float(x) for x in (ed.weights or [])]
            rat = 1 if w and len(w) == len(ed.control_points) else 0
            out = {"kind": 4, "degree": int(ed.degree), "rational": rat, "periodic": 1 if ed.periodic else 0,
                   "knots": [float(x) for x in ed.knot_values],
                   "control": [dict({"point": _p2(p)}, **({"weight": w[i]} if rat else {})) for i, p in enumerate(ed.control_points)],
                   "fit": [_p2(p) for p in (ed.fit_points or [])], "start_tangent": _p2(ed.start_tangent or (0, 0)),
                   "end_tangent": _p2(ed.end_tangent or (0, 0))}
            return out
        raise ValueError("hatch edge %s" % k)

    def e_viewport(self, e, owner):
        d = _D(e)
        r = self.entity(e, "VIEWPORT", owner)
        r["center"] = _p3(d.get("center", (0, 0, 0)))
        r["width"] = float(d.get("width", 1.0))
        r["height"] = float(d.get("height", 1.0))
        r["target"] = _p3(d.get("view_target_point", (0, 0, 0)))
        r["direction"] = _p3(d.get("view_direction_vector", (0, 0, 1)))
        r["twist"] = _rad(d.get("view_twist_angle", 0.0))
        r["view_height"] = float(d.get("view_height", 1.0))
        r["lens"] = float(d.get("perspective_lens_length", 50.0))
        r["front_clip"] = float(d.get("front_clip_plane_z_value", 0.0))
        r["back_clip"] = float(d.get("back_clip_plane_z_value", 0.0))
        r["snap_angle"] = _rad(d.get("snap_angle", 0.0))
        r["view_center"] = _p2(d.get("view_center_point", (0, 0)))
        r["snap_base"] = _p2(d.get("snap_base_point", (0, 0)))
        r["snap_spacing"] = _p2(d.get("snap_spacing", (10, 10)))
        r["grid_spacing"] = _p2(d.get("grid_spacing", (10, 10)))
        r["circle_zoom"] = int(d.get("circle_zoom", 1000))
        r["grid_major"] = int(d.get("grid_frequency", 5)) if d.is_supported("grid_frequency") else 5
        try:
            names = e.frozen_layers
            fr = [self.names["layers"].get(str(n).upper()) for n in names]
        except Exception:
            fr = []
        r["frozen"] = [{"code": 5, "ref": x} for x in fr if x]
        r["status"] = int(d.get("flags", 0))
        r["stylesheet"] = str(d.get("plot_style_name", "") or "")
        r["render_mode"] = int(d.get("render_mode", 0))
        r["ucs_at_origin"] = 0
        r["ucs_per_viewport"] = int(d.get("ucs_per_viewport", 0))
        r["ucs_origin"] = _p3(d.get("ucs_origin", (0, 0, 0)))
        r["ucs_x"] = _p3(d.get("ucs_x_axis", (1, 0, 0)))
        r["ucs_y"] = _p3(d.get("ucs_y_axis", (0, 1, 0)))
        r["ucs_elevation"] = float(d.get("elevation", 0.0))
        r["ucs_ortho"] = int(d.get("ucs_ortho_type", 0))
        r["shadeplot_mode"] = int(d.get("shade_plot_mode", 0))
        r["default_lights"] = int(d.get("default_lighting_flag", 1))
        r["lighting_type"] = int(d.get("default_lighting_type", 1))
        r["brightness"] = float(d.get("view_brightness", 0.0))
        r["contrast"] = float(d.get("view_contrast", 0.0))
        r["ambient"] = TB.color(self.ver, int(d.get("ambient_light_color_1", 250)), d.get("ambient_light_color_2"))
        for k, src in (("clip", "clipping_boundary_handle"), ("named_ucs", "ucs_handle"), ("base_ucs", "ucs_base_handle"),
                       ("background", "background_handle"), ("visual_style", "visual_style_handle"), ("shadeplot", "shade_plot_handle"),
                       ("sun", "sun_handle")):
            v = _hx(d.get(src, "0")) if d.is_supported(src) else 0
            r[k] = v if v in self.db_handles else 0
        r["vp_header"] = 0
        return r

    def e_image(self, e, owner, name="IMAGE"):
        d = _D(e)
        r = self.entity(e, name, owner)
        r["class_version"] = int(d.get("class_version", 0))
        r["insert"] = _p3(d.get("insert", (0, 0, 0)))
        r["u"] = _p3(d.get("u_pixel", (1, 0, 0)))
        r["v"] = _p3(d.get("v_pixel", (0, 1, 0)))
        r["size"] = _p2(d.get("image_size", (1, 1)))
        r["display"] = int(d.get("flags", 3))
        r["clipping"] = int(d.get("clipping", 0))
        r["brightness"] = int(d.get("brightness", 50))
        r["contrast"] = int(d.get("contrast", 50))
        r["fade"] = int(d.get("fade", 0))
        r["clip_inside"] = int(d.get("clip_mode", 0)) if d.is_supported("clip_mode") else 0
        bp = [_p2(p) for p in (e.boundary_path or [])]
        if len(bp) > 3 and bp[0] == bp[-1]:
            bp = bp[:-1]
        ct = int(d.get("clipping_boundary_type", 1))
        if ct == 1 and len(bp) != 2:
            ct = 2
        if len(bp) < 2:
            sx, sy = r["size"]
            bp = [(-0.5, -0.5), (sx - 0.5, sy - 0.5)]
            ct = 1
        r["clip_type"] = ct
        r["boundary"] = bp
        idf = _hx(d.get("image_def_handle", "0")) if d.is_supported("image_def_handle") else 0
        rea = _hx(d.get("image_def_reactor_handle", "0")) if d.is_supported("image_def_reactor_handle") else 0
        r["imagedef"] = {"code": 5, "ref": idf if idf in self.db_handles else 0}
        r["reactor"] = {"code": 3, "ref": rea if rea in self.db_handles else 0}
        return r

    def e_wipeout(self, e, owner):
        return self.e_image(e, owner, "WIPEOUT")

    def objects(self) -> None:
        doc = self.doc
        root = doc.rootdict
        self.nod = {}
        for k, v in root.items():
            self.nod[str(k)] = _hx(v.dxf.handle if hasattr(v, "dxf") else v)
        for o in doc.objects:
            t = o.dxftype()
            fn = getattr(self, "o_" + t.lower(), None)
            if fn is None:
                self.g.skipped[t] += 1
                continue
            try:
                rec = fn(o)
            except (ValueError, TypeError, KeyError, AttributeError, IndexError) as err:
                self.g.skipped["%s (%s)" % (t, str(err)[:40])] += 1
                continue
            if rec is None:
                self.g.skipped[t] += 1
                continue
            self.recs[rec["handle"]] = rec

    def obj(self, name: str, o) -> dict:
        return self.base(name, _hx(o.dxf.handle), _hx(o.dxf.get("owner", "0")), False, o)

    def o_dictionary(self, o, name="DICTIONARY"):
        r = self.obj(name, o)
        r["cloning"] = int(o.dxf.get("cloning", 1))
        hard = int(o.dxf.get("hard_owned", 0))
        r["hard_owner"] = hard
        ents = []
        for k, v in o.items():
            h = _hx(v.dxf.handle if hasattr(v, "dxf") else v)
            ents.append({"name": str(k), "h": {"code": 3 if hard else 2, "ref": h}})
        r["entries"] = ents
        return r

    def o_acdbdictionarywdflt(self, o):
        r = self.o_dictionary(o, "ACDBDICTIONARYWDFLT")
        r["default"] = {"code": 5, "ref": _hx(o.dxf.get("default", "0"))}
        return r

    def o_acdbplaceholder(self, o):
        return self.obj("PLACEHOLDER", o)

    def o_dictionaryvar(self, o):
        r = self.obj("DICTIONARYVAR", o)
        r["intval"] = int(o.dxf.get("schema", 0))
        r["value"] = str(o.dxf.get("value", "") or "")
        return r

    def o_xrecord(self, o):
        from app.interchange.dwgcodec import objects as OB

        r = self.obj("XRECORD", o)
        items = []
        for t in o.tags:
            code = int(t.code)
            try:
                kind = OB.xr_kind(code)
            except ValueError:
                continue
            v = t.value
            if kind == OB.XR_STR:
                v = str(v)
            elif kind == "bin":
                v = bytes(v)[:255]
            elif kind == "p3":
                v = _p3(v)
            elif kind == "rd":
                v = float(v)
            elif kind == "hdl":
                v = _hx(v)
            elif kind == "rc":
                v = int(v) & 0xFF
            else:
                v = int(v)
            items.append({"code": code, "value": v})
        r["items"] = items
        r["cloning"] = int(o.dxf.get("cloning", 1))
        r["objids"] = []
        return r

    def o_group(self, o):
        r = self.obj("GROUP", o)
        r["name"] = str(o.dxf.get("description", "") or "")
        r["unnamed"] = int(o.dxf.get("unnamed", 1))
        r["selectable"] = int(o.dxf.get("selectable", 1))
        r["entities"] = [{"h": {"code": 5, "ref": _hx(e.dxf.handle)}} for e in o if _hx(e.dxf.handle) in self.db_handles]
        return r

    def o_mlinestyle(self, o):
        r = self.obj("MLINESTYLE", o)
        d = _D(o)
        r["name"] = str(d.get("name", "Standard"))
        r["desc"] = str(d.get("description", "") or "")
        r["flags"] = int(d.get("flags", 0))
        r["fill_color"] = self.cmc(int(d.get("fill_color", 256)))
        r["start_angle"] = _rad(d.get("start_angle", 90.0))
        r["end_angle"] = _rad(d.get("end_angle", 90.0))
        lines = []
        entries = [x["ref"] for x in self.recs[self.controls["LTYPE_CONTROL"]]["entries"]]
        for el in o.elements:
            lt = str(el.linetype or "BYLAYER").upper()
            item = {"offset": float(el.offset), "color": self.cmc(int(el.color))}
            hlt = self.names["linetypes"].get(lt, 0)
            if self.ver >= 2018:
                item["ltype"] = {"code": 5, "ref": hlt}
            elif lt == "BYLAYER":
                item["ltindex"] = 32767
            elif lt == "BYBLOCK":
                item["ltindex"] = 32766
            else:
                item["ltindex"] = entries.index(hlt) if hlt in entries else 32767
            lines.append(item)
        r["lines"] = lines
        return r

    def cmc(self, aci: int, rgb=None) -> dict:
        if self.ver < 2004:
            return {"index": aci}
        return TB.color(self.ver, aci, rgb)

    def o_layout(self, o):
        r = self.obj("LAYOUT", o)
        d = _D(o)
        g = lambda k, dv: d.get(k, dv) if d.get(k) is not None else dv
        r.update(page_setup=str(g("page_setup_name", "")), printer=str(g("plot_configuration_file", "") or "none_device"),
                 plot_flags=int(g("plot_layout_flags", 688)), margin_left=float(g("left_margin", 7.5)), margin_bottom=float(g("bottom_margin", 20.0)),
                 margin_right=float(g("right_margin", 7.5)), margin_top=float(g("top_margin", 20.0)), paper_width=float(g("paper_width", 420.0)),
                 paper_height=float(g("paper_height", 297.0)), paper_size=str(g("paper_size", "A3")),
                 plot_origin=(float(g("plot_origin_x_offset", 0.0)), float(g("plot_origin_y_offset", 0.0))),
                 paper_units=int(g("plot_paper_units", 1)), plot_rotation=int(g("plot_rotation", 0)), plot_type=int(g("plot_type", 5)),
                 window_min=(float(g("plot_window_x1", 0.0)), float(g("plot_window_y1", 0.0))),
                 window_max=(float(g("plot_window_x2", 0.0)), float(g("plot_window_y2", 0.0))), plot_view_name=str(g("plot_view_name", "")),
                 real_world_units=float(g("scale_numerator", 1.0)), drawing_units=float(g("scale_denominator", 1.0)),
                 style_sheet=str(g("current_style_sheet", "")), scale_type=int(g("standard_scale_type", 16)), scale_factor=float(g("unit_factor", 1.0)),
                 paper_image_origin=(float(g("paper_image_origin_x", 0.0)), float(g("paper_image_origin_y", 0.0))),
                 shade_plot_mode=int(g("shade_plot_mode", 0)), shade_plot_res=int(g("shade_plot_resolution_level", 2)),
                 shade_plot_dpi=int(g("shade_plot_custom_dpi", 300)), name=str(g("name", "Layout")), tab_order=int(g("taborder", 1)),
                 flags=int(g("layout_flags", 1)), ucs_origin=_p3(g("ucs_origin", (0, 0, 0))), limmin=_p2(g("limmin", (0, 0))),
                 limmax=_p2(g("limmax", (420, 297))), insbase=_p3(g("insert_base", (0, 0, 0))), ucs_x=_p3(g("ucs_xaxis", (1, 0, 0))),
                 ucs_y=_p3(g("ucs_yaxis", (0, 1, 0))), elevation=float(g("elevation", 0.0)), ortho_type=int(g("ucs_type", 1)),
                 extmin=_p3(g("extmin", (1e20, 1e20, 1e20))), extmax=_p3(g("extmax", (-1e20, -1e20, -1e20))))
        br = _hx(g("block_record_handle", "0"))
        vp = _hx(g("viewport_handle", "0"))
        r["plot_view"] = {"code": 5, "ref": 0}
        r["visual_style"] = {"code": 4, "ref": 0}
        r["block"] = {"code": 4, "ref": br if br in self.db_handles else 0}
        r["active_viewport"] = {"code": 4, "ref": vp if vp in self.db_handles else 0}
        r["base_ucs"] = {"code": 5, "ref": 0}
        r["named_ucs"] = {"code": 5, "ref": 0}
        vps = []
        if br in self.db_handles:
            for e in self.db.values():
                if e.dxftype() == "VIEWPORT" and _hx(e.dxf.get("owner", "0")) == br:
                    vps.append({"h": {"code": 4, "ref": _hx(e.dxf.handle)}})
        r["viewports"] = vps
        return r

    def o_mleaderstyle(self, o):
        r = self.obj("MLEADERSTYLE", o)
        d = _D(o)
        g = lambda k, dv: d.get(k) if d.get(k) is not None else dv
        hh = lambda k: {"code": 5, "ref": _hx(g(k, "0")) if _hx(g(k, "0")) in self.db_handles else 0}
        col = lambda k: self.raw_color(int(g(k, -1056964608)))
        r.update(version=2, content_type=int(g("content_type", 2)), multileader_order=int(g("draw_mleader_order_type", 1)),
                 leader_order=int(g("draw_leader_order_type", 0)), max_points=int(g("max_leader_segments_points", 2)),
                 first_angle=float(g("first_segment_angle_constraint", 0.0)), second_angle=float(g("second_segment_angle_constraint", 0.0)),
                 leader_type=int(g("leader_type", 1)), leader_color=col("leader_line_color"), leader_ltype=hh("leader_linetype_handle"),
                 leader_lweight=int(g("leader_lineweight", -2)), landing_enabled=int(g("has_landing", 1)), landing_gap=float(g("landing_gap_size", 2.0)),
                 dogleg_enabled=int(g("has_dogleg", 1)), landing_distance=float(g("dogleg_length", 8.0)), description=str(g("name", "Standard")),
                 arrow_block=hh("arrow_head_handle"), arrow_size=float(g("arrow_head_size", 4.0)), text_default=str(g("default_text_content", "")),
                 text_style=hh("text_style_handle"), left_attachment=int(g("text_left_attachment_type", 1)),
                 right_attachment=int(g("text_right_attachment_type", 1)), text_angle_type=int(g("text_angle_type", 1)),
                 text_alignment=int(g("text_alignment_type", 0)), text_color=col("text_color"), text_height=float(g("char_height", 4.0)),
                 text_frame=int(g("has_text_frame", 0)), text_align_left=int(g("text_align_always_left", 0)), align_space=float(g("align_space", 4.0)),
                 block=hh("block_record_handle"), block_color=col("block_color"),
                 block_scale=(float(g("block_scale_x", 1.0)), float(g("block_scale_y", 1.0)), float(g("block_scale_z", 1.0))),
                 block_scale_enabled=int(g("has_block_scaling", 1)), block_rotation=float(g("block_rotation", 0.0)),
                 block_rotation_enabled=int(g("has_block_rotation", 1)), block_connection=int(g("block_connection_type", 0)),
                 scale=float(g("scale", 1.0)), changed=int(g("overwrite_property_value", 0)), annotative=int(g("is_annotative", 0)),
                 break_size=float(g("break_gap_size", 3.75)), attachment_direction=int(g("text_attachment_direction", 0)),
                 top_attachment=int(g("text_top_attachment_type", 9)), bottom_attachment=int(g("text_bottom_attachment_type", 9)),
                 text_extended=int(g("unknown2", 0) or 0), new_format=True)
        return r

    def raw_color(self, v: int) -> dict:
        v &= 0xFFFFFFFF
        if self.ver < 2004:
            m = v >> 24
            return {"index": 256 if m == 0xC0 else 0 if m == 0xC1 else v & 0xFF if m == 0xC3 else 7}
        return {"index": 0, "rgb": v, "flag": 0}

    def o_material(self, o):
        r = self.obj("MATERIAL", o)
        d = _D(o)
        g = lambda k, dv: d.get(k) if d.get(k) is not None else dv
        r["name"] = str(g("name", "Global"))
        r["description"] = str(g("description", ""))

        def color(prefix, dflt_method=0):
            m = int(g(prefix + "_color_method", dflt_method))
            c = {"method": m, "factor": float(g(prefix + "_color_factor", 1.0))}
            if m == 1:
                c["rgb"] = int(g(prefix + "_color_value", 0)) & 0xFFFFFFFF
            return [c]

        def mp(prefix):
            src = int(g(prefix + "_map_source", 1))
            m = {"blend": float(g(prefix + "_map_blend_factor", 1.0)), "projection": int(g(prefix + "_map_projection_method", 2)),
                 "tiling": int(g(prefix + "_map_tiling_method", 1)), "autotransform": int(g(prefix + "_map_auto_transform_method", 1)),
                 "matrix": [{"v": 1.0 if i % 5 == 0 else 0.0} for i in range(16)], "source": src}
            if src == 1:
                m["filename"] = str(g(prefix + "_map_file_name", ""))
            return [m]

        r["ambient"] = color("ambient")
        r["diffuse"] = color("diffuse")
        r["diffuse_map"] = mp("diffuse")
        r["specular"] = color("specular")
        r["specular_map"] = mp("specular")
        r["gloss"] = float(g("specular_gloss_factor", 0.5))
        r["reflection_map"] = mp("reflection")
        r["opacity"] = float(g("opacity", 1.0))
        r["opacity_map"] = mp("opacity")
        r["bump_map"] = mp("bump")
        r["refraction_index"] = float(g("refraction_index", 1.0))
        r["refraction_map"] = mp("refraction")
        r["color_bleed_scale"] = float(g("color_bleed_scale", 1.0))
        r["indirect_bump_scale"] = float(g("indirect_dump_scale", 1.0))
        r["reflectance_scale"] = float(g("reflectance_scale", 1.0))
        r["mode"] = 0
        r["channel_flags"] = int(g("channel_flags", 63))
        r["illumination_model"] = int(g("illumination_model", 0))
        return r

    def o_imagedef(self, o):
        r = self.obj("IMAGEDEF", o)
        d = _D(o)
        r["class_version"] = int(d.get("class_version", 0))
        r["size"] = _p2(d.get("image_size", (1, 1)))
        r["path"] = str(d.get("filename", "") or "")
        r["loaded"] = int(d.get("loaded", 1))
        r["res_units"] = int(d.get("resolution_units", 0))
        r["pixel_size"] = _p2(d.get("pixel_size", (1, 1)))
        return r

    def o_imagedef_reactor(self, o):
        r = self.obj("IMAGEDEF_REACTOR", o)
        r["class_version"] = int(o.dxf.get("class_version", 2))
        return r

    def o_rastervariables(self, o):
        r = self.obj("RASTERVARIABLES", o)
        d = _D(o)
        r["class_version"] = int(d.get("class_version", 0))
        r["display_frame"] = int(d.get("frame", 1))
        r["display_quality"] = int(d.get("quality", 1))
        r["units"] = int(d.get("units", 0))
        return r

    def o_wipeoutvariables(self, o):
        r = self.obj("WIPEOUTVARIABLES", o)
        r["display_frame"] = int(o.dxf.get("frame", 0))
        return r

    def o_sortentstable(self, o):
        r = self.obj("SORTENTSTABLE", o)
        ents = []
        for eh, sh in o.table.items():
            ents.append({"sort": {"code": 0, "ref": _hx(sh)}, "ent": {"code": 4, "ref": _hx(eh)}})
        r["entries"] = [x for x in ents if x["ent"]["ref"] in self.db_handles]
        r["block"] = {"code": 4, "ref": _hx(o.dxf.get("block_record_handle", "0"))}
        return r

    def prune(self) -> None:
        live = self.recs
        ok = lambda x: not x or (x["ref"] if isinstance(x, dict) else x) in live
        for r in live.values():
            r["reactor_handles"] = [x for x in r.get("reactor_handles", []) if ok(x)]
            if not ok(r.get("xdic")):
                r["xdic"] = 0
            if r["_name"] in ("DICTIONARY", "ACDBDICTIONARYWDFLT"):
                r["entries"] = [x for x in r["entries"] if ok(x["h"])]
                if r["_name"] == "ACDBDICTIONARYWDFLT" and not ok(r.get("default")):
                    r["default"] = {"code": 5, "ref": 0}
            for k in ("plotstyle", "material", "ltype", "layer"):
                if k in r and not ok(r[k]) and r["_name"] in ("LAYER",):
                    r[k] = 0
            if r.get("_entity"):
                if r.get("plotstyle_flags") == 3 and not ok(r.get("plotstyle")):
                    r["plotstyle_flags"] = 0
                if r.get("material_flags") == 3 and not ok(r.get("material")):
                    r["material_flags"] = 0
        if self.placeholder not in live:
            self.placeholder = 0
        for k in list(self.nod):
            if self.nod[k] not in live:
                del self.nod[k]

    def link_inserts(self) -> None:
        if self.ver < 2000:
            return
        for bh, ins in self.inserts.items():
            r = self.recs.get(bh)
            if r is not None and r.get("_name") == "BLOCK_HEADER":
                r["inserts"] = [{"code": 4, "ref": h} for h in ins]
                r["insert_rcs"] = [1] * len(ins)

    def header(self) -> None:
        doc = self.doc
        ver = self.ver
        tmpl = {}
        w = BitWriter()
        HD.header_vars(HD.HCodec("w", ver, w, BitWriter() if ver >= 2007 else None, BitWriter() if ver >= 2007 else None), tmpl)
        out = {}
        hdr = doc.header
        for k, v in tmpl.items():
            key = "$" + k
            if key not in hdr or isinstance(v, dict):
                continue
            x = hdr.get(key)
            if x is None:
                continue
            try:
                if isinstance(v, tuple):
                    x = tuple(float(c) for c in x)[:len(v)]
                    if len(x) < len(v):
                        continue
                elif isinstance(v, float):
                    x = float(x)
                elif isinstance(v, str):
                    x = str(x)
                else:
                    x = int(x)
            except (TypeError, ValueError):
                continue
            out[k] = x
        for k in ("CECOLOR", "DIMCLRD", "DIMCLRE", "DIMCLRT", "DIMTFILLCLR", "INTERFERECOLOR"):
            if "$" + k in hdr and k in tmpl:
                try:
                    out[k] = {"index": int(hdr.get("$" + k))}
                except (TypeError, ValueError):
                    pass
        for k in ("TDCREATE", "TDUPDATE", "TDINDWG", "TDUSRTIMER"):
            v = hdr.get("$" + k)
            if v is None:
                continue
            day = int(v)
            out[k + "_DAY"] = day
            out[k + "_MS"] = int(round((float(v) - day) * 86400000))
        for k in ("ANGBASE", "DIMJOGANG"):
            if k in out and "$" + k in hdr:
                out[k] = _rad(hdr.get("$" + k))
        flags = 0x2A1D
        cw = hdr.get("$CELWEIGHT")
        if cw is not None:
            flags = (flags & ~0x1F) | (_lw(cw) & 0x1F)
        for var, mask, inv in (("$LWDISPLAY", 0x200, True), ("$XEDIT", 0x400, True), ("$EXTNAMES", 0x800, False),
                               ("$PSTYLEMODE", 0x2000, False), ("$OLESTARTUP", 0x4000, False)):
            v = hdr.get(var)
            if v is None:
                continue
            on = bool(int(v))
            if inv:
                on = not on
            flags = flags | mask if on else flags & ~mask
        for var, shift, mask in (("$ENDCAPS", 5, 0x60), ("$JOINSTYLE", 7, 0x180)):
            v = hdr.get(var)
            if v is not None:
                flags = (flags & ~mask) | ((int(v) << shift) & mask)
        out["FLAGS"] = flags
        H = lambda v: {"code": 5, "ref": v or 0}
        n = self.names
        out["HANDSEED"] = {"code": 0, "ref": self.seed}
        out["CLAYER"] = H(n["layers"].get(str(hdr.get("$CLAYER", "0")).upper()) or n["layers"].get("0"))
        out["TEXTSTYLE"] = H(self.style_h(hdr.get("$TEXTSTYLE", "Standard")))
        out["CELTYPE"] = H(n["linetypes"].get(str(hdr.get("$CELTYPE", "ByLayer")).upper()) or n["linetypes"].get("BYLAYER"))
        cm = _hx(hdr.get("$CMATERIAL", "0"))
        out["CMATERIAL"] = H(cm if cm in self.db_handles else 0)
        out["DIMSTYLE"] = H(self.dimstyle_h(hdr.get("$DIMSTYLE", "Standard")))
        out["CMLSTYLE"] = H(self.mlinestyle)
        out["DIMTXSTY"] = H(self.style_h(hdr.get("$DIMTXSTY", "Standard")))
        for k in ("DIMLDRBLK", "DIMBLK", "DIMBLK1", "DIMBLK2"):
            out[k] = H(n["block_records"].get(str(hdr.get("$" + k, "") or "").upper(), 0))
        for k in ("DIMLTYPE", "DIMLTEX1", "DIMLTEX2"):
            out[k] = H(n["linetypes"].get(str(hdr.get("$" + k, "") or "").upper(), 0))
        for k in ("PUCSNAME", "PUCSORTHOREF", "PUCSBASE", "UCSNAME", "UCSORTHOREF", "UCSBASE", "UNKNOWN_H1", "DRAGVS", "CPSNID",
                  "VPORT_ENTITY_HEADER"):
            out[k] = H(0)
        for k in ("INTERFEREOBJVS", "INTERFEREVPVS"):
            v = _hx(hdr.get("$" + k, "0"))
            out[k] = H(v if v in self.db_handles else 0)
        for k, v in self.controls.items():
            out[k] = {"code": 3, "ref": v}
        root = _hx(doc.rootdict.dxf.handle)
        out["DICT_NAMED_OBJECTS"] = {"code": 3, "ref": root}
        for k, key in (("DICT_ACAD_GROUP", "ACAD_GROUP"), ("DICT_ACAD_MLINESTYLE", "ACAD_MLINESTYLE"), ("DICT_LAYOUTS", "ACAD_LAYOUT"),
                       ("DICT_PLOTSETTINGS", "ACAD_PLOTSETTINGS"), ("DICT_PLOTSTYLES", "ACAD_PLOTSTYLENAME"), ("DICT_MATERIALS", "ACAD_MATERIAL"),
                       ("DICT_COLORS", "ACAD_COLOR"), ("DICT_VISUALSTYLE", "ACAD_VISUALSTYLE")):
            out[k] = H(self.nod.get(key, 0))
        out["BLOCK_MODEL_SPACE"] = H(self.model)
        out["BLOCK_PAPER_SPACE"] = H(self.paper)
        out["LTYPE_BYLAYER"] = H(n["linetypes"].get("BYLAYER", 0))
        out["LTYPE_BYBLOCK"] = H(n["linetypes"].get("BYBLOCK", 0))
        out["LTYPE_CONTINUOUS"] = H(n["linetypes"].get("CONTINUOUS", 0))
        self.g.header = out

    def class_section(self) -> None:
        items = []
        names = list(self.cnum)
        for nm in ALWAYS:
            if nm not in self.cnum:
                self.cnum[nm] = 500 + len(self.cnum)
                names.append(nm)
        for nm in sorted(names, key=lambda x: self.cnum[x]):
            cpp, app, proxy, ent, dv, mt = CLASSES.get(nm, ("AcDb" + nm.title().replace("_", ""), ODBX, 0, False, 20, 0))
            num = self.cnum[nm]
            cnt = self.ccount[nm]
            if nm == "ACDBPLACEHOLDER":
                cnt += self.ccount["PLACEHOLDER"]
            if nm == "LAYOUT" and self.ver >= 2004:
                cnt = self.ccount["LAYOUT"]
            items.append({"num": num, "proxy": proxy, "app": app, "cpp": cpp, "dxf": nm, "zombie": 0, "itemclass": 0x1F2 if ent else 0x1F3,
                          "count": cnt, "dwgver": dv, "maint": mt, "unk1": 0, "unk2": 0})
            self.g.classmap[num] = {"dxf": nm, "cpp": cpp, "entity": ent}
        self.g.classes = {"items": items}


def build(doc, ver: int) -> Graph:
    return Builder(doc, ver).build()
