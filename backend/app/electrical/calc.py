import math

SECTIONS = (1.0, 1.5, 2.5, 4.0, 6.0, 10.0, 16.0, 25.0, 35.0, 50.0, 70.0, 95.0, 120.0, 150.0, 185.0, 240.0, 300.0, 400.0, 500.0, 630.0)
BREAKERS = (6, 10, 13, 16, 20, 25, 32, 40, 50, 63, 80, 100, 125, 160, 200, 250, 315, 400, 500, 630, 800, 1000, 1250, 1600)
RESISTIVITY = {"copper": 23.7, "aluminium": 37.6}
REACTANCE = 0.08
FAULT_K = {("copper", "pvc"): 115.0, ("copper", "xlpe"): 143.0, ("aluminium", "pvc"): 76.0, ("aluminium", "xlpe"): 94.0}
FAULT_K_LARGE = {("copper", "pvc"): 103.0, ("aluminium", "pvc"): 68.0}
LARGE = 300.0
CONDUIT_FILL = {1: 53.0, 2: 31.0}


def current(watts: float, pf: float, phases: int, volts: float, phase_volts: float) -> float:
    return watts / (math.sqrt(3.0) * volts * pf) if phases == 3 else watts / (phase_volts * pf)


def drop(amps: float, metres: float, size: float, pf: float, phases: int, material: str = "copper") -> float:
    r = RESISTIVITY[material] / size
    x = REACTANCE if size >= 50.0 else 0.0
    return (math.sqrt(3.0) if phases == 3 else 2.0) * amps * (r * pf + x * math.sqrt(max(0.0, 1.0 - pf * pf))) * metres / 1000.0


def fault_size(amps: float, seconds: float, material: str = "copper", insulation: str = "pvc") -> float:
    kind = (material, insulation)
    heat = amps * math.sqrt(seconds)
    size = heat / FAULT_K[kind]
    return heat / FAULT_K_LARGE.get(kind, FAULT_K[kind]) if size > LARGE else size


def carries(E: dict, cable: dict, phases: int, size: float | None = None):
    t = E["tables"].get(cable.get("table") or "")
    if t is None:
        return None
    row = next((r for r in t["rows"] if abs(r[0] - (size or cable["size"])) < 1e-9), None)
    return row[2 if phases == 3 else 1] * float(cable.get("factor") or 1.0) if row else None


def outside(E: dict, cable: dict, phases: int) -> float:
    t = E["tables"].get(cable.get("table") or "")
    row = next((r for r in t["rows"] if abs(r[0] - cable["size"]) < 1e-9), None) if t else None
    if row and row[3]:
        return row[3]
    core = math.sqrt(4.0 * cable["size"] / math.pi) * 1.15 + 2.0 * (0.7 if cable["size"] <= 6 else 1.0)
    return core * (2.7 if phases == 3 else 2.16) + 2.0 * 1.5


def _way(a, b) -> float:
    return (abs(a[0] - b[0]) + abs(a[1] - b[1]) + abs(a[2] - b[2])) / 1000.0


def chain(E: dict, c: dict) -> list:
    at = E["panels"][c["panel"]]["at"]
    left = [E["devices"][i] for i in c["devices"] if i in E["devices"]]
    out = []
    while left:
        d = min(left, key=lambda d: (_way(at, d["at"]), d["id"]))
        out.append((d, _way(at, d["at"])))
        at = d["at"]
        left.remove(d)
    return out


def _demand(E: dict, d: dict) -> float:
    return d["load"] * float(E["demand"].get(d["kind"], 1.0))


def circuit(E: dict, c: dict) -> dict:
    s = E["settings"]
    p = E["panels"][c["panel"]]
    legs = chain(E, c)
    slack = 1.0 + s["slack"] / 100.0
    rise = sum(n for _d, n in legs)
    length = float(c.get("length") or 0.0) or rise * slack
    stretch = length / rise if rise > 1e-9 else 0.0
    watts = sum(d["load"] for d, _n in legs)
    used = sum(_demand(E, d) for d, _n in legs)
    q = sum(_demand(E, d) * math.tan(math.acos(d["pf"])) for d, _n in legs)
    pf = used / math.hypot(used, q) if used > 0 else 1.0
    amps = current(used, pf, c["phases"], s["voltage"], s["phase_voltage"]) if used > 0 else 0.0
    lost, left = 0.0, used
    for d, n in legs:
        if left > 0:
            lost += drop(current(left, pf, c["phases"], s["voltage"], s["phase_voltage"]), n * stretch, c["cable"]["size"], pf, c["phases"], c["cable"]["material"])
        left -= _demand(E, d)
    volts = s["voltage"] if c["phases"] == 3 else s["phase_voltage"]
    pct = lost / volts * 100.0
    limit = s["drop_light"] if c["use"] == "light" else s["drop_power"]
    iz = carries(E, c["cable"], c["phases"])
    notes = []
    if not legs:
        notes.append("feeds nothing")
    if amps > c["breaker"] + 1e-9:
        notes.append("draws %.1f A through a %g A breaker" % (amps, c["breaker"]))
    if iz is not None and iz < c["breaker"] - 1e-9:
        notes.append("the cable carries %.1f A, less than its %g A breaker" % (iz, c["breaker"]))
    if iz is None and c["cable"].get("table"):
        notes.append("the current table has no %g mm² row" % c["cable"]["size"])
    return {"id": c["id"], "name": c["name"], "panel": c["panel"], "panel_name": p["name"], "phases": c["phases"], "phase": c["phase"], "use": c["use"], "devices": len(legs), "device_ids": [d["id"] for d, _n in legs], "load_w": round(watts, 1), "demand_w": round(used, 1), "pf": round(pf, 3), "amps": round(amps, 2), "breaker": c["breaker"],
            "cable": "%g mm² %s %s" % (c["cable"]["size"], c["cable"]["material"], c["cable"]["insulation"]), "size": c["cable"]["size"], "length_m": round(length, 2), "drop_v": round(lost, 3), "drop_percent": round(pct, 3), "limit_percent": limit, "carries": round(iz, 1) if iz is not None else "", "notes": notes}


def report(E: dict) -> dict:
    s = E["settings"]
    rows = {c["id"]: circuit(E, c) for c in E["circuits"].values()}
    done: dict = {}

    def load(pid: str) -> dict:
        if pid in done:
            return done[pid]
        p = E["panels"][pid]
        w, used, q = {k: 0.0 for k in "ABC"}, {k: 0.0 for k in "ABC"}, 0.0
        for r in rows.values():
            if r["panel"] != pid:
                continue
            for k in r["phase"]:
                w[k] += r["load_w"] / len(r["phase"])
                used[k] += r["demand_w"] / len(r["phase"])
            q += r["demand_w"] * math.tan(math.acos(min(1.0, r["pf"])))
        for o in E["panels"].values():
            if o["fed_by"] == pid:
                sub = load(o["id"])
                for k in "ABC":
                    w[k] += sub["w"][k]
                    used[k] += sub["used"][k]
                q += sub["q"]
        done[pid] = {"w": w, "used": used, "q": q}
        return done[pid]

    panels = []
    by_id = {}
    for p in E["panels"].values():
        x = load(p["id"])
        total = sum(x["used"].values())
        pf = total / math.hypot(total, x["q"]) if total > 0 else 1.0
        per = {k: x["used"][k] / (s["phase_voltage"] * pf) for k in "ABC"}
        amps = max(per.values())
        up = E["panels"].get(p["fed_by"])
        length = float(p.get("length") or 0.0) or (_way(up["at"], p["at"]) * (1.0 + s["slack"] / 100.0) if up else 0.0)
        lost = drop(amps, length, p["cable"]["size"], pf, p["phases"], p["cable"]["material"]) if up or length else 0.0
        pct = lost / (s["voltage"] if p["phases"] == 3 else s["phase_voltage"]) * 100.0
        mean = sum(per.values()) / 3.0
        iz = carries(E, p["cable"], p["phases"])
        notes = []
        if amps > p["main"] + 1e-9:
            notes.append("draws %.1f A through a %g A main" % (amps, p["main"]))
        if iz is not None and iz < p["main"] - 1e-9:
            notes.append("the feeder carries %.1f A, less than its %g A main" % (iz, p["main"]))
        by_id[p["id"]] = {"id": p["id"], "name": p["name"], "phases": p["phases"], "fed_by": p["fed_by"], "fed_from": up["name"] if up else "", "ways": sum(1 for r in rows.values() if r["panel"] == p["id"]), "spaces": p["spaces"], "main": p["main"], "load_w": round(sum(x["w"].values()), 1), "demand_w": round(total, 1), "pf": round(pf, 3),
                          "a_w": round(x["used"]["A"], 1), "b_w": round(x["used"]["B"], 1), "c_w": round(x["used"]["C"], 1), "amps": round(amps, 2), "unbalance_percent": round((max(per.values()) - mean) / mean * 100.0, 1) if mean > 0 and p["phases"] == 3 else 0.0, "cable": "%g mm² %s %s" % (p["cable"]["size"], p["cable"]["material"], p["cable"]["insulation"]),
                          "length_m": round(length, 2), "drop_v": round(lost, 3), "own_drop_percent": round(pct, 3), "carries": round(iz, 1) if iz is not None else "", "notes": notes}
        panels.append(by_id[p["id"]])

    def upstream(pid: str) -> float:
        return by_id[pid]["own_drop_percent"] + (upstream(by_id[pid]["fed_by"]) if by_id[pid]["fed_by"] else 0.0)

    for p in panels:
        p["drop_percent"] = round(upstream(p["id"]), 3)
    problems = []
    for r in rows.values():
        r["total_drop_percent"] = round(r["drop_percent"] + upstream(r["panel"]), 3)
        if r["total_drop_percent"] > r["limit_percent"] + 1e-9:
            r["notes"].append("loses %.2f %%, over the %g %% limit" % (r["total_drop_percent"], r["limit_percent"]))
        for n in r["notes"]:
            problems.append({"id": r["id"], "text": "%s %s: %s." % (r["panel_name"], r["name"], n)})
        r["note"] = "; ".join(r["notes"])
    for p in panels:
        for n in p["notes"]:
            problems.append({"id": p["id"], "text": "%s: %s." % (p["name"], n)})
        p["note"] = "; ".join(p["notes"])
    wired = {i for c in E["circuits"].values() for i in c["devices"]}
    loose = [d["id"] for d in E["devices"].values() if d["id"] not in wired and d["load"] > 0]
    if loose:
        problems.append({"id": loose[0], "text": "%d devices are on no circuit." % len(loose), "ids": loose})
    ways = []
    for w in E["ways"].values():
        cables = [outside(E, (E["circuits"].get(c) or E["panels"][c])["cable"], (E["circuits"].get(c) or E["panels"][c])["phases"]) for c in w["circuits"] if c in E["circuits"] or c in E["panels"]]
        used = sum(math.pi * d * d / 4.0 for d in cables)
        room = math.pi * w["inner"] ** 2 / 4.0 if w["kind"] == "conduit" else w["w"] * w["h"]
        cap = CONDUIT_FILL.get(len(cables), 40.0) if w["kind"] == "conduit" else s["fill_tray"]
        fill = used / room * 100.0
        ways.append({"id": w["id"], "kind": w["kind"], "size": "%g mm" % w["d"] if w["kind"] == "conduit" else "%g x %g mm" % (w["w"], w["h"]), "length_m": round(sum(math.dist(a, b) for a, b in zip(w["path"], w["path"][1:])) / 1000.0, 2), "circuits": w["circuits"], "fill_percent": round(fill, 1), "limit_percent": cap})
        if fill > cap + 1e-9:
            problems.append({"id": w["id"], "text": "%s is %.0f %% full, over %g %%." % (w["id"], fill, cap)})
    return {"circuits": list(rows.values()), "panels": panels, "ways": ways, "loose": loose, "problems": problems}


def _pick(E: dict, cable: dict, phases: int, breaker: float, fits, fault: float, seconds: float) -> tuple:
    least = fault_size(fault, seconds, cable["material"], cable["insulation"]) if fault > 0 else 0.0
    why = "smallest size"
    for size in SECTIONS:
        if size < 1.5 or size + 1e-9 < least:
            why = "short circuit" if size + 1e-9 < least else why
            continue
        iz = carries(E, cable, phases, size)
        if cable.get("table") and (iz is None or iz + 1e-9 < breaker):
            why = "current"
            continue
        if fits(size):
            return size, why
        why = "voltage drop"
    raise ValueError("No single cable up to 630 mm² is enough; split the load or shorten the run.")


def size_circuit(E: dict, c: dict, fault: float = 0.0, seconds: float = 0.1) -> dict:
    was = dict(c["cable"])
    r = circuit(E, c)
    c["breaker"] = float(next((b for b in BREAKERS if b + 1e-9 >= max(r["amps"], 6.0)), BREAKERS[-1]))
    up = next(p for p in report(E)["panels"] if p["id"] == c["panel"])["drop_percent"]

    def fits(size: float) -> bool:
        c["cable"]["size"] = size
        x = circuit(E, c)
        return x["drop_percent"] + up <= x["limit_percent"] + 1e-9

    try:
        size, why = _pick(E, c["cable"], c["phases"], c["breaker"], fits, fault, seconds)
    except ValueError:
        c["cable"] = was
        raise
    c["cable"]["size"] = size
    x = circuit(E, c)
    return {"id": c["id"], "size": size, "breaker": c["breaker"], "decided_by": why, "drop_percent": round(x["drop_percent"] + up, 3), "current_checked": bool(c["cable"].get("table"))}


def balance(E: dict, pid: str) -> dict:
    own = [c for c in E["circuits"].values() if c["panel"] == pid]
    loads = {k: 0.0 for k in "ABC"}
    val = {c["id"]: sum(_demand(E, E["devices"][i]) for i in c["devices"] if i in E["devices"]) for c in own}
    for c in own:
        if c["phases"] == 3:
            for k in loads:
                loads[k] += val[c["id"]] / 3.0
    if E["panels"][pid]["phases"] == 3:
        for c in sorted((c for c in own if c["phases"] == 1), key=lambda c: -val[c["id"]]):
            k = min(loads, key=lambda k: (loads[k], k))
            c["phase"] = k
            loads[k] += val[c["id"]]
    return {"panel": pid, "a_w": round(loads["A"], 1), "b_w": round(loads["B"], 1), "c_w": round(loads["C"], 1)}


def lay(E: dict, cid: str) -> list:
    c = E["circuits"][cid]
    at = E["panels"][c["panel"]]["at"]
    out = []
    for d, _n in chain(E, c):
        out.append((list(at), list(d["at"])))
        at = d["at"]
    return out
