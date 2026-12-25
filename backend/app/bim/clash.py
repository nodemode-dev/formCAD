import os
import re
import uuid
import zipfile
from collections import OrderedDict

import numpy as np

from app.bim import bodies

MODES = ("intersection", "clearance", "collision")
KIND = {"intersection": "protrusion", "clearance": "clearance", "collision": "collision"}
MOST = 10000
KEPT = 6
NOT_BUILT = ("IfcOpeningElement", "IfcOpeningStandardCase", "IfcVirtualElement", "IfcAnnotation", "IfcProxy", "IfcSpace", "IfcSite", "IfcProject", "IfcReferent", "IfcPort", "IfcDistributionPort", "IfcLinearElement", "IfcLinearPositioningElement",
             "IfcProjectionElement", "IfcSurfaceFeature", "IfcVoidingFeature", "IfcEarthworksCut", "IfcChamferEdgeFeature", "IfcRoundedEdgeFeature", "IfcMarinePart")
NOT_BUILT_FAMILIES = ("IfcBuilding", "IfcSpatial", "IfcExternalSpatial", "IfcStructural", "IfcGrid", "IfcAlignment", "IfcFacility", "IfcBridge", "IfcRoad", "IfcRailway", "IfcMarineFacility", "IfcPositioning")
FAMILIES = {
    "IfcFlowSegment": "CableCarrierSegment CableSegment ConveyorSegment DuctSegment PipeSegment",
    "IfcFlowFitting": "CableCarrierFitting CableFitting DuctFitting JunctionBox PipeFitting",
    "IfcFlowTerminal": "AirTerminal AudioVisualAppliance CommunicationsAppliance ElectricAppliance FireSuppressionTerminal Lamp LightFixture LiquidTerminal MedicalDevice MobileTelecommunicationsAppliance Outlet SanitaryTerminal Signal SpaceHeater StackTerminal WasteTerminal",
    "IfcFlowController": "AirTerminalBox Damper DistributionBoard ElectricDistributionBoard ElectricDistributionPoint ElectricTimeControl FlowMeter ProtectiveDevice SwitchingDevice Valve",
    "IfcFlowMovingDevice": "Compressor Fan Pump",
    "IfcFlowStorageDevice": "ElectricFlowStorageDevice Tank",
    "IfcFlowTreatmentDevice": "DuctSilencer ElectricFlowTreatmentDevice Filter Interceptor",
    "IfcEnergyConversionDevice": "AirToAirHeatRecovery Boiler Burner Chiller Coil Condenser CooledBeam CoolingTower ElectricGenerator ElectricMotor Engine EvaporativeCooler Evaporator HeatExchanger Humidifier MotorConnection SolarDevice Transformer TubeBundle UnitaryEquipment",
    "IfcDistributionControlElement": "Actuator Alarm Controller FlowInstrument ProtectiveDeviceTrippingUnit Sensor UnitaryControlElement",
    "IfcDistributionChamberElement": "",
    "IfcFurnishingElement": "Furniture SystemFurnitureElement",
    "IfcReinforcingElement": "ReinforcingBar ReinforcingMesh Tendon TendonAnchor TendonConduit",
    "IfcElementComponent": "BuildingElementPart DiscreteAccessory Fastener ImpactProtectionDevice MechanicalFastener Sign VibrationDamper VibrationIsolator",
    "IfcTransportElement": "Vehicle", "IfcGeotechnicalElement": "Borehole Geomodel Geoslice GeotechnicalStratum", "IfcElectricalElement": "", "IfcEquipmentElement": "",
    "IfcCivilElement": "", "IfcGeographicElement": "", "IfcElementAssembly": "", "IfcProxy": "",
}
PARENT = {"Ifc" + c: f for f, names in FAMILIES.items() for c in names.split()}
FLOW = {f for f in FAMILIES if f.startswith("IfcFlow")} | {"IfcEnergyConversionDevice", "IfcDistributionChamberElement"}
RELATION = re.compile(rb"=\s*(IFCREL(?:CONNECTSPATHELEMENTS|AGGREGATES|NESTS|VOIDSELEMENT|FILLSELEMENT))\s*\(")
STEP_ID = re.compile(rb"#(\d+)")

_kept: OrderedDict = OrderedDict()


def is_a(cls: str, want: str) -> bool:
    if cls == want or want == "IfcElement" or cls in (want + "StandardCase", want + "ElementedCase"):
        return True
    family = PARENT.get(cls, cls)
    if want == family or (want == "IfcElementComponent" and family == "IfcReinforcingElement"):
        return True
    services = family in FLOW or family in ("IfcDistributionControlElement", "IfcDistributionElement", "IfcDistributionFlowElement")
    if want == "IfcDistributionElement":
        return services
    if want == "IfcDistributionFlowElement":
        return services and family != "IfcDistributionControlElement"
    return want in ("IfcBuildingElement", "IfcBuiltElement") and not services and family not in FAMILIES


def built(cls: str) -> bool:
    return cls not in NOT_BUILT and (cls.startswith("IfcBuildingElement") or not cls.startswith(NOT_BUILT_FAMILIES))


def _arguments(raw: bytes, at: int) -> list:
    out, deep, start, quoted = [], 0, at, False
    for i in range(at, min(len(raw), at + (1 << 22))):
        c = raw[i]
        if c == 39:
            quoted = not quoted
        elif quoted:
            continue
        elif c == 40:
            deep += 1
        elif c == 41:
            if not deep:
                out.append(raw[start:i])
                return out
            deep -= 1
        elif c == 44 and not deep:
            out.append(raw[start:i])
            start = i + 1
    return out


def _text(path: str) -> bytes:
    try:
        if path.lower().endswith(".ifczip"):
            with zipfile.ZipFile(path) as z:
                name = next(n for n in z.namelist() if n.lower().endswith(".ifc"))
                return z.read(name)
        if path.lower().endswith(".ifc"):
            with open(path, "rb") as fh:
                return fh.read()
    except (OSError, StopIteration, zipfile.BadZipFile):
        pass
    return b""


def _unit(raw: bytes, ref) -> float:
    """Millimetres in the length unit of an IFC file."""
    m = re.search(rb"=\s*IFCUNITASSIGNMENT\s*\(([^)]*)\)", raw)
    for x in ref(m.group(1)) if m else []:
        u = re.search(rb"#%d\s*=\s*(IFCSIUNIT|IFCCONVERSIONBASEDUNIT(?:WITHOFFSET)?)\s*\(([^;]*)" % x, raw)
        if u is None or b".LENGTHUNIT." not in u.group(2):
            continue
        said = u.group(2).upper()
        if u.group(1) == b"IFCSIUNIT":
            return next((k for p, k in ((b".MILLI.", 1.0), (b".CENTI.", 10.0), (b".DECI.", 100.0), (b".KILO.", 1e6)) if p in said), 1000.0)
        return 25.4 if b"INCH" in said else 914.4 if b"YARD" in said else 304.8
    return 1.0


class Model:
    """The bodies of an open model with the names, storeys and bonds a coordination check needs."""

    def __init__(self, ask, handle: str, scratch):
        out = str(scratch / ("coord-%s.npz" % uuid.uuid4().hex))
        try:
            ask("geometry", {"model": handle, "out": out}, 1800.0)
            with np.load(out, allow_pickle=False) as z:
                arrays = {k: z[k] for k in ("verts", "tris", "vstart", "tstart", "ids", "guids", "classes")}
        finally:
            if os.path.isfile(out):
                os.remove(out)
        self.bodies = bodies.read(arrays)
        self.info: dict = {}
        self.storeys: dict = {}
        tree = ask("tree", {"model": handle}, 900.0)
        self.guid = {b.ident: b.guid for b in self.bodies}
        self.cut = tree.get("unplaced_count", 0) > len(tree.get("unplaced") or [])

        def walk(node, storey):
            if node["class"] == "IfcBuildingStorey":
                storey = node["name"] or node["guid"]
            for row in [node, *(node.get("elements") or [])]:
                self.info[row["guid"]] = {"name": row["name"], "class": row["class"], "storey": storey}
                self.guid[row["id"]] = row["guid"]
            for kid in node.get("children") or []:
                walk(kid, storey)

        for root in tree["tree"]:
            walk(root, "")
        for row in tree.get("unplaced") or []:
            self.info[row["guid"]] = {"name": row["name"], "class": row["class"], "storey": ""}
            self.guid[row["id"]] = row["guid"]
        self.joined, self.hosts, self.whole = set(), set(), {}
        self.mm = 1.0
        self._bonds(_text(str(ask("summary", {"model": handle}, 300.0).get("path") or "")))

    def _bonds(self, raw: bytes) -> None:
        ref = lambda b: [int(x) for x in STEP_ID.findall(b)]
        self.mm = _unit(raw, ref)
        voids, fills = {}, []
        for m in RELATION.finditer(raw):
            kind, args = m.group(1), _arguments(raw, m.end())
            if kind == b"IFCRELCONNECTSPATHELEMENTS" and len(args) > 6:
                self.joined.add(frozenset(self.guid.get(x, "") for x in ref(args[5]) + ref(args[6])))
            elif len(args) > 5:
                one, many = ref(args[4]), ref(args[5])
                if not one or not many:
                    continue
                if kind == b"IFCRELVOIDSELEMENT":
                    voids[many[0]] = one[0]
                elif kind == b"IFCRELFILLSELEMENT":
                    fills.append((one[0], many[0]))
                else:
                    for x in many:
                        if x in self.guid and one[0] in self.guid:
                            self.whole[self.guid[x]] = self.guid[one[0]]
        self.hosts = {frozenset((self.guid.get(voids.get(o), ""), self.guid.get(e, ""))) for o, e in fills}

    def above(self, guid: str) -> list:
        out = []
        while guid in self.whole and len(out) < 32:
            guid = self.whole[guid]
            out.append(guid)
        return out

    def storey(self, guid: str) -> str:
        return next((s for s in ((self.info.get(g) or {}).get("storey") for g in (guid, *self.above(guid))) if s), "")

    def name(self, guid: str) -> str:
        return (self.info.get(guid) or {}).get("name") or ""


def model(ask, handle: str, mark, scratch) -> Model:
    hit = _kept.get(handle)
    if hit is None or hit[0] != mark:
        hit = (mark, Model(ask, handle, scratch))
        _kept[handle] = hit
        while len(_kept) > KEPT:
            _kept.popitem(last=False)
    _kept.move_to_end(handle)
    return hit[1]


def forget(handle: str = "") -> None:
    if handle:
        _kept.pop(handle, None)
    else:
        _kept.clear()


def find(A: list, B: list, mode: str, tol: float, gap: float, skip, same: bool) -> list:
    """The clashes of two lists of bodies as (body, body, millimetres, point)."""
    reach = {"intersection": 0.0, "clearance": gap, "collision": max(tol, 1e-3)}[mode]
    pairs = [(A[i], B[j]) for i, j in bodies.neighbours(A, B, reach, same) if A[i].guid != B[j].guid and not skip(A[i].guid, B[j].guid)]
    if mode == "intersection":
        got = ((a, b, bodies.overlap(a, b, max(tol, 1e-3))) for a, b in pairs)
        return [(a, b, *hit) for a, b, hit in got if hit is not None]
    out = []
    for (a, b), hit in zip(pairs, bodies.nearest_many(pairs, reach)):
        far = hit[0] if hit is not None else None
        if far is None or far > 1e-4:
            for one, two in ((a, b), (b, a)):
                if (one.lo >= two.lo - 1.0).all() and (one.hi <= two.hi + 1.0).all() and bodies.holds(two, one.loose):
                    far, hit = 0.0, (0.0, (one.lo + one.hi) / 2.0, (one.lo + one.hi) / 2.0)
                    break
        if far is None or (mode == "collision" and far <= reach and bodies.overlap(a, b, reach) is not None):
            continue
        out.append((a, b, 0.0 if far < 1e-4 else far, (hit[1] + hit[2]) / 2.0))
    return out


def run(ask, marks, scratch, params: dict) -> dict:
    """Clashes between two open models, or inside one: each pair once, in millimetres."""
    handles = list(params.get("models") or [])
    if len(handles) not in (1, 2):
        raise ValueError("A clash run takes one model against itself or two models.")
    mode = str(params.get("mode") or "intersection")
    if mode not in MODES:
        raise ValueError("A clash mode is intersection, clearance or collision.")
    tol, gap = float(params.get("tolerance", 0.002)) * 1000.0, float(params.get("clearance", 0.05)) * 1000.0
    M = [model(ask, h, marks(h), scratch) for h in handles]
    one, two, same = M[0], M[-1], len(M) == 1

    def side(m, classes):
        want = [str(c) for c in classes or []]
        return [b for b in m.bodies if built(b.cls) and (not want or any(is_a(b.cls, w) for w in want))]

    A, B = side(one, params.get("a_classes")), side(two, params.get("b_classes"))
    whole = lambda g, h: any(h in m.above(g) or g in m.above(h) for m in {id(m): m for m in M}.values())
    bond = set().union(*(m.joined for m in M)) if mode != "collision" else set()
    if mode == "clearance":
        bond |= set().union(*(m.hosts for m in M))

    def skip(g, h):
        return frozenset((g, h)) in bond or whole(g, h)

    found = find(A, B, mode, tol, gap, skip, same)
    if len(found) > MOST:
        raise ValueError("There are %d clashes, more than the %d FormCAD keeps in one check. Choose categories for each side, or a smaller distance." % (len(found), MOST))
    found.sort(key=lambda c: ((-c[2] if mode == "intersection" else c[2]), c[0].guid, c[1].guid))
    for m, k in ((one, 0), (two, 1)):
        lost = [c[k].guid for c in found if c[k].guid not in m.info] if m.cut else []
        for i in range(0, len(lost), 200):
            for p in ask("props", {"model": handles[0 if k == 0 else -1], "ids": lost[i:i + 200]}, 600.0)["elements"]:
                m.info[p["guid"]] = {"name": p["name"], "class": p["class"], "storey": (p.get("container") or {}).get("name") or ""}
    out = []
    for a, b, far, at in found:
        sa, sb = one.storey(a.guid), two.storey(b.guid)
        out.append({"a": a.guid, "b": b.guid, "a_class": a.cls, "b_class": b.cls, "a_name": one.name(a.guid), "b_name": two.name(b.guid), "a_storey": sa or sb, "b_storey": sb or sa,
                    "point": [float(x) for x in at], "distance": round(float(far), 4), "type": KIND[mode]})
    return {"clashes": out, "a": len(A), "b": len(B)}


def carry(items: dict, clashes: list) -> int:
    """Clashes known from an earlier run whose elements came back under other GlobalIds take their status, assignee and
    topic along: the same two kinds and names, clashing in the same way within a millimetre of the same place."""
    key = lambda c: "%s|%s|%s" % (*sorted((c["a"], c["b"])), c["type"])
    look = lambda c: (*sorted(((c["a_class"], c.get("a_name") or ""), (c["b_class"], c.get("b_name") or ""))), c["type"])
    now = {key(c) for c in clashes}
    left: dict = {}
    for k, it in items.items():
        if k not in now and it.get("point") and it["status"] != "Resolved":
            left.setdefault(look(it), []).append(k)
    n = 0
    for c in clashes:
        k = key(c)
        for old in left.get(look(c), ()) if k not in items else ():
            if max(abs(x - y) for x, y in zip(items[old]["point"], c["point"])) <= 1.0:
                items[k] = {**items.pop(old), "key": k}
                left[look(c)].remove(old)
                n += 1
                break
    return n
