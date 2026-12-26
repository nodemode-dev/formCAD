"""What an exported building needs beyond the bodies the BIM worker writes: quantities, ids of other programs, curtain wall parts, room boundaries and the fields IFC2X3 insists on.
It works on the finished file, so that every BIM worker gives the same result."""
import re

from app.bim.store import lasting_guid
from app.building.spf import REF, Spf, num, text

STAIR = {"straight": "STRAIGHT_RUN_STAIR", "l": "QUARTER_TURN_STAIR", "u": "HALF_TURN_STAIR", "spiral": "SPIRAL_STAIR", "winder": "QUARTER_WINDING_STAIR", "uwinder": "HALF_WINDING_STAIR"}
ROOF = {"flat": "FLAT_ROOF", "single": "SHED_ROOF", "hip": "HIP_ROOF", "gable": "GABLE_ROOF"}
# Values behind the first eight, in IFC2X3 and later.
KEPT = {"IfcStairFlight": (4, 5), "IfcRampFlight": (0, 1), "IfcBuildingElementPart": (0, 1), "IfcDiscreteAccessory": (0, 1), "IfcFlowSegment": (0, 0), "IfcFlowFitting": (0, 0), "IfcFlowTerminal": (0, 0),
        "IfcFlowController": (0, 0), "IfcFlowMovingDevice": (0, 0), "IfcFlowStorageDevice": (0, 0), "IfcFlowTreatmentDevice": (0, 0), "IfcEnergyConversionDevice": (0, 0), "IfcDistributionElement": (0, 0)}
MEASURE = (("Area", "AREA"), ("Volume", "VOLUME"), ("Weight", "WEIGHT"), ("Count", "COUNT"))
PROFILES = ("IFCRECTANGLEPROFILEDEF", "IFCCIRCLEPROFILEDEF", "IFCISHAPEPROFILEDEF")


def _quantity(f: Spf, name: str, v: float) -> str:
    kind = next((k for end, k in MEASURE if name.endswith(end)), "LENGTH")
    return f.add("IFCQUANTITY" + kind, text(name), "$", "$", str(int(v)) if kind == "COUNT" else num(v), *([] if f.old else ["$"]))


class _File(Spf):
    def __init__(self, raw: str, key: str) -> None:
        super().__init__(raw)
        self.old = "'IFC2X3'" in self.head
        self.key = key
        self.owner = next(("#%d" % i for i in self.every("IFCOWNERHISTORY")), "$")

    def of(self, eid: str) -> int | None:
        return self.roots.get(lasting_guid(self.key, eid))

    def root(self, kind: str, what: str, name="$", note="$", *args) -> str:
        return self.add(kind, "'%s'" % lasting_guid(self.key, what), self.owner, name, note, *args)

    def point(self, *c) -> str:
        return self.add("IFCCARTESIANPOINT", "(%s)" % ",".join(num(x) for x in c))

    def way(self, *c) -> str:
        return self.add("IFCDIRECTION", "(%s)" % ",".join(num(x) for x in c))


def _units(f: _File) -> None:
    given = "".join(f.rows[i] for i in f.every("IFCSIUNIT", "IFCCONVERSIONBASEDUNIT"))
    more = [f.add("IFCSIUNIT", "*", ".%s." % u, *v) for u, v in (("MASSUNIT", (".KILO.", ".GRAM.")), ("PLANEANGLEUNIT", ("$", ".RADIAN."))) if ".%s." % u not in given]
    for i in f.every("IFCUNITASSIGNMENT")[:1]:
        f.set(i, "IFCUNITASSIGNMENT", ["(%s)" % ",".join([*f.args(i)[0][1:-1].split(","), *more])])


def _fields(f: _File, elements: list) -> None:
    for e in elements:
        i = f.of(e["id"])
        if i is None:
            continue
        kind, a = f.kind(i), f.args(i)
        form = {"IFCSTAIR": STAIR, "IFCROOF": ROOF}.get(kind, {}).get(e.get("form"))
        if kind == "IFCSPACE":
            a[8:10] = ".ELEMENT.", ".INTERNAL."
        elif form and a[8] in ("$", ".NOTDEFINED."):
            a[8] = ".%s." % form
        elif kind in ("IFCSTAIR", "IFCROOF", "IFCFOOTING", "IFCRAMP") and a[8] == "$":
            a[8] = ".NOTDEFINED."
        elif kind == "IFCELEMENTASSEMBLY" and a[9] == "$":
            a[9] = ".NOTDEFINED."
        else:
            continue
        f.set(i, kind, a)
    if not f.old:
        return
    for i in f.every("IFCSURFACESTYLE"):
        a = f.args(i)
        if a[0] == "'Glass'" and a[2][2:-1].isdigit():
            n = int(a[2][2:-1])
            if f.kind(n) == "IFCSURFACESTYLESHADING":
                f.set(n, "IFCSURFACESTYLERENDERING", [f.args(n)[0], "0.6", "$", "$", "$", "$", "$", "$", ".NOTDEFINED."])
    for i in f.every("IFCCLASSIFICATION"):
        a = f.args(i)
        year = re.search(r"\b(?:19|20)\d\d\b", a[3])
        a[0] = a[3] if a[0] == "$" else a[0]
        a[1] = ("'%s'" % year.group() if year else "'Not stated'") if a[1] == "$" else a[1]
        f.set(i, "IFCCLASSIFICATION", a)
    for i in f.every("IFCRELASSOCIATESCLASSIFICATION"):
        if f.kind(int(f.args(i)[5][1:])) == "IFCCLASSIFICATION":
            del f.rows[i]
            f.roots = {g: r for g, r in f.roots.items() if r != i}
    for i in f.every("IFCSWEPTDISKSOLID"):
        a = f.args(i)
        line = int(a[0][1:])
        if a[3] == "$" and f.kind(line) == "IFCPOLYLINE":
            a[3:5] = "0.", num(f.args(line)[0].count("#") - 1)
            f.set(i, "IFCSWEPTDISKSOLID", a)
    seat = ""
    for i in f.every(*PROFILES):
        a = f.args(i)
        if a[2] == "$":
            seat = seat or f.add("IFCAXIS2PLACEMENT2D", f.point(0, 0), "$")
            a[2] = seat
            f.set(i, f.kind(i), a)
    for i in f.roots.values():
        a = f.args(i)
        if a[1] == "$":
            a[1] = f.owner
            f.set(i, f.kind(i), a)


def _named(p: dict, old: bool) -> tuple:
    """The section of a column as IFC names it, with the values behind its position."""
    w, d, more = num(p["w"]), num(p["d"]), ["$"] if old else []
    k, t = p["kind"], p.get("t")
    if k == "circle":
        return ("IFCCIRCLEHOLLOWPROFILEDEF", [num(p["w"] / 2.0), num(t)]) if t else ("IFCCIRCLEPROFILEDEF", [num(p["w"] / 2.0)])
    if k == "rect":
        return ("IFCRECTANGLEHOLLOWPROFILEDEF", [w, d, num(t), "$", "$"]) if t else ("IFCRECTANGLEPROFILEDEF", [w, d])
    if k == "angle":
        return "IFCLSHAPEPROFILEDEF", [d, w, num(t), "$", "$", "$", *more, *more]
    thick = [num(p["tw"]), num(p["tf"])]
    if k == "i":
        return "IFCISHAPEPROFILEDEF", [w, d, *thick, "$", *([] if old else ["$", "$"])]
    if k == "channel":
        return "IFCUSHAPEPROFILEDEF", [d, w, *thick, "$", "$", "$", *more]
    return "IFCTSHAPEPROFILEDEF", [d, w, *thick, "$", "$", "$", "$", "$", *more]


def _sections(f: _File, elements: list) -> None:
    """A worker knows round, square and I sections only; every column gets the section it has."""
    seat, done = "", {}
    for e in elements:
        g = e.get("geometry") or {}
        i = f.of(e["id"]) if g.get("type") == "profile" else None
        if i is None:
            continue
        solid = next(n for n in _under(f, i) if f.kind(n) == "IFCEXTRUDEDAREASOLID")
        kind, values = _named(g["profile"], f.old)
        name = text(g["profile"]["name"]) if g["profile"].get("name") else "$"
        seat = seat or f.add("IFCAXIS2PLACEMENT2D", f.point(0, 0), "$")
        key = (kind, name, *values)
        n = int(f.args(solid)[0][1:])
        if key not in done:
            f.set(n, kind, [".AREA.", name, seat, *values])
            done[key] = "#%d" % n
        elif done[key] != "#%d" % n:
            f.set(solid, "IFCEXTRUDEDAREASOLID", [done[key], *f.args(solid)[1:]])
            del f.rows[n]


def _under(f: _File, i: int) -> list:
    """The bodies of an element."""
    shape = f.args(i)[6]
    out = []
    for r in REF.findall(f.args(int(shape[1:]))[2]) if shape.startswith("#") else ():
        out += [int(b) for b in REF.findall(f.args(int(r))[3])]
    return out


def _classes(f: _File, elements: list) -> None:
    """An element of another program that the worker only writes as a proxy gets its own class back."""
    for e in elements:
        i = f.of(e["id"]) if e.get("as") in KEPT else None
        if i is None or f.kind(i) != "IFCBUILDINGELEMENTPROXY":
            continue
        first, later = KEPT[e["as"]]
        f.set(i, e["as"].upper(), [*f.args(i)[:8], *["$"] * (first if f.old else later)])


def _curtains(f: _File, elements: list) -> None:
    gone = []
    for e in elements:
        i = f.of(e["id"]) if e.get("parts") else None
        kids = [k for k in (f.of(p) for p in e.get("parts") or []) if k is not None]
        if i is None or not kids:
            continue
        a = f.args(i)
        if a[6].startswith("#"):
            gone.append(int(a[6][1:]))
            a[6] = "$"
            f.set(i, f.kind(i), a)
        f.root("IFCRELAGGREGATES", "parts:" + e["id"], "$", "$", "#%d" % i, "(%s)" % ",".join("#%d" % k for k in kids))
    if gone:
        f.drop(gone)


def _quantities(f: _File, elements: list) -> None:
    for e in elements:
        i = f.of(e["id"])
        for name, values in (e.get("quantities") or {}).items():
            if i is None or not values:
                continue
            got = f.root("IFCELEMENTQUANTITY", "%s:%s" % (name, e["id"]), text(name), "$", "$", "(%s)" % ",".join(_quantity(f, k, v) for k, v in values.items()))
            f.root("IFCRELDEFINESBYPROPERTIES", "rel:%s:%s" % (name, e["id"]), "$", "$", "(#%d)" % i, got)


def _surface(f: _File, face: dict, dz: float, axes: dict) -> str:
    def way(*c) -> str:
        if c not in axes:
            axes[c] = f.way(*c)
        return axes[c]

    if "line" in face:
        line = f.add("IFCPOLYLINE", "(%s)" % ",".join(f.point(*p) for p in face["line"]))
        seat = f.add("IFCAXIS2PLACEMENT3D", f.point(0, 0, face["z"] - dz), way(0, 0, 1), way(1, 0, 0))
        got = f.add("IFCSURFACEOFLINEAREXTRUSION", f.add("IFCARBITRARYOPENPROFILEDEF", ".CURVE.", "$", line), seat, way(0, 0, 1), num(face["height"]))
    else:
        s = 1.0 if face["up"] else -1.0
        plane = f.add("IFCPLANE", f.add("IFCAXIS2PLACEMENT3D", f.point(0, 0, face["z"] - dz), way(0, 0, s), way(1, 0, 0)))
        rings = []
        for r in face["rings"]:
            pts = [f.point(x, y * s) for x, y in r]
            rings.append(f.add("IFCPOLYLINE", "(%s)" % ",".join([*pts, pts[0]])))
        got = f.add("IFCCURVEBOUNDEDPLANE", plane, rings[0], "(%s)" % ",".join(rings[1:]))
    return f.add("IFCCONNECTIONSURFACEGEOMETRY", got, "$")


def _boundaries(f: _File, given: dict) -> int:
    kind = "IFCRELSPACEBOUNDARY" if f.old else "IFCRELSPACEBOUNDARY1STLEVEL"
    made: dict = {}
    axes: dict = {}

    def put(space: int, element: str, key: str, face: dict, how: tuple, parent: str = "$") -> str:
        dz = given["base"].get(space, 0.0)
        return f.root(kind, "bound:" + key, "'1stLevel'", "$", "#%d" % space, element, _surface(f, face, dz, axes), *how, *([] if f.old else [parent]))

    given["base"] = {f.of(k): z for k, z in given["base"].items()}
    for r in given["rows"]:
        s, e = f.of(r["space"]), f.of(r["element"])
        if s is None or e is None:
            continue
        made[r["key"]] = put(s, "#%d" % e, r["key"], r["face"], (".PHYSICAL.", ".EXTERNAL." if r["outside"] else ".INTERNAL."), made.get(r.get("parent") or "", "$"))
    world = ""
    for r in given["shared"]:
        a, b = (f.of(s) for s in r["spaces"])
        if a is None or b is None:
            continue
        world = world or f.add("IFCLOCALPLACEMENT", "$", f.add("IFCAXIS2PLACEMENT3D", f.point(0, 0, 0), "$", "$"))
        e = f.root("IFCVIRTUALELEMENT", "open:" + r["key"], "'Open side'", "$", "$", world, "$", "$", *(["$"] if f.newest else []))
        for s, end in ((a, "a"), (b, "b")):
            made["%s %s" % (r["key"], end)] = put(s, e, "%s %s" % (r["key"], end), r["face"], (".VIRTUAL.", ".INTERNAL."))
        st = f.of("storey:" + r["storey"])
        if st is not None:
            f.root("IFCRELCONTAINEDINSPATIALSTRUCTURE", "in:" + r["key"], "$", "$", "(%s)" % e, "#%d" % st)
    return len(made)


def complete(raw: str, params: dict) -> tuple:
    f = _File(raw, params["project"]["key"])
    f.newest = "'IFC4X3" in f.head
    elements = params["elements"]
    if params.get("title"):
        f.head = f.head.replace("FILE_NAME('/dev/null'", "FILE_NAME(" + text(params["title"]), 1)
    _units(f)
    _sections(f, elements)
    _classes(f, elements)
    _curtains(f, elements)
    _quantities(f, elements)
    bounds = _boundaries(f, params["bounds"]) if params.get("bounds") else 0
    _fields(f, elements)
    for e in elements:
        i = f.of(e["id"]) if e.get("guid") else None
        if i is not None and e["guid"] not in f.roots:
            f.rows[i] = f.rows[i].replace(lasting_guid(f.key, e["id"]), e["guid"], 1)
    return f.write(), bounds
