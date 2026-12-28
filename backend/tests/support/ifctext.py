"""Writes small IFC files as plain text, so that a test needs no IFC program to make its input."""

from pathlib import Path


class Ref(int):
    pass


def _word(v) -> str:
    if isinstance(v, Ref):
        return "#%d" % v
    if v is None:
        return "$"
    if v is True or v is False:
        return ".T." if v else ".F."
    if isinstance(v, (list, tuple)):
        return "(%s)" % ",".join(_word(x) for x in v)
    if isinstance(v, str):
        return v if v[:1] in ".*" or v.startswith("IFC") and v.endswith(")") else "'%s'" % v
    return repr(float(v)) if isinstance(v, float) else str(v)


class Ifc:
    def __init__(self, schema: str = "IFC4", unit: str = ".MILLI.") -> None:
        self.schema, self.lines, self.count = schema, [], 0
        self.owner = None
        if schema == "IFC2X3":
            person, firm = self.add("IfcPerson", None, "x", None, None, None, None, None, None), self.add("IfcOrganization", None, "x", None, None, None)
            who = self.add("IfcPersonAndOrganization", person, firm, None)
            self.owner = self.add("IfcOwnerHistory", who, self.add("IfcApplication", firm, "1", "t", "t"), None, ".ADDED.", None, None, None, 1)
        world = self.add("IfcGeometricRepresentationContext", None, "Model", 3, 1e-5, self.axes(), None)
        self.context = world
        self.body = self.add("IfcGeometricRepresentationSubContext", "Body", "Model", "*", "*", "*", "*", world, None, ".MODEL_VIEW.", None)
        units = self.add("IfcUnitAssignment", (self.add("IfcSIUnit", "*", ".LENGTHUNIT.", unit, ".METRE."), self.add("IfcSIUnit", "*", ".PLANEANGLEUNIT.", None, ".RADIAN.")))
        project = self.root("IfcProject", "P", None, None, None, None, (world,), units)
        self.ground = self.at()
        site = self.root("IfcSite", "S", None, None, self.ground, None, None, ".ELEMENT.", None, None, None, None, None)
        house = self.root("IfcBuilding", "B", None, None, self.ground, None, None, ".ELEMENT.", None, None, None)
        self.storey = self.root("IfcBuildingStorey", "L", None, None, self.ground, None, None, ".ELEMENT.", 0.0)
        for a, b in ((project, site), (site, house), (house, self.storey)):
            self.root("IfcRelAggregates", None, None, a, (b,))
        self.held: list = []

    def add(self, kind: str, *values) -> Ref:
        self.count += 1
        self.lines.append("#%d=%s(%s);" % (self.count, kind.upper(), ",".join(_word(v) for v in values)))
        return Ref(self.count)

    def root(self, kind: str, name, *values) -> Ref:
        return self.add(kind, "%022d" % (self.count + 1), self.owner, name, *values)

    def point(self, *c) -> Ref:
        return self.add("IfcCartesianPoint", tuple(float(x) for x in c))

    def way(self, *c) -> Ref:
        return self.add("IfcDirection", tuple(float(x) for x in c))

    def axes(self, p=(0, 0, 0), z=None, x=None) -> Ref:
        return self.add("IfcAxis2Placement3D", self.point(*p), self.way(*z) if z else None, self.way(*x) if x else None)

    def flat(self, x=0, y=0) -> Ref:
        return self.add("IfcAxis2Placement2D", self.point(x, y), None)

    def at(self, p=(0, 0, 0), under=None, z=None, x=None) -> Ref:
        return self.add("IfcLocalPlacement", under, self.axes(p, z, x))

    def rectangle(self, w, d, x=0, y=0) -> Ref:
        return self.add("IfcRectangleProfileDef", ".AREA.", None, self.flat(x, y), float(w), float(d))

    def outline(self, *points) -> Ref:
        return self.add("IfcArbitraryClosedProfileDef", ".AREA.", None, self.add("IfcPolyline", tuple(self.point(*p) for p in (*points, points[0]))))

    def push(self, profile, depth, where=None, way=(0, 0, 1)) -> Ref:
        return self.add("IfcExtrudedAreaSolid", profile, where or self.axes(), self.way(*way), float(depth))

    def shape(self, *items, kind="SweptSolid") -> Ref:
        return self.add("IfcProductDefinitionShape", None, None, (self.add("IfcShapeRepresentation", self.body, "Body", kind, items),))

    def element(self, kind: str, name: str, items, where=None, extra=(None,)) -> Ref:
        e = self.root(kind, name, None, None, where or self.ground, self.shape(*items), None, *extra)
        self.held.append(e)
        return e

    def wall(self, name: str, items, where=None) -> Ref:
        return self.element("IfcWall", name, items, where, () if self.schema == "IFC2X3" else (None,))

    def opening(self, host, items, where) -> Ref:
        o = self.root("IfcOpeningElement", "O", None, None, where, self.shape(*items), None, *(() if self.schema == "IFC2X3" else (None,)))
        self.root("IfcRelVoidsElement", None, None, host, o)
        return o

    def look(self, r, g, b, clear=0.0) -> Ref:
        style = self.add("IfcSurfaceStyle", "s", ".BOTH.", (self.add("IfcSurfaceStyleRendering", self.add("IfcColourRgb", None, r, g, b), clear, None, None, None, None, None, None, ".FLAT."),))
        return self.add("IfcPresentationStyleAssignment", (style,)) if self.schema == "IFC2X3" else style

    def paint(self, item, look) -> Ref:
        self.add("IfcStyledItem", item, (look,), None)
        return item

    def material(self, name: str, look=None) -> Ref:
        m = self.add("IfcMaterial", name, *(() if self.schema == "IFC2X3" else (None, None)))
        if look:
            self.add("IfcMaterialDefinitionRepresentation", None, None, (self.add("IfcStyledRepresentation", self.context, "Style", "Material", (self.add("IfcStyledItem", None, (look,), None),)),), m)
        return m

    def made_of(self, material, *elements) -> None:
        self.root("IfcRelAssociatesMaterial", None, None, elements, material)

    def write(self, path) -> str:
        if self.held:
            self.root("IfcRelContainedInSpatialStructure", None, None, tuple(self.held), self.storey)
            self.held = []
        head = "ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION((''),'2;1');\nFILE_NAME('t','2026-01-01T00:00:00',(''),(''),'','','');\nFILE_SCHEMA(('%s'));\nENDSEC;\nDATA;\n" % self.schema
        Path(path).write_text(head + "\n".join(self.lines) + "\nENDSEC;\nEND-ISO-10303-21;\n")
        return str(path)
