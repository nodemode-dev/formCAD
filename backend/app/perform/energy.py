import glob
import os
import re
import shutil
import sqlite3
import subprocess
import time

from app.perform.envelope import FLIPPED
from app.perform.thermal import PerformError

TIMEOUT = 1800


def _search() -> list:
    out = []
    env = os.environ.get("FORMCAD_ENERGYPLUS")
    if env:
        out.append(env)
    from app.perform import energy_tools

    own = energy_tools.installed()
    if own:
        out.append(own["path"])
    w = shutil.which("energyplus")
    if w:
        out.append(w)
    for pat in ("/usr/local/EnergyPlus-*/energyplus", "/opt/EnergyPlus-*/energyplus", "/Applications/EnergyPlus-*/energyplus", "C:/EnergyPlusV*/energyplus.exe",
                os.path.expanduser("~/EnergyPlus-*/energyplus")):
        out += sorted(glob.glob(pat), reverse=True)
    return out


def _said(r) -> str:
    text = (r.stderr or "").strip() or (r.stdout or "").strip()
    if len(text) > 400:
        text = text[-400:].partition("\n")[2] or text[-400:]
    return text or "it ended with code %d and no message" % r.returncode


def find(configured: str = "") -> dict:
    failed = ""
    for p in ([configured] if configured else []) + _search():
        if p and os.path.isfile(p) and os.access(p, os.X_OK):
            try:
                r = subprocess.run([p, "--version"], capture_output=True, text=True, errors="replace", timeout=30)
            except subprocess.TimeoutExpired:
                failed = failed or "EnergyPlus at %s does not start: it gave no answer in 30 seconds." % p
                continue
            except OSError as err:
                failed = failed or "EnergyPlus at %s does not start: %s." % (p, err.strerror or err)
                continue
            m = re.search(r"Version\s+(\d+)\.(\d+)\.(\d+)", r.stdout + r.stderr)
            if not m:
                failed = failed or "EnergyPlus at %s does not start: %s" % (p, _said(r))
                continue
            ver = tuple(int(x) for x in m.groups())
            root = os.path.dirname(os.path.realpath(p))
            weather = sorted(glob.glob(os.path.join(root, "WeatherData", "*.epw")))
            return {"path": p, "version": "%d.%d.%d" % ver, "major_minor": "%d.%d" % ver[:2], "supported": ver >= (9, 6, 0), "weather": weather}
    return {"path": None, "failed": failed}


def _v(p: list) -> str:
    return ",\n".join("    %.4f, %.4f, %.4f" % (x / 1000.0, y / 1000.0, z / 1000.0) for x, y, z in p)


SYSTEMS = {"ideal": "Ideal air", "none": "Not heated or cooled", "heat pump": "Heat pump in each room", "fan coil": "Fan coils with a boiler and a chiller", "radiators": "Radiators with a boiler", "electric": "Electric heaters"}
TEMPLATED = ("heat pump", "fan coil", "radiators", "electric")


def uses_templates(systems: dict | None) -> bool:
    return any(s["type"] in TEMPLATED for s in (systems or {}).values())


def _word(v) -> str:
    return re.sub(r"[,;!\n]", " ", str(v)).strip()[:90] or "Unnamed"


def _materials(tm: dict, add) -> dict:
    names: dict = {}
    built: dict = {}
    for k, con in tm["constructions"].items():
        rows = []
        for i, r in enumerate(con["rows"]):
            key = (r["name"], round(r["thickness"], 5), r["k"], r["rho"], r["cp"])
            if key not in names:
                base = _word(r["name"])
                n = base if base.lower() not in {v.lower() for v in names.values()} else "%s %d" % (base, len(names) + 1)
                names[key] = n
                if r["rho"] < 5.0 and 0 < i < len(con["rows"]) - 1:
                    add("Material:AirGap, %s, %.4f;" % (n, r["thickness"] / r["k"]))
                else:
                    add("Material, %s, MediumRough, %.5f, %.4f, %.1f, %.1f, 0.9, 0.7, 0.7;" % (n, max(r["thickness"], 0.0005), r["k"], max(r["rho"], 1.0), max(r["cp"], 100.0)))
            rows.append(names[key])
        built[k] = _word(con["name"])
        add("Construction, %s, %s;" % (built[k], ", ".join(rows)))
        add("Construction, %s reversed, %s;" % (built[k], ", ".join(reversed(rows))))
    return built


def _systems(add, systems: dict) -> None:
    kinds = {s["type"] for s in systems.values()}
    if "fan coil" in kinds:
        chiller = next(s for s in systems.values() if s["type"] == "fan coil")
        add("HVACTemplate:Plant:ChilledWaterLoop, Chilled water;")
        add("HVACTemplate:Plant:Chiller, Chiller, ElectricReciprocatingChiller, autosize, %.2f, AirCooled;" % float(chiller.get("cop") or 3.0))
    wet = next((s for s in systems.values() if s["type"] in ("fan coil", "radiators")), None)
    if wet:
        add("HVACTemplate:Plant:HotWaterLoop, Hot water;")
        add("HVACTemplate:Plant:Boiler, Boiler, HotWaterBoiler, autosize, %.3f, %s;" % (float(wet.get("efficiency") or 0.9), wet.get("fuel") or "NaturalGas"))


def idf(tm: dict, version: str, name: str = "FormCAD building", north: float = 0.0, setpoints=(20.0, 24.0), systems: dict | None = None, zone_system: dict | None = None) -> str:
    o = []
    add = o.append
    systems = systems or {}
    zone_system = zone_system or {}
    sized = uses_templates(systems)
    add("Version, %s;" % version)
    add("SimulationControl, %s, No, Yes;" % ", ".join(["Yes" if sized else "No"] * 3))
    if sized:
        add("SizingPeriod:WeatherFileConditionType, Hottest week, SummerExtreme, SummerDesignDay, Yes, Yes;")
        add("SizingPeriod:WeatherFileConditionType, Coldest week, WinterExtreme, WinterDesignDay, Yes, Yes;")
    add("Building, %s, %.2f, Suburbs, 0.04, 0.4, FullExterior, 25, 6;" % (name.replace(",", " ")[:60], north))
    add("Timestep, 4;")
    add("Site:GroundTemperature:BuildingSurface, %s;" % ", ".join(["18"] * 12))
    add("GlobalGeometryRules, UpperLeftCorner, Counterclockwise, World;")
    add("RunPeriod, Annual, 1, 1, , 12, 31, , , Yes, Yes, No, Yes, Yes, No;")
    add("ScheduleTypeLimits, Fraction, 0, 1, Continuous;")
    add("ScheduleTypeLimits, Temperature, -60, 200, Continuous;")
    add("ScheduleTypeLimits, Control, 0, 4, Discrete;")
    add("ScheduleTypeLimits, Any, , , Continuous;")
    add("Schedule:Constant, Always on, Fraction, 1;")
    add("Schedule:Constant, Heating setpoint, Temperature, %.1f;" % setpoints[0])
    add("Schedule:Constant, Cooling setpoint, Temperature, %.1f;" % setpoints[1])
    add("Schedule:Constant, Dual setpoint control, Control, 4;")
    add("Schedule:Constant, Activity, Any, 120;")
    add("Schedule:Compact, Occupancy, Fraction, Through: 12/31, For: Weekdays SummerDesignDay WinterDesignDay, Until: 08:00, 0.05, Until: 18:00, 1.0, Until: 24:00, 0.05, For: AllOtherDays, Until: 24:00, 0.05;")
    built = _materials(tm, add)
    panes: dict = {}
    for s in tm["surfaces"]:
        for op in s["openings"]:
            g = op["glazing"]
            key = (op["type"], round(g["u"], 3), round(g["shgc"], 3), round(g["vt"], 3))
            if key in panes:
                continue
            panes[key] = "Opening %d" % (len(panes) + 1)
            if op["type"] == "FixedWindow":
                add("WindowMaterial:SimpleGlazingSystem, %s glass, %.3f, %.3f, %.3f;" % (panes[key], g["u"], max(g["shgc"], 0.02), max(g["vt"], 0.02)))
            else:
                add("Material:NoMass, %s glass, MediumRough, %.4f;" % (panes[key], max(1.0 / g["u"] - 0.17, 0.01)))
            add("Construction, %s, %s glass;" % (panes[key], panes[key]))
    for sid, s in systems.items():
        if s["type"] == "none":
            continue
        heat, cool = float(s.get("heating") if s.get("heating") is not None else setpoints[0]), float(s.get("cooling") if s.get("cooling") is not None else setpoints[1])
        add("Schedule:Constant, %s heating, Temperature, %.1f;" % (sid, heat))
        add("Schedule:Constant, %s cooling, Temperature, %.1f;" % (sid, cool))
        if s["type"] in TEMPLATED:
            add("HVACTemplate:Thermostat, %s thermostat, %s heating, , %s cooling, ;" % (sid, sid, sid))
    _systems(add, systems)
    etype = {"ExteriorWall": "Wall", "UndergroundWall": "Wall", "InteriorWall": "Wall", "Roof": "Roof", "Ceiling": "Ceiling", "InteriorFloor": "Floor", "SlabOnGrade": "Floor", "RaisedFloor": "Floor"}
    for z in tm["zones"]:
        zn = "Z_" + z["id"]
        sid = zone_system.get(z["id"], "")
        plant = systems.get(sid) or {"type": "ideal"}
        add("Zone, %s, 0, 0, 0, 0, 1, 1, %.3f, %.3f, %.3f;" % (zn, z["height"] / 1000.0, z["volume"] / 1e9, z["area"] / 1e6))
        add("People, %s people, %s, Occupancy, People/Area, , 0.05, , 0.3, autocalculate, Activity;" % (zn, zn))
        add("Lights, %s lights, %s, Occupancy, Watts/Area, , 8, , 0, 0.37, 0.18, 0;" % (zn, zn))
        add("ElectricEquipment, %s equipment, %s, Occupancy, Watts/Area, , 10, , 0, 0.5, 0;" % (zn, zn))
        add("ZoneInfiltration:DesignFlowRate, %s infiltration, %s, Always on, AirChanges/Hour, , , , 0.3, 1, 0, 0, 0;" % (zn, zn))
        if plant["type"] == "none":
            continue
        if plant["type"] == "heat pump":
            add("HVACTemplate:Zone:PTHP, %s, %s thermostat;" % (zn, sid))
        elif plant["type"] == "fan coil":
            add("HVACTemplate:Zone:FanCoil, %s, %s thermostat;" % (zn, sid))
        elif plant["type"] in ("radiators", "electric"):
            add("HVACTemplate:Zone:BaseboardHeat, %s, %s thermostat, , %s;" % (zn, sid, "HotWater" if plant["type"] == "radiators" else "Electric"))
        if plant["type"] in TEMPLATED:
            continue
        add("ZoneControl:Thermostat, %s thermostat, %s, Dual setpoint control, ThermostatSetpoint:DualSetpoint, %s setpoints;" % (zn, zn, zn))
        add("ThermostatSetpoint:DualSetpoint, %s setpoints, %s, %s;" % (zn, "%s heating" % sid if sid else "Heating setpoint", "%s cooling" % sid if sid else "Cooling setpoint"))
        add("ZoneHVAC:IdealLoadsAirSystem, %s ideal loads, , %s supply node;" % (zn, zn))
        add("ZoneHVAC:EquipmentList, %s equipment list, SequentialLoad, ZoneHVAC:IdealLoadsAirSystem, %s ideal loads, 1, 1, , ;" % (zn, zn))
        add("ZoneHVAC:EquipmentConnections, %s, %s equipment list, %s supply node, , %s air node, %s return node;" % (zn, zn, zn, zn, zn))
    title = ["S%d %s" % (i, s["type"]) for i, s in enumerate(tm["surfaces"], 1)]
    for i, s in enumerate(tm["surfaces"], 1):
        zn = "Z_" + s["zone"]
        t = s["type"]
        facing = ""
        if s.get("pair") is not None:
            obc, sun, wind, facing = "Surface", "NoSun", "NoWind", title[s["pair"]]
        elif t in ("SlabOnGrade", "UndergroundWall"):
            obc, sun, wind = "Ground", "NoSun", "NoWind"
        else:
            obc, sun, wind = "Outdoors", "SunExposed", "WindExposed"
        sname = title[i - 1]
        other_way = t in FLIPPED or t == "InteriorWall" and s.get("back")
        cname = built[s["con"]] + (" reversed" if other_way else "")
        add("BuildingSurface:Detailed, %s, %s, %s, %s, , %s, %s, %s, %s, autocalculate, %d,\n%s;" % (sname, etype[t], cname, zn, obc, facing, sun, wind, len(s["poly"]), _v(s["poly"])))
        for j, op in enumerate(s["openings"], 1):
            g = op["glazing"]
            win = op["type"] == "FixedWindow"
            add("FenestrationSurface:Detailed, %s O%d, %s, %s, %s, , autocalculate, , 1, 4,\n%s;" % (sname, j, "Window" if win else "Door", panes[(op["type"], round(g["u"], 3), round(g["shgc"], 3), round(g["vt"], 3))], sname, _v(op["poly"])))
    add("Output:Table:SummaryReports, AllSummary;")
    add("OutputControl:Table:Style, Comma;")
    add("Output:SQLite, SimpleAndTabular;")
    add("Output:Variable, *, Zone Ideal Loads Supply Air Total Heating Energy, RunPeriod;")
    add("Output:Variable, *, Zone Ideal Loads Supply Air Total Cooling Energy, RunPeriod;")
    return "\n\n".join(o) + "\n"


def run(exe: str, idf_text: str, weather: str, folder: str, timeout: int = TIMEOUT) -> dict:
    if not weather or not os.path.isfile(weather) or not weather.lower().endswith(".epw"):
        raise PerformError("An annual run needs a weather file (.epw) for the site.")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "in.idf")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(idf_text)
    t0 = time.time()
    try:
        r = subprocess.run([exe, *(["-x"] if "HVACTemplate:" in idf_text else []), "-w", weather, "-d", folder, path], capture_output=True, text=True, errors="replace", timeout=timeout, cwd=folder)
    except subprocess.TimeoutExpired:
        raise PerformError("EnergyPlus did not finish within %d minutes." % (timeout // 60))
    except OSError as err:
        raise PerformError("EnergyPlus could not be started: %s." % (err.strerror or err))
    err = os.path.join(folder, "eplusout.err")
    errs = open(err, encoding="utf-8", errors="replace").read() if os.path.isfile(err) else ""
    severe = [ln.strip() for ln in errs.splitlines() if "** Severe  **" in ln or "**  Fatal  **" in ln][:8]
    sql = os.path.join(folder, "eplusout.sql")
    if r.returncode != 0 or not os.path.isfile(sql):
        raise PerformError("EnergyPlus stopped: %s" % ("; ".join(severe) or _said(r)))
    res = results(sql)
    res.update({"seconds": round(time.time() - t0, 1), "warnings": errs.count("** Warning **"), "severe": severe, "folder": folder})
    return res


def results(sql: str) -> dict:
    con = sqlite3.connect("file:%s?mode=ro" % sql, uri=True)
    try:
        q = lambda *a: con.execute("SELECT RowName, ColumnName, Units, Value FROM TabularDataWithStrings WHERE ReportName=? AND TableName=?", a).fetchall()
        site = {(r[0], r[1]): r for r in q("AnnualBuildingUtilityPerformanceSummary", "Site and Source Energy")}
        end = q("AnnualBuildingUtilityPerformanceSummary", "End Uses")
        area = {(r[0], r[1]): r for r in q("AnnualBuildingUtilityPerformanceSummary", "Building Area")}

        def num(v):
            try:
                return float(str(v).strip())
            except ValueError:
                return 0.0

        uses = {}
        for row, col, unit, val in end:
            if row.startswith("Total") or col in ("Water",) or unit not in ("GJ", "kWh"):
                continue
            g = num(val) * (1.0 if unit == "GJ" else 0.0036)
            if g:
                uses[row] = round(uses.get(row, 0.0) + g * 277.7778, 1)
        total = site.get(("Total Site Energy", "Total Energy"))
        tot_kwh = num(total[3]) * (277.7778 if total and total[2] == "GJ" else 1.0) if total else sum(uses.values())
        a = area.get(("Total Building Area", "Area"))
        floor = num(a[3]) if a else 0.0
        heat = con.execute("SELECT SUM(Value) FROM ReportData JOIN ReportDataDictionary USING (ReportDataDictionaryIndex) WHERE Name='Zone Ideal Loads Supply Air Total Heating Energy'").fetchone()[0] or 0.0
        cool = con.execute("SELECT SUM(Value) FROM ReportData JOIN ReportDataDictionary USING (ReportDataDictionaryIndex) WHERE Name='Zone Ideal Loads Supply Air Total Cooling Energy'").fetchone()[0] or 0.0
        return {"site_energy_kwh": round(tot_kwh, 1), "floor_area_m2": round(floor, 1), "intensity_kwh_m2": round(tot_kwh / floor, 1) if floor else None,
                "heating_kwh": round(heat / 3.6e6, 1) or uses.get("Heating", 0.0), "cooling_kwh": round(cool / 3.6e6, 1) or uses.get("Cooling", 0.0), "end_uses_kwh": uses}
    finally:
        con.close()
