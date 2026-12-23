"""What the records of a Revit file say about its elements: category, family, type, level, phase, and the parameters of
elements and types with their names, values and units."""

import math
from collections import OrderedDict

from app.interchange.revit import names as N
from app.interchange.revit.decode import Bad, ident

KEEP = 4000
MAX_TEXT = 2000
SETS = (("m_pParamValueSetDouble", "m_value"), ("m_pParamValueSetInt", "m_int"), ("m_pParamValueSetAString", "m_str"), ("m_pParamValueSetElementId", "m_elemId"))
TYPE_FIELDS = ("m_masterSymbolId", "m_symbolId", "m_typeId", "m_attrId", "m_WallAttributesId", "m_floorAttributesId", "m_roofAttributesId", "m_ceilingAttributesId", "m_stairsAttrId",
               "m_stairsRailingAttrId", "m_idType", "m_attributesId", "m_buildingPadTypeId")


def values(o, name: str) -> dict:
    s = o.get(name) if o else None
    return {ident(r.get("m_paramId")): r.get("m_value") for r in (s or {}).get("m_paramSet") or ()}


class Facts:
    def __init__(self, reader):
        self.reader = reader
        self.model = reader.model
        self.kept = OrderedDict()
        self.defs = {}
        self.types = {}
        self.unnamed = set()
        self.unread = set()
        self.read = 0

    def kind(self, num: int) -> tuple:
        rec = self.reader.raw.get(num)
        return self.reader.lineage(rec[3]) if rec else ()

    def get(self, num: int):
        """A record with all it holds, or None."""
        if num in self.kept:
            self.kept.move_to_end(num)
            return self.kept[num]
        rec = self.reader.raw.get(num)
        out = None
        if rec is not None:
            try:
                out = self.reader.dec.loose(*rec)
            except (Bad, RecursionError):
                self.unread.add(num)
        self.kept[num] = out
        if len(self.kept) > KEEP:
            self.kept.popitem(last=False)
        return out

    def label(self, num: int) -> str:
        """The name of a material, type, level, phase or family."""
        if num <= 0:
            return ""
        m = self.model
        if num in m.materials:
            return m.materials[num][0]
        if num in m.levels:
            return m.levels[num][0]
        if num in m.names:
            return m.names[num][0]
        o = self.get(num) or {}
        info = o.get("m_symbolInfo")
        for v in ((info or {}).get("m_name") if isinstance(info, dict) else None, o.get("m_name"), o.get("m_viewName"), o.get("m_strName"), o.get("m_text")):
            if isinstance(v, str) and v:
                return v
        return ""

    def definition(self, pid: int):
        """Name, the field its value stands in, and the kind of number. None for a parameter nobody can name."""
        if pid in self.defs:
            return self.defs[pid]
        got = None
        if pid < 0:
            b = N.BUILTIN.get(pid)
            if b:
                got = (b[0], {N.TEXT: "m_str", N.LINK: "m_elemId", N.YES: "yes"}.get(b[1], "m_value"), b[1])
        else:
            d = (self.get(pid) or {}).get("m_pParamDef")
            if d and d.get("m_caption") and d.get("m_userVisible", 1):
                k, name = d.kind, str(d["m_caption"]).strip()
                if k == "ParamDefValue":
                    spec = d.get("m_specTypeId") or {}
                    got = (name, "m_value", str(spec.get("m_typeId") if isinstance(spec, dict) else spec))
                elif k == "ParamDefYesNo":
                    got = (name, "yes", "")
                elif k in ("ParamDefInt", "ParamDefNoOfPoles"):
                    got = (name, "m_int", "")
                elif k in ("ParamDefString", "ParamDefURL", "ParamDefMultilineText"):
                    got = (name, "m_str", "")
                elif k in ("ParamDefMaterialBrowse", "ParamDefFamType"):
                    got = (name, "m_elemId", "")
        self.defs[pid] = got
        return got

    def one(self, pid: int, row: dict, out: dict) -> None:
        d = self.definition(pid)
        if d is None:
            self.unnamed.add(pid)
            return
        name, field, spec = d
        v = row.get("m_int" if field == "yes" else field)
        if v is None:
            return
        if field == "yes":
            v = bool(v)
        elif field == "m_elemId":
            v = self.label(ident(v))
            if not v:
                return
        elif field == "m_str":
            v = str(v).strip()[:MAX_TEXT]
            if not v:
                return
        elif field == "m_value":
            unit = N.unit_of(spec)
            if unit is None:
                self.unnamed.add(pid)
                return
            v = float(v)
            if not math.isfinite(v) or abs(v) > 1e20:
                return
            v = round(v * unit[1], unit[2])
            name = N.with_unit(name, unit[0])
        else:
            v = int(v)
        if name in out and out[name] != v:
            return
        out[name] = v
        self.read += 1

    def params(self, o) -> dict:
        """The parameters that a record carries, by name."""
        out = {}
        for field, slot in SETS:
            for pid, v in values(o, field).items():
                self.one(pid, {slot: v}, out)
        for field in ("m_pParams", "m_pInstParams"):
            for r in ((o.get(field) or {}).get("m_params") or ()) if o else ():
                self.one(ident(r.get("m_paramId")), r, out)
        return out

    def plain(self, o, pid: int):
        """A stored number of a record by the number of its parameter."""
        for field, _slot in SETS[:2]:
            got = values(o, field)
            if pid in got:
                return got[pid]
        for field in ("m_pInstParams", "m_pParams"):
            for r in ((o.get(field) or {}).get("m_params") or ()) if o else ():
                if ident(r.get("m_paramId")) == pid:
                    return r.get("m_value")
        return None

    def type_of(self, o) -> int:
        for key in TYPE_FIELDS:
            if o is not None and key in o:
                n = ident(o[key])
                if n > 0 and "Symbol" in self.kind(n):
                    return n
        return -1

    def type_params(self, num: int) -> dict:
        if num not in self.types:
            self.types[num] = self.params(self.get(num)) if num > 0 else {}
        return self.types[num]

    def family(self, tid: int) -> int:
        return ident((self.get(tid) or {}).get("m_familyId")) if tid > 0 else -1

    def category_name(self, num: int) -> str:
        """The name of a category, up through its parents."""
        m = self.model
        style = m.styles.get(num)
        num = style[1] if style else num
        for _ in range(10):
            if num in N.CATEGORIES:
                return N.CATEGORIES[num]
            c = m.categories.get(num)
            if c is None:
                return ""
            if c[1] == -1:
                return c[0]
            num = c[1]
        return ""

    def category(self, e, tid: int) -> tuple:
        """Number and name of an element's category: from its family, or from the class of the element."""
        fam = self.family(tid)
        if fam > 0:
            c = ident((self.get(fam) or {}).get("m_categoryId"))
            if c != -1:
                return c, self.category_name(c) or "Other"
        for k in self.reader.lineage(e.bits_class):
            if k in N.KINDS:
                return -1, N.KINDS[k]
        return -1, ""

    def layers(self, tid: int) -> list:
        """The layers of a wall, floor, roof or ceiling type, outside or top first: material, thickness, function, whether
        the type has them at all."""
        cs = (self.get(tid) or {}).get("m_pCompoundStructure") or {}
        out = []
        for l in cs.get("m_layers") or ():
            t = float(l.get("m_layerWidth") or 0.0) * N.FOOT
            f = N.LAYERS.get(l.get("m_layerFunction"))
            mat = self.label(ident(l.get("m_materialId")))
            row = {"material": mat[:60] or "By category", "thickness": round(t, 4)}
            if f:
                row["function"] = f
            out.append(row)
        return out

    def about(self, num: int, tid: int, category: str, level: int, o) -> dict:
        """The property sets that go with an element."""
        fam = self.family(tid)
        base = {"Category": category, "Family": self.label(fam), "Type": self.label(tid), "Level": self.label(level), "Phase created": self.label(ident(o.get("m_createdPhaseId")) if o else -1), "Element id": num}
        out = {"Element": {k: v for k, v in base.items() if v not in ("", None)}}
        mine = self.params(o) if o else {}
        size = ((o.get("m_pDesignPropManager") or {}).get("m_sOverallSize") if o else "") or ""
        if size and "m_dWidthOrDiameter" in o:
            mine["Overall Size"] = str(size)[:80]
            c = (o.get("m_pCurveDriver") or {}).get("m_pCrv") or {}
            if getattr(c, "kind", "") == "GLine":
                mine["Length (mm)"] = round((c["m_endParams"][1] - c["m_endParams"][0]) * N.FOOT, 4)
        if mine:
            out["Parameters"] = mine
        kind = self.type_params(tid)
        if kind:
            out["Type parameters"] = dict(kind)
        layers = self.layers(tid)
        if layers:
            out["Layers"] = {"%d %s" % (i + 1, l["material"]): "%g mm%s" % (l["thickness"], ", " + l["function"] if l.get("function") else "") for i, l in enumerate(layers)}
        return out
