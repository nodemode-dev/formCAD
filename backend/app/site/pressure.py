import math

import numpy as np

from app.site.tin import SiteError

G = 9.81
NODES = ("junction", "reservoir", "tank")
LINKS = ("pipe", "pump")


def blank() -> dict:
    return {"nodes": {}, "links": {}, "pattern": [], "formula": "hw"}


def net_of(St: dict) -> dict:
    return St.setdefault("water", blank())


def add_node(St: dict, raw: dict) -> dict:
    from app.site.store import new_id, tin_of
    from app.site.tin import sample

    W = net_of(St)
    k = str(raw.get("kind") or "junction")
    if k not in NODES:
        raise SiteError("A water node is a junction, a reservoir or a tank.")
    if not raw.get("at"):
        raise SiteError("A water node needs a place [x, y].")
    at = [float(raw["at"][0]), float(raw["at"][1])]
    z = raw.get("z")
    if z in (None, ""):
        sid = next((s for s, r in St["surfaces"].items() if not r.get("hidden")), "")
        g = sample(tin_of(St, sid), np.array([at]))[0] if sid else np.nan
        z = 0.0 if np.isnan(g) else float(g) - (0.0 if k != "junction" else float(raw.get("cover") or 1000.0))
    nid = str(raw.get("id") or "") or new_id(St, {"junction": "N", "reservoir": "RS", "tank": "TK"}[k])
    n = {"id": nid, "kind": k, "name": str(raw.get("name") or nid)[:40], "at": at, "z": float(z)}
    if k == "junction":
        n["demand_l_s"] = float(raw.get("demand_l_s") or 0.0)
        n["least_m"] = float(raw["least_m"]) if raw.get("least_m") not in (None, "") else None
    elif k == "reservoir":
        n["head_m"] = float(raw["head_m"]) if raw.get("head_m") not in (None, "") else float(z) / 1000.0
    else:
        n.update(diameter_m=float(raw.get("diameter_m") or 10.0), level_m=float(raw.get("level_m") or 3.0), low_m=float(raw.get("low_m") or 0.0), high_m=float(raw.get("high_m") or 6.0))
        if not n["low_m"] <= n["level_m"] <= n["high_m"] or n["diameter_m"] <= 0:
            raise SiteError("A tank's level lies between its lowest and highest level.")
    W["nodes"][nid] = n
    return n


def add_link(St: dict, raw: dict) -> dict:
    from app.site.store import new_id

    W = net_of(St)
    k = str(raw.get("kind") or "pipe")
    a, b = str(raw.get("from") or ""), str(raw.get("to") or "")
    if k not in LINKS:
        raise SiteError("A water link is a pipe or a pump.")
    if a not in W["nodes"] or b not in W["nodes"] or a == b:
        raise SiteError("A %s runs from one water node to another." % k)
    lid = str(raw.get("id") or "") or new_id(St, "W" if k == "pipe" else "PU")
    L = {"id": lid, "kind": k, "from": a, "to": b, "open": bool(raw.get("open", True))}
    if k == "pipe":
        L.update(diameter=float(raw.get("diameter") or 150.0), rough=float(raw.get("rough") or (130.0 if W["formula"] == "hw" else 0.1)), minor=float(raw.get("minor") or 0.0), check=bool(raw.get("check")))
        L["length_m"] = float(raw["length_m"]) if raw.get("length_m") not in (None, "") else None
        if L["diameter"] <= 0 or L["rough"] <= 0:
            raise SiteError("A pipe has a diameter and a roughness above zero.")
    else:
        pts = [[float(q), float(h)] for q, h in raw.get("curve") or []]
        if not pts:
            raise SiteError("A pump has a curve: one point of flow in l/s and head in m, or three.")
        L["curve"] = pts
        pump(pts)
        L["efficiency"] = float(raw.get("efficiency") or 75.0)
    W["links"][lid] = L
    return L


def pump(pts: list) -> tuple:
    p = sorted(pts)
    if len(p) == 1:
        q, h = p[0]
        if q <= 0 or h <= 0:
            raise SiteError("A pump point has a flow and a head above zero.")
        return 4.0 / 3.0 * h, h / 3.0 / (q / 1000.0) ** 2, 2.0
    if len(p) != 3 or p[0][0] != 0 or not p[0][1] > p[1][1] > p[2][1]:
        raise SiteError("Three pump points start at no flow, and their heads fall as the flow rises.")
    h0, (q1, h1), (q2, h2) = p[0][1], p[1], p[2]
    n = math.log((h0 - h2) / (h0 - h1)) / math.log(q2 / q1)
    if not 0 < n <= 20:
        raise SiteError("No pump curve runs through those three points.")
    return h0, (h0 - h1) / (q1 / 1000.0) ** n, n


def friction(re: float, rel: float) -> float:
    if re < 2000.0:
        return 64.0 / max(re, 1e-9)
    f = 0.25 / math.log10(rel / 3.7 + 5.74 / re ** 0.9) ** 2
    for _ in range(30):
        x = -2.0 * math.log10(rel / 3.7 + 2.51 / (re * math.sqrt(f)))
        g = 1.0 / (x * x)
        if abs(g - f) < 1e-14:
            break
        f = g
    return f


def _loss(L: dict, q: float, length: float, formula: str, nu: float) -> tuple:
    if L["kind"] == "pump":
        h0, r, n = pump(L["curve"])
        if q < 0:
            return -h0 + 1e8 * q, 1e8
        a = max(q, 1e-6)
        return -(h0 - r * a ** n), max(n * r * a ** (n - 1.0), 1e-6)
    D = L["diameter"] / 1000.0
    A = math.pi * D * D / 4.0
    m = L["minor"] / (2.0 * G * A * A)
    aq = abs(q)
    if formula == "hw":
        r = 10.6744 * length / (L["rough"] ** 1.852 * D ** 4.871)
        g = 1.852 * r * max(aq, 1e-7) ** 0.852 + 2.0 * m * aq
        h = r * aq ** 1.852 + m * aq * aq
    else:
        v = aq / A
        f = friction(max(v * D / nu, 1.0), L["rough"] / 1000.0 / D)
        r = f * length / D / (2.0 * G * A * A)
        h = (r + m) * aq * aq
        g = max(2.0 * (r + m) * aq, 1e-6)
    if L.get("check") and q < 0:
        return -h + 1e8 * q, g + 1e8
    return math.copysign(h, q), max(g, 1e-9)


def solve(W: dict, levels: dict | None = None, factor: float = 1.0, shut: set | None = None, start: dict | None = None, part: bool = False) -> dict:
    from scipy.sparse import coo_matrix, diags
    from scipy.sparse.linalg import spsolve

    nodes, formula, nu = W["nodes"], W.get("formula") or "hw", float(W.get("viscosity") or 1.0e-6)
    links = [L for L in W["links"].values() if L["open"] and L["id"] not in (shut or ())]
    fixed = {k: n["head_m"] for k, n in nodes.items() if n["kind"] == "reservoir"}
    fixed.update({k: n["z"] / 1000.0 + (levels or {}).get(k, n["level_m"]) for k, n in nodes.items() if n["kind"] == "tank"})
    if not fixed:
        raise SiteError("A pressure network needs a reservoir or a tank to feed it.")
    if not links and part:
        return {"heads": dict(fixed), "flows": {}, "loss": {}, "lengths": {}, "iterations": 0, "dry": [k for k, n in nodes.items() if n["kind"] == "junction"]}
    if not links:
        raise SiteError("The pressure network has no open pipes.")
    reach, more = set(fixed), True
    while more:
        more = False
        for L in links:
            if (L["from"] in reach) != (L["to"] in reach):
                reach |= {L["from"], L["to"]}
                more = True
    dry = [k for k, n in nodes.items() if n["kind"] == "junction" and k not in reach]
    if not part and any(nodes[k]["demand_l_s"] for k in dry):
        raise SiteError("No open pipe leads water to %s." % ", ".join(k for k in dry if nodes[k]["demand_l_s"]))
    free = [k for k, n in nodes.items() if n["kind"] == "junction" and k in reach]
    ix = {k: i for i, k in enumerate(free)}
    links = [L for L in links if L["from"] in reach and L["to"] in reach]
    m, n = len(links), len(free)
    lens = [L.get("length_m") or math.dist(nodes[L["from"]]["at"], nodes[L["to"]]["at"]) / 1000.0 for L in links] if m else []
    if any(L["kind"] == "pipe" and x <= 0 for L, x in zip(links, lens)):
        raise SiteError("A pipe between two nodes on the same place needs a length.")
    I, J, X = [], [], []
    hf = np.zeros(m)
    for k, L in enumerate(links):
        for end, s in ((L["from"], 1.0), (L["to"], -1.0)):
            if end in ix:
                I.append(k)
                J.append(ix[end])
                X.append(s)
            else:
                hf[k] += s * fixed[end]
    A = coo_matrix((X, (I, J)), shape=(m, n)).tocsr()
    d = np.array([nodes[k]["demand_l_s"] / 1000.0 * factor for k in free])
    q = np.array([(start or {}).get(L["id"], (L["curve"][0][0] or L["curve"][-1][0]) / 1000.0 if L["kind"] == "pump" else math.pi * (L["diameter"] / 1000.0) ** 2 / 4.0 * 0.3) for L in links])
    H = np.zeros(n)
    err = 1.0
    for it in range(1, 201):
        hg = [_loss(L, float(x), z, formula, nu) for L, x, z in zip(links, q, lens)]
        h, g = np.array([a for a, _ in hg]), np.array([b for _, b in hg])
        w = 1.0 / g
        if n:
            K = (A.T @ diags(w) @ A).tocsc()
            rhs = -d - A.T @ q + A.T @ (w * (h - hf))
            H = np.atleast_1d(spsolve(K, rhs))
            dq = w * (A @ H + hf - h)
        else:
            dq = w * (hf - h)
        step = 1.0 if it < 40 else 0.5
        q = q + dq * step
        err = float(np.abs(dq).sum() / max(np.abs(q).sum(), 1e-4 * m))
        if err < 1e-9:
            break
    if not np.isfinite(H).all() or err > 1e-5:
        raise SiteError("The pressure network did not settle; check for a closed-off part or an undersized pump.")
    heads = {**fixed, **{k: float(H[i]) for k, i in ix.items()}}
    return {"heads": heads, "flows": {L["id"]: float(x) for L, x in zip(links, q)}, "loss": {L["id"]: float(_loss(L, float(x), z, formula, nu)[0]) for L, x, z in zip(links, q, lens)}, "lengths": {L["id"]: z for L, z in zip(links, lens)}, "iterations": it, "dry": dry}


def report(W: dict, r: dict, factor: float = 1.0, least: float = 0.0) -> dict:
    nodes, rows, links = W["nodes"], [], []
    for k, n in nodes.items():
        if k not in r["heads"]:
            continue
        p = r["heads"][k] - n["z"] / 1000.0
        need = n.get("least_m") if n.get("least_m") is not None else least
        rows.append({"id": k, "kind": n["kind"], "head_m": round(r["heads"][k], 3), "pressure_m": round(p, 3), "pressure_kpa": round(p * 9.81, 1), "demand_l_s": round(n.get("demand_l_s", 0.0) * factor, 3), "low": bool(n["kind"] == "junction" and p < (need or 0.0))})
    for k, L in W["links"].items():
        if k not in r["flows"]:
            links.append({"id": k, "kind": L["kind"], "from": L["from"], "to": L["to"], "flow_l_s": 0.0, "closed": True})
            continue
        q = r["flows"][k]
        e = {"id": k, "kind": L["kind"], "from": L["from"], "to": L["to"], "flow_l_s": round(q * 1000.0, 3), "head_loss_m": round(r["loss"][k], 4)}
        if L["kind"] == "pipe":
            v = abs(q) / (math.pi * (L["diameter"] / 1000.0) ** 2 / 4.0)
            e.update(diameter=L["diameter"], length_m=round(r["lengths"][k], 2), velocity_m_s=round(v, 3), per_km_m=round(abs(r["loss"][k]) / r["lengths"][k] * 1000.0, 3))
        else:
            e.update(head_m=round(-r["loss"][k], 3), power_kw=round(9.81 * max(q, 0.0) * -r["loss"][k] / (L["efficiency"] / 100.0), 3))
        links.append(e)
    return {"nodes": rows, "links": links, "iterations": r["iterations"], "dry": r["dry"], "low": [x["id"] for x in rows if x["low"]]}


def day(W: dict, hours: float, step: float, least: float = 0.0) -> dict:
    tanks = {k: n for k, n in W["nodes"].items() if n["kind"] == "tank"}
    pat = [float(x) for x in W.get("pattern") or []] or [1.0]
    lv = {k: n["level_m"] for k, n in tanks.items()}
    links = W["links"]
    if not 0 < step <= hours <= 24 * 30:
        raise SiteError("Run for 1 to 720 hours, with a step no longer than the run.")
    rows, t, low, q0 = [], 0.0, {}, None
    while t < hours + 1e-9:
        f = pat[int(t // (24.0 / len(pat)) if len(pat) != 24 else t) % len(pat)]
        shut = set()
        for _ in range(len(tanks) + 1):
            r = solve(W, lv, f, shut, q0, bool(shut))
            flow = {k: sum(r["flows"].get(i, 0.0) * (1 if L["to"] == k else -1) for i, L in links.items() if k in (L["from"], L["to"])) for k in tanks}
            bad = {i for k, n in tanks.items() for i, L in links.items() if k in (L["from"], L["to"]) and i not in shut and ((lv[k] <= n["low_m"] + 1e-9 and flow[k] < -1e-9) or (lv[k] >= n["high_m"] - 1e-9 and flow[k] > 1e-9))}
            if not bad:
                break
            shut |= bad
        q0 = r["flows"]
        rep = report(W, r, f, least)
        for k in rep["low"]:
            low[k] = min(low.get(k, 1e9), next(x["pressure_m"] for x in rep["nodes"] if x["id"] == k))
        none = [k for k in r["dry"] if W["nodes"][k]["demand_l_s"]]
        low.update({k: 0.0 for k in none})
        rows.append({"hour": round(t, 4), "factor": f, "without_water": none, "levels": {k: round(v, 4) for k, v in lv.items()}, "tank_l_s": {k: round(v * 1000.0, 3) for k, v in flow.items()},
                     "lowest_m": round(min((x["pressure_m"] for x in rep["nodes"] if x["kind"] == "junction"), default=0.0), 3), "pumps_kw": round(sum(x.get("power_kw", 0.0) for x in rep["links"]), 3)})
        go = min(step, hours - t) if hours - t > 1e-9 else step
        for k, n in tanks.items():
            A = math.pi * n["diameter_m"] ** 2 / 4.0
            if abs(flow[k]) > 1e-12:
                room = (n["high_m"] - lv[k]) if flow[k] > 0 else (lv[k] - n["low_m"])
                full = room * A / abs(flow[k]) / 3600.0
                if 1e-6 < full < go:
                    go = full
        for k, n in tanks.items():
            A = math.pi * n["diameter_m"] ** 2 / 4.0
            lv[k] = min(max(lv[k] + flow[k] * go * 3600.0 / A, n["low_m"]), n["high_m"])
        t += go
        if len(rows) > 20000:
            raise SiteError("The run takes more than 20,000 steps; use a longer step.")
    return {"rows": rows, "low": {k: round(v, 3) for k, v in low.items()}, "energy_kwh": round(sum(a["pumps_kw"] * (b["hour"] - a["hour"]) for a, b in zip(rows, rows[1:])), 3)}


def remove(St: dict, oid: str) -> dict:
    W = net_of(St)
    if oid in W["links"]:
        del W["links"][oid]
    elif oid in W["nodes"]:
        del W["nodes"][oid]
        for k in [k for k, L in W["links"].items() if oid in (L["from"], L["to"])]:
            del W["links"][k]
    else:
        raise KeyError("The pressure network has no %s." % oid)
    return {"removed": oid}
