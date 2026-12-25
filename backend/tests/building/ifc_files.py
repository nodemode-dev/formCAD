"""IFC files written line by line, so that no part of FormCAD or its worker makes the file it is checked with."""

import hashlib
import json
import subprocess

CODE = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"
UNITS = {"mm": 1.0, "m": 0.001, "ft": 1.0 / 304.8}


def guid(name: str) -> str:
    n = int.from_bytes(hashlib.md5(name.encode()).digest(), "big")
    return "".join(CODE[(n >> (6 * k)) & 63] for k in range(21, -1, -1))


def num(v) -> str:
    s = repr(round(float(v), 9))
    return s if "e" not in s else ("%.9f" % v)


def write(path, items, schema="IFC4", unit="mm", origin=(0, 0, 0), storeys=(("Ground", 0),), joined=(), parts=(), turn=(1, 0)):
    """Boxes and cylinders in millimetres. An item is a dict: cls, name, at, size (or d and size[2]), storey, x (its
    direction), guid, psets {set: {name: value}}, tag. The origin moves the whole site; the unit is the file's own."""
    k = UNITS[unit]
    old = schema == "IFC2X3"
    lines = []

    def add(text) -> str:
        lines.append(text)
        return "#%d" % len(lines)

    point = lambda *c: add("IFCCARTESIANPOINT((%s))" % ",".join(num(x) for x in c))
    way = lambda *c: add("IFCDIRECTION((%s))" % ",".join(num(x) for x in c))
    seat = lambda at, x=(1, 0, 0): add("IFCAXIS2PLACEMENT3D(%s,%s,%s)" % (point(*(v * k for v in at)), way(0, 0, 1), way(*x)))
    place = lambda up, at, x=(1, 0, 0): add("IFCLOCALPLACEMENT(%s,%s)" % (up, seat(at, x)))
    person, firm = add("IFCPERSON($,'Doe',$,$,$,$,$,$)"), add("IFCORGANIZATION($,'Office',$,$,$)")
    who = add("IFCPERSONANDORGANIZATION(%s,%s,$)" % (person, firm))
    app = add("IFCAPPLICATION(%s,'1','Other program','other')" % firm)
    own = add("IFCOWNERHISTORY(%s,%s,$,.ADDED.,$,$,$,1700000000)" % (who, app))
    if unit == "ft":
        metre = add("IFCSIUNIT(*,.LENGTHUNIT.,$,.METRE.)")
        length = add("IFCCONVERSIONBASEDUNIT(%s,.LENGTHUNIT.,'FOOT',%s)" % (add("IFCDIMENSIONALEXPONENTS(1,0,0,0,0,0,0)"), add("IFCMEASUREWITHUNIT(IFCLENGTHMEASURE(0.3048),%s)" % metre)))
    else:
        length = add("IFCSIUNIT(*,.LENGTHUNIT.,%s,.METRE.)" % (".MILLI." if unit == "mm" else "$"))
    units = add("IFCUNITASSIGNMENT((%s))" % length)
    ctx = add("IFCGEOMETRICREPRESENTATIONCONTEXT($,'Model',3,1.E-05,%s,$)" % seat((0, 0, 0)))
    head = lambda name, label=None: "'%s',%s,%s,$" % (guid(name), own, "'%s'" % label if label else "$")
    project = add("IFCPROJECT(%s,$,$,$,(%s),%s)" % (head("project", "Project"), ctx, units))
    site_at = place("$", origin, (*turn, 0))
    site = add("IFCSITE(%s,$,%s,$,$,.ELEMENT.,$,$,$,$,$)" % (head("site", "Site"), site_at))
    house_at = place(site_at, (0, 0, 0))
    house = add("IFCBUILDING(%s,$,%s,$,$,.ELEMENT.,$,$,$)" % (head("building", "Building"), house_at))
    floors = {n: (add("IFCBUILDINGSTOREY(%s,$,%s,$,$,.ELEMENT.,%s)" % (head("storey " + n, n), place(house_at, (0, 0, z)), num(z * k))), place(house_at, (0, 0, z)), z) for n, z in storeys}
    for up, kids in ((project, [site]), (site, [house]), (house, [f[0] for f in floors.values()])):
        add("IFCRELAGGREGATES(%s,%s,(%s))" % (head("holds" + up), up, ",".join(kids)))
    made, on = {}, {}
    loose = {p for _w, kids in parts for p in kids}
    for it in items:
        w, d, h = it["size"]
        if it.get("round"):
            profile = add("IFCCIRCLEPROFILEDEF(.AREA.,$,$,%s)" % num(w * k / 2))
        else:
            profile = add("IFCRECTANGLEPROFILEDEF(.AREA.,$,%s,%s,%s)" % (add("IFCAXIS2PLACEMENT2D(%s,$)" % point(w * k / 2, d * k / 2)), num(w * k), num(d * k)))
        solid = add("IFCEXTRUDEDAREASOLID(%s,%s,%s,%s)" % (profile, seat((0, 0, 0)), way(0, 0, 1), num(h * k)))
        shape = add("IFCPRODUCTDEFINITIONSHAPE($,$,(%s))" % add("IFCSHAPEREPRESENTATION(%s,'Body','SweptSolid',(%s))" % (ctx, solid)))
        floor = it.get("storey") or storeys[0][0]
        cls = it["cls"].upper()
        more = {"IFCDOOR": ",%s,%s" % (num(h * k), num(w * k)), "IFCWINDOW": ",%s,%s" % (num(h * k), num(w * k))}.get(cls, "")
        if cls in ("IFCSLAB", "IFCFOOTING", "IFCBUILDINGELEMENTPROXY") or (not old and cls != "IFCFLOWSEGMENT"):
            more += ",$"
        if not old and cls in ("IFCDOOR", "IFCWINDOW"):
            more += ",$,$"
        if schema == "IFC4X3_ADD2" and cls in ("IFCFLOWSEGMENT",):
            more = ""
        name = it["name"]
        e = add("%s(%s,$,%s,%s,%s%s)" % (cls, head(it.get("guid") or name, name), place(floors[floor][1], it["at"], it.get("x") or (1, 0, 0)), shape, "'%s'" % it["tag"] if it.get("tag") else "$", more))
        made[name] = e
        if name not in loose:
            on.setdefault(floor, []).append(e)
        for pset, values in (it.get("psets") or {}).items():
            rows = []
            for key, v in values.items():
                rows.append(add("IFCPROPERTYSINGLEVALUE('%s',$,%s,$)" % (key, "IFCBOOLEAN(.%s.)" % ("T" if v else "F") if isinstance(v, bool) else "IFCREAL(%s)" % num(v) if isinstance(v, float) else "IFCLABEL('%s')" % v)))
            add("IFCRELDEFINESBYPROPERTIES(%s,(%s),%s)" % (head("gives" + pset + name), e, add("IFCPROPERTYSET(%s,(%s))" % (head(pset + name, pset), ",".join(rows)))))
    for floor, kids in on.items():
        add("IFCRELCONTAINEDINSPATIALSTRUCTURE(%s,(%s),%s)" % (head("on" + floor), ",".join(kids), floors[floor][0]))
    for a, b in joined:
        add("IFCRELCONNECTSPATHELEMENTS(%s,$,%s,%s,(),(),.ATEND.,.ATSTART.)" % (head("joins" + a + b), made[a], made[b]))
    for whole, kids in parts:
        add("IFCRELAGGREGATES(%s,%s,(%s))" % (head("parts" + whole), made[whole], ",".join(made[p] for p in kids)))
    body = "\n".join("#%d=%s;" % (i + 1, x) for i, x in enumerate(lines))
    path.write_text("ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION(('ViewDefinition [CoordinationView]'),'2;1');\nFILE_NAME('%s','2026-01-01T00:00:00',(''),(''),'','','');\nFILE_SCHEMA(('%s'));\nENDSEC;\nDATA;\n%s\nENDSEC;\nEND-ISO-10303-21;\n" % (path.name, schema, body))
    return path


READER = """
import json, sys
import ifcopenshell, ifcopenshell.geom, ifcopenshell.validate, ifcopenshell.util.element as ue
f = ifcopenshell.open(sys.argv[1])
s = ifcopenshell.geom.settings(); s.set("use-world-coords", True)
out = {"schema": f.schema_identifier if hasattr(f, "schema_identifier") else f.schema, "elements": {}}
log = ifcopenshell.validate.json_logger(); ifcopenshell.validate.validate(f, log)
out["faults"] = [str(x.get("message") if isinstance(x, dict) else x)[:300] for x in log.statements]
for e in f.by_type("IfcElement"):
    row = {"guid": e.GlobalId, "class": e.is_a(), "psets": ue.get_psets(e), "owned": e.OwnerHistory is not None}
    if e.Representation:
        v = ifcopenshell.geom.create_shape(s, e).geometry.verts
        row["box"] = [[round(fn(v[k::3]) * 1000, 3) for k in range(3)] for fn in (min, max)]
    out["elements"][e.Name] = row
print("@@" + json.dumps(out, default=str))
"""


def read(service, path) -> dict | None:
    """The file as IfcOpenShell alone reads it, in its own process; None when the worker is a finished program."""
    command = service.resolve()[0]
    if len(command) < 2:
        return None
    got = subprocess.run([command[0], "-c", READER, str(path)], capture_output=True, text=True, timeout=120)
    assert got.returncode == 0, got.stderr[-800:]
    return json.loads(got.stdout.split("@@", 1)[1])
