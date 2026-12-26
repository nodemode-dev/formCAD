import re

from app.building import geometry as G
from app.building import model as M
from app.bim.store import lasting_guid
from app.building import identity, rooms, shapes, walls

EXT = ["ExtSystem", "ExtObject", "ExtIdentifier"]
HEAD = {
    "Contact": ["Email", "CreatedBy", "CreatedOn", "Category", "Company", "Phone", "ExternalSystem", "ExternalObject", "ExternalIdentifier", "Department", "OrganizationCode", "GivenName", "FamilyName", "Street", "PostalBox", "Town", "StateRegion", "PostalCode", "Country"],
    "Facility": ["Name", "CreatedBy", "CreatedOn", "Category", "ProjectName", "SiteName", "LinearUnits", "AreaUnits", "VolumeUnits", "CurrencyUnit", "AreaMeasurement", "ExternalSystem", "ExternalProjectObject", "ExternalProjectIdentifier", "ExternalSiteObject", "ExternalSiteIdentifier", "ExternalFacilityObject", "ExternalFacilityIdentifier", "Description", "ProjectDescription", "SiteDescription", "Phase"],
    "Floor": ["Name", "CreatedBy", "CreatedOn", "Category", *EXT, "Description", "Elevation", "Height"],
    "Space": ["Name", "CreatedBy", "CreatedOn", "Category", "FloorName", "Description", *EXT, "RoomTag", "UsableHeight", "GrossArea", "NetArea"],
    "Zone": ["Name", "CreatedBy", "CreatedOn", "Category", "SpaceNames", *EXT, "Description"],
    "Type": ["Name", "CreatedBy", "CreatedOn", "Category", "Description", "AssetType", "Manufacturer", "ModelNumber", "WarrantyGuarantorParts", "WarrantyDurationParts", "WarrantyGuarantorLabor", "WarrantyDurationLabor", "WarrantyDurationUnit", *EXT, "ReplacementCost", "ExpectedLife", "DurationUnit", "WarrantyDescription", "NominalLength", "NominalWidth", "NominalHeight", "ModelReference", "Shape", "Size", "Color", "Finish", "Grade", "Material", "Constituents", "Features", "AccessibilityPerformance", "CodePerformance", "SustainabilityPerformance"],
    "Component": ["Name", "CreatedBy", "CreatedOn", "TypeName", "Space", "Description", *EXT, "SerialNumber", "InstallationDate", "WarrantyStartDate", "TagNumber", "BarCode", "AssetIdentifier"],
    "System": ["Name", "CreatedBy", "CreatedOn", "Category", "ComponentNames", *EXT, "Description"],
    "Attribute": ["Name", "CreatedBy", "CreatedOn", "Category", "SheetName", "RowName", "Value", "Unit", *EXT, "Description", "AllowedValues"],
}
SYSTEM_CATEGORY = {"supply": "Supply air", "return": "Return air", "exhaust": "Exhaust air", "heating": "Heating water", "chilled": "Chilled water", "domestic": "Domestic water", "drainage": "Drainage", "sprinkler": "Fire suppression"}


def _unique(name: str, seen: set) -> str:
    name = re.sub(r"\s+", " ", str(name)).strip() or "Unnamed"
    out, n = name, 2
    while out.lower() in seen:
        out = "%s (%d)" % (name, n)
        n += 1
    seen.add(out.lower())
    return out


def _spaces(h: dict) -> list:
    z = {s["id"]: s["elevation"] for s in h["storeys"]}
    return [(e, z.get(e["storey"], 0.0) + float(e.get("offset") or 0.0)) for e in h["elements"].values() if e["kind"] == "space"]


def _at(rows: list, p, storey: str = "") -> str:
    for e, z in rows:
        if storey and e["storey"] != storey:
            continue
        if not storey and not (z - 100.0 <= p[2] <= z + e["height"] + 1500.0):
            continue
        if shapes.inside(p, e["outline"]) and not any(shapes.inside(p, q) for q in e.get("holes") or []):
            return e["id"]
    return ""


def _where(h: dict, e: dict, rows: list) -> list:
    if e["kind"] in M.HOSTED:
        host = h["elements"].get(e["host"])
        if host is None or host["kind"] != "wall":
            return []
        c, _d, n, _sag = walls.frame_at(host, float(e["at"]), float(e["width"]))
        out = [_at(rows, (c[0] + s * n[0] * (host["thickness"] / 2.0 + 200.0), c[1] + s * n[1] * (host["thickness"] / 2.0 + 200.0)), e["storey"]) for s in (1.0, -1.0)]
        return [x for i, x in enumerate(out) if x and x not in out[:i]]
    p = e.get("at") if isinstance(e.get("at"), (list, tuple)) else None
    if p is None and e.get("outline"):
        p = [sum(q[0] for q in e["outline"]) / len(e["outline"]), sum(q[1] for q in e["outline"]) / len(e["outline"])]
    got = _at(rows, p, e["storey"]) if p else ""
    return [got] if got else []


def write(h: dict, path: str, author: str = "", drawing=None, when: str = "") -> dict:
    from app.building import data
    from app.doc import xlsxwrite

    who, when = author or "author@example.com", when or data.now()
    p = h["project"]
    out = {k: [] for k in HEAD}

    def row(sheet: str, name: str, **v) -> None:
        rec = {"Name": name, "Email": name, "CreatedBy": who, "CreatedOn": when, **v}
        out[sheet].append([rec.get(c, "n/a" if c == "Category" else "") for c in HEAD[sheet]])

    key = identity.of(drawing) if drawing is not None else ""
    came = identity.own(h)

    def ext(obj: str, ident: str) -> dict:
        """The same GlobalId as in the IFC files of the building and its services; a name of our own only where IFC has no object."""
        kind = {"IfcBuildingStorey": "storey:", "IfcZone": "zone:", "IfcDistributionSystem": "system:", "IfcDistributionCircuit": "system:"}.get(obj)
        if kind is None:
            kind = "type:" if ident in (h.get("types") or {}) else "" if ident in h["elements"] else "item:"
        if not key or not ident or (obj.endswith("Type") and kind != "type:"):
            return {"ExtSystem": "FormCAD", "ExtObject": obj, "ExtIdentifier": ident}
        return {"ExtSystem": "FormCAD", "ExtObject": obj, "ExtIdentifier": came.get(ident) if kind == "" and ident in came else lasting_guid(key, kind + ident)}

    def attributes(sheet: str, name: str, psets: dict) -> None:
        for ps, vals in (psets or {}).items():
            for k, v in vals.items():
                row("Attribute", "%s.%s" % (ps, k), Category="Requirement", SheetName=sheet, RowName=name, Value=v, **ext("IfcPropertySingleValue", ""))

    row("Contact", who, Category="Author", Company=p.get("organisation") or "n/a", Phone="n/a")
    row("Facility", p.get("building") or "Building", ProjectName=p.get("name") or "Project", SiteName=p.get("site") or "Site", LinearUnits="millimeters", AreaUnits="square meters", VolumeUnits="cubic meters", CurrencyUnit="n/a", AreaMeasurement="Net area inside the finished walls", ExternalSystem="FormCAD")
    names = {}
    seen: set = set()
    for s in sorted(h["storeys"], key=lambda s: s["elevation"]):
        names[s["id"]] = _unique(s["name"], seen)
        row("Floor", names[s["id"]], Category="Floor", Elevation=s["elevation"], Height=s["height"], **ext("IfcBuildingStorey", s["id"]))
    seen = set()
    space = {}
    located = _spaces(h)
    for e, _z in sorted(located, key=lambda x: (str(x[0].get("number") or ""), x[0]["id"])):
        q = rooms.measure(h, e)
        space[e["id"]] = _unique(e.get("number") or e["id"], seen)
        row("Space", space[e["id"]], Category=(e.get("classification") or {}).get("code") or e.get("occupancy") or "n/a", FloorName=names.get(e["storey"], ""), Description=e["name"], RoomTag=e.get("number") or "", UsableHeight=e["height"], GrossArea=q["area_m2"], NetArea=q["area_m2"], **ext("IfcSpace", e["id"]))
        attributes("Space", space[e["id"]], {**(e.get("psets") or {}), **({"Finishes": e["finishes"]} if e.get("finishes") else {})})
    for z in (h.get("zones") or {}).values():
        for s in z["spaces"]:
            if s in space:
                row("Zone", z["name"], Category=z["kind"].capitalize(), SpaceNames=space[s], **ext("IfcZone", z["id"]))
    types: dict = {}
    tseen: set = set()
    cseen: set = set()
    comp = {}

    def typed(key, name: str, **v) -> str:
        if key not in types:
            types[key] = _unique(name, tseen)
            row("Type", types[key], AssetType="Fixed", WarrantyDurationUnit="year", DurationUnit="year", **v)
        return types[key]

    def component(ident: str, name: str, tname: str, where: list, cls: str, desc: str) -> str:
        comp[ident] = _unique(name, cseen)
        row("Component", comp[ident], TypeName=tname, Space=", ".join(where) or "n/a", Description=desc, TagNumber=ident, AssetIdentifier=ident, SerialNumber="n/a", **ext(cls, ident))
        return comp[ident]

    for e in sorted(h["elements"].values(), key=lambda x: x["id"]):
        if e["kind"] in ("space", "mass", "opening") or not M.visible(h, e):
            continue
        cls = e.get("ifc_class", "IfcBuildingElementProxy") if e["kind"] in ("object", "freeform") else G.IFC.get(e["kind"], "IfcBuildingElementProxy")
        t = (h.get("types") or {}).get(e.get("type") or "")
        more = {"Category": (e.get("classification") or {}).get("code") or "n/a", "Description": cls, "Material": e.get("material") or "", "Grade": e.get("grade") or ""}
        if e["kind"] in M.HOSTED:
            more.update(NominalWidth=e["width"], NominalHeight=e["height"], Size="%d x %d" % (round(e["width"]), round(e["height"])))
        if t:
            more.update(Description=t.get("description") or cls, Manufacturer=t.get("manufacturer") or "", ModelNumber=t.get("article") or "", ReplacementCost=t.get("cost", ""), Constituents="; ".join("%s %g mm" % (l["material"], l["thickness"]) for l in t.get("layers") or []), CodePerformance=t.get("fire") or "", Material=t.get("material") or more["Material"], **ext(cls + "Type", t["id"]))
            tname = typed(("t", t["id"]), t["name"], **more)
        else:
            plain = "%s %s" % (cls[3:], e.get("definition") or e.get("material") or "")
            if e["kind"] in M.HOSTED:
                plain = "%s %dx%d" % (cls[3:], round(e["width"]), round(e["height"]))
            tname = typed(("p", plain), plain, **more, **ext(cls + "Type", plain))
        name = component(e["id"], e.get("name") or e["id"], tname, [space[s] for s in _where(h, e, located) if s in space], cls, e.get("status", "new"))
        attributes("Component", name, e.get("psets"))
    if drawing is not None:
        _services(h, drawing, located, space, typed, component, row, ext)
    sheets = [(k, [HEAD[k], *out[k]]) for k in HEAD]
    xlsxwrite.write(path, sheets)
    return {"path": path, "floors": len(out["Floor"]), "spaces": len(out["Space"]), "zones": len({r[0] for r in out["Zone"]}), "types": len(out["Type"]), "components": len(out["Component"]), "systems": len({r[0] for r in out["System"]}), "attributes": len(out["Attribute"])}


def _services(h, drawing, located, space, typed, component, row, ext) -> None:
    from app.electrical import store as EL
    from app.systems import store as Y

    S = Y.header(drawing)
    for e in S["equipment"].values():
        cls = Y.IFC_CLASS[e["kind"]]
        size = "%g x %g x %g" % tuple(e["size"])
        tname = typed(("y", e["kind"], size), "%s %s" % (e["kind"].capitalize(), size), Description=cls, Size=size, **ext(cls + "Type", e["kind"]))
        at = _at(located, e["at"])
        sysname = S["systems"][e["system"]]
        name = component(e["id"], e["name"] if e["name"].lower() != e["kind"] else "%s %s" % (e["name"], e["id"]), tname, [space[at]] if at else [], cls, e["kind"])
        row("System", sysname["name"], Category=SYSTEM_CATEGORY.get(sysname["type"], sysname["type"]), ComponentNames=name, **ext("IfcDistributionSystem", sysname["id"]))
    E = EL.header(drawing)
    made = {}
    for p in E["panels"].values():
        at = _at(located, p["at"])
        size = "%g x %g x %g" % tuple(p["size"])
        tname = typed(("e", "panel", size, p["phases"]), "Distribution board %s, %d phase" % (size, p["phases"]), Description="IfcElectricDistributionBoard", Size=size, **ext("IfcElectricDistributionBoardType", "panel"))
        made[p["id"]] = component(p["id"], p["name"], tname, [space[at]] if at else [], "IfcElectricDistributionBoard", "distribution board")
    for d in E["devices"].values():
        at = _at(located, d["at"])
        cls = EL.IFC_CLASS[d["kind"]]
        label = "%s %g W" % (d["kind"].capitalize(), d["load"])
        tname = typed(("e", d["kind"], d["load"]), label, Description=cls, **ext(cls + "Type", d["kind"]))
        made[d["id"]] = component(d["id"], d["name"] if d["name"].lower() != d["kind"] else "%s %s" % (d["name"], d["id"]), tname, [space[at]] if at else [], cls, d["kind"])
    for c in E["circuits"].values():
        panel = E["panels"].get(c["panel"])
        title = "%s %s" % (panel["name"] if panel else "Unfed", c["name"])
        for i in c["devices"]:
            if i in made:
                row("System", title, Category="Electrical", ComponentNames=made[i], **ext("IfcDistributionCircuit", c["id"]))
