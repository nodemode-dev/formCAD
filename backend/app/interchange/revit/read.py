"""What FormCAD takes out of a Revit file: version, project information, levels, materials, categories and the placed
elements with their pictures. Elements that belong to a loaded family's own document are left aside."""

import io
import re
import struct
import zipfile

from app.interchange import safexml
from app.interchange.errors import InterchangeError
from app.interchange.revit import picture
from app.interchange.revit.decode import Bad, Decoder, ident
from app.interchange.revit.schema import Schema
from app.interchange.revit.store import ELEMENTS, PICTURES, Store

PROTOTYPE = -4
MAX_ELEMENTS = 5_000_000
NOT_BUILT = {"Symbol", "DBView", "CurveElem", "Sketch", "Viewer", "RoomElem", "AreaElem", "SpaceElem", "RbsZoneElem", "FilledRegion", "LegendComponent", "DatumPlane",
             "ExtrusionElem", "SweepElem", "BlendElem", "RevolutionElem", "SweptBlendElem", "FamilyGeomCombination", "FormElem", "AnalyticalPanel", "AnalyticalMember",
             "ImposterLight", "ImposterContent", "RefPlane", "SketchPlane", "Family", "RevisionCloud", "BasePoint", "CoordinateSystemDisplayElem", "ElementGroup"}
LOOKS = {"MaterialElem", "GStyleElem", "CategoryElem"}
OPENING = re.compile("Opening")


class Element:
    __slots__ = ("id", "kind", "level", "type", "option", "demolished", "parts", "category", "bits", "bits_class")

    def __init__(self, num, kind, cls=0):
        self.id = num
        self.kind = kind
        self.bits_class = cls
        self.level = self.type = self.option = -1
        self.demolished = False
        self.parts = None
        self.category = -1
        self.bits = None


class Model:
    def __init__(self):
        self.info = {}
        self.project = {}
        self.levels = {}
        self.materials = {}
        self.styles = {}
        self.categories = {}
        self.names = {}
        self.elements = {}
        self.symbols = {}
        self.options = {}
        self.main_options = set()
        self.links = []
        self.count = 0
        self.bad = 0
        self.bare = {}


def file_info(store: Store) -> dict:
    """Version, build and the like, from the block of plain text that every version writes."""
    raw = store.raw("BasicFileInfo")
    if not raw:
        raise InterchangeError("This is not a Revit file: its information block is missing.", "badfile")
    out = {}
    for shift in (0, 1):
        text = raw[shift:].decode("utf-16-le", "replace")
        for key, name in (("Format", "version"), ("Build", "build"), ("Worksharing", "worksharing")):
            m = re.search(r"%s: ?([^\r\n]{1,200})" % key, text)
            if m and name not in out:
                out[name] = m.group(1).strip()
        m = re.search(r"Revit Build: ?([^\r\n]{1,200})", text)
        if m and "build" not in out:
            out["build"] = m.group(1).strip()
        m = re.search(r"(20\d\d)", out.get("version", "") or "") or re.search(r"Autodesk Revit (20\d\d)", text)
        if m:
            out["version"] = m.group(1)
    return out


def preview(store: Store) -> bytes:
    raw = store.raw("RevitPreview4.0")
    at = raw.find(b"\x89PNG\r\n\x1a\n")
    end = raw.find(b"IEND", at)
    return raw[at:end + 8] if 0 <= at < end else b""


PROJECT = {"Project Name": "name", "Project Number": "number", "Project Address": "address", "Client Name": "client", "Project Status": "status",
           "Project Issue Date": "date", "Author": "author", "Building Name": "building", "Organization Name": "organization"}


def project(store: Store) -> dict:
    """The project's own fields, from the small zip of XML inside the file."""
    raw = store.raw("ProjectInformation")
    out = {}
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw))
        info = next(i for i in zf.infolist() if i.filename.lower().endswith(".xml") and i.file_size < 4 << 20)
        root = safexml.parse(zf.read(info))
    except Exception:
        return out
    for e in root.iter():
        name = e.get("displayName") if hasattr(e, "get") else None
        if name in PROJECT and (e.text or "").strip():
            out[PROJECT[name]] = e.text.strip()[:500]
    for e in root.iter():
        if safexml.tag(e) == "title" and (e.text or "").strip() and "title" not in out:
            out["title"] = e.text.strip()[:500]
    return out


def params(o, name="m_pParamValueSetAString") -> dict:
    s = o.get(name)
    return {ident(r.get("m_paramId")): r.get("m_value") for r in (s or {}).get("m_paramSet") or ()}


class Reader:
    def __init__(self, store: Store):
        self.store = store
        self.model = Model()
        data = store.whole("Formats/Latest")
        if not data:
            raise InterchangeError("The class table of the Revit file is missing. Files older than version 2010 are not read.", "unsupported")
        self.schema = Schema(data)
        self.dec = Decoder(self.schema)
        base = self.schema.names.get("Identifier")
        if base is None or "Element" not in self.schema.names or "GElement" not in self.schema.names:
            raise InterchangeError("This version of the Revit format is not known.", "unsupported")
        wide = self.schema.fields(base.number)[0][1][0] in (10, 11)
        self.form = struct.Struct("<qIIH" if wide else "<iIIH")
        self.fixed = self.form.size - 2
        self.line = {}
        self.main = {}
        self.raw = {}
        self.own = {}
        self.index = {}
        self.arcs = {}

    def lineage(self, number: int) -> tuple:
        got = self.line.get(number)
        if got is None:
            got = self.line[number] = self.schema.lineage(number)
        return got

    def records(self, data):
        p, fixed, form = 0, self.fixed, self.form
        while p + fixed + 6 <= len(data):
            num, _hash, size, cls = form.unpack_from(data, p)
            end = p + fixed + size
            if size < 2 or end + 4 > len(data):
                return
            self.model.count += 1
            if self.model.count > MAX_ELEMENTS:
                raise InterchangeError("The Revit file holds too many elements.", "too_large")
            yield num, cls, p + fixed + 2, end
            p = end + 4

    def run(self) -> Model:
        m = self.model
        m.info = file_info(self.store)
        m.project = project(self.store)
        pictures = []
        for kind, data in self.store.blocks():
            if kind == ELEMENTS:
                for num, cls, a, z in self.records(data):
                    self.element(num, cls, data, a, z)
            elif kind == PICTURES:
                pictures.append(data)
        shape = self.schema.names["GElement"].number
        index = {}
        for data in pictures:
            for num, cls, a, z in self.records(data):
                if cls == shape:
                    index[num] = (data, a, z)
        self.index = index
        self.pictures(index)
        return m

    def element(self, num: int, cls: int, data, a: int, z: int) -> None:
        line = self.lineage(cls)
        if "Element" not in line:
            return
        m = self.model
        kind = line[0]
        self.raw[num] = (data, a, z, cls)
        try:
            head = self.dec.head(data, a, z, self.schema.names["Element"].number)
        except Bad:
            m.bad += 1
            return
        inside = ident(head.get("m_famId")) != -1 or ident(head.get("m_designOptionId")) == PROTOTYPE
        if inside and kind not in LOOKS and "Symbol" not in line:
            return
        self.main[num] = kind
        if not inside:
            self.own[num] = kind
        try:
            if "Level" in line:
                o = self.dec.read(data, a, z, cls)
                at = o.get("m_pSurface")
                m.levels[num] = (o.get("m_text") or "Level", float(at["m_origin"][2]) if at and "m_origin" in at else float(o["m_freeEnd"][2]))
            elif kind == "MaterialElem":
                mat = self.dec.read(data, a, z, cls).get("m_pMaterial") or {}
                c = int(mat.get("m_color") or 0)
                m.materials[num] = (mat.get("m_name") or "", (c & 255, c >> 8 & 255, c >> 16 & 255), 1.0 - float(mat.get("m_transparency") or 0.0))
            elif kind == "GStyleElem":
                o = self.dec.read(data, a, z, cls)
                st = o.get("m_pGStyle") or {}
                m.styles[num] = (ident(st.get("m_materialElemId")), ident(o.get("m_categoryId")), int(st.get("m_color") or 0))
            elif kind == "CategoryElem":
                c = self.dec.read(data, a, z, cls).get("m_pCategory") or {}
                m.categories[num] = (c.get("m_name") or "", ident(c.get("m_parentCategoryId")))
            elif kind == "DesignOption":
                m.options[num] = self.dec.head(data, a, z, cls).get("m_strName") or ""
            elif kind == "DesignOptionSet":
                m.main_options.add(ident(self.dec.head(data, a, z, cls).get("m_mainDesignOption")))
            elif "Symbol" in line:
                o = self.dec.read(data, a, z, cls)
                info = o.get("m_symbolInfo") or {}
                m.names[num] = (info.get("m_name") or "", ident(o.get("m_familyId")) if "m_familyId" in o else -1)
                if "LinkType" in line and not inside:
                    name = info.get("m_name") or "a linked file"
                    if not re.search(r"\.dwg\.|\.dxf\.|\.dgn\.", name, re.I):
                        m.links.append(name)
            elif "FamilyBase" in line:
                m.names[num] = (self.dec.head(data, a, z, cls).get("m_name") or "", -1)
            elif kind == "ProjectInfo":
                m.project.update({k: v for k, v in self.project_fields(params(self.dec.read(data, a, z, cls))).items() if v and k not in m.project})
        except (Bad, KeyError, TypeError, ValueError, IndexError):
            m.bad += 1
        if inside or ident(head.get("m_ownerDBViewId")) != -1 or NOT_BUILT.intersection(line) or OPENING.search(kind):
            return
        e = m.elements[num] = Element(num, kind, cls)
        e.level = ident(head.get("m_assocLevelId"))
        e.option = ident(head.get("m_designOptionId"))
        e.demolished = ident(head.get("m_demolishedPhaseId")) != -1
        e.bits = (data, a, z, cls)

    @staticmethod
    def project_fields(vals: dict) -> dict:
        names = {-1006317: "name", -1006316: "number", -1006318: "address", -1006319: "client", -1006320: "status", -1006321: "date"}
        return {names[k]: v for k, v in vals.items() if k in names and isinstance(v, str)}

    def look(self, index: dict, num: int):
        """The parts of one picture, read once."""
        m = self.model
        if num in m.symbols:
            return m.symbols[num]
        m.symbols[num] = None
        got = index.get(num)
        if got is None:
            return None
        data, a, z = got
        try:
            top = self.dec.read(data, a, z, self.schema.names["GElement"].number)
            parts = picture.seen(top, self.dec.numbered)
        except (Bad, KeyError, TypeError, ValueError, IndexError):
            m.bad += 1
            return None
        m.symbols[num] = parts
        return parts

    def swings(self, num: int) -> list:
        """The quarter circles in the plan picture of a door: hinge, middle of the arc, radius."""
        got = self.arcs.get(num)
        if got is None:
            got = self.arcs[num] = []
            if num in self.index:
                try:
                    top = self.dec.read(*self.index[num], self.schema.names["GElement"].number)
                    got += picture.swings(top)
                except (Bad, KeyError, TypeError, ValueError, IndexError):
                    pass
        return got

    def pictures(self, index: dict) -> None:
        m = self.model
        for num, e in list(m.elements.items()):
            parts = self.look(index, num) if num in index else None
            if parts is None or not (parts.meshes or parts.places):
                m.bare[num] = m.elements.pop(num)
                continue
            e.parts = parts
            data, a, z, cls = e.bits
            e.bits = None
            e.type = self.type_of(data, a, z, cls)
        left = [e.parts for e in m.elements.values()]
        while left:
            for num, _M, _c in left.pop().places:
                if num not in m.symbols:
                    got = self.look(index, num)
                    if got is not None:
                        left.append(got)

    def type_of(self, data, a: int, z: int, cls: int) -> int:
        try:
            o = self.dec.head(data, a, z, cls)
        except Bad:
            return -1
        for key in ("m_masterSymbolId", "m_symbolId", "m_typeId", "m_attrId", "m_wallTypeId"):
            if key in o:
                n = ident(o[key])
                if n in self.model.names:
                    return n
        for v in o.values():
            if isinstance(v, dict):
                n = ident(v) if len(v) == 1 else -1
                if n in self.model.names and self.main.get(n) != "Family":
                    return n
        return -1
