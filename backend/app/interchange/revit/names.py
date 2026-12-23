"""Names and units. A Revit file names the parameters that people made; its built-in ones are only numbers. The labels here
stand in the published reference of those numbers, and those that also head a column of a schedule in a file agree with it.
A parameter without a name here is left out, never guessed."""

LENGTH, ANGLE, NUMBER, AREA, VOLUME, YES, TEXT, LINK, MONEY = "length", "angle", "number", "area", "volume", "yes", "text", "link", "currency"

BUILTIN = {
    -1001105: ("Unconnected Height", LENGTH), -1001108: ("Base Offset", LENGTH), -1001109: ("Top Offset", LENGTH),
    -1001203: ("Mark", TEXT), -1001205: ("Cost", MONEY), -1001206: ("Fire Rating", TEXT), -1001210: ("Frame Material", TEXT), -1001211: ("Operation", TEXT),
    -1001300: ("Height", LENGTH), -1001301: ("Width", LENGTH), -1001302: ("Thickness", LENGTH), -1001303: ("Inset", LENGTH),
    -1001320: ("Default Elevation", LENGTH), -1001375: ("Length", LENGTH), -1001405: ("Type Mark", TEXT),
    -1001701: ("Base Offset From Level", LENGTH), -1001703: ("Cutoff Offset", LENGTH),
    -1001951: ("Height Offset From Level", LENGTH), -1001954: ("Structural", YES), -1001955: ("Span Direction", ANGLE),
    -1002062: ("Level", LINK), -1002063: ("Base Level", LINK), -1002064: ("Top Level", LINK), -1002065: ("Base Offset", LENGTH), -1002066: ("Top Offset", LENGTH),
    -1002300: ("Height Offset From Level", LENGTH), -1002500: ("Assembly Code", TEXT), -1002501: ("Assembly Description", TEXT),
    -1005500: ("Structural Material", LINK), -1005502: ("Section Width", LENGTH), -1005503: ("Section Height", LENGTH), -1005504: ("Section Diameter", LENGTH),
    -1005507: ("Section Area", AREA),
    -1006900: ("Name", TEXT), -1006901: ("Number", TEXT), -1006902: ("Area", AREA), -1006903: ("Floor Finish", TEXT), -1006904: ("Wall Finish", TEXT),
    -1006905: ("Ceiling Finish", TEXT), -1006906: ("Base Finish", TEXT), -1006907: ("Department", TEXT), -1006921: ("Volume", VOLUME),
    -1007112: ("Structural", YES), -1007202: ("Maximum Riser Height", LENGTH), -1007203: ("Minimum Tread Depth", LENGTH), -1007204: ("Width", LENGTH),
    -1007209: ("Stringer Height", LENGTH), -1007210: ("Stringer Thickness", LENGTH), -1007211: ("Tread Thickness", LENGTH),
    -1007218: ("Base Offset", LENGTH), -1007219: ("Top Offset", LENGTH),
    -1007300: ("Width on side 1", LENGTH), -1007301: ("Width on side 2", LENGTH), -1007304: ("Thickness", LENGTH),
    -1008602: ("Railing Height", LENGTH), -1008609: ("Baluster Separation", LENGTH), -1008611: ("Baluster Width", LENGTH), -1008612: ("Baluster Length", LENGTH),
    -1008621: ("Base Offset", LENGTH), -1008622: ("Baluster Height", LENGTH), -1008623: ("Top Cut Angle", ANGLE), -1008624: ("Bottom Cut Angle", ANGLE),
    -1008625: ("Slope Angle", ANGLE), -1008633: ("Post", YES),
    -1010103: ("Description", TEXT), -1010104: ("URL", TEXT), -1010105: ("Type Comments", TEXT), -1010106: ("Comments", TEXT), -1010108: ("Manufacturer", TEXT),
    -1010109: ("Model", TEXT), -1010501: ("Lamp", TEXT), -1012102: ("Phase", LINK), -1012103: ("Phase Filter", LINK), -1012201: ("Scope Box", LINK),
    -1012502: ("Height Offset From Level", LENGTH), -1012805: ("Area", AREA), -1012806: ("Volume", VOLUME), -1114174: ("Number of People", NUMBER),
    -1114211: ("Offset Width", LENGTH), -1114212: ("Offset Height", LENGTH), -1114213: ("Takeoff Length", LENGTH), -1114214: ("Takeoff Length Projection", LENGTH),
    -1114215: ("Takeoff Fixed Length", LENGTH), -1140078: ("Panel Name", TEXT), -1140422: ("Keynote", TEXT),
}
FOOT = 304.8
MM, M2, M3 = ("mm", FOOT, 4), ("m2", 0.3048 ** 2, 6), ("m3", 0.3048 ** 3, 6)
PLAIN = ("", 1.0, 6)
UNITS = {
    "length": MM, "ductSize": MM, "cableTraySize": MM, "pipeSize": MM, "conduitSize": MM, "reinforcementLength": MM, "sectionDimension": MM, "sectionProperty": MM,
    "barDiameter": MM, "reinforcementCover": MM, "reinforcementSpacing": MM, "pipeInsulationThickness": MM, "ductInsulationThickness": MM, "displacement": MM,
    "area": M2, "crossSection": M2, "sectionArea": M2, "volume": M3, "angle": ("deg", 57.29577951308232, 4), "slope": PLAIN, "number": PLAIN, "currency": PLAIN, "demandFactor": PLAIN,
    "potential": ("V", 0.3048 ** 2, 3), "current": ("A", 1.0, 4), "apparentPower": ("VA", 0.3048 ** 2, 3), "power": ("W", 0.3048 ** 2, 3), "wattage": ("W", 0.3048 ** 2, 3),
    "flow": ("L/s", 28.316846592, 4), "airFlow": ("L/s", 28.316846592, 4), "pressure": ("Pa", 1.0 / 0.3048, 3), "force": ("N", 0.3048, 3), "moment": ("N m", 0.3048 ** 2, 3),
}
CATEGORIES = {
    -2000011: "Walls", -2000014: "Windows", -2000023: "Doors", -2000032: "Floors", -2000035: "Roofs", -2000038: "Ceilings", -2000080: "Furniture",
    -2000100: "Columns", -2000120: "Stairs", -2000126: "Railings", -2000151: "Generic models", -2000160: "Rooms", -2000170: "Curtain panels", -2000171: "Curtain wall mullions",
    -2000180: "Ramps", -2000220: "Grids", -2000240: "Levels", -2001000: "Casework", -2001040: "Electrical equipment", -2001060: "Electrical fixtures", -2001100: "Furniture systems",
    -2001120: "Lighting fixtures", -2001140: "Mechanical equipment", -2001160: "Plumbing fixtures", -2001180: "Parking", -2001220: "Roads", -2001260: "Site",
    -2001300: "Structural foundations", -2001320: "Structural framing", -2001330: "Structural columns", -2001340: "Topography", -2001350: "Specialty equipment",
    -2001354: "Structural stiffeners", -2001360: "Planting", -2001370: "Entourage", -2008000: "Ducts", -2008010: "Duct fittings", -2008013: "Air terminals", -2008016: "Duct accessories",
    -2008044: "Pipes", -2008049: "Pipe fittings", -2008055: "Pipe accessories", -2008087: "Lighting devices", -2008099: "Sprinklers", -2008126: "Cable tray fittings", -2008128: "Conduit fittings",
    -2008130: "Cable trays", -2008132: "Conduits", -2009000: "Rebar",
    -2001321: "Structural framing", -2001322: "Structural framing", -2001324: "Structural framing", -2001392: "Floors", -2000999: "Walls",
}
DRAWN_ONLY = {-2000150, -2000280, -2000515, -2002000, -2005100, -2005110, -2006040, -2009020}
KINDS = {"SWall": "Walls", "Floor": "Floors", "Roof": "Roofs", "ProfileRoof": "Roofs", "FaceRoof": "Roofs", "Ceiling": "Ceilings", "BaseRailing": "Railings", "SiteSurface": "Topography",
         "BuildingPad": "Site", "Property": "Site", "StairsElement": "Stairs", "MultistoryStairs": "Stairs", "Stairs": "Stairs", "WallSweep": "Walls", "RbsDuctCurve": "Ducts", "RbsFlexDuctCurve": "Ducts",
         "RbsPipeCurve": "Pipes", "RbsFlexPipeCurve": "Pipes", "RbsConduitCurve": "Conduits", "CableTray": "Cable trays", "Rebar": "Rebar", "RebarSystem": "Rebar", "ContFooting": "Structural foundations"}
IFC = {
    "Walls": "IfcWall", "Windows": "IfcWindow", "Doors": "IfcDoor", "Floors": "IfcSlab", "Roofs": "IfcRoof", "Ceilings": "IfcCovering", "Furniture": "IfcFurniture", "Furniture systems": "IfcFurniture",
    "Casework": "IfcFurniture", "Columns": "IfcColumn", "Structural columns": "IfcColumn", "Structural framing": "IfcBeam", "Stairs": "IfcStair", "Railings": "IfcRailing", "Ramps": "IfcRamp",
    "Structural foundations": "IfcFooting", "Curtain panels": "IfcPlate", "Curtain wall mullions": "IfcMember", "Rebar": "IfcReinforcingBar", "Structural stiffeners": "IfcPlate",
    "Plumbing fixtures": "IfcSanitaryTerminal",
}
LAYERS = {1: "structure", 2: "substrate", 3: "insulation", 4: "finish", 5: "finish", 100: "membrane", 200: "structure"}


def unit_of(spec: str):
    """The unit of a kind of number: its sign, the factor from what is stored, and the digits worth keeping."""
    return UNITS.get(str(spec or "").rsplit(":", 1)[-1].split("-")[0])


def with_unit(name: str, unit: str) -> str:
    return "%s (%s)" % (name, unit) if unit else name
