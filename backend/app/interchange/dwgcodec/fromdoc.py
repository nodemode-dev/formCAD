import base64
import collections
import math

from ezdxf.math import OCS, Vec3

from app.doc import scene_objs
from app.interchange import dwgfit, dwgkept, dwgraw, mtextcolumns
from app.interchange.dwgcodec import header as HD
from app.interchange.dwgcodec import tables as TB
from app.interchange.dwgcodec.bits import BitWriter, _text_encode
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
    "DWFDEFINITION": ("AcDbDwfDefinition", ODBX, 1153, False, 26, 0),
    "DWFUNDERLAY": ("AcDbDwfReference", ODBX, 4095, True, 26, 0),
    "DGNDEFINITION": ("AcDbDgnDefinition", ODBX, 1153, False, 26, 0),
    "DGNUNDERLAY": ("AcDbDgnReference", ODBX, 4095, True, 26, 0),
    "SPATIAL_FILTER": ("AcDbSpatialFilter", ODBX, 0, False, 20, 0),
    "MESH": ("AcDbSubDMesh", ODBX, 0, True, 29, 0),
    "ARC_DIMENSION": ("AcDbArcDimension", ODBX, 1025, True, 25, 0),
    "LARGE_RADIAL_DIMENSION": ("AcDbRadialDimensionLarge", ODBX, 1025, True, 25, 0),
    "GEODATA": ("AcDbGeoData", ODBX, 4095, False, 27, 0),
    "ACDB_TEXTOBJECTCONTEXTDATA_CLASS": ("AcDbTextObjectContextData", ODBX, 1153, False, 27, 0),
    "DIMASSOC": ("AcDbDimAssoc", "AcDbDimAssoc", 0, False, 23, 12),
    "ACAD_TABLE": ("AcDbTable", ODBX, 1025, True, 25, 20),
    "TABLECONTENT": ("AcDbTableContent", ODBX, 1152, False, 25, 21),
    "TABLEGEOMETRY": ("AcDbTableGeometry", ODBX, 1152, False, 27, 1),
    "ACAD_EVALUATION_GRAPH": ("AcDbEvalGraph", ODBX, 1153, False, 25, 55),
    "BLOCKLINEARPARAMETER": ("AcDbBlockLinearParameter", ODBX, 1153, False, 25, 55),
    "BLOCKLINEARGRIP": ("AcDbBlockLinearGrip", ODBX, 1153, False, 25, 55),
    "BLOCKGRIPLOCATIONCOMPONENT": ("AcDbBlockGripExpr", ODBX, 1153, False, 25, 20),
    "BLOCKSCALEACTION": ("AcDbBlockScaleAction", ODBX, 1153, False, 25, 55),
    "BLOCKVISIBILITYPARAMETER": ("AcDbBlockVisibilityParameter", ODBX, 1153, False, 25, 55),
    "BLOCKVISIBILITYGRIP": ("AcDbBlockVisibilityGrip", ODBX, 1153, False, 25, 55),
    "ACDB_DYNAMICBLOCKPURGEPREVENTER_VERSION": ("AcDbDynamicBlockPurgePreventer", ODBX, 1153, False, 25, 61),
    "ACDB_BLOCKREPRESENTATION_DATA": ("AcDbBlockRepresentationData", ODBX, 1153, False, 25, 58),
    "ACSH_HISTORY_CLASS": ("AcDbShHistory", ODBX, 1153, False, 26, 0),
    "ACSH_BOX_CLASS": ("AcDbShBox", ODBX, 1153, False, 26, 0),
    "ACSH_EXTRUSION_CLASS": ("AcDbShExtrusion", ODBX, 1153, False, 26, 0),
    "ACDBASSOCPERSSUBENTMANAGER": ("AcDbAssocPersSubentManager", ODBX, 1024, False, 27, 50),
    "ACDBPERSSUBENTMANAGER": ("AcDbPersSubentManager", "AcDbPersSubentManager", 1024, False, 27, 50),
    "ACDBSECTIONVIEWSTYLE": ("AcDbSectionViewStyle", ODBX, 1025, False, 27, 50),
    "ACDBDETAILVIEWSTYLE": ("AcDbDetailViewStyle", ODBX, 1025, False, 33, 329),
    "DATATABLE": ("AcDbDataTable", ODBX, 1025, False, 20, 0),
    "LIGHT": ("AcDbLight", "SCENEOE", 1025, True, 29, 37),
    "CAMERA": ("AcDbCamera", "ACCAMERA", 195, True, 25, 0),
}
for _n, _cpp, _app, _proxy, _dv, _mt in (
        ("ACSH_BOOLEAN_CLASS", "AcDbShBoolean", ODBX, 1153, 25, 55), ("ACSH_BREP_CLASS", "AcDbShBrep", ODBX, 1153, 26, 0),
        ("ACSH_CONE_CLASS", "AcDbShCone", ODBX, 1153, 26, 0), ("ACSH_CYLINDER_CLASS", "AcDbShCylinder", ODBX, 1153, 26, 0),
        ("ACSH_FILLET_CLASS", "AcDbShFillet", ODBX, 1153, 25, 55), ("ACSH_LOFT_CLASS", "AcDbShLoft", ODBX, 1153, 26, 0),
        ("ACSH_REVOLVE_CLASS", "AcDbShRevolve", ODBX, 1153, 26, 0), ("ACSH_SPHERE_CLASS", "AcDbShSphere", ODBX, 1153, 26, 0),
        ("ACSH_SUBENT_MATERIAL_CLASS", "AcDbShSubentMaterial", ODBX, 1153, 25, 55), ("ACSH_SWEEP_CLASS", "AcDbShSweep", ODBX, 1153, 26, 0),
        ("ACSH_WEDGE_CLASS", "AcDbShWedge", ODBX, 1153, 26, 0), ("SUN", "AcDbSun", "SCENEOE", 1153, 29, 37),
        ("RENDERGLOBAL", "AcDbRenderGlobal", "SCENEOE", 1024, 29, 37), ("MENTALRAYRENDERSETTINGS", "AcDbMentalRayRenderSettings", "SCENEOE", 1024, 29, 37),
        ("RENDERENTRY", "AcDbRenderEntry", "SCENEOE", 1024, 29, 37), ("SKYLIGHT_BACKGROUND", "AcDbSkyBackground", "SCENEOE", 4095, 29, 37)):
    CLASSES[_n] = (_cpp, _app, _proxy, False, _dv, _mt)
_PRIM = ((90, "prim_major", "i"), (91, "prim_minor", "i"))
DXF_SPECS = {
    "ACSH_CYLINDER_CLASS": ("AcDbShCylinder", _PRIM + ((40, "height", "d"), (41, "major_radius", "d"), (42, "minor_radius", "d"), (43, "x_radius", "d"))),
    "ACSH_CONE_CLASS": ("AcDbShCone", _PRIM + ((40, "height", "d"), (41, "major_radius", "d"), (42, "minor_radius", "d"), (43, "x_radius", "d"))),
    "ACSH_WEDGE_CLASS": ("AcDbShWedge", _PRIM + ((40, "length", "d"), (41, "width", "d"), (42, "height", "d"))),
    "ACSH_SPHERE_CLASS": ("AcDbShSphere", _PRIM + ((40, "radius", "d"),)),
    "ACSH_BOOLEAN_CLASS": ("AcDbShBoolean", _PRIM + ((280, "operation", "i"), (92, "operand1", "i"), (93, "operand2", "i"))),
    "ACSH_SUBENT_MATERIAL_CLASS": ("AcDbShSubentMaterial", _PRIM + ((92, "operand", "i"), (93, "subent", "i"), (340, "subent_material", "h"))),
    "ACSH_FILLET_CLASS": ("AcDbShFillet", _PRIM + ((70, "method", "i"),)),
    "ACSH_LOFT_CLASS": ("AcDbShLoft", ()),
    "ACSH_REVOLVE_CLASS": ("AcDbShRevolve", _PRIM + ((10, "axis_point", "p"), (11, "axis_dir", "p"), (40, "revolve_angle", "d"), (41, "start_angle", "d"),
                                                      (42, "draft_angle", "d"), (43, "draft_start_distance", "d"), (44, "draft_end_distance", "d"),
                                                      (45, "twist_angle", "d"), (290, "solid", "i"), (291, "close_to_axis", "i"))),
    "RENDERGLOBAL": ("AcDbRenderGlobal", ((90, "class_version", "i"), (90, "procedure", "i"), (90, "destination", "i"), (290, "save_enabled", "i"),
                                          (1, "save_file", "s"), (90, "width", "i"), (90, "height", "i"), (290, "presets_first", "i"), (290, "high_info", "i"))),
    "MENTALRAYRENDERSETTINGS": ("AcDbMentalRayRenderSettings", tuple((
        {"BL": 90, "BS": 70, "BD": 40, "B": 290, "T": 1}[kind], name, {"BD": "d", "T": "s"}.get(kind, "i")) for kind, name in (
        ("BL", "mr_version"), ("BL", "sampling_min"), ("BL", "sampling_max"), ("BS", "filter_type"), ("BD", "filter_width"), ("BD", "filter_height"),
        ("BD", "contrast_r"), ("BD", "contrast_g"), ("BD", "contrast_b"), ("BD", "contrast_a"), ("BS", "shadow_mode"), ("B", "shadow_maps"),
        ("B", "ray_tracing"), ("BL", "trace_reflections"), ("BL", "trace_refractions"), ("BL", "trace_max"), ("B", "gi"), ("BL", "gi_samples"),
        ("B", "gi_radius_on"), ("BD", "gi_radius"), ("BL", "photons_per_light"), ("BL", "photon_reflections"), ("BL", "photon_refractions"),
        ("BL", "photon_max"), ("B", "final_gather"), ("BL", "fg_rays"), ("B", "fg_min_on"), ("B", "fg_max_on"), ("B", "fg_pixels"), ("BD", "fg_min"),
        ("BD", "fg_max"), ("BD", "luminance_scale"), ("BS", "diag_mode"), ("BS", "diag_grid_mode"), ("BD", "diag_grid_size"), ("BS", "diag_photon_mode"),
        ("BS", "diag_bsp_mode"), ("B", "export_mi"), ("T", "mi_file"), ("BL", "tile_size"), ("BS", "tile_order"), ("BL", "memory_limit"),
        ("B", "diag_samples"), ("BD", "energy_multiplier")))),
    "SKYLIGHT_BACKGROUND": ("AcDbSkyBackground", ((90, "class_version", "i"), (340, "sun", "h"))),
    "RENDERENTRY": ("AcDbRenderEntry", ((90, "class_version", "i"), (1, "image_file", "s"), (1, "preset", "s"), (1, "view", "s"), (90, "width", "i"), (90, "height", "i"))
                    + tuple((70, "%s_%s" % (s, p), "i") for s in ("start", "end") for p in ("year", "month", "day", "hour", "minute", "second", "msec"))
                    + ((40, "render_time", "d"), (90, "memory", "i"), (90, "materials", "i"), (90, "lights", "i"), (90, "triangles", "i"), (90, "display_index", "i"))),
}
RENDER_SETTINGS = ((90, "class_version", "i"), (1, "name", "s"), (290, "materials", "i"), (90, "texture_sampling", "i"), (290, "backfaces", "i"),
                   (290, "shadows", "i"), (1, "preview_file", "s"), (1, "description", "s"), (90, "display_index", "i"))
LOFT_TAIL = ((40, "start_draft_angle", "d"), (41, "end_draft_angle", "d"), (42, "start_draft_magnitude", "d"), (43, "end_draft_magnitude", "d"),
             (290, "arc_length", "i"), (291, "no_twist", "i"), (292, "align_direction", "i"), (293, "simple_surfaces", "i"), (294, "closed_surfaces", "i"),
             (295, "solid", "i"), (296, "ruled", "i"), (297, "virtual_guide", "i"), (70, "normal_type", "i"))
ALWAYS = ("ACDBDICTIONARYWDFLT", "ACDBPLACEHOLDER", "LAYOUT")
CARRY_SAME_ERA = {"ACDBASSOC2DCONSTRAINTGROUP", "ACDBASSOCGEOMDEPENDENCY", "BLOCKLOOKUPPARAMETER", "BLOCKLOOKUPACTION"}


def _era(ver: int) -> int:
    return 0 if ver <= 2000 else 1 if ver <= 2004 else 2 if ver <= 2010 else 3
DIMS = {0: "DIMENSION_LINEAR", 1: "DIMENSION_ALIGNED", 2: "DIMENSION_ANG2LN", 3: "DIMENSION_DIAMETER", 4: "DIMENSION_RADIUS",
        5: "DIMENSION_ANG3PT", 6: "DIMENSION_ORDINATE"}
TABLES = (("BLOCK_CONTROL", "block_records", "BLOCK_HEADER"), ("LAYER_CONTROL", "layers", "LAYER"), ("STYLE_CONTROL", "styles", "STYLE"),
          ("LTYPE_CONTROL", "linetypes", "LTYPE"), ("VIEW_CONTROL", "views", "VIEW"), ("UCS_CONTROL", "ucs", "UCS"),
          ("VPORT_CONTROL", "viewports", "VPORT"), ("APPID_CONTROL", "appids", "APPID"), ("DIMSTYLE_CONTROL", "dimstyles", "DIMSTYLE"))


LOOK_ATTRS = ("layer", "linetype", "color", "true_color", "transparency", "color_name", "ltscale", "invisible", "lineweight", "plotstyle_handle",
              "plotstyle_enum", "material_handle", "shadow_mode")
PLAIN = (int, float, str, tuple, bytes, bool, type(None))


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


class _Ref(int):
    pass


def _drop_dangling(x, live):
    if isinstance(x, dict):
        if len(x) <= 3 and "ref" in x and "code" in x:
            if x["ref"] and x["ref"] not in live:
                x["ref"] = 0
            return x
        for k, v in x.items():
            if type(v) in PLAIN:
                continue
            if isinstance(v, _Ref):
                if v and v not in live:
                    x[k] = _Ref(0)
            elif isinstance(v, (dict, list)):
                _drop_dangling(v, live)
    elif isinstance(x, list):
        for i, v in enumerate(x):
            if isinstance(v, _Ref):
                if v and v not in live:
                    x[i] = _Ref(0)
            elif isinstance(v, (dict, list)):
                _drop_dangling(v, live)
    return x


def _nearest_aci(rgb: int) -> int:
    from ezdxf.colors import aci2rgb

    r, g, b = (rgb >> 16) & 0xFF, (rgb >> 8) & 0xFF, rgb & 0xFF
    return min(range(1, 250), key=lambda i: sum((p - q) ** 2 for p, q in zip(aci2rgb(i), (r, g, b))))


class _Cur:
    def __init__(self, o, start=1):
        subs = o.xtags.subclasses[start:] if hasattr(o, "xtags") else []
        self.t = [(t.code, t.value) for s in subs for t in s]
        self.i = 0

    def at(self, name: str) -> bool:
        for j, (k, v) in enumerate(self.t):
            if k == 100 and v == name:
                self.i = j + 1
                return True
        return False

    def w(self, code, dv=None):
        if self.peek() == code:
            return self.next()
        return dv

    def upto(self, code, value):
        while self.i < len(self.t) and self.t[self.i] != (code, value):
            self.i += 1
        if self.i < len(self.t):
            self.i += 1
            return True
        return False

    def run(self, code) -> list:
        out = []
        while self.peek() == code:
            out.append(self.next())
        return out

    def peek(self):
        return self.t[self.i][0] if self.i < len(self.t) else None

    def get(self, code, dv=None):
        for j in range(self.i, len(self.t)):
            if self.t[j][0] == code:
                self.i = j + 1
                return self.t[j][1]
        return dv

    def next(self, dv=None):
        if self.i < len(self.t):
            self.i += 1
            return self.t[self.i - 1][1]
        return dv


CELL_TAGS = ((170, 0x1, "alignment", "i"), (283, 0x2, "fill_none", "i"), (63, 0x4, "fill_color", "c"), (64, 0x8, "content_color", "c"),
             (7, 0x10, "text_style", "s"), (140, 0x20, "text_height", "d"), (69, 0x40, "top_color", "c"), (65, 0x80, "right_color", "c"),
             (66, 0x100, "bottom_color", "c"), (68, 0x200, "left_color", "c"), (279, 0x400, "top_lineweight", "i"),
             (275, 0x800, "right_lineweight", "i"), (276, 0x1000, "bottom_lineweight", "i"), (278, 0x2000, "left_lineweight", "i"))
CELL_VIS = ((289, 0x4000, 0x440, "top_visible"), (285, 0x8000, 0x880, "right_visible"), (286, 0x10000, 0x1100, "bottom_visible"),
            (288, 0x20000, 0x2200, "left_visible"))


def _tc(aci, rgb=None) -> dict:
    if rgb is not None:
        return {"index": 0, "rgb": 0xC2000000 | (int(rgb) & 0xFFFFFF), "flag": 0}
    aci = int(aci)
    return {"index": 0, "rgb": {256: 0xC0000000, 0: 0xC1000000, 257: 0xC8000000}.get(aci, 0xC3000000 | (aci & 0xFF)), "flag": 0}


class _TableTags:
    def __init__(self, b):
        self.b = b

    def color(self, c):
        aci = c.w(62, 0)
        return _tc(aci, c.w(420))

    def value(self, c) -> dict:
        import struct

        old = c.peek() != 93
        v = {"flags": int(c.w(93, 0)), "data_type": int(c.w(90, 0))}
        data = []
        if old:
            while c.peek() in (1, 2, 3, 11, 91, 92, 140, 310, 330):
                data.append(c.t[c.i])
                c.i += 1
            v.update(unit_type=0, format="", text="")
            if not data:
                v["flags"] = 1
        else:
            while c.peek() is not None and c.peek() != 94 and c.t[c.i] != (304, "ACVALUE_END"):
                data.append(c.t[c.i])
                c.i += 1
            v["unit_type"] = int(c.w(94, 0))
            v["format"] = str(c.w(300, "") or "")
            v["text"] = str(c.w(302, "") or "")
            c.w(304)
        t = v["data_type"]
        if v["flags"] & 1 and self.b.ver >= 2007:
            return v
        get = lambda code, dv=None: next((x for k, x in data if k == code), dv)
        if t in (0, 1):
            v["value"] = int(get(91, 0))
        elif t == 2:
            v["value"] = float(get(140, 0.0))
        elif t == 4:
            s = "".join(str(x) for k, x in data if k in (2, 3)) + str(get(1, "") or "")
            s = _caret(s)
            v["value"] = s if self.b.ver < 2007 else (s + "\0").encode("utf-16-le")
        elif t in (8, 128, 512):
            v["value"] = b"".join(bytes(x) for k, x in data if k == 310)
        elif t in (16, 32):
            p = get(11, (0, 0, 0))
            p = tuple(float(x) for x in p)
            v["value"] = struct.pack("<2d", *p[:2]) if t == 16 else struct.pack("<3d", *_p3(p))
        elif t == 64:
            v["value"] = self.b.href(get(330, 0))
        else:
            v["value"] = 0
            v["data_type"] = 1
        return v

    def datamap(self, c) -> list:
        c.w(301)
        c.w(1)
        out = []
        for _ in range(int(c.w(90, 0))):
            name = str(c.w(300, "") or "")
            c.w(301)
            out.append({"name": name, "value": [self.value(c)]})
        c.w(309)
        return out

    def content_format(self, c) -> dict:
        c.w(300)
        c.w(1)
        f = {"override_flags": int(c.w(90, 0)), "property_flags": int(c.w(91, 0)), "value_data_type": int(c.w(92, 0)),
             "value_unit_type": int(c.w(93, 0)), "value_format": str(c.w(300, "") or ""), "rotation": float(c.w(40, 0.0)),
             "block_scale": float(c.w(140, 1.0)), "alignment": int(c.w(94, 1)), "content_color": self.color(c),
             "text_style": self.b.href(c.w(340, 0)), "text_height": float(c.w(144, 0.0))}
        c.w(309)
        return f

    def table_format(self, c) -> dict:
        c.w(300)
        c.w(1)
        s = {"style_type": int(c.w(90, 0)), "data_flags": int(c.w(170, 0))}
        if s["data_flags"]:
            s.update(override_flags=int(c.w(91, 0)), merge_flags=int(c.w(92, 0)), background=self.color(c), content_layout=int(c.w(93, 1)))
            s["content"] = [self.content_format(c)]
            s["margin_flags"] = int(c.w(171, 0))
            if s["margin_flags"] & 1:
                c.w(301)
                c.w(1)
                for k in ("margin_vertical", "margin_horizontal", "margin_bottom", "margin_right", "margin_hspacing", "margin_vspacing"):
                    s[k] = float(c.w(40, 0.0))
                c.w(309)
            borders = []
            for _ in range(int(c.w(94, 0))):
                e = {"edge": int(c.w(95, 0))}
                c.w(302)
                c.w(1)
                if e["edge"]:
                    e.update(override_flags=int(c.w(90, 0)), border_type=int(c.w(91, 1)), color=self.color(c), lineweight=int(c.w(92, -2)),
                             ltype=self.b.href(c.w(340, 0)), invisible=int(c.w(93, 0)), double_spacing=float(c.w(40, 0.0)))
                c.w(309)
                borders.append(e)
            s["borders"] = borders
        c.upto(309, "TABLEFORMAT_END")
        return s

    def cell_style_named(self, c) -> dict:
        s = self.table_format(c)
        c.upto(1, "CELLSTYLE_BEGIN")
        s.update(id=int(c.w(90, 0)), **{"class": int(c.w(91, 0))}, name=str(c.w(300, "") or ""))
        c.w(309)
        return s

    def cell(self, c) -> dict:
        c.upto(1, "LINKEDTABLEDATACELL_BEGIN")
        e = {"state": int(c.w(90, 0)), "tooltip": str(c.w(300, "") or ""), "custom": int(c.w(91, 0))}
        e["custom_items"] = self.datamap(c)
        e["has_link"] = int(c.w(92, 0))
        if e["has_link"]:
            e.update(link=self.b.href(c.w(340, 0)), link_rows=int(c.w(93, 0)), link_cols=int(c.w(94, 0)), link_unknown=int(c.w(96, 0)))
        contents = []
        for _ in range(int(c.w(95, 0))):
            c.upto(1, "CELLCONTENT_BEGIN")
            k = {"type": int(c.w(90, 0))}
            if k["type"] == 1:
                c.w(300)
                k["value"] = [self.value(c)]
            elif k["type"] in (2, 4):
                k["ref"] = self.b.href(c.w(340, 0))
            k["attrs"] = []
            for _a in range(int(c.w(91, 0))):
                k["attrs"].append({"attdef": self.b.href(c.w(330, 0)), "value": str(c.w(301, "") or ""), "index": int(c.w(92, 0))})
            c.upto(309, "CELLCONTENT_END")
            c.upto(1, "FORMATTEDCELLCONTENT_BEGIN")
            k["has_format"] = int(c.w(170, 0))
            if k["has_format"]:
                k["format"] = [self.content_format(c)]
            c.upto(309, "FORMATTEDCELLCONTENT_END")
            contents.append(k)
        e["contents"] = contents
        c.upto(309, "LINKEDTABLEDATACELL_END")
        c.upto(1, "FORMATTEDTABLEDATACELL_BEGIN")
        e["style"] = [self.table_format(c)]
        c.upto(309, "FORMATTEDTABLEDATACELL_END")
        c.upto(1, "TABLECELL_BEGIN")
        e["style_id"] = int(c.w(90, 0))
        e["geom_flag"] = int(c.w(91, 0))
        if e["geom_flag"]:
            e.update(geom_unknown=int(c.w(91, 0)), geom_w=float(c.w(40, 0.0)), geom_h=float(c.w(41, 0.0)), geom_h_unknown=self.b.href(c.w(330, 0)),
                     geom_data_flags=int(c.w(92, 0)))
            if e["geom_data_flags"]:
                e["geometry"] = [{"top_left": _p3(c.w(10, (0, 0, 0))), "center": _p3(c.w(11, (0, 0, 0))), "content_width": float(c.w(43, 0.0)),
                                  "content_height": float(c.w(44, 0.0)), "width": float(c.w(45, 0.0)), "height": float(c.w(46, 0.0)),
                                  "flags": int(c.w(95, 0))}]
        c.upto(309, "TABLECELL_END")
        return e

    def content(self, o) -> dict:
        c = _Cur(o)
        c.at("AcDbLinkedData")
        t = {"name": str(c.w(1, "") or ""), "description": str(c.w(300, "") or "")}
        c.at("AcDbLinkedTableData")
        cols = []
        for _ in range(int(c.w(90, 0))):
            c.upto(1, "LINKEDTABLEDATACOLUMN_BEGIN")
            col = {"name": str(c.w(300, "") or ""), "custom": int(c.w(91, 0))}
            col["custom_items"] = self.datamap(c)
            c.upto(1, "FORMATTEDTABLEDATACOLUMN_BEGIN")
            col["style"] = [self.table_format(c)]
            c.upto(1, "TABLECOLUMN_BEGIN")
            col["style_id"] = int(c.w(90, 0))
            col["width"] = float(c.w(40, 0.0))
            c.upto(309, "TABLECOLUMN_END")
            cols.append(col)
        t["cols"] = cols
        rows = []
        for _ in range(int(c.w(91, 0))):
            c.upto(1, "LINKEDTABLEDATAROW_BEGIN")
            row = {"cells": [self.cell(c) for _k in range(int(c.w(90, 0)))]}
            row["custom"] = int(c.w(91, 0))
            row["custom_items"] = self.datamap(c)
            c.upto(1, "FORMATTEDTABLEDATAROW_BEGIN")
            row["style"] = [self.table_format(c)]
            c.upto(1, "TABLEROW_BEGIN")
            row["style_id"] = int(c.w(90, 0))
            row["height"] = float(c.w(40, 0.0))
            c.upto(309, "TABLEROW_END")
            rows.append(row)
        t["rows"] = rows
        t["fields"] = [self.b.href(c.next()) for _ in range(int(c.w(92, 0)))]
        c.at("AcDbFormattedTableData")
        t["table_style_override"] = [self.table_format(c)]
        merged = []
        for _ in range(int(c.w(90, 0))):
            merged.append({"top": int(c.w(91, 0)), "left": int(c.w(92, 0)), "bottom": int(c.w(93, 0)), "right": int(c.w(94, 0))})
        t["merged"] = merged
        c.at("AcDbTableContent")
        t["tablestyle"] = self.b.href(c.w(340, 0))
        return t


_VS_TPL = {}
VS_NAMED = {"face_lighting_model": "face_lighting_model", "face_lighting_quality": "face_lighting_quality", "face_color_mode": "face_color_mode",
            "face_modifiers": "face_modifiers", "face_opacity": "face_opacity_level", "face_specular": "face_specular_level",
            "face_mono_color": "face_style_mono_color", "edge_model": "edge_style_model", "edge_style": "edge_style",
            "edge_intersection_color": "edge_intersection_color", "edge_obscured_color": "edge_obscured_color",
            "edge_obscured_ltype": "edge_obscured_linetype", "edge_intersection_ltype": "edge_intersection_linetype",
            "edge_crease_angle": "edge_crease_angle", "edge_modifiers": "edge_modifiers", "edge_color": "edge_color",
            "edge_opacity": "edge_opacity_level", "edge_width": "edge_width", "edge_overhang": "edge_overhang", "edge_jitter": "edge_jitter",
            "edge_silhouette_color": "edge_silhouette_color", "edge_silhouette_width": "edge_silhouette_width", "edge_halo_gap": "edge_halo_gap",
            "edge_isolines": "edge_isoline_count", "edge_hide_precision": "edge_hide_precision", "display_settings": "edge_style_apply",
            "display_brightness": "style_display_settings", "brightness": "brightness", "shadow_type": "shadow_type"}
VS_INDEX = {k: i for i, k in enumerate(("face_lighting_model", "face_lighting_quality", "face_color_mode", "face_modifiers", "face_opacity",
                                        "face_specular", "face_mono_color", "edge_model", "edge_style", "edge_intersection_color",
                                        "edge_obscured_color", "edge_obscured_ltype", "edge_intersection_ltype", "edge_crease_angle",
                                        "edge_modifiers", "edge_color", "edge_opacity", "edge_width", "edge_overhang", "edge_jitter",
                                        "edge_silhouette_color", "edge_silhouette_width", "edge_halo_gap", "edge_isolines",
                                        "edge_hide_precision", "display_brightness", "brightness", "shadow_type"))}
SAB_ENDS = (b"\x0e\x03End\x0e\x02of\x0e\x04ACIS\x0d\x04data", b"\x0e\x03End\x0e\x02of\x0e\x03ASM\x0d\x04data")


def _sab_end(sab: bytes) -> bytes:
    sab = bytes(sab)
    if any(x[2:] in sab[-64:] for x in SAB_ENDS):
        return sab
    return sab + SAB_ENDS[1 if sab.startswith(b"ASM") else 0]


def _sat_encrypt(lines: list) -> bytes:
    raw = ("\r\n".join(lines) + "\r\n").encode("cp1252", "replace")
    return bytes(0x9F - b if 0x21 <= b <= 0x7E else b for b in raw)


SAT_NUMS = {"asmheader": ("4",), "body": ("4", ""), "lump": ("4", ""), "shell": ("4", ""), "face": ("4", ""), "loop": ("4", ""),
            "coedge": ("4", ""), "edge": ("466", "66", ""), "vertex": ("4", "44", ""), "point": ("4p", "p"), "plane-surface": ("4pvv", "pvv"),
            "straight-curve": ("4pv", "pv"), "transform": ("4vvvv6", "vvvv6"), "persubent-acadSolidHistory-attrib": ("44444", "4444")}
SAT_BOOLS = {"forward": 0, "reversed": 1, "single": 0, "double": 1, "out": 0, "in": 1, "I": 0, "F": 1, "forward_v": 0, "reverse_v": 1,
             "no_rotate": 0, "rotate": 1, "no_reflect": 0, "reflect": 1, "no_shear": 0, "shear": 1}


def _sab_str(s: str) -> bytes:
    import struct

    b = s.encode("utf-8")
    if len(b) < 0x100:
        return bytes((0x07, len(b))) + b
    if len(b) < 0x10000:
        return b"\x08" + struct.pack("<H", len(b)) + b
    return b"\x09" + struct.pack("<I", len(b)) + b


def _sat_to_sab(lines: list, date: str):
    import struct

    try:
        head = lines[0].split()
        version = int(head[0])
        pieces = []
        rest = lines[1]
        for _ in range(3):
            rest = rest.lstrip()
            sp = rest.find(" ")
            n = int(rest[:sp] if sp >= 0 else rest)
            rest = rest[sp + 1:] if sp >= 0 else ""
            pieces.append(rest[:n])
            rest = rest[n:]
        product, acis_ver = pieces[0], pieces[1]
        units = [float(x) for x in lines[2].split()[:3]]
        out = bytearray(b"ACIS BinaryFile" + struct.pack("<iiii", version, 0, int(head[2]), int(head[3])))
        out += _sab_str(product) + _sab_str(acis_ver) + _sab_str(date)
        for u in units:
            out += b"\x06" + struct.pack("<d", u)
        text = " ".join(lines[3:])
        recs = [x.strip() for x in text.split("#")]
        recs = [x for x in recs if x]
        for rec in recs:
            if rec.startswith(("End-of-ACIS-data", "End-of-ASM-data")):
                break
            toks = rec.split()
            name = toks[0]
            parts = name.split("-")
            for p in parts[:-1]:
                out += bytes((0x0E, len(p))) + p.encode()
            out += bytes((0x0D, len(parts[-1]))) + parts[-1].encode()
            nums = []
            body = []
            j = 1
            prev_f = False
            while j < len(toks):
                t = toks[j]
                if t.startswith("$"):
                    body.append(("p", int(t[1:])))
                elif t.startswith("@"):
                    n = int(t[1:])
                    s = " ".join(toks[j + 1:])[:n]
                    body.append(("s", s))
                    j += len(s.split()) if s else 0
                elif t in SAT_BOOLS:
                    body.append(("b", SAT_BOOLS[t]))
                    prev_f = t == "F"
                    j += 1
                    continue
                elif t in ("{", "}"):
                    body.append(("x", 0x0F if t == "{" else 0x10))
                else:
                    float(t)
                    if prev_f:
                        body.append(("d", float(t)))
                    else:
                        body.append(("n", t))
                        nums.append(t)
                prev_f = False
                j += 1
            kinds = next((k for k in SAT_NUMS.get(name, ()) if sum(3 if c in "pv" else 1 for c in k) == len(nums)), None)
            if kinds is None:
                return None
            slots = []
            for c in kinds:
                slots += [c] + ([None, None] if c in "pv" else [])
            k = 0
            for kind, v in body:
                if kind == "p":
                    out += b"\x0c" + struct.pack("<i", v)
                elif kind == "s":
                    out += _sab_str(v)
                elif kind == "b":
                    out.append(0x0A if v else 0x0B)
                elif kind == "x":
                    out.append(v)
                elif kind == "d":
                    out += b"\x06" + struct.pack("<d", v)
                else:
                    c = slots[k] or ""
                    if c == "4":
                        out += b"\x04" + struct.pack("<i", int(v))
                    elif c == "6":
                        out += b"\x06" + struct.pack("<d", float(v))
                    elif c in ("p", "v"):
                        out += (b"\x13" if c == "p" else b"\x14") + struct.pack("<3d", *(float(x) for x in nums[k:k + 3]))
                    k += 1
            out.append(0x11)
        out += SAB_ENDS[1 if version >= 21800 else 0]
        return bytes(out)
    except (ValueError, IndexError, TypeError):
        return None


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
        self.lost = collections.Counter()
        self.acis = {}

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
        self.root_h = 0
        self.inserts = collections.defaultdict(list)
        self.carry_cpp = {}
        self.kept_classes = {}
        self.looks = {}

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
                    b = s.encode("utf-16-le", "surrogatepass")
                    out += struct.pack("<H", len(b) // 2) + b
                else:
                    b = _text_encode(s)[:255]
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
        ns = e.dxf.__dict__
        key = (type(e), *[ns.get(k) for k in LOOK_ATTRS])
        look = self.looks.get(key)
        if look is None:
            look = self.looks[key] = self.look(e)
        rec.update(look)
        return rec

    def look(self, e) -> dict:
        rec = {}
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
        book = self.book_handle(d.get("color_name")) if self.ver >= 2004 and d.is_supported("color_name") else 0
        if book:
            rec["color"] = {"flags": 0xC000 | (rec["color"]["flags"] & 0x2000), "index": int(d.get("color", 7)) & 0x1FF}
            if "alpha" in rec["color"] or d.get("transparency") is not None:
                rec["color"]["alpha"] = int(d.get("transparency"))
            rec["color_book"] = {"code": 5, "ref": book}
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

    def book_handle(self, name) -> int:
        if not name:
            return 0
        m = getattr(self, "_books", None)
        if m is None:
            m = self._books = {}
            for o in self.db.values():
                if o.dxftype() == "DBCOLOR":
                    try:
                        nm = str(_Cur(o).get(430, "") or "")
                    except Exception:
                        nm = ""
                    if nm:
                        m[nm.upper()] = _hx(o.dxf.handle)
        return m.get(str(name).upper(), 0)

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
        for rec in self.recs.values():
            if "raw_refs" in rec:
                dwgraw.seal(rec)
        self.relocate_root()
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
            ents = list(tbl)
            if rname == "STYLE":
                seen = {_hx(e.dxf.handle) for e in ents}
                hh = self.controls[ctrl]
                ents += [e for e in self.db.values() if e.dxftype() == "STYLE" and _hx(e.dxf.handle) not in seen
                         and _hx(e.dxf.get("owner", "0")) == hh and int(e.dxf.get("flags", 0)) & 1]
            for e in ents:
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
                          front_clip=float(d.get("front_clipping", 0.0)), back_clip=float(d.get("back_clipping", 0.0)),
                          camera_plottable=1 if int(d.get("camera_plottable", 0) or 0) else 0)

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
        rec.update(render_mode=int(d.get("render_mode", 0)), ucs_per_viewport=int(d.get("ucs_vp", 1)), ucs_origin=_p3(d.get("ucs_origin", (0, 0, 0))),
                   ucs_x=_p3(d.get("ucs_xaxis", (1, 0, 0))), ucs_y=_p3(d.get("ucs_yaxis", (0, 1, 0))), ucs_elevation=float(d.get("elevation", 0.0)),
                   ucs_ortho_type=int(d.get("ucs_ortho_type", 0)), grid_flags=int(d.get("unknown1", 3)), grid_major=int(d.get("major_grid_lines", 5)),
                   use_default_lights=int(d.get("default_lighting_on", 1)), default_lighting_type=int(d.get("default_lighting_type", 1)),
                   brightness=float(d.get("brightness", 0.0)), contrast=float(d.get("contrast", 0.0)))
        if d.get("ambient_color_aci") is not None or d.get("ambient_true_color") is not None:
            rec["ambient_color"] = TB.color(self.ver, int(d.get("ambient_color_aci", 7)), d.get("ambient_true_color"))
        for key, attr in (("visual_style", "visual_style_handle"), ("background", "background_handle"), ("named_ucs", "ucs_handle"),
                          ("base_ucs", "base_ucs_handle"), ("sun", "sun_handle")):
            h = self.href(d.get(attr))
            if h:
                rec[key] = h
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
        rec["xref"] = 1 if flags & 12 else 0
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
            self.g.lost[t] += 1
            return None
        try:
            rec = fn(e, owner)
        except (ValueError, TypeError, KeyError, AttributeError, IndexError, ZeroDivisionError) as err:
            self.g.skipped["%s (%s)" % (t, str(err)[:40])] += 1
            self.g.lost[t] += 1
            return None
        if rec is None:
            self.g.skipped[t] += 1
            self.g.lost[t] += 1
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

    def e_formcad_dwgentity(self, e, owner):
        data = dwgkept.of_entity(e)
        if data is None or int(data.get("ver") or 0) != self.ver:
            return None
        name = str(data["type"])
        c = data.get("class") or {}
        proxy = bool(data.get("proxy"))
        if name not in CLASSES and name not in NUM:
            self.kept_classes[name] = (str(c.get("cpp") or "AcDbEntity"), str(c.get("app") or ODBX), int(c.get("flags") or 0), True, 25, 0)
        r = self.entity(e, "PROXY_ENTITY" if proxy else name, owner)
        r.update(self.look(dwgkept.stated(e)))
        dwgkept.fill(r, data, self.tnum(name) if proxy else 0)
        if data.get("sab"):
            self.g.acis[r["handle"]] = base64.b64decode(data["sab"])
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
            app = self.names["appids"].get(dwgfit.APP)
            if fit and app and (rows := dwgfit.tags(e, ctrl)):
                r["eed"] = [*r["eed"], {"app": {"code": 5, "ref": app}, "data": self.eed_bytes(rows)}]
        elif len(fit) >= 2:
            r["scenario"] = 1 if self.ver >= 2013 else 2
            r["spline_flags"] = ((flags >> 7) & 0xFF) | 9 | (4 if flags & 1 else 0)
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
        if self.ver < 2018 and not r["text"] and getattr(e, "has_embedded_mtext_entity", False):
            try:
                r["text"] = " ".join(e.virtual_mtext_entity().plain_text(split=True))
            except Exception:
                pass
        if self.ver >= 2018 and getattr(e, "has_embedded_mtext_entity", False):
            try:
                m = e.virtual_mtext_entity()
            except Exception:
                m = None
            if m is not None:
                emb = {"entmode": 0, "has_ds": 0, "color": r["color"], "ltype_scale": 1.0, "ltype_flags": 0, "plotstyle_flags": 0,
                       "material_flags": 0, "shadow": 0, "full_vs": 0, "face_vs": 0, "edge_vs": 0, "invisible": 0, "lineweight": 29,
                       "owner": 0, "reactor_handles": [], "layer": r["layer"]}
                bl = self.names["linetypes"].get("BYLAYER")
                if bl:
                    emb.update(ltype_flags=3, ltype=bl)
                if self.placeholder:
                    emb.update(plotstyle_flags=3, plotstyle=self.placeholder)
                self.mtext_body(emb, m)
                r["attr_type"] = int(d.get("attribute_type", 2)) if int(d.get("attribute_type", 2)) in (2, 4) else 2
                r["mtext"] = [emb]
                r["annot_size"] = 0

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
        return self.mtext_body(r, e)

    def mtext_body(self, r, e):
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
            if getattr(e, "has_columns", False):
                r.update(mtextcolumns.to_record(e.columns))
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
                r["gradient_single"] = 1 if grad.one_color or grad.number_of_colors == 1 else 0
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
        pixel = False
        for p in e.paths:
            flag = int(p.path_type_flags)
            src = [_hx(x) for x in getattr(p, "source_boundary_objects", [])] if assoc else []
            src = [x for x in src if x in self.db_handles]
            item = {"flag": flag, "boundary": [{"code": 4, "ref": x} for x in src]}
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
        return r

    def hatch_edge(self, ed) -> dict:
        k = ed.type.name
        if k in ("ARC", "ELLIPSE"):
            first, last = (ed.start_angle, ed.end_angle) if ed.ccw else (360.0 - ed.end_angle, 360.0 - ed.start_angle)
        if k == "LINE":
            return {"kind": 1, "start": _p2(ed.start), "end": _p2(ed.end)}
        if k == "ARC":
            return {"kind": 2, "center": _p2(ed.center), "radius": float(ed.radius), "start_angle": _rad(first),
                    "end_angle": _rad(last), "ccw": 1 if ed.ccw else 0}
        if k == "ELLIPSE":
            return {"kind": 3, "center": _p2(ed.center), "major": _p2(ed.major_axis), "ratio": float(ed.ratio),
                    "start_angle": _rad(first), "end_angle": _rad(last), "ccw": 1 if ed.ccw else 0}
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

    def e_mesh(self, e, owner):
        d = _D(e)
        r = self.entity(e, "MESH", owner)
        r["version"] = int(d.get("version", 2))
        r["blend_crease"] = int(d.get("blend_crease", 0))
        r["subdivision"] = int(d.get("subdivision_levels", 0))
        r["verts"] = [_p3(v) for v in e.vertices]
        fd = []
        for f in e.faces:
            fd.append(len(f))
            fd += [int(i) for i in f]
        r["facedata"] = fd
        r["edges"] = [{"a": int(a), "b": int(b)} for a, b in e.edges]
        r["creases"] = [float(v) for v in e.creases]
        r["noverrides"] = 0
        return r

    def e_3dsolid(self, e, owner, name="3DSOLID"):
        d = _D(e)
        sat = [str(x) for x in (getattr(e, "sat", None) or [])]
        sab = bytes(getattr(e, "sab", None) or b"")
        if not sat and not sab:
            return None
        r = self.entity(e, name, owner)
        r.update(has_point=0, isolines=int(self.doc.header.get("$ISOLINES", 4) or 4), isolines_present=1, wires=[],
                 silhouettes=[], acis_empty2=1, wireframe=1)
        from app.interchange import acis as A

        if sat and not sab and self.ver >= 2004:
            try:
                sab = bytes(A.to_sab(sat))
            except Exception:
                sab = _sat_to_sab(sat, self.acis_date()) or b""
            if not sab:
                self.g.skipped["%s kept as SAT (no SAB form)" % name] += 1
        if sab and not sat and self.ver < 2004:
            try:
                sat = [str(x).rstrip("\n") for x in A.to_sat(sab)]
            except Exception:
                self.g.skipped["%s kept as SAB (no SAT form)" % name] += 1
        use_sab = bool(sab) and (self.ver >= 2004 or not sat)
        if self.ver >= 2013 and use_sab:
            r["acis_empty"] = 1
            self.g.acis[r["handle"]] = _sab_end(sab)
        elif use_sab:
            r.update(acis_empty=0, acis_unknown=0, acis_version=2, sab=_sab_end(sab))
        else:
            raw = _sat_encrypt(sat)
            r.update(acis_empty=0, acis_unknown=1, acis_version=1, sat_blocks=[raw[i:i + 4096] for i in range(0, len(raw), 4096)], acis_end=0)
        if self.ver >= 2007:
            r["materials"] = []
        if self.ver >= 2013:
            import uuid

            u = str(d.get("uid", "") or "")
            try:
                g = uuid.UUID(u)
            except ValueError:
                g = uuid.uuid5(uuid.NAMESPACE_OID, "formcad-acis-%X" % r["handle"])
            b = g.bytes
            sgn = lambda v: v - 0x10000 if v >= 0x8000 else v
            r.update(guid_flag=int(d.get("flags", 1) or 0), guid1=int.from_bytes(b[0:4], "big"), guid2=sgn(int.from_bytes(b[4:6], "big")),
                     guid3=sgn(int.from_bytes(b[6:8], "big")), guid4=b[8:16], unknown_2013=0)
            if r["guid1"] >= 0x80000000:
                r["guid1"] -= 0x100000000
        if name == "3DSOLID" and self.ver >= 2007:
            r["history"] = {"code": 3, "ref": self.href(d.get("history_handle", 0)) if d.is_supported("history_handle") else 0}
        return r

    def acis_date(self) -> str:
        import datetime

        try:
            jd = float(self.doc.header.get("$TDUPDATE", 2451545.0))
            dt = datetime.datetime(1970, 1, 1) + datetime.timedelta(days=jd - 2440587.5)
        except (TypeError, ValueError, OverflowError):
            dt = datetime.datetime(2000, 1, 1)
        return "%s %2d %s" % (dt.strftime("%a %b"), dt.day, dt.strftime("%H:%M:%S %Y"))

    def e_region(self, e, owner):
        return self.e_3dsolid(e, owner, "REGION")

    def e_body(self, e, owner):
        return self.e_3dsolid(e, owner, "BODY")

    def shape_ref(self, name: str) -> tuple:
        cache = getattr(self, "_shapes", None)
        if cache is None:
            cache = self._shapes = {}
            ltref = set()
            for r in self.recs.values():
                if r.get("_name") == "LTYPE":
                    ltref |= {x.get("shapefile") for x in r.get("dashes", [])}
            styles = [r for r in self.recs.values() if r.get("_name") == "STYLE" and r.get("shapefile")]
            styles.sort(key=lambda r: (r["handle"] in ltref, -r["handle"]))
            self._shape_styles = styles
        if name in cache:
            return cache[name]
        from ezdxf.fonts import shapefile

        hit = None
        for st in self._shape_styles:
            try:
                n = shapefile.find_shape_number(str(st.get("font", "")), name.encode("cp1252", "replace"))
            except Exception:
                n = -1
            if n > 0:
                hit = (n, st["handle"])
                break
        if hit is None:
            used = {v[0] for v in cache.values()}
            n = 1
            while n in used:
                n += 1
            hit = (n, self._shape_styles[0]["handle"] if self._shape_styles else self.style_h("STANDARD"))
            self.g.skipped["SHAPE number guessed (shape file not found)"] += 1
        cache[name] = hit
        return hit

    def e_shape(self, e, owner):
        d = _D(e)
        r = self.entity(e, "SHAPE", owner)
        r["insert"] = _p3(d.get("insert", (0, 0, 0)))
        r["scale"] = float(d.get("size", 1.0))
        r["rotation"] = _rad(d.get("rotation", 0.0))
        r["width_factor"] = float(d.get("xscale", 1.0))
        r["oblique"] = _rad(d.get("oblique", 0.0))
        r["thickness"] = float(d.get("thickness", 0.0))
        r["extrusion"] = _p3(d.get("extrusion", (0, 0, 1)))
        r["shape_no"], r["style"] = self.shape_ref(str(d.get("name", "")))
        return r

    def e_pdfunderlay(self, e, owner, name="PDFUNDERLAY"):
        d = _D(e)
        r = self.entity(e, name, owner)
        r["extrusion"] = _p3(d.get("extrusion", (0, 0, 1)))
        r["insert"] = _p3(d.get("insert", (0, 0, 0)))
        r["rotation"] = _rad(d.get("rotation", 0.0))
        r["scale"] = (float(d.get("scale_x", 1.0)), float(d.get("scale_y", 1.0)), float(d.get("scale_z", 1.0)))
        r["flags"] = (int(d.get("flags", 2)) | 1) & 0xFF
        r["contrast"] = int(d.get("contrast", 100)) & 0xFF
        r["fade"] = int(d.get("fade", 0)) & 0xFF
        r["boundary"] = [_p2(p) for p in (e.boundary_path or [])]
        r["definition"] = self.href(d.get("underlay_def_handle", 0))
        return r

    def e_dwfunderlay(self, e, owner):
        return self.e_pdfunderlay(e, owner, "DWFUNDERLAY")

    def e_dgnunderlay(self, e, owner):
        return self.e_pdfunderlay(e, owner, "DGNUNDERLAY")

    def e_light(self, e, owner):
        d = _D(e)
        r = self.entity(e, "LIGHT", owner)
        r["class_version"] = int(d.get("version", 1) or 1)
        r["name"] = str(d.get("name", "") or "")
        r["light_type"] = int(d.get("type", 2))
        r["status"] = 1 if int(d.get("status", 1)) else 0
        rgb = d.get("lamp_true_color")
        aci = d.get("lamp_color")
        if rgb is None and aci is None:
            rgb = scene_objs.WHITE
        r["lamp_color"] = self.cmc(int(aci if aci is not None else 7), None if rgb is None else int(rgb) & 0xFFFFFF)
        r["plot_glyph"] = 1 if int(d.get("plot_glyph", 0)) else 0
        r["intensity"] = float(d.get("intensity", 1.0))
        r["position"] = _p3(d.get("location", (0, 0, 0)))
        r["target"] = _p3(d.get("target", (0, 0, -1)))
        r["attenuation_type"] = int(d.get("attenuation_type", 0))
        r["use_limits"] = 1 if int(d.get("use_attenuation_limits", 0)) else 0
        r["limit_start"] = float(d.get("attenuation_start_limits", 1.0))
        r["limit_end"] = float(d.get("attenuation_end_limits", 10.0))
        r["hotspot"] = _rad(d.get("hotspot_angle", 45.0))
        r["falloff"] = _rad(d.get("falloff_angle", 50.0))
        r["cast_shadows"] = 1 if int(d.get("cast_shadows", 1)) else 0
        r["shadow_type"] = int(d.get("shadow_type", 0))
        r["shadow_map_size"] = int(d.get("shadow_map_size", 256))
        r["shadow_softness"] = int(d.get("shadow_map_softness", 1)) & 0xFF
        return r

    def e_camera(self, e, owner):
        r = self.entity(e, "CAMERA", owner)
        r["view"] = self.href(_D(e).get("view_handle", "0"))
        return r

    def e_ole2frame(self, e, owner):
        sub = getattr(e, "acdb_ole2frame", None)
        if sub is not None:
            items = [(t.code, t.value) for t in sub][1:]
        else:
            cur = _Cur(e)
            if not cur.at("AcDbOle2Frame"):
                return None
            items = cur.t[cur.i:]
        vals = {}
        data = bytearray()
        for k, v in items:
            if k == 310:
                data += bytes(v) if not isinstance(v, str) else bytes.fromhex(v)
            elif k == 100:
                break
            else:
                vals.setdefault(k, v)
        r = self.entity(e, "OLE2FRAME", owner)
        r["flags"] = int(vals.get(70, 2))
        r["mode"] = int(vals.get(72, 0))
        r["data"] = bytes(data)
        r["unknown"] = int(vals.get(73, 1)) & 0xFF
        return r

    def e_oleframe(self, e, owner):
        cur = _Cur(e)
        if not cur.at("AcDbOleFrame"):
            return None
        data = bytearray()
        vals = {}
        for k, v in cur.t[cur.i:]:
            if k == 310:
                data += bytes(v) if not isinstance(v, str) else bytes.fromhex(v)
            elif k == 100:
                break
            else:
                vals.setdefault(k, v)
        r = self.entity(e, "OLEFRAME", owner)
        r["flags"] = int(vals.get(70, 2))
        r["mode"] = int(vals.get(72, 0))
        r["data"] = bytes(data)
        r["unknown"] = int(vals.get(73, 1)) & 0xFF
        return r

    def href(self, v) -> int:
        h = _hx(v)
        return _Ref(h if h in self.db_handles else 0)

    def e_multileader(self, e, owner):
        d = _D(e)
        r = self.entity(e, "MULTILEADER", owner)
        g = lambda k, dv: d.get(k) if d.get(k) is not None else dv
        col = lambda v: self.raw_color(int(v if v is not None else -1056964608))
        c = e.context
        x = {"scale": float(c.scale), "base": _p3(c.base_point), "text_height": float(c.char_height), "arrow_size": float(c.arrow_head_size),
             "landing_gap": float(c.landing_gap_size), "left_attach": int(c.left_attachment), "right_attach": int(c.right_attachment),
             "text_align": int(c.text_align_type), "attach_type": int(c.attachment_type), "base_point": _p3(c.plane_origin),
             "base_dir": _p3(c.plane_x_axis), "base_vertical": _p3(c.plane_y_axis), "normal_reversed": int(c.plane_normal_reversed),
             "top_attach": int(c.top_attachment), "bottom_attach": int(c.bottom_attachment)}
        roots = []
        for ld in c.leaders:
            br = [_p3(p) for p in ld.breaks]
            lines = []
            for ln in ld.lines:
                info = []
                cur = None
                for b in ln.breaks:
                    if isinstance(b, int):
                        cur = {"segment": b, "pairs": []}
                        info.append(cur)
                    elif cur is not None:
                        if cur["pairs"] and "end" not in cur["pairs"][-1]:
                            cur["pairs"][-1]["end"] = _p3(b)
                        else:
                            cur["pairs"].append({"start": _p3(b)})
                for b in info:
                    b["pairs"] = [p for p in b["pairs"] if "end" in p]
                lines.append({"points": [_p3(p) for p in ln.vertices], "breakinfo": info, "index": int(ln.index), "leader_type": 1,
                              "color": col(ln.color), "linetype": 0, "lineweight": -2, "arrow_size": 0.0, "arrow": 0, "overrides": 0})
            roots.append({"content_valid": int(ld.has_last_leader_line), "unknown": int(ld.has_dogleg_vector), "connection": _p3(ld.last_leader_point),
                          "direction": _p3(ld.dogleg_vector), "breaks": [{"start": br[i], "end": br[i + 1]} for i in range(0, len(br) - 1, 2)],
                          "index": int(ld.index), "landing": float(ld.dogleg_length), "lines": lines, "attach_dir": int(ld.attachment_direction)})
        x["roots"] = roots
        m = c.mtext
        x["has_text"] = 1 if m is not None else 0
        if m is not None:
            x.update(text=_caret(m.default_content), text_normal=_p3(m.extrusion), text_style=self.href(m.style_handle), text_location=_p3(m.insert),
                     text_direction=_p3(m.text_direction), text_rotation=float(m.rotation), box_width=float(m.width), box_height=float(m.defined_height),
                     line_spacing=float(m.line_spacing_factor), line_spacing_style=int(m.line_spacing_style), text_color=col(m.color),
                     alignment=int(m.alignment), flow=int(m.flow_direction), bg_color=col(m.bg_color), bg_scale=float(m.bg_scale_factor),
                     bg_transparency=int(m.bg_transparency), bg_fill=int(m.use_window_bg_color), bg_mask=int(m.has_bg_fill),
                     column_type=int(m.column_type), auto_height=int(m.use_auto_height), column_width=float(m.column_width),
                     column_gutter=float(m.column_gutter_width), column_flow_reversed=int(m.column_flow_reversed),
                     column_sizes=[float(v) for v in m.column_sizes], word_break=int(m.use_word_break), unknown=0)
        b = c.block
        x["has_block"] = 1 if m is None and b is not None else 0
        if x["has_block"]:
            mat = [float(v) for v in (b._matrix or [])]
            if len(mat) != 16:
                mat = [1.0 if i % 5 == 0 else 0.0 for i in range(16)]
            x.update(block=self.href(b.block_record_handle), block_normal=_p3(b.extrusion), block_location=_p3(b.insert), block_scale=_p3(b.scale),
                     block_rotation=float(b.rotation), block_color=col(b.color), block_matrix=mat)
        r["context"] = x
        r.update(version=int(g("version", 2)), style=self.href(g("style_handle", 0)), overrides=int(g("property_override_flags", 0)),
                 leader_type=int(g("leader_type", 1)), leader_color=col(g("leader_line_color", None)),
                 leader_linetype=self.href(g("leader_linetype_handle", 0)), leader_lineweight=int(g("leader_lineweight", -2)),
                 landing=int(g("has_landing", 1)), dogleg=int(g("has_dogleg", 1)), landing_distance=float(g("dogleg_length", 8.0)),
                 arrow=self.href(g("arrow_head_handle", 0)), arrow_size=float(g("arrow_head_size", 4.0)), content_type=int(g("content_type", 2)),
                 text_style=self.href(g("text_style_handle", 0)), left_attach=int(g("text_left_attachment_type", 1)),
                 right_attach=int(g("text_right_attachment_type", 1)), text_angle=int(g("text_angle_type", 1)),
                 unknown=int(g("text_alignment_type", 0)), text_color=col(g("text_color", None)), text_frame=int(g("has_text_frame", 0)),
                 block=self.href(g("block_record_handle", 0)), block_color=col(g("block_color", None)),
                 block_scale=_p3(g("block_scale_vector", (1, 1, 1))), block_rotation=float(g("block_rotation", 0.0)),
                 block_attach=int(g("block_connection_type", 0)), annotative=int(g("is_annotative", 0)),
                 text_dir_negative=int(g("is_text_direction_negative", 0)), ipe_align=int(g("text_IPE_align", 0)),
                 justification=int(g("text_attachment_point", 1)), scale_factor=float(g("scale", 1.0)),
                 attach_dir=int(g("text_attachment_direction", 0)), top_attach=int(g("text_top_attachment_type", 9)),
                 bottom_attach=int(g("text_bottom_attachment_type", 9)), extend_to_text=int(g("leader_extend_to_text", 0)))
        r["arrows"] = [{"is_default": int(a.index), "arrow": self.href(a.handle)} for a in e.arrow_heads]
        r["labels"] = [{"attdef": self.href(a.handle), "text": _caret(a.text), "ui_index": int(a.index), "width": float(a.width)} for a in e.block_attribs]
        return r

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
                fn = self.o_carried if t not in NUM and t not in CLASSES else None
            if fn is None:
                self.g.skipped[t] += 1
                continue
            try:
                rec = fn(o)
            except (ValueError, TypeError, KeyError, AttributeError, IndexError) as err:
                self.g.skipped["%s (%s)" % (t, str(err)[:40])] += 1
                continue
            if rec is False:
                continue
            if rec is None:
                self.g.skipped[t] += 1
                continue
            self.recs[rec["handle"]] = rec

    def o_carried(self, o):
        from app.interchange import dxfobjs

        got = dxfobjs.unpack(o)
        if got is None:
            return None
        rec, cpp, src, name = got
        bits = "raw_refs" in rec
        if name in CARRY_SAME_ERA and _era(src or 2010) != _era(self.ver) or bits and src != self.ver:
            self.g.skipped["%s, which only a DWG file of version %s can hold," % (name, src or 2010)] += 1
            self.g.lost[dwgraw.kind_of(name)] += 1
            return False
        rec = dwgraw.closed(rec)
        self.carry_cpp[name] = cpp
        r = self.obj(name, o)
        for k, v in rec.items():
            if k not in r:
                r[k] = v
        from app.interchange.dwgcodec import common

        try:
            tried = dict(r)
            dwgraw.seal(tried)
            common.encode_object(tried, self.ver, {r["type"]: {"dxf": name, "cpp": cpp, "entity": False}})
        except Exception:
            self.ccount[name] -= 1
            return None
        return r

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
                v = _caret(v)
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
                 scale=float(g("scale", 1.0)), changed=int(g("is_annotative", 0)), annotative=int(g("overwrite_property_value", 0)),
                 break_size=float(g("break_gap_size", 3.75)), attachment_direction=int(g("text_attachment_direction", 0)),
                 top_attachment=int(g("text_top_attachment_type", 9)), bottom_attachment=int(g("text_bottom_attachment_type", 9)),
                 text_extended=int(g("unknown2", 0) or 0), new_format=True)
        return r

    def raw_color(self, v: int) -> dict:
        v &= 0xFFFFFFFF
        if self.ver < 2004:
            m = v >> 24
            if m == 0xC2:
                return {"index": _nearest_aci(v & 0xFFFFFF)}
            return {"index": 256 if m == 0xC0 else 0 if m == 0xC1 else v & 0xFF if m == 0xC3 else 7}
        return {"index": 0, "rgb": v, "flag": 0}

    def o_material(self, o):
        r = self.obj("MATERIAL", o)
        d = _D(o)
        g = lambda k, dv: d.get(k) if d.get(k) is not None else dv
        r["name"] = str(g("name", "Global"))
        r["description"] = str(g("description", ""))

        def color(prefix, dflt_method=0):
            m = int(g(prefix + "_color_method", 1 if d.get(prefix + "_color_value") is not None else dflt_method))
            c = {"method": m, "factor": float(g(prefix + "_color_factor", 1.0))}
            if m == 1:
                c["rgb"] = int(g(prefix + "_color_value", 0)) & 0xFFFFFFFF
            return [c]

        def mp(prefix):
            src = int(g(prefix + "_map_source", 0 if prefix == "refraction" else 1))
            attr = "reflexion_mapper_matrix" if prefix == "reflection" else prefix + "_mapper_matrix"
            mat = getattr(o, attr, None)
            vals = [float(x) for x in mat] if mat is not None else []
            if len(vals) != 16:
                vals = [1.0 if i % 5 == 0 else 0.0 for i in range(16)]
            m = {"blend": float(g(prefix + "_map_blend_factor", 1.0)), "projection": int(g(prefix + "_map_projection_method", 2)),
                 "tiling": int(g(prefix + "_map_tiling_method", 1)), "autotransform": int(g(prefix + "_map_auto_transform_method", 1)),
                 "matrix": [{"v": v} for v in vals], "source": src}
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
        r["color_bleed_scale"] = float(g("translucence", g("color_bleed_scale", 0.0)))
        r["indirect_bump_scale"] = float(g("indirect_dump_scale", 0.0))
        r["reflectance_scale"] = float(g("reflectivity", g("reflectance_scale", 0.0)))
        r["mode"] = int(g("illumination_model", 0))
        r["channel_flags"] = int(g("channel_flags", 63))
        r["illumination_model"] = 0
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

    def o_scale(self, o):
        r = self.obj("SCALE", o)
        c = _Cur(o)
        r.update(unknown=int(c.get(70, 0)), name=str(c.get(300, "")), paper_units=float(c.get(140, 1.0)), drawing_units=float(c.get(141, 1.0)),
                 unit_scale=int(c.get(290, 0)))
        return r

    def book_color(self, aci, rgb, book) -> dict:
        if self.ver < 2004:
            return {"index": int(aci)}
        out = {"index": 0, "rgb": 0xC2000000 | (int(rgb) & 0xFFFFFF) if rgb is not None else 0xC3000000 | (int(aci) & 0xFF), "flag": 0}
        if book and "$" in book:
            bk, nm = book.split("$", 1)
            out.update(flag=3, name=nm, book=bk)
        return out

    def o_dbcolor(self, o):
        r = self.obj("DBCOLOR", o)
        c = _Cur(o)
        r["color"] = self.book_color(c.get(62, 7), c.get(420), str(c.get(430, "") or ""))
        return r

    def osnap_ref(self, c) -> dict:
        ref = {"class_name": str(c.get(1, "AcDbOsnapPointRef")), "osnap_type": int(c.get(72, 0)) & 0xFF}
        objs = []
        while c.peek() == 331:
            objs.append({"h": self.href(c.get(331))})
        ref.update(objects=objs, subent_type=int(c.get(73, 0)), gs_marker=int(c.get(91, 0)))
        xrefs = []
        while c.peek() == 301:
            xrefs.append({"h": self.href(c.next())})
        ref["xrefs"] = xrefs
        ref["geom_param"] = float(c.w(40, 0.0))
        ref["point"] = _p3(c.w(10, (0, 0, 0)))
        ints = []
        while c.peek() == 332:
            ints.append({"h": self.href(c.next())})
        if ref["osnap_type"] in (6, 11):
            ref.update(int_objects=ints, int_subent_type=int(c.w(74, 0)), int_gs_marker=int(c.w(92, 0)))
            ixr = []
            while c.peek() == 302:
                ixr.append({"h": self.href(c.next())})
            ref["int_xrefs"] = ixr
        last = int(c.get(75, 0))
        ref["has_last"] = 1 if last else 0
        if last:
            ref["last"] = [self.osnap_ref(c)]
        return ref

    def o_dimassoc(self, o):
        r = self.obj("DIMASSOC", o)
        c = _Cur(o)
        r["dimension"] = self.href(c.get(330, 0))
        flags = int(c.get(90, 0))
        r["assoc_flags"] = flags
        r["trans_space"] = int(c.get(70, 0))
        r["rotated_type"] = int(c.get(71, 0)) & 0xFF
        refs = []
        for bit in range(4):
            if flags & (1 << bit):
                refs.append(self.osnap_ref(c))
        r["refs"] = refs
        return r

    def o_acdb_textobjectcontextdata_class(self, o):
        r = self.obj("ACDB_TEXTOBJECTCONTEXTDATA_CLASS", o)
        c = _Cur(o)
        r.update(version=int(c.get(70, 4)), default_flag=int(c.get(290, 0)), scale=self.href(c.get(340, 0)), horizontal_mode=int(c.get(70, 0)),
                 rotation=float(c.get(50, 0.0)), insertion=_p2(c.get(10, (0, 0))), alignment=_p2(c.get(11, (0, 0))))
        return r

    def o_acsh_history_class(self, o):
        r = self.obj("ACSH_HISTORY_CLASS", o)
        c = _Cur(o)
        r.update(major=int(c.get(90, 33)), minor=int(c.get(91, 329)), owner_graph=self.href(c.get(360, 0)), unknown=int(c.get(92, 0)),
                 show_history=int(c.get(280, 0)), record_history=int(c.get(281, 0)))
        return r

    def o_acdb_blockrepresentation_data(self, o, name="ACDB_BLOCKREPRESENTATION_DATA"):
        r = self.obj(name, o)
        c = _Cur(o)
        r["version"] = int(c.get(70, 1))
        blk = self.href(c.get(340, 0))
        if not blk:
            own = self.db.get(o.dxf.get("owner", "0"))
            blk = self.href(own.dxf.get("owner", "0")) if own is not None else 0
        r["block"] = blk
        return r

    def o_acdb_dynamicblockpurgepreventer_version(self, o):
        return self.o_acdb_blockrepresentation_data(o, "ACDB_DYNAMICBLOCKPURGEPREVENTER_VERSION")

    def o_acdbperssubentmanager(self, o):
        r = self.obj("ACDBPERSSUBENTMANAGER", o)
        r["values"] = [int(v) for k, v in _Cur(o).t if k == 90]
        return r

    def o_acdbassocperssubentmanager(self, o):
        r = self.obj("ACDBASSOCPERSSUBENTMANAGER", o)
        c = _Cur(o)
        r["values"] = [int(v) for k, v in c.t if k == 90]
        r["flag"] = int(c.get(290, 0))
        return r

    def o_spatial_filter(self, o):
        r = self.obj("SPATIAL_FILTER", o)
        d = _D(o)
        r["points"] = [{"p": _p2(p)} for p in o.boundary_vertices]
        r["extrusion"] = _p3(d.get("extrusion", (0, 0, 1)))
        r["origin"] = _p3(d.get("origin", (0, 0, 0)))
        r["display_boundary"] = int(d.get("is_clipping_enabled", 1))
        r["front_clip"] = int(d.get("has_front_clipping_plane", 0))
        if r["front_clip"]:
            r["front_dist"] = float(d.get("front_clipping_plane_distance", 0.0))
        r["back_clip"] = int(d.get("has_back_clipping_plane", 0))
        if r["back_clip"]:
            r["back_dist"] = float(d.get("back_clipping_plane_distance", 0.0))
        for key, m in (("inverse_block", o.inverse_insert_matrix), ("clip_bound", o.transform_matrix)):
            rows = [list(m.get_row(i)) for i in range(4)]
            r[key] = [{"v": float(rows[col][row])} for row in range(3) for col in range(4)]
        return r

    def eval_expr(self, r, c) -> None:
        c.at("AcDbEvalExpr")
        r.update(parent=-1, node_id=int(c.get(90, 0)), major=int(c.get(98, 33)), minor=int(c.get(99, 329)))
        vt = -9999
        if c.peek() == 1:
            c.next()
            vt = int(c.get(70, -9999))
        r["value_type"] = vt
        if vt in (0, -9999):
            return
        v = c.next()
        if 10 <= vt <= 39:
            v = _p3(v)
        elif 40 <= vt <= 59 or 140 <= vt <= 149:
            v = float(v)
            if v >= 1.7976931348623e99:
                v = 1.7976931348623157e307
        elif 330 <= vt <= 369:
            v = self.href(v)
        elif not (1 <= vt <= 9 or 300 <= vt <= 309):
            v = int(v)
        r["value"] = v

    def block_element(self, r, c) -> None:
        self.eval_expr(r, c)
        c.at("AcDbBlockElement")
        r.update(name=str(c.get(300, "")), el_major=int(c.get(98, 33)), el_minor=int(c.get(99, 329)), eval_flag=int(c.get(1071, 0)))

    def prop_list(self, c, count_code, code, name_code) -> dict:
        n = int(c.get(count_code, 0))
        conns = [{"code": int(c.get(code, 0)), "name": str(c.get(name_code, ""))} for _ in range(n)]
        return {"conns": conns}

    def block_grip(self, name, o):
        r = self.obj(name, o)
        c = _Cur(o)
        self.block_element(r, c)
        c.at("AcDbBlockGrip")
        r.update(bbox_x=int(c.get(91, 0)), bbox_y=int(c.get(92, 0)), location=_p3(c.get(1010, (0, 0, 0))), insert_cycling=int(c.get(280, 0)),
                 insert_weight=int(c.get(93, -1)))
        return r, c

    def o_blocklineargrip(self, o):
        r, c = self.block_grip("BLOCKLINEARGRIP", o)
        c.at("AcDbBlockLinearGrip")
        r["orientation"] = (float(c.get(140, 0.0)), float(c.get(141, 0.0)), float(c.get(142, 0.0)))
        return r

    def o_blockvisibilitygrip(self, o):
        return self.block_grip("BLOCKVISIBILITYGRIP", o)[0]

    def o_blockgriplocationcomponent(self, o):
        r = self.obj("BLOCKGRIPLOCATIONCOMPONENT", o)
        c = _Cur(o)
        self.eval_expr(r, c)
        c.at("AcDbBlockGripExpr")
        r["grip_type"] = int(c.get(91, 0))
        r["grip_expr"] = str(c.get(300, ""))
        return r

    def block_parameter(self, name, o):
        r = self.obj(name, o)
        c = _Cur(o)
        self.block_element(r, c)
        c.at("AcDbBlockParameter")
        r["show_properties"] = int(c.get(280, 0))
        r["chain_actions"] = int(c.get(281, 0))
        return r, c

    def o_blocklinearparameter(self, o):
        r, c = self.block_parameter("BLOCKLINEARPARAMETER", o)
        c.at("AcDbBlock2PtParameter")
        r["def_point1"] = _p3(c.get(1010, (0, 0, 0)))
        r["def_point2"] = _p3(c.get(1011, (0, 0, 0)))
        nid = int(c.get(170, 4))
        r["code_91"] = [{"v": int(c.get(91, 0))} for _ in range(nid)][:4] + [{"v": 0}] * max(0, 4 - nid)
        r["prop_infos"] = [self.prop_list(c, 171 + k, 92 + k, 301 + k) for k in range(4)]
        r["code_177"] =int(c.get(177, 0))
        c.at("AcDbBlockLinearParameter")
        r.update(label=str(c.get(305, "")), description=str(c.get(306, "")), offset=float(c.get(140, 0.0)))
        c.get(307)
        r.update(value_flags=int(c.get(96, 0)), minimum=float(c.get(141, 0.0)), maximum=float(c.get(142, 0.0)),
                 increment=float(c.get(143, 0.0)))
        n = int(c.get(175, 0))
        r["values"] = [{"v": float(c.get(144, 0.0))} for _ in range(n)]
        return r

    def o_blockvisibilityparameter(self, o):
        r, c = self.block_parameter("BLOCKVISIBILITYPARAMETER", o)
        c.at("AcDbBlock1PtParameter")
        r["def_point"] = _p3(c.get(1010, (0, 0, 0)))
        r["prop_id"] = int(c.get(93, 0))
        r["prop_infos"] = [self.prop_list(c, 170, 91, 301), self.prop_list(c, 171, 92, 302)]
        c.at("AcDbBlockVisibilityParameter")
        r.update(code_281=int(c.get(281, 0)), label=str(c.get(301, "")), description=str(c.get(302, "")), code_91=int(c.get(91, 0)))
        n = int(c.get(93, 0))
        r["ents"] = [{"h": self.href(c.get(331))} for _ in range(n)]
        states = []
        for _ in range(int(c.get(92, 0))):
            s = {"name": str(c.get(303, ""))}
            s["ents"] = [{"h": self.href(c.get(332))} for _ in range(int(c.get(94, 0)))]
            s["params"] = [{"h": self.href(c.get(333))} for _ in range(int(c.get(95, 0)))]
            states.append(s)
        r["states"] = states
        return r

    def o_blockscaleaction(self, o):
        r = self.obj("BLOCKSCALEACTION", o)
        c = _Cur(o)
        self.block_element(r, c)
        c.at("AcDbBlockAction")
        nd = int(c.get(70, 0))
        ne = int(c.get(71, 0))
        r["ents"] = [{"h": self.href(c.get(330))} for _ in range(ne)]
        r["deps"] = [{"v": int(c.get(91, 0))} for _ in range(nd)]
        r["display_location"] = _p3(c.get(1010, (0, 0, 0)))
        c.at("AcDbBlockActionWithBasePt")
        r["conn_x"] = [{"code": int(c.get(92, 0)), "name": ""}]
        r["conn_y"] = [{"code": int(c.get(93, 0)), "name": ""}]
        r["conn_x"][0]["name"] = str(c.get(301, ""))
        r["conn_y"][0]["name"] = str(c.get(302, ""))
        r["base_point"] = _p3(c.get(1011, (0, 0, 0)))
        r["dependent"] = int(c.get(280, 0))
        r["base_offset"] = _p3(c.get(1012, (0, 0, 0)))
        c.at("AcDbBlockScaleAction")
        codes = [int(c.get(k, 0)) for k in (94, 95, 96)]
        names = [str(c.get(k, "")) for k in (303, 304, 305)]
        for key, cd, nm in zip(("conn_scale", "conn_xscale", "conn_yscale"), codes, names):
            r[key] = [{"code": cd, "name": nm}]
        r["scale_type"] = 0
        return r

    def sh_node(self, r, c) -> None:
        import math as _m

        self.eval_expr(r, c)
        c.at("AcDbShHistoryNode")
        r["sh_major"] = int(c.get(90, 33))
        r["sh_minor"] = int(c.get(91, 329))
        mat = []
        for k in range(16):
            v = float(c.get(40 + k, 0.0))
            mat.append({"v": _m.radians(v) if 50 <= 40 + k <= 55 else v})
        r["matrix"] = mat
        aci = int(c.get(62, 256))
        rgb = c.w(421)
        r["color"] = self.cmc(aci, None if rgb is None else int(rgb))
        r["step_id"] = int(c.get(92, 0))
        r["material"] = self.href(c.get(347, 0))

    def o_acsh_box_class(self, o):
        r = self.obj("ACSH_BOX_CLASS", o)
        c = _Cur(o)
        self.sh_node(r, c)
        c.at("AcDbShBox")
        r.update(prim_major=int(c.get(90, 33)), prim_minor=int(c.get(91, 329)), length=float(c.get(40, 0.0)), width=float(c.get(41, 0.0)),
                 height=float(c.get(42, 0.0)))
        return r

    def blob(self, c, r, data_key) -> None:
        nbits = int(c.w(90, 0) or 0)
        data = b"".join(bytes(v) if not isinstance(v, str) else bytes.fromhex(v) for v in c.run(310))
        r[data_key] = (nbits, data[:(nbits + 7) // 8])

    def o_acsh_sweep_class(self, o, name="ACSH_SWEEP_CLASS"):
        return self.o_acsh_extrusion_class(o, name)

    def o_acsh_extrusion_class(self, o, name="ACSH_EXTRUSION_CLASS"):
        r = self.obj(name, o)
        c = _Cur(o)
        self.sh_node(r, c)
        c.at("AcDbShSweepBase")
        tail = c.t[c.i:]
        r["sweep_major"] = int(c.get(90, 33))
        r["sweep_minor"] = int(c.get(91, 329))
        r["sweep_vector"] = _p3(c.get(10, (0, 0, 0)))
        r["profile_type"] = int(c.get(92, 0))
        self.blob(c, r, "profile_data")
        r["path_type"] = int(c.get(93, 0))
        if r["path_type"]:
            self.blob(c, r, "path_data")
        for k, code in zip(("draft_angle", "draft_start_distance", "draft_end_distance", "twist_angle", "scale_factor", "align_angle"),
                           (42, 43, 44, 45, 48, 49)):
            r[k] = float(c.get(code, 0.0))
        r["sweep_matrix"] = [{"v": float(v)} for k, v in tail if k == 46][:16]
        r["path_matrix"] = [{"v": float(v)} for k, v in tail if k == 47][:16]
        c.at("AcDbShSweepBase")
        r["solid"] = int(c.get(290, 1))
        r["sweep_alignment"] = int(c.get(70, 0))
        r["unknown_71"] = int(c.get(71, 0))
        for k, code in zip(("align_start", "bank", "base_point_set", "sweep_transform_computed", "path_transform_computed"), range(292, 297)):
            r[k] = int(c.get(code, 0))
        r["reference_vector"] = _p3(c.get(11, (0, 0, 0)))
        return r

    def sh_spec(self, o):
        name = o.dxftype()
        r = self.obj(name, o)
        c = _Cur(o)
        self.sh_node(r, c)
        sub, spec = DXF_SPECS[name]
        c.at(sub)
        self.spec_fill(r, c, spec)
        return r, c

    def o_acsh_cylinder_class(self, o):
        return self.sh_spec(o)[0]

    o_acsh_cone_class = o_acsh_wedge_class = o_acsh_sphere_class = o_acsh_boolean_class = o_acsh_subent_material_class = o_acsh_cylinder_class

    def o_acsh_revolve_class(self, o):
        r, c = self.sh_spec(o)
        r["profile_type"] = int(c.w(92, 0) or 0)
        self.blob(c, r, "profile_data")
        return r

    def o_acsh_fillet_class(self, o):
        r, c = self.sh_spec(o)
        for key, code, cnt, kind in (("edges", 93, 92, int), ("radii", 41, 94, float), ("start_setbacks", 42, 95, float), ("end_setbacks", 43, 96, float)):
            n = int(c.w(cnt, 0) or 0)
            r[key] = [{"v": kind(c.w(code, 0))} for _ in range(n)]
        return r

    def o_acsh_loft_class(self, o):
        r, c = self.sh_spec(o)
        for key, cnt in (("sections", 94), ("guides", 95)):
            items = []
            for _ in range(int(c.w(cnt, 0) or 0)):
                it = {"type": int(c.w(92, 0) or 0)}
                self.blob(c, it, "data")
                items.append(it)
            r[key] = items
        r["path_type"] = int(c.w(93, 0) or 0)
        if r["path_type"]:
            self.blob(c, r, "path_data")
        self.spec_fill(r, c, LOFT_TAIL)
        return r

    def o_acsh_brep_class(self, o):
        r = self.obj("ACSH_BREP_CLASS", o)
        c = _Cur(o)
        self.sh_node(r, c)
        c.at("AcDbShBrep")
        r.update(acis_empty=int(c.w(290, 0) or 0), acis_unknown=int(c.w(280, 0) or 0), acis_version=int(c.w(70, 2) or 2))
        if r["acis_version"] == 1:
            blocks = []
            for _ in range(int(c.w(91, 0) or 0)):
                n = int(c.w(92, 0) or 0)
                blocks.append(b"".join(bytes(v) for v in c.run(310))[:n])
            r["sat_blocks"] = blocks
            r["acis_end"] = int(c.w(93, 0) or 0)
        else:
            n = int(c.w(90, 0) or 0)
            r["sab"] = b"".join(bytes(v) for v in c.run(310))[:n]
        return r

    def o_sun(self, o):
        r = self.obj("SUN", o)
        d = _D(o)
        tc = d.get("true_color")
        r.update(class_version=int(d.get("version", 1)), status=1 if int(d.get("status", 1)) else 0,
                 sun_color=self.cmc(int(d.get("color", 7)), None if tc is None else int(tc)), intensity=float(d.get("intensity", 1.0)),
                 shadows=1 if int(d.get("shadows", 1)) else 0, julian_day=int(d.get("julian_day", 2456922)), msecs=int(d.get("time", 43200)) * 1000,
                 dst=1 if int(d.get("daylight_savings_time", 0)) else 0, shadow_type=int(d.get("shadow_type", 0)),
                 shadow_map_size=int(d.get("shadow_map_size", 256)), shadow_softness=int(d.get("shadow_softness", 1)) & 0xFF)
        return r

    def o_renderglobal(self, o):
        r = self.obj("RENDERGLOBAL", o)
        c = _Cur(o)
        sub, spec = DXF_SPECS["RENDERGLOBAL"]
        c.at(sub)
        self.spec_fill(r, c, spec)
        return r

    def plain_spec(self, o):
        name = o.dxftype()
        r = self.obj(name, o)
        c = _Cur(o)
        sub, spec = DXF_SPECS[name]
        c.at(sub)
        self.spec_fill(r, c, spec)
        return r

    o_skylight_background = o_renderentry = plain_spec

    def o_mentalrayrendersettings(self, o):
        r = self.obj("MENTALRAYRENDERSETTINGS", o)
        c = _Cur(o)
        c.at("AcDbRenderSettings")
        self.spec_fill(r, c, RENDER_SETTINGS)
        sub, spec = DXF_SPECS["MENTALRAYRENDERSETTINGS"]
        c.at(sub)
        self.spec_fill(r, c, spec)
        for k in ("materials", "texture_sampling", "backfaces", "shadows"):
            r[k] = 1 if r[k] else 0
        return r

    def o_acad_evaluation_graph(self, o):
        r = self.obj("ACAD_EVALUATION_GRAPH", o)
        c = _Cur(o)
        r["last_node"] = int(c.get(96, 0))
        r["last_edge"] = int(c.get(97, 0))
        nodes, edges = [], []
        while c.peek() == 91:
            nd = {"index": int(c.next()), "flags": int(c.get(93, 0)), "next": int(c.get(95, 0)), "expr": self.href(c.get(360, 0))}
            nd["edges"] = [{"v": int(c.get(92, -1))} for _ in range(4)]
            nodes.append(nd)
        while c.peek() == 92:
            ed = {"id": int(c.next()), "flags": int(c.get(93, 0)), "count": int(c.get(94, 0)), "from": int(c.get(91, 0)), "to": int(c.get(91, 0))}
            ed["links"] = [{"v": int(c.get(92, -1))} for _ in range(5)]
            edges.append(ed)
        r["nodes"] = nodes
        r["edges"] = edges
        return r

    def spec_fill(self, r, c, spec) -> None:
        for code, key, kind in spec:
            if key is None:
                c.w(code)
                continue
            v = c.w(code)
            if kind == "h":
                r[key] = self.href(v or 0)
            elif kind == "c":
                r[key] = self.vs_color(int(v if v is not None else 256))
            elif kind == "d":
                r[key] = float(v or 0.0)
            elif kind == "s":
                r[key] = _caret(str(v or ""))
            elif kind == "p":
                r[key] = _p3(v if v is not None else (0, 0, 0))
            else:
                r[key] = int(v or 0)

    def view_style(self, name, o, spec):
        r = self.obj(name, o)
        c = _Cur(o)
        c.at("AcDbModelDocViewStyle")
        self.spec_fill(r, c, ((70, "mdoc_version", "i"), (3, "description", "s"), (290, "modified_for_recompute", "i"),
                              (300, "display_name", "s"), (90, "mdoc_flags", "i")))
        c.at(spec[0])
        self.spec_fill(r, c, spec[1])
        return r, c

    def o_acdbdetailviewstyle(self, o):
        line = lambda p: ((340, p + "_ltype", "h"), (90, p + "_lweight", "i"), (62, p + "_color", "c"))
        spec = ("AcDbDetailViewStyle", ((70, "class_version", "i"), (71, None, None), (90, "flags", "i"), (71, None, None),
                                        (340, "id_style", "h"), (62, "id_color", "c"), (40, "id_height", "d"), (340, "arrow_block", "h"),
                                        (62, "arrow_color", "c"), (40, "arrow_size", "d"), (300, "id_exclude_chars", "s"),
                                        (40, "id_offset", "d"), (280, "id_placement", "i"), (71, None, None)) + line("boundary")
                + ((71, None, None), (340, "label_style", "h"), (62, "label_color", "c"), (40, "label_height", "d"),
                   (90, "label_attachment", "i"), (40, "label_offset", "d"), (90, "label_alignment", "i"), (300, "label_pattern", "s"),
                   (71, None, None)) + line("connection") + line("border") + ((280, "model_edge", "i"),))
        return self.view_style("ACDBDETAILVIEWSTYLE", o, spec)[0]

    def o_acdbsectionviewstyle(self, o):
        line = lambda p: ((340, p + "_ltype", "h"), (90, p + "_lweight", "i"), (62, p + "_color", "c"))
        spec = ("AcDbSectionViewStyle", ((70, "class_version", "i"), (71, None, None), (90, "flags", "i"), (71, None, None),
                                         (340, "id_style", "h"), (62, "id_color", "c"), (40, "id_height", "d"), (340, "arrow_start_block", "h"),
                                         (340, "arrow_end_block", "h"), (62, "arrow_color", "c"), (40, "arrow_size", "d"),
                                         (300, "id_exclude_chars", "s"), (40, "id_offset", "d"), (90, "id_position", "i"),
                                         (40, "arrow_extension", "d"), (90, "arrow_position", "i"), (71, None, None)) + line("plane")
                + line("bend") + ((40, "bend_length", "d"), (40, "end_overshoot", "d"), (40, "end_length", "d"), (71, None, None),
                                  (340, "label_style", "h"), (62, "label_color", "c"), (40, "label_height", "d"), (90, "label_attachment", "i"),
                                  (40, "label_offset", "d"), (90, "label_alignment", "i"), (300, "label_pattern", "s"), (71, None, None),
                                  (62, "hatch_color", "c"), (62, "hatch_bg_color", "c"), (300, "hatch_pattern", "s"), (40, "hatch_scale", "d"),
                                  (90, "hatch_transparency", "i"), (290, "unknown_290a", "i"), (290, "unknown_290b", "i")))
        r, c = self.view_style("ACDBSECTIONVIEWSTYLE", o, spec)
        r["hatch_angles"] = [{"v": float(c.w(40, 0.0))} for _ in range(int(c.w(90, 0)))]
        return r

    def o_datatable(self, o):
        if self.ver >= 2007:
            self.g.skipped["DATATABLE (not kept in 2007 and later files)"] += 1
            return False
        r = self.obj("DATATABLE", o)
        c = _Cur(o)
        r["flags"] = int(c.get(70, 0))
        nc, nr = int(c.get(90, 0)), int(c.get(91, 0))
        r["nrows"] = nr
        r["name"] = str(c.get(1, "") or "")
        cols = []
        for _ in range(nc):
            t = int(c.get(92, 1))
            col = {"type": t, "name": str(c.w(2, "") or "")}
            code = {1: 93, 2: 40, 6: 360}.get(t)
            if code is None:
                raise ValueError("data table column type %d" % t)
            vals = [c.w(code) for _k in range(nr)]
            col["cells"] = [{"value": {"code": 3, "ref": self.href(v or 0)} if t == 6 else float(v or 0.0) if t == 2 else int(v or 0)}
                            for v in vals]
            cols.append(col)
        r["cols"] = cols
        return r

    def o_acdbdatatable(self, o):
        return self.o_datatable(o)

    def o_tablegeometry(self, o):
        r = self.obj("TABLEGEOMETRY", o)
        c = _Cur(o)
        c.at("AcDbTableGeometry")
        r["nrows"] = int(c.w(90, 0))
        r["ncols"] = int(c.w(91, 0))
        cells = []
        for _ in range(int(c.w(92, 0))):
            e = {"flags": int(c.w(93, 0)), "width": float(c.w(40, 0.0)), "height": float(c.w(41, 0.0)), "unknown": self.href(c.w(330, 0))}
            cont = []
            for _k in range(int(c.w(94, 0))):
                cont.append({"top_left": _p3(c.w(10, (0, 0, 0))), "center": _p3(c.w(11, (0, 0, 0))), "content_width": float(c.w(43, 0.0)),
                             "content_height": float(c.w(44, 0.0)), "width": float(c.w(45, 0.0)), "height": float(c.w(46, 0.0)),
                             "flags": int(c.w(95, 0))})
            e["contents"] = cont
            cells.append(e)
        r["cells"] = cells
        return r

    def table_content(self, o) -> dict:
        cache = self.__dict__.setdefault("_tcontent", {})
        h = _hx(o.dxf.handle)
        if h not in cache:
            t = _TableTags(self).content(o)
            t["fields"] = [{"h": x} for x in t["fields"]]
            cache[h] = t
        return cache[h]

    def o_tablecontent(self, o):
        r = self.obj("TABLECONTENT", o)
        r.update(self.table_content(o))
        return r

    def table_owner(self, o) -> int:
        h = o
        for _ in range(4):
            own = self.db.get(h.dxf.get("owner", "0")) if h is not None else None
            if own is None:
                return 0
            if own.dxftype() == "ACAD_TABLE":
                return _hx(own.dxf.handle)
            h = own
        return 0

    def cell_styles(self, style_h: int) -> list:
        maps = [x for x in self.db.values() if x.dxftype() == "CELLSTYLEMAP"]
        pick = None
        for m in maps:
            x = m
            for _ in range(4):
                x = self.db.get(x.dxf.get("owner", "0"))
                if x is None:
                    break
                if _hx(x.dxf.handle) == style_h:
                    pick = m
                    break
            if pick is not None:
                break
        if pick is None and maps:
            pick = maps[0]
        if pick is None:
            return []
        c = _Cur(pick)
        c.at("AcDbCellStyleMap")
        tt = _TableTags(self)
        out = []
        for _ in range(int(c.w(90, 0))):
            c.upto(300, "CELLSTYLE")
            out.append(tt.cell_style_named(c))
        return out

    def o_cellstylemap(self, o):
        if self.ver >= 2010:
            self.g.skipped["CELLSTYLEMAP (merged into TABLESTYLE from 2010)"] += 1
            return False
        r = self.obj("CELLSTYLEMAP", o)
        c = _Cur(o)
        c.at("AcDbCellStyleMap")
        tt = _TableTags(self)
        styles = []
        for _ in range(int(c.w(90, 0))):
            c.upto(300, "CELLSTYLE")
            styles.append(tt.cell_style_named(c))
        r["styles"] = styles
        return r

    def o_tablestyle(self, o):
        r = self.obj("TABLESTYLE", o)
        c = _Cur(o)
        c.at("AcDbTableStyle")
        c.w(280)
        desc = str(c.w(3, "") or "")
        flow, flags = int(c.w(70, 0)), int(c.w(71, 0))
        hm, vm = float(c.w(40, 0.06)), float(c.w(41, 0.06))
        st, sh = int(c.w(280, 0)), int(c.w(281, 0))
        rows = []
        for _ in range(3):
            row = {"text_style": self.style_h(c.get(7, "Standard")), "text_height": float(c.w(140, 0.18)), "alignment": int(c.w(170, 1)),
                   "text_color": _tc(c.w(62, 0)), "fill_color": _tc(c.w(63, 7)), "bg_enabled": int(c.w(283, 0)),
                   "data_type": int(c.w(90, 512)), "unit_type": int(c.w(91, 0)), "format": str(c.w(1, "") or "")}
            borders = []
            for k in range(6):
                lw = int(c.get(274 + k, -2))
                vis = int(c.get(284 + k, 1))
                borders.append({"lineweight": lw, "visible": vis, "color": _tc(c.get(64 + k, 0))})
            row["borders"] = borders
            rows.append(row)
        if self.ver < 2010:
            r.update(description=desc, flow=flow, flags=flags, hmargin=hm, vmargin=vm, suppress_title=st, suppress_header=sh, rows=rows)
            return r
        styles = self.cell_styles(r["handle"])
        if not styles:
            if desc == "formCAD":
                return False
            raise ValueError("table style without cell styles")
        cf = {"override_flags": 0, "property_flags": 0, "value_data_type": 512, "value_unit_type": 0, "value_format": "", "rotation": 0.0,
              "block_scale": 1.0, "alignment": 1, "content_color": _tc(0), "text_style": 0, "text_height": rows[2]["text_height"]}
        table = {"style_type": 5, "data_flags": 1, "override_flags": 0, "merge_flags": 0, "background": _tc(257), "content_layout": 1,
                 "content": [cf], "margin_flags": 1, "margin_vertical": vm, "margin_horizontal": hm, "margin_bottom": vm, "margin_right": hm,
                 "margin_hspacing": rows[2]["text_height"], "margin_vspacing": rows[2]["text_height"], "borders": [], "id": 4, "class": 2,
                 "name": "Table"}
        for s in styles:
            s["id0"] = s.get("id", 0)
        r.update(unknown_rc=0, description=desc, unknown1=0, unknown2=101, unknown_h=0, table_style=[table], styles=styles)
        return r

    def e_acad_table(self, e, owner):
        r = self.entity(e, "ACAD_TABLE", owner)
        c = _Cur(e)
        c.at("AcDbBlockReference")
        name = str(c.w(2, "") or "")
        r["insert"] = _p3(c.get(10, (0, 0, 0)))
        r["scale"] = (float(c.w(41, 1.0)), float(c.w(42, 1.0)), float(c.w(43, 1.0)))
        r["rotation"] = _rad(c.w(50, 0.0))
        r["extrusion"] = _p3(c.w(210, (0, 0, 1)))
        r["has_attribs"] = 0
        c.at("AcDbTable")
        c.w(280)
        style = self.href(c.get(342, 0))
        bh = self.href(c.get(343, 0)) or self.names["block_records"].get(name.upper(), 0)
        r["block_header"] = bh
        if bh:
            self.inserts[bh].append(r["handle"])
        direction = _p3(c.get(11, (1, 0, 0)))
        flags = int(c.get(90, 0))
        nr, nc = int(c.get(91, 0)), int(c.get(92, 0))
        tflags = int(c.get(93, 0))
        pre, off = [], {}
        while c.peek() not in (141, None):
            k = c.peek()
            v = c.next()
            if k in (40, 41, 140):
                pre.append(v)
            elif k in (280, 281):
                off[k] = int(v)
        tov = {"title_suppressed": off.get(280, 1)} if tflags & 1 else {}
        vals = list(pre)
        for bit, key in ((0x8, "h_margin"), (0x10, "v_margin"), (0x400000, "data_height"), (0x100000, "title_height"),
                         (0x200000, "header_height")):
            if tflags & bit and vals:
                tov[key] = float(vals.pop(0))
        keep = sum(b for b, k in ((0x8, "h_margin"), (0x10, "v_margin"), (0x100000, "title_height"), (0x200000, "header_height"),
                                  (0x400000, "data_height"), (0x1, "title_suppressed")) if k in tov) | tflags & 2
        if tflags & ~keep:
            self.g.skipped["ACAD_TABLE table overrides other than margins and heights"] += 1
        first = c.get(141)
        heights = ([float(first)] if first is not None else []) + [float(x) for x in c.run(141)]
        widths = [float(x) for x in c.run(142)]
        if self.ver >= 2010:
            content = None
            for x in self.db.values():
                if x.dxftype() == "TABLECONTENT" and self.table_owner(x) == r["handle"]:
                    content = dict(self.table_content(x))
                    break
            if content is None:
                raise ValueError("table without TABLECONTENT")
            content.setdefault("tablestyle", style)
            geo = next((x for x in self.db.values() if x.dxftype() == "TABLEGEOMETRY" and self.table_owner(x) == r["handle"]), None)
            if geo is not None:
                gcells = self.o_tablegeometry(geo)["cells"]
                rows = []
                k = 0
                for row in content["rows"]:
                    cells = []
                    for cell in row["cells"]:
                        cell = dict(cell)
                        gc = gcells[k] if k < len(gcells) else None
                        k += 1
                        if gc is not None:
                            cell.update(geom_flag=1, geom_unknown=gc["flags"], geom_w=gc["width"], geom_h=gc["height"],
                                        geom_data_flags=1 if gc["contents"] else 0, geom_h_unknown=gc["unknown"])
                            if gc["contents"]:
                                cell["geometry"] = gc["contents"][:1]
                        cells.append(cell)
                    rows.append(dict(row, cells=cells))
                content["rows"] = rows
            r.update(unknown_rc=0, unknown_handle=0, unknown_bl=0, unknown_b=1, unknown_bl2=0, content=content, unknown_bs=6, direction=direction,
                     has_breaks=0, ranges=[{"position": (0.0, 0.0, 0.0), "start": 0, "end": max(0, len(content["rows"]) - 1)}])
            return r
        tt = _TableTags(self)
        cells = []
        for _ in range(nr * nc):
            cells.append(self.old_cell(c, tt))
        r.update(table_style=style, flags=flags, direction=direction, col_widths=widths, row_heights=heights, cells=cells,
                 has_table_overrides=1 if keep else 0, has_border_color=0, has_border_lineweight=0, has_border_visibility=0)
        if keep:
            r["table_override_flags"] = keep
            r.update(tov)
        return r

    def old_cell(self, c, tt) -> dict:
        while c.peek() not in (171, None):
            c.next()
        kind = int(c.w(171, 1))
        e = {"kind": kind, "edge_flags": int(c.w(172, 0)), "merged": int(c.w(173, 0)), "autofit": int(c.w(174, 0)),
             "merged_width": int(c.w(175, 1)), "merged_height": int(c.w(176, 1))}
        f = int(c.w(91, c.w(177, 0)))
        e["virtual_edges"] = int(c.w(178, 0))
        e["rotation"] = _rad(c.w(145, 0.0))
        text = ""
        value = None
        if kind == 2:
            e["block"] = self.href(c.w(340, 0))
            e["block_scale"] = float(c.w(144, 1.0))
            na = int(c.w(179, 0))
            e["has_attdefs"] = 1 if na else 0
            e["attdefs"] = [{"attdef": self.href(c.w(331, 0)), "index": int(c.w(179, 0)), "text": str(c.w(300, "") or "")} for _ in range(na)]
        tags = {}
        while c.peek() is not None and c.peek() != 171:
            k, v = c.t[c.i]
            if (k, v) == (301, "CELL_VALUE"):
                c.next()
                value = tt.value(c)
                text = value.get("text", "")
                continue
            if k == 1 and value is None:
                text = str(v)
            tags.setdefault(k, v)
            c.next()
        if kind == 1:
            e["value_handle"] = 0
            e["text"] = _caret(text)
        flags = f & 0x7C000
        for code, bit, key, conv in CELL_TAGS:
            if code in tags:
                flags |= bit
                v = tags[code]
                e[key] = _tc(v) if conv == "c" else self.style_h(v) if conv == "s" else float(v) if conv == "d" else int(v)
        for code, bit, side, key in CELL_VIS:
            if flags & side or code in tags:
                flags |= bit
            if flags & bit:
                e[key] = int(tags.get(code, 0))
        e["has_overrides"] = 1 if flags else 0
        if flags:
            e["override_flags"] = flags
        if self.ver >= 2007:
            e["unknown"] = 0
            if value is None:
                value = {"flags": 0, "data_type": 4, "value": (_caret(text) + "\0").encode("utf-16-le"), "unit_type": 0, "format": "", "text": ""}
            e["value"] = value
        return e

    def vs_color(self, aci, rgb=None) -> dict:
        aci = int(aci)
        if self.ver < 2004:
            return {"index": aci}
        if rgb is not None:
            return {"index": 0, "rgb": 0xC2000000 | (int(rgb) & 0xFFFFFF), "flag": 0}
        m = {256: 0xC0000000, 0: 0xC1000000, 257: 0xC8000000}.get(aci, 0xC3000000 | (aci & 0xFF))
        return {"index": 0, "rgb": m, "flag": 0}

    def vs_props(self, o):
        tags = list(getattr(o, "acad_xdata", None) or [])
        if tags and tags[0].code == 70:
            tags = tags[1:]
        out = []
        cur = []
        for t in tags:
            if t.code == 176:
                out.append((cur, int(t.value)))
                cur = []
            else:
                cur.append(t)
        res = []
        for vals, flag in out:
            if not vals:
                return []
            c = vals[0].code
            if 62 <= c <= 67:
                rgb = next((t.value for t in vals[1:] if 420 <= t.code <= 429), None)
                v = ("c", int(vals[0].value), rgb)
            else:
                v = vals[0].value
            res.append([v, flag])
        return res

    def vs_template(self, desc: str):
        t = _VS_TPL.get("t")
        if t is None:
            import ezdxf

            t = _VS_TPL["t"] = {}
            try:
                for v in ezdxf.new("R2018", setup=True).objects:
                    if v.dxftype() == "VISUALSTYLE":
                        t[str(v.dxf.get("description", ""))] = self.vs_props(v)
            except Exception:
                pass
        return t.get(desc) or t.get("Flat") or next(iter(t.values()), [])

    def o_visualstyle(self, o):
        from app.interchange.dwgcodec import objects as OB

        r = self.obj("VISUALSTYLE", o)
        d = _D(o)
        desc = str(d.get("description", "") or "")
        r["description"] = desc
        r["style_type"] = int(d.get("style_type", 0))
        r["internal"] = int(d.get("internal_use_only_flag", 0))
        props = self.vs_props(o)
        named = {k: d.get(src) for k, src in VS_NAMED.items() if d.get(src) is not None}
        if "face_mono_color" not in named and d.get("color2") is not None:
            named["face_mono_color"] = None
        if len(props) < 28:
            props = [list(p) for p in self.vs_template(desc)]
            for k, i in VS_INDEX.items():
                if k in named and i < len(props):
                    v = named[k]
                    if k in ("face_mono_color",):
                        v = ("c", int(d.get("color2", 7)), v)
                    elif k.endswith("_color"):
                        v = ("c", int(v), None)
                    elif k in ("face_opacity", "face_specular"):
                        v = abs(float(v))
                    props[i][0] = v
        if len(props) < 28:
            raise ValueError("visual style has no properties")
        if self.ver >= 2010:
            kinds = (OB.VS_2010 if self.ver < 2013 else OB.VS_2013).split()
            if len(props) < len(kinds):
                tpl = self.vs_template(desc)
                props = props + [list(p) for p in tpl[len(props):len(kinds)]]
            out = []
            for kind, (v, flag) in zip(kinds, props):
                out.append({"value": self.vs_value(kind, v), "flag": int(flag)})
            r["ext_version"] = 2
            r["props"] = out
            return r
        fm = int(props[3][0])
        for kind, name in OB.VS_OLD:
            if name == "display_settings":
                r[name] = int(named.get(name, 0) or 0)
                continue
            v = props[VS_INDEX[name]][0]
            if name == "face_opacity":
                v = float(v) if fm & 1 else -abs(float(v))
            elif name == "face_specular":
                v = float(v) if fm & 2 else -abs(float(v))
            r[name] = self.vs_value(kind, v)
        if self.ver >= 2007:
            r["unknown_a"] = 0
            r["unknown_b"] = 0
        return r

    def vs_value(self, kind, v):
        if isinstance(v, tuple) and v[:1] == ("c",):
            return self.vs_color(v[1], v[2]) if kind == "CMC" else int(v[1])
        if kind == "CMC":
            return self.vs_color(int(v))
        if kind == "BD":
            return float(v)
        if kind == "T":
            return str(v)
        if kind == "B":
            return 1 if int(v) else 0
        return int(float(v))

    def o_pdfdefinition(self, o, name="PDFDEFINITION"):
        r = self.obj(name, o)
        r["filename"] = str(o.dxf.get("filename", "") or "")
        r["name"] = str(o.dxf.get("name", "") or "")
        return r

    def o_dwfdefinition(self, o):
        return self.o_pdfdefinition(o, "DWFDEFINITION")

    def o_dgndefinition(self, o):
        return self.o_pdfdefinition(o, "DGNDEFINITION")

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
            ents.append({"sort": int(_hx(sh)), "ent": {"code": 4, "ref": _hx(eh)}})
        r["entries"] = [x for x in ents if x["ent"]["ref"] in self.db_handles]
        r["block"] = {"code": 4, "ref": _hx(o.dxf.get("block_record_handle", "0"))}
        return r

    def relocate_root(self) -> None:
        old = _hx(self.doc.rootdict.dxf.handle)
        self.root_h = old
        if old not in self.recs:
            return
        tables = {"BLOCK_HEADER", "LAYER", "STYLE", "LTYPE", "VIEW", "UCS", "VPORT", "APPID", "DIMSTYLE", "VX", "BLOCK_CONTROL",
                  "LAYER_CONTROL", "STYLE_CONTROL", "LTYPE_CONTROL", "VIEW_CONTROL", "UCS_CONTROL", "VPORT_CONTROL", "APPID_CONTROL",
                  "DIMSTYLE_CONTROL", "VX_CONTROL"}
        later = [h for h, r in self.recs.items() if h < old and r["_name"] not in tables]
        if not later:
            return
        new = next((h for h in range(1, min(later)) if h not in self.recs), 0)
        if not new:
            return
        rec = self.recs.pop(old)
        rec["handle"] = new
        self.recs[new] = rec
        self.root_h = new

        def swap(x):
            if isinstance(x, dict):
                if len(x) <= 4 and "ref" in x and "code" in x and not isinstance(x.get("ref"), (dict, list)):
                    if x["ref"] == old:
                        x["ref"] = new
                        x.pop("n", None)
                    return
                for k, v in x.items():
                    if isinstance(v, _Ref) and v == old:
                        x[k] = _Ref(new)
                    elif isinstance(v, (dict, list)):
                        swap(v)
            elif isinstance(x, list):
                for i, v in enumerate(x):
                    if isinstance(v, _Ref) and v == old:
                        x[i] = _Ref(new)
                    elif isinstance(v, (dict, list)):
                        swap(v)

        for r in self.recs.values():
            for k, v in r.items():
                if type(v) in PLAIN or k == "handle" or k.startswith("_"):
                    continue
                if isinstance(v, _Ref) and v == old:
                    r[k] = _Ref(new)
                elif isinstance(v, (dict, list)):
                    swap(v)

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
        for r in live.values():
            for k, v in r.items():
                if type(v) is _Ref:
                    if v and v not in live:
                        r[k] = _Ref(0)
                elif v and type(v) in (dict, list):
                    _drop_dangling(v, live)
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
        for k in ("PUCSORTHOREF", "PUCSBASE", "UCSORTHOREF", "UCSBASE", "UNKNOWN_H1", "DRAGVS", "CPSNID", "VPORT_ENTITY_HEADER"):
            out[k] = H(0)
        ucs = n.get("ucs") or {str(u.dxf.name).upper(): _hx(u.dxf.handle) for u in self.doc.ucs}
        for k in ("UCSNAME", "PUCSNAME"):
            out[k] = H(ucs.get(str(hdr.get("$" + k, "") or "").upper(), 0))
        for k in ("INTERFEREOBJVS", "INTERFEREVPVS"):
            v = _hx(hdr.get("$" + k, "0"))
            out[k] = H(v if v in self.db_handles else 0)
        for k, v in self.controls.items():
            out[k] = {"code": 3, "ref": v}
        root = self.root_h or _hx(doc.rootdict.dxf.handle)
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
            cpp, app, proxy, ent, dv, mt = CLASSES.get(nm) or self.kept_classes.get(nm, (self.carry_cpp.get(nm) or "AcDb" + nm.title().replace("_", ""), ODBX, 0, False, 20, 0))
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


PREVIEW_W, PREVIEW_H = 256, 192


def _preview_paths(doc, limit=6000):
    from ezdxf import path as P

    out = []
    layers = {str(x.dxf.name).upper(): abs(int(x.dxf.get("color", 7) or 7)) for x in doc.layers}

    def color(e, inherited):
        c = int(e.dxf.get("color", 256) if e.dxf.is_supported("color") else 256)
        if c == 256:
            c = layers.get(str(e.dxf.get("layer", "0")).upper(), 7)
        elif c == 0:
            c = inherited
        return c if 1 <= c <= 255 else 7

    def walk(ents, depth, inherited):
        for e in ents:
            if len(out) >= limit:
                return
            t = e.dxftype()
            if t in ("TEXT", "MTEXT", "POINT", "RAY", "XLINE"):
                continue
            if hasattr(e, "real"):
                e = e.real(doc)
            try:
                if t in ("INSERT", "DIMENSION", "MLINE", "ACAD_TABLE") and depth < 4:
                    walk(list(e.virtual_entities()), depth + 1, color(e, inherited))
                    continue
                if t == "LEADER":
                    out.append((P.from_vertices(e.vertices), color(e, inherited)))
                    continue
                if t == "MULTILEADER":
                    for ld in e.context.leaders:
                        for ln in ld.lines:
                            out.append((P.from_vertices(list(ln.vertices) + [ld.last_leader_point]), color(e, inherited)))
                    continue
                if t in ("VIEWPORT", "TEXT", "MTEXT", "ATTDEF", "ATTRIB", "POINT", "IMAGE", "WIPEOUT", "RAY", "XLINE"):
                    continue
                if t == "HATCH":
                    for p in P.from_hatch(e):
                        out.append((p, color(e, inherited)))
                    continue
                out.append((P.make_path(e), color(e, inherited)))
            except Exception:
                continue

    walk(doc.modelspace(), 0, 7)
    return out


def preview_images(doc, ver: int) -> list:
    from ezdxf.colors import aci2rgb
    from app.interchange.dwgcodec import files as F

    try:
        paths = _preview_paths(doc)
    except Exception:
        return []
    xs, ys = [], []
    for p, _c in paths:
        for v in p.control_vertices():
            if abs(v.x) < 1e15 and abs(v.y) < 1e15:
                xs.append(v.x)
                ys.append(v.y)
    if not xs:
        return []
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    w, h = PREVIEW_W, PREVIEW_H
    span = max(x1 - x0, y1 - y0, 1e-9)
    scale = min((w - 8) / max(x1 - x0, span * 1e-6), (h - 8) / max(y1 - y0, span * 1e-6))
    ox = (w - (x1 - x0) * scale) / 2
    oy = (h - (y1 - y0) * scale) / 2
    pix = bytearray(w * h)
    budget = [400000]

    def plot(ax, ay, bx, by, c):
        ax, ay = int(round(ox + (ax - x0) * scale)), int(round(h - 1 - (oy + (ay - y0) * scale)))
        bx, by = int(round(ox + (bx - x0) * scale)), int(round(h - 1 - (oy + (by - y0) * scale)))
        dx, dy = abs(bx - ax), -abs(by - ay)
        sx, sy = (1 if ax < bx else -1), (1 if ay < by else -1)
        err = dx + dy
        while budget[0] > 0:
            budget[0] -= 1
            if 0 <= ax < w and 0 <= ay < h:
                pix[ay * w + ax] = c
            if ax == bx and ay == by:
                return
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                ax += sx
            if e2 <= dx:
                err += dx
                ay += sy

    tol = span / 400.0
    for p, c in paths:
        try:
            pts = list(p.flattening(tol))
        except Exception:
            continue
        for a, b in zip(pts, pts[1:]):
            plot(a.x, a.y, b.x, b.y, c)
        if budget[0] <= 0:
            break
    palette = [(0, 0, 0)] + [tuple(aci2rgb(i)) for i in range(1, 256)]
    if ver >= 2013:
        return [(6, F.png8(w, h, pix, palette))]
    return [(2, F.bmp8(w, h, pix, palette))]


def build(doc, ver: int) -> Graph:
    return Builder(doc, ver).build()
