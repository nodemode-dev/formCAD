import math
import struct
from typing import Optional

from ezdxf.entities.dxfentity import SubclassProcessor, base_class
from ezdxf.entities.dxfgfx import DXFGraphic, acdb_entity
from ezdxf.entities.factory import ENTITY_CLASSES
from ezdxf.entities.light import Light, acdb_light
from ezdxf.lldxf.attributes import DefSubclass, DXFAttr, DXFAttributes, group_code_mapping
from ezdxf.lldxf.const import DXF2000, SUBCLASS_MARKER
from ezdxf.sections import classes as _classes

TYPES = ("LIGHT", "CAMERA", "OLE2FRAME", "OLEFRAME")
LIGHT_TYPES = {1: "distant", 2: "point", 3: "spot"}
WHITE = 0xFFFFFF

acdb_scene_light = DefSubclass("AcDbLight", {**acdb_light.attribs, "lamp_color": DXFAttr(63, default=7, optional=True),
                                             "lamp_true_color": DXFAttr(421, optional=True)})
_light_codes = group_code_mapping(acdb_scene_light)
LIGHT_EXPORT = ("version", "name", "type", "status", "lamp_color", "lamp_true_color", "plot_glyph", "intensity", "location", "target",
                "attenuation_type", "use_attenuation_limits", "attenuation_start_limits", "attenuation_end_limits", "hotspot_angle",
                "falloff_angle", "cast_shadows", "shadow_type", "shadow_map_size", "shadow_map_softness")

acdb_camera = DefSubclass("AcDbCamera", {"view_handle": DXFAttr(340, default="0")})
_camera_codes = group_code_mapping(acdb_camera)


class SceneLight(Light):
    DXFATTRIBS = DXFAttributes(base_class, acdb_entity, acdb_scene_light)
    MIN_DXF_VERSION_FOR_EXPORT = DXF2000

    def load_dxf_attribs(self, processor: Optional[SubclassProcessor] = None):
        dxf = DXFGraphic.load_dxf_attribs(self, processor)
        if processor:
            processor.fast_load_dxfattribs(dxf, _light_codes, 2, recover=True)
        return dxf

    def export_entity(self, tagwriter) -> None:
        DXFGraphic.export_entity(self, tagwriter)
        tagwriter.write_tag2(SUBCLASS_MARKER, acdb_scene_light.name)
        self.dxf.export_dxf_attribs(tagwriter, LIGHT_EXPORT)


class Camera(DXFGraphic):
    DXFTYPE = "CAMERA"
    DXFATTRIBS = DXFAttributes(base_class, acdb_entity, acdb_camera)
    MIN_DXF_VERSION_FOR_EXPORT = DXF2000

    def load_dxf_attribs(self, processor: Optional[SubclassProcessor] = None):
        dxf = super().load_dxf_attribs(processor)
        if processor:
            processor.fast_load_dxfattribs(dxf, _camera_codes, 2, recover=True)
        return dxf

    def export_entity(self, tagwriter) -> None:
        super().export_entity(tagwriter)
        tagwriter.write_tag2(SUBCLASS_MARKER, acdb_camera.name)
        self.dxf.export_dxf_attribs(tagwriter, ["view_handle"])


ENTITY_CLASSES["LIGHT"] = SceneLight
ENTITY_CLASSES["CAMERA"] = Camera
_classes.CLASS_DEFINITIONS.setdefault("LIGHT", ["AcDbLight", "SCENEOE", 1025, 0, 1])
_classes.CLASS_DEFINITIONS.setdefault("CAMERA", ["AcDbCamera", "ACCAMERA", 195, 0, 1])


def tag_list(raw) -> list:
    out = []
    for item in (raw or {}).get("dxf_tags") or []:
        try:
            out.append((int(item[0]), item[1]))
        except (TypeError, ValueError, IndexError):
            continue
    return out


def _f(v, dv=0.0) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return dv
    return x if math.isfinite(x) else dv


def _i(v, dv=0) -> int:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return dv


def _sub(tags, name: str) -> list:
    out = []
    inside = False
    for c, v in tags:
        if c == 100:
            inside = str(v) == name
            continue
        if c == 1001:
            inside = False
        if inside:
            out.append((c, v))
    return out


def _pt(sub, code) -> list:
    vals = {c: v for c, v in sub}
    return [_f(vals.get(code)), _f(vals.get(code + 10)), _f(vals.get(code + 20))]


def light_of(raw) -> dict:
    sub = _sub(tag_list(raw), "AcDbLight")
    vals = {}
    for c, v in sub:
        vals.setdefault(c, v)
    return {"name": str(vals.get(1, "")), "type": _i(vals.get(70), 2), "on": bool(_i(vals.get(290), 1)), "intensity": _f(vals.get(40), 1.0),
            "position": _pt(sub, 10), "target": _pt(sub, 11), "hotspot": _f(vals.get(50), 45.0), "falloff": _f(vals.get(51), 50.0)}


def camera_of(raw) -> dict:
    cam = dict((raw or {}).get("camera") or {})
    target = [_f(x) for x in (cam.get("target") or [0.0, 0.0, 0.0])][:3]
    direction = [_f(x) for x in (cam.get("direction") or [0.0, 0.0, 1.0])][:3]
    return {"view": str(cam.get("view") or ""), "target": target, "direction": direction, "lens": _f(cam.get("lens"), 50.0),
            "height": _f(cam.get("height"), 1.0), "width": _f(cam.get("width"), 1.0)}


def ole_data(raw) -> bytes:
    sub = _sub(tag_list(raw), "AcDbOle2Frame") or _sub(tag_list(raw), "AcDbOleFrame")
    out = bytearray()
    for c, v in sub:
        if c == 310:
            try:
                out += bytes.fromhex(str(v))
            except ValueError:
                continue
    return bytes(out)


def ole_of(raw) -> dict:
    tags = tag_list(raw)
    sub = _sub(tags, "AcDbOle2Frame")
    vals = {}
    for c, v in sub:
        vals.setdefault(c, v)
    name = str(vals.get(3, "") or "")
    corners = None
    if 10 in vals and 11 in vals:
        a, b = _pt(sub, 10), _pt(sub, 11)
        corners = [[a[0], a[1], a[2]], [b[0], a[1], a[2]], [b[0], b[1], b[2]], [a[0], b[1], b[2]]]
    data = ole_data(raw)
    if corners is None:
        corners = ole_corners(data)
    return {"name": name or ole_name(data) or "OLE", "corners": corners}


def ole_corners(data: bytes):
    if len(data) < 98:
        return None
    v = struct.unpack_from("<12d", data, 2)
    pts = [[v[3 * i], v[3 * i + 1], v[3 * i + 2]] for i in range(4)]
    if not all(math.isfinite(x) and abs(x) < 1e15 for p in pts for x in p):
        return None
    return pts


def _cfb_stream(blob: bytes, want: str):
    if len(blob) < 512 or blob[:8] != b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        return None
    ssz = 1 << struct.unpack_from("<H", blob, 0x1E)[0]
    msz = 1 << struct.unpack_from("<H", blob, 0x20)[0]
    if ssz not in (512, 4096) or msz > ssz:
        return None
    dir_start, = struct.unpack_from("<I", blob, 0x30)
    cutoff, = struct.unpack_from("<I", blob, 0x38)
    mfat_start, = struct.unpack_from("<I", blob, 0x3C)
    nfat, = struct.unpack_from("<I", blob, 0x2C)
    difat = [x for x in struct.unpack_from("<109I", blob, 0x4C) if x < 0xFFFFFFFA][:nfat]

    def sector(n):
        at = (n + 1) * ssz
        return blob[at:at + ssz]

    fat = []
    for s in difat:
        sec = sector(s)
        fat += struct.unpack("<%dI" % (len(sec) // 4), sec)

    def chain(start, limit=1 << 16):
        out = bytearray()
        n = start
        seen = 0
        while n < len(fat) and n < 0xFFFFFFFA and seen < limit:
            out += sector(n)
            n = fat[n]
            seen += 1
        return bytes(out)

    dirs = chain(dir_start)
    entries = []
    for i in range(0, len(dirs) - 127, 128):
        d = dirs[i:i + 128]
        nl, = struct.unpack_from("<H", d, 0x40)
        name = d[:max(0, nl - 2)].decode("utf-16-le", "replace")
        start, size = struct.unpack_from("<IQ", d, 0x74)
        entries.append((name, d[0x42], start, size))
    if not entries:
        return None
    root = entries[0]
    for name, kind, start, size in entries[1:]:
        if name != want or kind != 2:
            continue
        if size >= cutoff:
            return chain(start)[:size]
        mini = chain(root[2])
        mfat_raw = chain(mfat_start)
        mfat = struct.unpack("<%dI" % (len(mfat_raw) // 4), mfat_raw)
        out = bytearray()
        n = start
        guard = 0
        while n < len(mfat) and n < 0xFFFFFFFA and guard < 4096:
            out += mini[n * msz:(n + 1) * msz]
            n = mfat[n]
            guard += 1
        return bytes(out[:size])
    return None


def ole_name(data: bytes) -> str:
    at = data.find(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")
    if at < 0:
        return ""
    try:
        comp = _cfb_stream(data[at:], "\x01CompObj")
        if not comp or len(comp) < 32:
            return ""
        n, = struct.unpack_from("<I", comp, 28)
        if not 0 < n < 256:
            return ""
        return comp[32:32 + n].split(b"\0", 1)[0].decode("cp1252", "replace").strip()
    except (struct.error, IndexError, ValueError):
        return ""
