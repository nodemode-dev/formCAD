import glob
import os
import re
import shutil
import sqlite3
import subprocess
import time

from app.perform import constructions as C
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


def find(configured: str = "") -> dict:
    for p in ([configured] if configured else []) + _search():
        if p and os.path.isfile(p) and os.access(p, os.X_OK):
            try:
                r = subprocess.run([p, "--version"], capture_output=True, text=True, timeout=30)
            except (OSError, subprocess.TimeoutExpired):
                continue
            m = re.search(r"Version\s+(\d+)\.(\d+)\.(\d+)", r.stdout + r.stderr)
            if not m:
                continue
            ver = tuple(int(x) for x in m.groups())
            root = os.path.dirname(os.path.realpath(p))
            weather = sorted(glob.glob(os.path.join(root, "WeatherData", "*.epw")))
            return {"path": p, "version": "%d.%d.%d" % ver, "major_minor": "%d.%d" % ver[:2], "supported": ver >= (9, 6, 0), "weather": weather}
    return {"path": None}


def _v(p: list) -> str:
    return ",\n".join("    %.4f, %.4f, %.4f" % (x / 1000.0, y / 1000.0, z / 1000.0) for x, y, z in p)


def idf(tm: dict, version: str, name: str = "FormCAD building", north: float = 0.0, setpoints=(20.0, 24.0)) -> str:
    o = []
    add = o.append
    add("Version, %s;" % version)
    add("SimulationControl, No, No, No, No, Yes;")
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
    for k, m in C.MATERIALS.items():
        add("Material, %s, MediumRough, %.4f, %.4f, %.1f, %.1f, 0.9, 0.7, 0.7;" % (m["name"], m["thickness"], m["k"], m["rho"], m["cp"]))
    add("WindowMaterial:SimpleGlazingSystem, %s, %.3f, %.3f, %.3f;" % (C.GLAZING["name"], C.GLAZING["u"], C.GLAZING["shgc"], C.GLAZING["vt"]))
    done = set()
    for t, (cname, layers) in C.CONSTRUCTIONS.items():
        if cname in done:
            continue
        done.add(cname)
        add("Construction, %s, %s;" % (cname, ", ".join(C.MATERIALS[m]["name"] for m in layers)))
    add("Construction, Window, %s;" % C.GLAZING["name"])
    etype = {"ExteriorWall": "Wall", "UndergroundWall": "Wall", "InteriorWall": "Wall", "Roof": "Roof", "Ceiling": "Ceiling", "InteriorFloor": "Floor", "SlabOnGrade": "Floor", "RaisedFloor": "Floor"}
    for z in tm["zones"]:
        zn = "Z_" + z["id"]
        add("Zone, %s, 0, 0, 0, 0, 1, 1, autocalculate, autocalculate;" % zn)
        add("People, %s people, %s, Occupancy, People/Area, , 0.05, , 0.3, autocalculate, Activity;" % (zn, zn))
        add("Lights, %s lights, %s, Occupancy, Watts/Area, , 8, , 0, 0.37, 0.18, 0;" % (zn, zn))
        add("ElectricEquipment, %s equipment, %s, Occupancy, Watts/Area, , 10, , 0, 0.5, 0;" % (zn, zn))
        add("ZoneInfiltration:DesignFlowRate, %s infiltration, %s, Always on, AirChanges/Hour, , , , 0.3, 1, 0, 0, 0;" % (zn, zn))
        add("ZoneControl:Thermostat, %s thermostat, %s, Dual setpoint control, ThermostatSetpoint:DualSetpoint, %s setpoints;" % (zn, zn, zn))
        add("ThermostatSetpoint:DualSetpoint, %s setpoints, Heating setpoint, Cooling setpoint;" % zn)
        add("ZoneHVAC:IdealLoadsAirSystem, %s ideal loads, , %s supply node;" % (zn, zn))
        add("ZoneHVAC:EquipmentList, %s equipment list, SequentialLoad, ZoneHVAC:IdealLoadsAirSystem, %s ideal loads, 1, 1, , ;" % (zn, zn))
        add("ZoneHVAC:EquipmentConnections, %s, %s equipment list, %s supply node, , %s air node, %s return node;" % (zn, zn, zn, zn, zn))
    for i, s in enumerate(tm["surfaces"], 1):
        zn = "Z_" + s["zone"]
        t = s["type"]
        if t in ("InteriorWall", "Ceiling", "InteriorFloor"):
            obc, sun, wind = "Adiabatic", "NoSun", "NoWind"
        elif t in ("SlabOnGrade", "UndergroundWall"):
            obc, sun, wind = "Ground", "NoSun", "NoWind"
        else:
            obc, sun, wind = "Outdoors", "SunExposed", "WindExposed"
        sname = "S%d %s" % (i, t)
        add("BuildingSurface:Detailed, %s, %s, %s, %s, , %s, , %s, %s, autocalculate, %d,\n%s;" % (sname, etype[t], C.CONSTRUCTIONS[t][0], zn, obc, sun, wind, len(s["poly"]), _v(s["poly"])))
        for j, op in enumerate(s["openings"], 1):
            win = op["type"] == "FixedWindow"
            add("FenestrationSurface:Detailed, %s O%d, %s, %s, %s, , autocalculate, , 1, 4,\n%s;" % (sname, j, "Window" if win else "Door", "Window" if win else C.CONSTRUCTIONS["Door"][0], sname, _v(op["poly"])))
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
        r = subprocess.run([exe, "-w", weather, "-d", folder, path], capture_output=True, text=True, timeout=timeout, cwd=folder)
    except subprocess.TimeoutExpired:
        raise PerformError("EnergyPlus did not finish within %d minutes." % (timeout // 60))
    err = os.path.join(folder, "eplusout.err")
    errs = open(err, encoding="utf-8", errors="replace").read() if os.path.isfile(err) else ""
    severe = [ln.strip() for ln in errs.splitlines() if "** Severe  **" in ln or "**  Fatal  **" in ln][:8]
    sql = os.path.join(folder, "eplusout.sql")
    if r.returncode != 0 or not os.path.isfile(sql):
        raise PerformError("EnergyPlus stopped: %s" % ("; ".join(severe) or (r.stderr or r.stdout)[-400:]))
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
                "heating_kwh": round(heat / 3.6e6, 1), "cooling_kwh": round(cool / 3.6e6, 1), "end_uses_kwh": uses}
    finally:
        con.close()
