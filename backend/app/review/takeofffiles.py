"""Quantities straight from a file: blocks, lengths and areas by layer of a DXF or DWG, and the quantity sets of an IFC model."""

import math
import os
import re
import zipfile

from app.review import store as S

EXT = (".dxf", ".dwg", ".ifc", ".ifczip")
MOST = 4000


def read(path: str) -> dict:
    ext = os.path.splitext(path)[1].lower()
    if ext not in EXT:
        raise S.ReviewError("Quantities are read from a DXF, DWG or IFC file.")
    if not os.path.isfile(path):
        raise S.ReviewError("The file was not found: %s" % os.path.basename(path))
    got = _model(path) if ext in (".ifc", ".ifczip") else _drawing(path)
    if not got["groups"]:
        raise S.ReviewError("The file holds nothing that can be measured.")
    return {**got, "file": os.path.basename(path)[:200], "groups": got["groups"][:MOST], "more": max(0, len(got["groups"]) - MOST)}


def _length(e) -> float | None:
    from app.doc import curvepath, measure

    k = e.kind
    if k == "line":
        return math.dist(e.start, e.end)
    if k == "lwpolyline":
        return measure.polygon_measure(e.vertices, bool(e.closed))[1]
    if k == "circle":
        return 2.0 * math.pi * e.radius
    if k in ("arc", "ellipse", "spline", "polyline3d"):
        try:
            c = curvepath.build(e)
        except (ValueError, ZeroDivisionError, OverflowError):
            return None
        return c.length if c is not None else None
    return None


def _area(e) -> float | None:
    from app.doc import measure

    if e.kind not in ("hatch", "circle", "ellipse", "lwpolyline", "spline", "polyline3d") or e.kind in ("lwpolyline", "polyline3d", "spline") and not getattr(e, "closed", False):
        return None
    try:
        return measure.entity_measure(e)[0]
    except measure.NoArea:
        return None


def _drawing(path: str) -> dict:
    from app.doc import count
    from app.param import units
    from app.review import pages

    d = pages._drawing(path).drawing
    k = units.mm_per_unit(d) / 1000.0
    out: dict = {}

    def put(what: str, name: str, unit: str, v: float, handle: int) -> None:
        g = out.setdefault((what, name), {"key": "%s|%s" % (what, name), "what": what, "name": name, "unit": unit, "values": {}, "ids": [], "storey": "", "n": 0})
        g["values"][unit] = g["values"].get(unit, 0.0) + v
        g["n"] += 1
        g["ids"].append("%X" % handle)

    skipped = unseen = 0
    for e in d.entities("model"):
        unseen += not d.layer_visible(e.layer)
        if e.kind == "insert":
            name = count.report_name(d, e.block)
            if count.shown(d, e.block) or name != e.block:
                put("block", name, "each", float(count.multiplicity(e)), e.handle)
            continue
        if e.kind != "hatch":
            v = _length(e)
            if v is None:
                skipped += e.kind not in ("text", "mtext", "dimension", "point", "attdef", "leader", "mleader")
            elif math.isfinite(v) and v > 0:
                put("length", e.layer, "m", v * k, e.handle)
        a = _area(e)
        if a and math.isfinite(a):
            put("hatch" if e.kind == "hatch" else "area", e.layer, "m2", a * k * k, e.handle)
    order = {"block": 0, "length": 1, "area": 2, "hatch": 3}
    said = {"block": "%s", "length": "%s, length", "area": "%s, closed outlines", "hatch": "%s, hatched"}
    groups = []
    for (what, name), g in sorted(out.items(), key=lambda x: (order[x[0][0]], x[0][1].casefold())):
        groups.append({**g, "name": (said[what] % name)[:120], "values": {**{u: round(v, 6) for u, v in g["values"].items()}, "each": g["values"].get("each", float(g["n"]))}})
    notes = []
    if not int(d.header.get("INSUNITS", 0) or 0):
        notes.append("The drawing does not say its unit; %s are taken." % ("millimetres" if units.mm_per_unit(d) == 1.0 else "inches"))
    if unseen:
        notes.append("%d objects lie on layers that are switched off or frozen; they are counted too." % unseen)
    if skipped:
        notes.append("%d objects of other kinds are not measured. Lines inside blocks count as blocks, not as lengths." % skipped)
    return {"kind": "drawing", "groups": groups, "notes": notes}


STEP = re.compile(r"#(\d+)\s*=\s*([A-Z0-9_]+)\s*\((.*)\)\s*;", re.S)
REF = re.compile(r"#(\d+)")
PREFIX = {"EXA": 1e18, "PETA": 1e15, "TERA": 1e12, "GIGA": 1e9, "MEGA": 1e6, "KILO": 1e3, "HECTO": 1e2, "DECA": 10.0, "DECI": 0.1, "CENTI": 0.01, "MILLI": 1e-3, "MICRO": 1e-6}
PLAIN = ("IFCQUANTITYLENGTH", "IFCQUANTITYAREA", "IFCQUANTITYVOLUME", "IFCQUANTITYWEIGHT")
WANT = {"IFCELEMENTQUANTITY", "IFCRELDEFINESBYPROPERTIES", "IFCRELDEFINESBYTYPE", "IFCRELCONTAINEDINSPATIALSTRUCTURE", "IFCRELAGGREGATES", "IFCUNITASSIGNMENT", "IFCSIUNIT", "IFCCONVERSIONBASEDUNIT", "IFCMEASUREWITHUNIT", "IFCDERIVEDUNIT", "IFCDERIVEDUNITELEMENT", *PLAIN}
SPACES = {"IFCPROJECT", "IFCSITE", "IFCBUILDING", "IFCBUILDINGSTOREY", "IFCSPACE", "IFCSPATIALZONE", "IFCOPENINGELEMENT", "IFCOPENINGSTANDARDCASE", "IFCGRID", "IFCANNOTATION", "IFCVIRTUALELEMENT", "IFCFACILITY", "IFCFACILITYPART", "IFCELEMENTASSEMBLY"}
FIRST = {"m2": ("netsidearea", "netarea", "grosssidearea", "grossarea", "area", "netsurfacearea", "outersurfacearea", "grosssurfacearea"), "m3": ("netvolume", "grossvolume", "volume"), "m": ("length", "netlength", "perimeter", "grossperimeter"), "kg": ("netweight", "grossweight", "weight")}
USUAL = {"WALL": "m2", "WALLSTANDARDCASE": "m2", "SLAB": "m2", "ROOF": "m2", "COVERING": "m2", "CURTAINWALL": "m2", "PLATE": "m2", "BEAM": "m", "BEAMSTANDARDCASE": "m", "COLUMN": "m", "COLUMNSTANDARDCASE": "m", "MEMBER": "m", "RAILING": "m", "PIPESEGMENT": "m", "DUCTSEGMENT": "m",
         "CABLECARRIERSEGMENT": "m", "CABLESEGMENT": "m", "FOOTING": "m3", "PILE": "m", "REINFORCINGBAR": "kg"}


def _fields(s: str) -> list:
    """The arguments of a STEP record at its top level."""
    out, depth, start, i, n = [], 0, 0, 0, len(s)
    while i < n:
        c = s[i]
        if c == "'":
            i = s.find("'", i + 1)
            if i < 0:
                break
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
        elif c == "," and depth == 0:
            out.append(s[start:i].strip())
            start = i + 1
        i += 1
    return [*out, s[start:].strip()]


def _word(s: str) -> str:
    """The text of a STEP string, with its escapes for letters outside ASCII."""
    if len(s) < 2 or s[0] != "'":
        return ""
    s = s[1:-1].replace("''", "'")
    s = re.sub(r"\\X2\\((?:[0-9A-Fa-f]{4})*)\\X0\\", lambda m: bytes.fromhex(m[1]).decode("utf-16-be", "replace"), s)
    s = re.sub(r"\\X4\\((?:[0-9A-Fa-f]{8})*)\\X0\\", lambda m: bytes.fromhex(m[1]).decode("utf-32-be", "replace"), s)
    s = re.sub(r"\\X\\([0-9A-Fa-f]{2})", lambda m: chr(int(m[1], 16)), s)
    return re.sub(r"\\S\\(.)", lambda m: chr(ord(m[1]) + 128), s).replace("\\\\", "\\")


def _refs(s: str) -> list:
    return [int(x) for x in REF.findall(s)]


def _text(path: str) -> str:
    if path.lower().endswith(".ifczip"):
        try:
            with zipfile.ZipFile(path) as z:
                name = next((n for n in z.namelist() if n.lower().endswith(".ifc")), "")
                if not name or z.getinfo(name).file_size > 2_000_000_000:
                    raise S.ReviewError("The zip file holds no .ifc file that can be read.")
                raw = z.read(name)
        except zipfile.BadZipFile:
            raise S.ReviewError("The .ifczip file is damaged.")
    else:
        with open(path, "rb") as fh:
            raw = fh.read()
    if b"ISO-10303-21" not in raw[:4096]:
        raise S.ReviewError("The file is not an IFC file in the usual text form. Save it as .ifc first.")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", "replace")


def _records(text: str):
    """Each record of the data section; a semicolon inside a string does not end one."""
    at = max(0, text.find("DATA;"))
    part = ""
    for piece in text[at + 5:].split(";"):
        part = part + ";" + piece if part else piece
        if part.count("'") % 2:
            continue
        m = STEP.search(part + ";")
        if m:
            yield int(m[1]), m[2], m[3]
        part = ""


def _units(rec: dict) -> dict:
    """What one unit of the file is in m, m2, m3 and kg."""
    def size(n: int, seen: int = 0) -> tuple:
        kind, args = rec.get(n, ("", ""))
        a = _fields(args)
        if seen > 5:
            return "", 1.0
        if kind == "IFCSIUNIT":
            what, name = a[1].strip("."), a[3].strip(".")
            k = PREFIX.get(a[2].strip("."), 1.0)
            return what, k ** {"SQUARE_METRE": 2, "CUBIC_METRE": 3}.get(name, 1) * (0.001 if name == "GRAM" else 1.0)
        if kind == "IFCCONVERSIONBASEDUNIT":
            _k, m = rec.get((_refs(a[3]) or [0])[0], ("", ""))
            f = _fields(m)
            if len(f) == 2:
                v = re.search(r"\(\s*([-+.\dEe]+)\s*\)", f[0])
                return a[1].strip("."), (float(v[1]) if v else 1.0) * size((_refs(f[1]) or [0])[0], seen + 1)[1]
        return "", 1.0

    out = {"LENGTHUNIT": 1.0, "AREAUNIT": 1.0, "VOLUMEUNIT": 1.0, "MASSUNIT": 1.0}
    for _n, (kind, args) in rec.items():
        if kind == "IFCUNITASSIGNMENT":
            for r in _refs(args):
                what, k = size(r)
                if what in out:
                    out[what] = k
            break
    return {**out, "of": size}


def _model(path: str) -> dict:
    rec, other = {}, {}
    for n, kind, args in _records(_text(path)):
        if kind in WANT:
            rec[n] = (kind, args)
        elif args.startswith("'"):
            other[n] = (kind, args)
    k = _units(rec)
    unit = {"IFCQUANTITYLENGTH": ("m", "LENGTHUNIT"), "IFCQUANTITYAREA": ("m2", "AREAUNIT"), "IFCQUANTITYVOLUME": ("m3", "VOLUMEUNIT"), "IFCQUANTITYWEIGHT": ("kg", "MASSUNIT")}
    parent, inside, types, found = {}, {}, {}, {}
    for kind, args in rec.values():
        if kind == "IFCRELAGGREGATES":
            f = _fields(args)
            for r in _refs(f[5]):
                parent[r] = _refs(f[4])[0]
        elif kind == "IFCRELCONTAINEDINSPATIALSTRUCTURE":
            f = _fields(args)
            for r in _refs(f[4]):
                inside[r] = _refs(f[5])[0]
        elif kind == "IFCRELDEFINESBYTYPE":
            f = _fields(args)
            for r in _refs(f[4]):
                types[r] = _refs(f[5])[0]
        elif kind == "IFCRELDEFINESBYPROPERTIES":
            f = _fields(args)
            for q in _refs(f[5]):
                if rec.get(q, ("",))[0] == "IFCELEMENTQUANTITY":
                    for r in _refs(f[4]):
                        found.setdefault(r, []).append(q)

    def one(q: int) -> dict:
        out: dict = {}
        for r in _refs(_fields(rec[q][1])[5]):
            kind, args = rec.get(r, ("", ""))
            if kind not in unit:
                continue
            f = _fields(args)
            u, of = unit[kind]
            try:
                v = float(f[3])
            except (ValueError, IndexError):
                continue
            own = _refs(f[2])
            out[u, _word(f[0]).casefold().replace(" ", "")] = v * (k["of"](own[0])[1] if own else k[of])
        return out

    sets: dict = {}

    def above(n: int) -> int:
        for _i in range(50):
            if n in inside:
                n = inside[n]
            elif n in parent:
                n = parent[n]
            else:
                return 0
            if other.get(n, ("",))[0] == "IFCBUILDINGSTOREY":
                return n
        return 0

    placed = set(inside) | {r for r in parent if other.get(r, ("",))[0] not in SPACES}
    out: dict = {}
    bare = 0
    for n in sorted(placed):
        kind, args = other.get(n, ("", ""))
        if not kind or kind in SPACES or kind.startswith("IFCREL"):
            continue
        f = _fields(args)
        short = kind[3:]
        t = other.get(types.get(n, 0))
        name = _word(_fields(t[1])[2]) if t else ""
        if not name and len(f) > 4:
            name = _word(f[4]) or re.sub(r":\d+$", "", _word(f[2]))
        low = short.lower().replace("standardcase", "")
        kindly = {"curtainwall": "Curtain wall", "buildingelementproxy": "Other element", "furnishingelement": "Furniture", "stairflight": "Stair flight", "rampflight": "Ramp flight", "pipesegment": "Pipe", "ductsegment": "Duct", "reinforcingbar": "Reinforcing bar",
                  "flowterminal": "Terminal", "flowsegment": "Segment", "flowfitting": "Fitting"}.get(low, low.capitalize())
        label = ("%s: %s" % (kindly, name) if name and name.casefold() != kindly.casefold() else kindly)[:120]
        st = above(n)
        level = _word(_fields(other[st][1])[2]) if st else ""
        g = out.setdefault((label, level), {"key": "%s|%s" % (label, level), "what": kindly, "name": label, "storey": level[:60], "unit": USUAL.get(short, "each"), "values": {}, "has": {}, "ids": [], "n": 0})
        got: dict = {}
        for q in found.get(n, []):
            if q not in sets:
                sets[q] = one(q)
            got.update(sets[q])
        bare += not got
        for u, names in FIRST.items():
            v = next((got[u, x] for x in names if (u, x) in got), None)
            if v is not None:
                g["values"][u] = g["values"].get(u, 0.0) + v
                g["has"][u] = g["has"].get(u, 0) + 1
        g["n"] += 1
        g["ids"].append(_word(f[0]))
    groups = []
    for _k, g in sorted(out.items(), key=lambda x: (x[0][1].casefold(), x[0][0].casefold())):
        has = g.pop("has")
        vals = {u: round(v, 6) for u, v in g["values"].items() if has[u] == g["n"]}
        g["part"] = sorted(u for u in has if has[u] < g["n"])
        g["values"] = {**vals, "each": float(g["n"])}
        g["unit"] = g["unit"] if g["unit"] in g["values"] else next((u for u in ("m2", "m", "m3") if u in vals), "each")
        groups.append(g)
    notes = []
    if bare:
        notes.append("%d of %d elements carry no quantities in the file; they are counted as pieces. Export the model with its base quantities to have lengths, areas and volumes." % (bare, sum(g["n"] for g in groups)))
    if any(g["part"] for g in groups):
        notes.append("Where only some elements of a type have a quantity, it is left out and not added up in part.")
    return {"kind": "model", "groups": groups, "notes": notes}


def add(R: dict, path: str, got: dict, keys: list | None) -> dict:
    from app.review import takeoff as T

    want = set(map(str, keys)) if keys else None
    had = files(R)
    name, n = got["file"], 2
    while had.get(name, path) != path:
        name, n = "%s (%d)" % (got["file"], n), n + 1
    got = {**got, "file": name}
    rows = [g for g in got["groups"] if want is None or g["key"] in want]
    if not rows:
        raise S.ReviewError("Pick at least one quantity.")
    if want is not None:
        there = {x.get("key") for x in R["items"] if x.get("file") == name} - want
        rows += [g for g in got["groups"] if g["key"] in there]
    out = T.measured_of(R, rows, got["file"], {"path": path, "auto": True})
    return {"items": [x["id"] for x in out], "file": got["file"], "notes": got["notes"]}


def files(R: dict) -> dict:
    return {x["file"]: x["path"] for x in R["items"] if x.get("file") and x.get("path")}


def again(R: dict, file: str, path: str, got: dict) -> dict:
    """The file read once more: what became more or less, and what is gone. Prices stay."""
    from app.review import takeoff as T

    old = [x for x in R["items"] if x.get("file") == file]
    was = {x["key"]: T.quantity(R, x) for x in old}
    names = {x["key"]: x["name"] for x in old}
    now = {g["key"]: g for g in got["groups"]}
    new = T.measured_of(R, [now[k] for k in was if k in now], file, {"path": path})
    rows = []
    for x in new:
        a, b = was[x["key"]], T.quantity(R, x)
        if abs((a["value"] or 0.0) - (b["value"] or 0.0)) > 1e-6 or a["unit"] != b["unit"]:
            x.pop("seen", None)
            x["auto"] = True
            rows.append({"id": x["id"], "name": x["name"], "was": a["value"], "now": b["value"], "unit": b["unit"], "change": round((b["value"] or 0.0) - (a["value"] or 0.0), 6)})
        else:
            x["seen"] = x["id"]
    gone = [names[k] for k in was if k not in now]
    return {"changed": rows, "gone": gone, "same": len(new) - len(rows), "fresh": [g["name"] for k, g in now.items() if k not in was][:200]}
