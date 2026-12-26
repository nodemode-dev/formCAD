"""Entities of a DWG file that the reader does not decode (procedural surfaces, objects of add-on programs). Their undecoded
bits travel with the drawing and are written again when the drawing is saved in the DWG version they came from."""

import base64
import hashlib
import json
import zlib
from collections import OrderedDict

from app.interchange import facewire

TYPE = "FORMCAD_DWGENTITY"
MARK = "AcDbFormcadEntity"
CLASS = [TYPE, MARK, "formCAD", 1153, 0, 1]
PROXY = "PROXY_ENTITY"
MAX_BYTES = 32 << 20
MAX_POINTS = 200000
YEARS = {"AC1015": 2000, "AC1018": 2004, "AC1021": 2007, "AC1024": 2010, "AC1027": 2013, "AC1032": 2018}
_cache: OrderedDict = OrderedDict()


def _b(x) -> str:
    return base64.b64encode(bytes(x)).decode("ascii")


def _bits(tail):
    return [int(tail[0]), _b(tail[1])] if tail else None


def _unbits(row):
    return (int(row[0]), base64.b64decode(row[1])) if row else None


def keepable(name: str, rec, class_entities) -> bool:
    if not rec or not rec.get("_entity") or not (rec.get("_raw") or rec.get("_error")):
        return False
    return name in class_entities or rec.get("_name") == PROXY


def pack(rec: dict, name: str, cls: dict, ver: int, sab=None, known=None) -> list:
    """The tags that carry one undecoded entity; `cls` is its class row, `known` the class table for add-on objects."""
    data = {"type": name, "ver": int(ver), "class": {k: cls.get(k) for k in ("dxf", "cpp", "app", "flags")}, "strflag": rec.get("_strflag"), "ds": int(rec.get("ds_binary") or 0)}
    for key in ("_mtail", "_stail", "_htail"):
        data[key] = _bits(rec.get(key))
    if name == PROXY:
        from app.interchange.dwgcodec.bits import BitReader

        n, raw = rec["_mtail"]
        r = BitReader(raw, 0, n)
        num = r.bl()
        row = (known or {}).get(num) or {}
        data["class"] = {k: row.get(k) for k in ("dxf", "cpp", "app", "flags")}
        data["type"] = str(row.get("dxf") or PROXY)
        data["proxy"] = True
        data["_mtail"] = _bits(r.rawbits(n - r.pos))
    g = rec.get("graphics")
    if g:
        data["graphics"] = _b(g)
    if sab:
        data["sab"] = _b(sab)
    text = _b(zlib.compress(json.dumps(data, separators=(",", ":")).encode("utf-8"), 6))
    if len(text) > MAX_BYTES:
        raise ValueError("an undecoded entity is larger than 32 MB")
    return [(100, MARK), (90, len(text))] + [(1, text[i:i + 250]) for i in range(0, len(text), 250)]


def _open(text: str) -> dict:
    z = zlib.decompressobj()
    raw = z.decompress(base64.b64decode(text), 4 * MAX_BYTES)
    if z.unconsumed_tail:
        raise ValueError("an undecoded entity is too large")
    return json.loads(raw)


def of_tags(tags) -> dict | None:
    """What is carried in the flat tag rows of an unknown entity."""
    if not tags or str(tags[0][1]) != TYPE:
        return None
    try:
        return _open("".join(str(v) for c, v in tags if int(c) == 1))
    except (ValueError, KeyError, zlib.error, TypeError):
        return None


def of_entity(e) -> dict | None:
    subs = getattr(getattr(e, "xtags", None), "subclasses", None) or []
    sub = next((s for s in subs if len(s) and s[0].code == 100 and s[0].value == MARK), None)
    if sub is None:
        return None
    try:
        return _open("".join(str(t.value) for t in sub if t.code == 1))
    except (ValueError, zlib.error, TypeError):
        return None


def fill(rec: dict, data: dict, number: int = 0) -> None:
    """Puts the undecoded parts back into an object record that is about to be written."""
    rec["_raw"] = True
    rec["ds_binary"] = int(data.get("ds") or 0)
    if data.get("strflag") is not None:
        rec["_strflag"] = data["strflag"]
    for key in ("_mtail", "_stail", "_htail"):
        rec[key] = _unbits(data.get(key))
    if data.get("proxy"):
        from app.interchange.dwgcodec.bits import BitReader, BitWriter

        w = BitWriter()
        w.bl(number)
        if rec["_mtail"]:
            w.rawbits(*rec["_mtail"])
        rec["_mtail"] = BitReader(w.getvalue(), 0, w.pos).rawbits(w.pos)
    rec["graphics"] = base64.b64decode(data["graphics"]) if data.get("graphics") else None


def lines(raw: dict) -> list:
    """The picture that the file stores with the entity, as lists of points."""
    tags = (raw or {}).get("dxf_tags")
    if not tags or str(tags[0][1]) != TYPE:
        return facewire.lines(raw)
    text = "".join(str(v) for c, v in tags if int(c) == 1)
    key = hashlib.sha1(text.encode("ascii", "replace")).digest()
    if key in _cache:
        _cache.move_to_end(key)
        return _cache[key]
    out = []
    data = of_tags(tags) or {}
    if data.get("graphics"):
        try:
            out = _strokes(base64.b64decode(data["graphics"]))
        except Exception:
            out = []
    _cache[key] = out
    while len(_cache) > 256:
        _cache.popitem(last=False)
    return out


def _strokes(graphics: bytes) -> list:
    import ezdxf
    from ezdxf.path import make_path
    from ezdxf.proxygraphic import ProxyGraphic

    out, left = [], MAX_POINTS
    for e in ProxyGraphic(graphics, ezdxf.new("R2018")).virtual_entities():
        if left <= 0:
            break
        rows = []
        if e.dxftype() == "POLYLINE" and (e.is_poly_face_mesh or e.is_polygon_mesh):
            seen = set()
            for f in e.virtual_entities():
                if f.dxftype() != "3DFACE":
                    continue
                pts = [tuple(p) for p in f.wcs_vertices()]
                for a, b in zip(pts, pts[1:] + pts[:1]):
                    k = tuple(sorted((a, b)))
                    if a != b and k not in seen:
                        seen.add(k)
                        rows.append([a, b])
        else:
            try:
                rows.append([tuple(p) for p in make_path(e).flattening(0.01)])
            except (TypeError, ValueError):
                continue
        for pl in rows:
            pts = [[float(c) for c in p] for p in pl]
            if len(pts) > 1:
                out.append(pts)
                left -= len(pts)
    return out


def dress(d) -> None:
    """Gives the kept entities of a drawing the layer, colour, linetype and lineweight that the file states for them."""
    for e in d.ents.values():
        if e.kind != "unknown":
            continue
        tags = (e.raw or {}).get("dxf_tags")
        if not tags or str(tags[0][1]) != TYPE:
            continue
        got = {}
        for c, v in tags:
            if int(c) == 100 and str(v) == MARK:
                break
            got.setdefault(int(c), v)
        e.layer = str(got.get(8) or e.layer or "0")
        if 420 in got:
            e.color = "#%06X" % (int(got[420]) & 0xFFFFFF)
        elif 62 in got:
            e.color = int(got[62])
        if 6 in got:
            e.linetype = {"BYLAYER": "ByLayer", "BYBLOCK": "ByBlock"}.get(str(got[6]).upper(), str(got[6]))
        if 60 in got:
            e.visible = not int(got[60])


NAMES = {8: "layer", 6: "linetype", 62: "color", 420: "true_color", 60: "invisible", 48: "ltscale", 370: "lineweight", 440: "transparency"}


def stated(e):
    """The common values of a kept entity. The DXF library does not name them for a type it does not know."""
    from app.interchange.dwgstraight import Stand

    try:
        tags = e.xtags.get_subclass("AcDbEntity")
    except Exception:
        tags = ()
    return Stand(TYPE, {NAMES[t.code]: t.value for t in tags if t.code in NAMES})
