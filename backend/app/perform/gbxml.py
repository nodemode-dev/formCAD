import re
import xml.etree.ElementTree as ET

from app.perform.envelope import u_of
from app.perform.thermal import poly_area

NS = "http://www.gbxml.org/schema"
VERSION = "7.03"


def _id(prefix: str, raw: str) -> str:
    return prefix + re.sub(r"[^A-Za-z0-9_.-]", "_", str(raw))


def _poly(parent, poly: list, tag: str = "PlanarGeometry") -> None:
    pg = ET.SubElement(parent, tag)
    loop = ET.SubElement(pg, "PolyLoop")
    for p in poly:
        cp = ET.SubElement(loop, "CartesianPoint")
        for c in p:
            ET.SubElement(cp, "Coordinate").text = "%.4f" % (c / 1000.0)


def export(h: dict, tm: dict, name: str = "FormCAD building", lat: float = 0.0, lon: float = 0.0, postcode: str = "") -> str:
    root = ET.Element("gbXML", {"xmlns": NS, "version": VERSION, "temperatureUnit": "C", "lengthUnit": "Meters", "areaUnit": "SquareMeters", "volumeUnit": "CubicMeters",
                                "useSIUnitsForResults": "true"})
    campus = ET.SubElement(root, "Campus", {"id": "campus-1"})
    loc = ET.SubElement(campus, "Location")
    ET.SubElement(loc, "Name").text = name
    ET.SubElement(loc, "ZipcodeOrPostalCode").text = str(postcode or "00000")[:20]
    ET.SubElement(loc, "Longitude").text = "%.6f" % lon
    ET.SubElement(loc, "Latitude").text = "%.6f" % lat
    b = ET.SubElement(campus, "Building", {"id": "building-1", "buildingType": "Office"})
    total = sum(z["area"] for z in tm["zones"]) / 1e6
    ET.SubElement(b, "Area").text = "%.3f" % total
    for s in h["storeys"]:
        st = ET.SubElement(b, "BuildingStorey", {"id": _id("st-", s["id"])})
        ET.SubElement(st, "Name").text = s["name"]
        ET.SubElement(st, "Level").text = "%.4f" % (s["elevation"] / 1000.0)
    for z in tm["zones"]:
        sp = ET.SubElement(b, "Space", {"id": _id("sp-", z["id"]), "buildingStoreyIdRef": _id("st-", z["storey"])})
        ET.SubElement(sp, "Name").text = z["name"]
        ET.SubElement(sp, "Area").text = "%.3f" % (z["area"] / 1e6)
        ET.SubElement(sp, "Volume").text = "%.3f" % (z["volume"] / 1e9)
    n = 0
    m = 0
    used: dict = {}
    for s in tm["surfaces"]:
        if s.get("back") and s["type"] == "InteriorWall" or s["type"] == "Ceiling":
            continue
        n += 1
        used.setdefault(s["con"], s["type"])
        su = ET.SubElement(campus, "Surface", {"id": "su-%d" % n, "surfaceType": s["type"], "constructionIdRef": "cn-" + s["con"]})
        ET.SubElement(su, "Name").text = "%s %s %d" % (s["type"], s["zone"], n)
        ET.SubElement(su, "AdjacentSpaceId", {"spaceIdRef": _id("sp-", s["zone"])})
        if s["other"]:
            ET.SubElement(su, "AdjacentSpaceId", {"spaceIdRef": _id("sp-", s["other"])})
        _poly(su, s["poly"])
        for o in s["openings"]:
            m += 1
            op = ET.SubElement(su, "Opening", {"id": "op-%d" % m, "openingType": o["type"]})
            ET.SubElement(op, "Name").text = o["id"]
            if o["type"] == "FixedWindow":
                ET.SubElement(op, "U-value", {"unit": "WPerSquareMeterK"}).text = "%.3f" % o["glazing"]["u"]
                ET.SubElement(op, "SolarHeatGainCoeff", {"unit": "Fraction"}).text = "%.3f" % o["glazing"]["shgc"]
            _poly(op, o["poly"])
    mats: dict = {}
    for k, t in used.items():
        con = tm["constructions"][k]
        cn = ET.SubElement(root, "Construction", {"id": "cn-" + k})
        ET.SubElement(cn, "Name").text = con["name"]
        ET.SubElement(cn, "U-value", {"unit": "WPerSquareMeterK"}).text = "%.4f" % u_of(con, t)
        ET.SubElement(cn, "LayerId", {"layerIdRef": "ly-" + k})
    for k in used:
        ly = ET.SubElement(root, "Layer", {"id": "ly-" + k})
        for r in tm["constructions"][k]["rows"]:
            mk = mats.setdefault(tuple(r[x] for x in ("name", "thickness", "k", "rho", "cp")), ("%d" % (len(mats) + 1), r))[0]
            ET.SubElement(ly, "MaterialId", {"materialIdRef": "mt-" + mk})
    for mk, mm in mats.values():
        mt = ET.SubElement(root, "Material", {"id": "mt-" + mk})
        ET.SubElement(mt, "Name").text = mm["name"]
        ET.SubElement(mt, "R-value", {"unit": "SquareMeterKPerW"}).text = "%.4f" % (mm["thickness"] / mm["k"])
        ET.SubElement(mt, "Thickness", {"unit": "Meters"}).text = "%.4f" % mm["thickness"]
        ET.SubElement(mt, "Conductivity", {"unit": "WPerMeterK"}).text = "%.4f" % mm["k"]
        ET.SubElement(mt, "Density", {"unit": "KgPerCubicM"}).text = "%.1f" % mm["rho"]
        ET.SubElement(mt, "SpecificHeat", {"unit": "JPerKgK"}).text = "%.1f" % mm["cp"]
    hdr = ET.SubElement(root, "DocumentHistory")
    ET.SubElement(hdr, "CreatedBy", {"programId": "formcad", "date": "2026-01-01T00:00:00", "personId": "formcad-user"})
    prog = ET.SubElement(hdr, "ProgramInfo", {"id": "formcad"})
    ET.SubElement(prog, "ProductName").text = "FormCAD"
    ET.SubElement(hdr, "PersonInfo", {"id": "formcad-user"})
    ET.indent(root)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def summary(tm: dict) -> dict:
    out = {}
    for s in tm["surfaces"]:
        out.setdefault(s["type"], 0.0)
        out[s["type"]] += poly_area(s["poly"]) / 1e6
    glaz = sum(o["width"] * o["height"] for s in tm["surfaces"] for o in s["openings"]) / 1e6
    return {"zones": len(tm["zones"]), "floor_area_m2": round(sum(z["area"] for z in tm["zones"]) / 1e6, 2), "surface_area_m2": {k: round(v, 2) for k, v in out.items()}, "openings_m2": round(glaz, 2)}
