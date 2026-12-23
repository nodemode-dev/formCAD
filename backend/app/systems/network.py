import math

import numpy as np

from app.systems import losses as L

TOL = 12.0
REACH = 80.0
SOURCES = {"supply": ("air handler", "fan"), "return": ("air handler", "fan"), "exhaust": ("air handler", "fan"), "heating": ("boiler", "tank", "pump"), "chilled": ("chiller", "tank", "pump"),
           "domestic": ("tank", "boiler", "pump"), "sprinkler": ("pump", "tank"), "drainage": ("outlet", "tank")}
INWARD = ("return", "exhaust", "drainage")
INLINE = ("valve", "damper")
ENDS = ("terminal", "fixture", "radiator", "sprinkler")
FAST = {"duct": 9.0, "pipe": 2.0}
TEMPERATURE = {"supply": 16.0, "return": 22.0, "exhaust": 22.0, "heating": 70.0, "chilled": 7.0, "domestic": 55.0, "drainage": 20.0, "sprinkler": 20.0}


def _unit(v):
    n = math.sqrt(sum(c * c for c in v)) or 1.0
    return [c / n for c in v]


def _angle(u, v) -> float:
    return math.degrees(math.acos(max(-1.0, min(1.0, sum(a * b for a, b in zip(u, v))))))


def _holds(e: dict, p, reach: float = REACH) -> bool:
    return abs(p[0] - e["at"][0]) <= e["size"][0] / 2.0 + reach and abs(p[1] - e["at"][1]) <= e["size"][1] / 2.0 + reach and e["at"][2] - reach <= p[2] <= e["at"][2] + e["size"][2] + reach


def _on(a, b, p):
    d = [b[i] - a[i] for i in range(3)]
    n = sum(c * c for c in d)
    t = sum((p[i] - a[i]) * d[i] for i in range(3)) / n
    q = [a[i] + d[i] * t for i in range(3)]
    return t, math.dist(q, p)


class Net:
    def __init__(self, S: dict, sys_id: str):
        self.S = S
        self.sys = S["systems"][sys_id]
        self.inward = self.sys["type"] in INWARD
        self.runs = [r for r in S["runs"].values() if r["system"] == sys_id]
        self.gear = [e for e in S["equipment"].values() if e["system"] == sys_id or e["kind"] in ("air handler", "tank")]
        self.nodes: list = []
        self.edges: list = []
        self.at: dict = {}
        self._build()

    def _node(self, p) -> int:
        cell = tuple(int(math.floor(c / 50.0)) for c in p)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    for i in self.at.get((cell[0] + dx, cell[1] + dy, cell[2] + dz), ()):
                        if math.dist(self.nodes[i]["p"], p) <= TOL:
                            return i
        self.nodes.append({"p": [float(c) for c in p], "legs": [], "gear": ""})
        self.at.setdefault(cell, []).append(len(self.nodes) - 1)
        return len(self.nodes) - 1

    def _build(self) -> None:
        ends = [(r, k, r["path"][0 if k == 0 else -1]) for r in self.runs for k in (0, 1)]
        for r in self.runs:
            for i, (a, b) in enumerate(zip(r["path"], r["path"][1:])):
                cuts = [(0.0, a), (1.0, b)]
                n = math.dist(a, b)
                for o, _k, p in ends:
                    if o is r:
                        continue
                    t, off = _on(a, b, p)
                    if off <= TOL and TOL / n < t < 1.0 - TOL / n:
                        cuts.append((t, p))
                for e in self.gear:
                    if e["kind"] in INLINE:
                        c = [e["at"][0], e["at"][1], e["at"][2] + e["size"][2] / 2.0]
                        t, off = _on(a, b, c)
                        if off <= max(e["size"]) / 2.0 + REACH and TOL / n < t < 1.0 - TOL / n:
                            cuts.append((t, [a[j] + (b[j] - a[j]) * t for j in range(3)]))
                cuts.sort(key=lambda x: x[0])
                last = self._node(cuts[0][1])
                for _t, p in cuts[1:]:
                    cur = self._node(p)
                    if cur == last:
                        continue
                    self.edges.append({"run": r["id"], "r": r, "seg": i, "a": last, "b": cur, "length": math.dist(self.nodes[last]["p"], self.nodes[cur]["p"]) / 1000.0})
                    last = cur
        by_gear: dict = {}
        for i, nd in enumerate(self.nodes):
            hit = min((e for e in self.gear if _holds(e, nd["p"])), key=lambda e: (e["kind"] in INLINE, math.dist(nd["p"], [e["at"][0], e["at"][1], e["at"][2] + e["size"][2] / 2.0])), default=None)
            if hit is not None:
                nd["gear"] = hit["id"]
                by_gear.setdefault(hit["id"], []).append(i)
        for k, e in enumerate(self.edges):
            self.nodes[e["a"]]["legs"].append(k)
            self.nodes[e["b"]]["legs"].append(k)
        self.by_gear = by_gear
        self.merge = list(range(len(self.nodes)))
        for ids in by_gear.values():
            for i in ids[1:]:
                self.merge[i] = ids[0]
        for g, ids in by_gear.items():
            self.nodes[ids[0]]["gear"] = g

    def away(self, k: int, n: int) -> list:
        e = self.edges[k]
        o = e["b"] if e["a"] == n else e["a"]
        return _unit([self.nodes[o]["p"][i] - self.nodes[n]["p"][i] for i in range(3)])

    def fits(self) -> list:
        if hasattr(self, "_fits"):
            return self._fits
        out = []
        for n, nd in enumerate(self.nodes):
            legs = nd["legs"]
            g = self.S["equipment"].get(nd["gear"])
            if g is not None and g["kind"] in INLINE:
                out.append({"id": g["id"], "node": n, "kind": g["kind"], "legs": legs, "angle": 0.0})
            if len(legs) < 2 or (g is not None and g["kind"] not in INLINE):
                continue
            runs = sorted({self.edges[k]["run"] for k in legs})
            if len(legs) == 2:
                turn = 180.0 - _angle(self.away(legs[0], n), self.away(legs[1], n))
                a, b = self.edges[legs[0]]["r"], self.edges[legs[1]]["r"]
                changed = abs(L.area(a) - L.area(b)) > 1e-7
                if turn < 1.0 and not changed:
                    continue
                kind = "elbow" if turn >= 1.0 else "reducer"
                if len(runs) == 1:
                    ident = "%s-%d" % (runs[0], max(self.edges[k]["seg"] for k in legs))
                else:
                    ident = "+".join(runs)
                out.append({"id": ident, "node": n, "kind": kind, "legs": legs, "angle": round(turn, 1), "changed": changed})
            else:
                out.append({"id": "+".join(runs) if len(runs) > 1 else "%s-x%d" % (runs[0], n), "node": n, "kind": "tee" if len(legs) == 3 else "cross", "legs": legs, "angle": 90.0})
        seen: dict = {}
        for f in out:
            c = seen.get(f["id"], 0)
            seen[f["id"]] = c + 1
            if c:
                f["id"] = "%s.%d" % (f["id"], c + 1)
        self._fits = out
        return out

    def coefficients(self, q) -> list:
        over = self.sys.get("k") or {}
        per = [[] for _ in self.edges]
        for f in self.fits():
            legs = f["legs"]
            given = over.get(f["id"])
            if f["kind"] in INLINE:
                g = self.S["equipment"][f["id"]]
                per[legs[0]].append((f, float(g.get("k") if g.get("k") is not None else L.INLINE_K[f["kind"]]), self.edges[legs[0]]["r"]))
                continue
            if len(legs) == 2:
                into = [k for k in legs if (q[k] > 0) == (self.edges[k]["b"] == f["node"])]
                first = into[0] if len(into) == 1 else legs[0]
                second = legs[1] if legs[0] == first else legs[0]
                a, b = self.edges[first]["r"], self.edges[second]["r"]
                if given is not None:
                    per[second].append((f, float(given), b))
                    continue
                if f["kind"] == "elbow":
                    per[second].append((f, L.elbow(b, q[second], f["angle"], self.sys.get("bends") == "long"), b))
                if f.get("changed"):
                    k, ref = L.step(a, b)
                    per[second if ref is b else first].append((f, k, ref))
                continue
            main = max(legs, key=lambda k: abs(q[k]))
            for k in legs:
                if k == main or abs(q[k]) < 1e-12:
                    continue
                straight = 180.0 - _angle(self.away(main, f["node"]), self.away(k, f["node"])) < 20.0
                r = self.edges[k]["r"]
                c = float(given) if given is not None and not straight else L.leg(r, q[k], straight)
                per[k].append((f, c, r))
                if straight and given is None and L.area(r) > L.area(self.edges[main]["r"]) * 1.0001:
                    s, ref = L.step(self.edges[main]["r"], r)
                    if ref is r:
                        per[k].append((f, s, r))
        return per

    def demand(self) -> dict:
        out: dict = {}
        for g, ids in self.by_gear.items():
            e = self.S["equipment"][g]
            if e["kind"] in ENDS:
                k = 1.0 if self.edges and self.edges[self.nodes[ids[0]]["legs"][0]]["r"]["kind"] == "duct" else 0.001
                out[ids[0]] = out.get(ids[0], 0.0) + float(e.get("flow") or 0.0) * k
        return out

    def sources(self) -> list:
        want = SOURCES[self.sys["type"]]
        order = {k: i for i, k in enumerate(want)}
        found = [(order[self.S["equipment"][g]["kind"]], ids[0]) for g, ids in self.by_gear.items() if self.S["equipment"][g]["kind"] in want]
        if not found:
            return []
        best = min(o for o, _n in found)
        return [n for o, n in found if o == best]


def solve(edges: list, demand: dict, fixed: list, drop, n: int) -> list:
    if not edges or not fixed:
        return [0.0] * len(edges)
    free = [i for i in range(n) if i not in set(fixed) and any(i in e for e in edges)]
    row = {f: i for i, f in enumerate(free)}
    A = np.zeros((len(edges), len(free)))
    for k, (a, b) in enumerate(edges):
        if a in row:
            A[k, row[a]] = 1.0
        if b in row:
            A[k, row[b]] = -1.0
    dem = np.array([demand.get(f, 0.0) for f in free])
    total = sum(abs(v) for v in demand.values()) or 1.0
    q = np.full(len(edges), total / 4.0)
    for step in range(100):
        r = np.array([max(drop(k, q[k]), 1e-9) / max(abs(q[k]), 1e-9 * total) for k in range(len(edges))])
        W = 1.0 / (r if step == 0 else 2.0 * r)
        half = np.zeros(len(edges)) if step == 0 else q / 2.0
        G = A.T @ (W[:, None] * A)
        h = np.linalg.lstsq(G, -dem - A.T @ half, rcond=None)[0]
        new = half + W * (A @ h)
        if step and np.max(np.abs(new - q)) < 1e-10 * total:
            q = new
            break
        q = new
    q[np.abs(q) < 1e-9 * total] = 0.0
    return q.tolist()


def _component(net: Net, start: list) -> set:
    near: dict = {}
    for e in net.edges:
        a, b = net.merge[e["a"]], net.merge[e["b"]]
        near.setdefault(a, set()).add(b)
        near.setdefault(b, set()).add(a)
    seen, todo = set(start), list(start)
    while todo:
        for m in near.get(todo.pop(), ()):
            if m not in seen:
                seen.add(m)
                todo.append(m)
    return seen


def analyse(S: dict, sys_id: str) -> dict:
    net = Net(S, sys_id)
    kind = net.sys["type"]
    if kind == "drainage":
        return _waste(net)
    src = net.sources()
    reach = _component(net, src)
    demand = net.demand()
    problems = []
    if net.runs and not src:
        problems.append({"id": sys_id, "text": "Nothing feeds this system: connect %s." % " or ".join(SOURCES[kind][:2])})
    for e in S["equipment"].values():
        if e["system"] != sys_id:
            continue
        if e["id"] not in net.by_gear:
            problems.append({"id": e["id"], "text": "%s is not connected to a run." % e["name"]})
        elif src and net.by_gear[e["id"]][0] not in reach:
            problems.append({"id": e["id"], "text": "%s is not reached from the source." % e["name"]})
    for n, nd in enumerate(net.nodes):
        if len(nd["legs"]) == 1 and not nd["gear"]:
            problems.append({"id": net.edges[nd["legs"][0]]["run"], "text": "%s has an open end." % net.edges[nd["legs"][0]]["run"], "at": nd["p"]})
    live = [k for k, e in enumerate(net.edges) if net.merge[e["a"]] in reach]
    pairs = [(net.merge[net.edges[k]["a"]], net.merge[net.edges[k]["b"]]) for k in live]
    want = {n: v for n, v in demand.items() if n in reach and n not in src}
    full = [0.0] * len(net.edges)
    if src and want and sum(want.values()) > 0:
        coef = [[] for _ in net.edges]

        def drop(i, q):
            e = net.edges[live[i]]
            return L.friction(e["r"], q) * e["length"] + sum(k * L.velocity_pressure(r, q) for _f, k, r in coef[live[i]])

        q = solve(pairs, want, src, drop, len(net.nodes))
        for _ in range(4):
            for i, k in enumerate(live):
                full[k] = -q[i] if net.inward else q[i]
            coef = net.coefficients(full)
            q = solve(pairs, want, src, drop, len(net.nodes))
        for i, k in enumerate(live):
            full[k] = q[i]
    else:
        for k, e in enumerate(net.edges):
            full[k] = float(e["r"].get("flow") or 0.0) * (1.0 if e["r"]["kind"] == "duct" else 0.001)
    shown = [-v for v in full] if net.inward else full
    coef = net.coefficients(shown)
    rows = []
    for k, e in enumerate(net.edges):
        q = shown[k]
        r = e["r"]
        fr = L.friction(r, q)
        fits = [{"id": f["id"], "kind": f["kind"], "k": round(c, 3), "pa": round(c * L.velocity_pressure(ref, q), 2)} for f, c, ref in coef[k]]
        a, b = (e["a"], e["b"]) if q >= 0 else (e["b"], e["a"])
        v = L.speed(r, q)
        rows.append({"run": e["run"], "from": a, "to": b, "length_m": round(e["length"], 3), "flow": round(abs(q) * (1.0 if r["kind"] == "duct" else 1000.0), 5), "velocity_ms": round(v, 2), "pa_per_m": round(fr, 3), "friction_pa": round(fr * e["length"], 2), "fittings": fits, "pa": round(fr * e["length"] + sum(f["pa"] for f in fits), 2)})
        if v > FAST[r["kind"]] and not any(p["id"] == e["run"] and "fast" in p["text"] for p in problems):
            problems.append({"id": e["run"], "text": "%s runs fast, %.1f m/s." % (e["run"], v)})
    paths = _paths(net, rows, src, want, S)
    crit = max(paths, key=lambda p: p["pa"], default=None)
    for p in paths:
        p["balance_pa"] = round(crit["pa"] - p["pa"], 1)
    source = S["equipment"].get(net.nodes[src[0]]["gear"]) if src else None
    lost = float((source or {}).get("drop") or 0.0)
    return {"id": sys_id, "kind": kind, "sections": rows, "terminals": paths, "critical": crit, "total_flow": round(sum(want.values()) * (1.0 if any(e["r"]["kind"] == "duct" for e in net.edges) else 1000.0), 5) if want else 0.0,
            "needed_pa": round(crit["pa"] + lost, 1) if crit else 0.0, "source": source["id"] if source else "", "problems": problems, "heat_w": round(sum(heat(S, r) for r in net.runs), 1), "nodes": [nd["p"] for nd in net.nodes]}


def _paths(net: Net, rows: list, src: list, want: dict, S: dict) -> list:
    if not src:
        return []
    near: dict = {}
    for k, (e, r) in enumerate(zip(net.edges, rows)):
        a, b = net.merge[e["a"]], net.merge[e["b"]]
        if r["flow"] > 0:
            near.setdefault(a, []).append((b, k))
            near.setdefault(b, []).append((a, k))
    down = {s: (0.0, []) for s in src}
    todo = list(src)
    while todo:
        n = todo.pop(0)
        for m, k in near.get(n, ()):
            e = net.edges[k]
            goes = net.merge[rows[k]["to"]] == m if not net.inward else net.merge[rows[k]["from"]] == m
            if not goes or e is None:
                continue
            p = down[n][0] + rows[k]["pa"]
            if m not in down or p > down[m][0] + 1e-9 and k not in down[n][1]:
                down[m] = (p, [*down[n][1], k])
                todo.append(m)
    out = []
    for n, q in want.items():
        if n not in down or q <= 0:
            continue
        g = S["equipment"].get(net.nodes[n]["gear"]) or {}
        own = float(g.get("drop") or 0.0)
        runs = []
        for k in down[n][1]:
            if net.edges[k]["run"] not in runs:
                runs.append(net.edges[k]["run"])
        out.append({"id": g.get("id", ""), "name": g.get("name", ""), "flow": g.get("flow", 0.0), "pa": round(down[n][0] + own, 2), "length_m": round(sum(net.edges[k]["length"] for k in down[n][1]), 2), "runs": runs, "sections": down[n][1]})
    return out


def _waste(net: Net) -> dict:
    S, use = net.S, net.sys.get("use") or "dwelling"
    problems = []
    src = net.sources()
    if net.runs and not src:
        problems.append({"id": net.sys["id"], "text": "Nothing takes the waste away: place an outlet at the lowest end."})
    units, big, least = {}, {}, {}
    for g, ids in net.by_gear.items():
        e = S["equipment"][g]
        if e["kind"] in ENDS:
            du, dn = L.FIXTURES.get(e.get("fixture") or "", (0.0, 0))
            units[ids[0]] = float(e.get("units") if e.get("units") is not None else du)
            big[ids[0]], least[ids[0]] = units[ids[0]], dn
    for e in S["equipment"].values():
        if e["system"] == net.sys["id"] and e["id"] not in net.by_gear:
            problems.append({"id": e["id"], "text": "%s is not connected to a run." % e["name"]})
    near: dict = {}
    for k, e in enumerate(net.edges):
        a, b = net.merge[e["a"]], net.merge[e["b"]]
        near.setdefault(a, []).append((b, k))
        near.setdefault(b, []).append((a, k))
    parent, order, seen = {}, [], set(src)
    todo = list(src)
    loops = False
    while todo:
        n = todo.pop(0)
        order.append(n)
        for m, k in near.get(n, ()):
            if m in seen:
                loops = loops or parent.get(n, (None, None))[1] != k
                continue
            seen.add(m)
            parent[m] = (n, k)
            todo.append(m)
    if loops:
        problems.append({"id": net.sys["id"], "text": "The drains close a loop; waste needs one way down."})
    acc = {n: [units.get(n, 0.0), big.get(n, 0.0), least.get(n, 0)] for n in order}
    rows: dict = {}
    for n in reversed(order):
        if n not in parent:
            continue
        up, k = parent[n]
        e = net.edges[k]
        r = e["r"]
        q = L.waste(acc[n][0], use, acc[n][1])
        hi = net.nodes[e["a"] if net.merge[e["a"]] == n else e["b"]]["p"]
        lo = net.nodes[e["b"] if net.merge[e["a"]] == n else e["a"]]["p"]
        flat = math.dist(hi[:2], lo[:2])
        fall = (hi[2] - lo[2]) / flat if flat > 1.0 else None
        cap = None
        if fall is None:
            if hi[2] < lo[2] - 1.0:
                problems.append({"id": e["run"], "text": "%s runs uphill." % e["run"]})
        elif fall <= 1e-6:
            problems.append({"id": e["run"], "text": "%s has no fall towards the outlet." % e["run"]})
        else:
            cap = L.partly_full(L.bore(r), fall, float(net.sys.get("fill") or 0.5)) * 1000.0
            if cap < q - 1e-9:
                problems.append({"id": e["run"], "text": "%s carries %.2f l/s at that fall but gets %.2f l/s." % (e["run"], cap, q)})
        if r["kind"] == "pipe" and r["dn"] < acc[n][2]:
            problems.append({"id": e["run"], "text": "%s is smaller than the DN%d its fixtures need." % (e["run"], acc[n][2])})
        rows[k] = {"run": e["run"], "from": n, "to": up, "length_m": round(e["length"], 3), "units": round(acc[n][0], 2), "flow": round(q, 3), "least_dn": acc[n][2], "slope_percent": round(fall * 100.0, 3) if fall is not None else None, "capacity_ls": round(cap, 2) if cap is not None else None, "fittings": [], "pa": 0.0}
        for i, v in enumerate(acc[n]):
            acc[up][i] = acc[up][i] + v if i == 0 else max(acc[up][i], v)
    total = sum(acc[s][0] for s in src)
    return {"id": net.sys["id"], "kind": "drainage", "sections": [rows[k] for k in sorted(rows)], "terminals": [], "critical": None, "units": round(total, 2), "total_flow": round(L.waste(total, use, max([acc[s][1] for s in src] + [0.0])), 3) if total else 0.0, "needed_pa": 0.0,
            "source": net.nodes[src[0]]["gear"] if src else "", "problems": problems, "heat_w": 0.0, "nodes": [nd["p"] for nd in net.nodes]}


def heat(S: dict, r: dict) -> float:
    s = S["systems"][r["system"]]
    ins = r.get("insulation") or {}
    inside = float(s.get("temperature") if s.get("temperature") is not None else TEMPERATURE[s["type"]])
    around = float(s.get("around") if s.get("around") is not None else 20.0)
    long = sum(math.dist(a, b) for a, b in zip(r["path"], r["path"][1:])) / 1000.0
    t, k = float(ins.get("thickness") or 0.0), float(ins.get("k") or 0.035)
    if r["kind"] == "duct" and r["shape"] == "rect":
        return L.flat_heat(2.0 * (r["w"] + r["h"]), t, k, inside, around) * long
    return L.pipe_heat(r["d"], t, k, inside, around) * long


def fittings(S: dict) -> list:
    out = []
    for sid in S["systems"]:
        net = Net(S, sid)
        for f in net.fits():
            if f["kind"] in INLINE:
                continue
            r = net.edges[f["legs"][0]]["r"]
            out.append({"id": f["id"], "system": sid, "kind": f["kind"], "angle": f["angle"], "run_kind": r["kind"], "size": size_text(r), "x": round(net.nodes[f["node"]]["p"][0], 1), "y": round(net.nodes[f["node"]]["p"][1], 1), "z": round(net.nodes[f["node"]]["p"][2], 1)})
    return out


def size_text(r: dict) -> str:
    return ("%g mm" % r["d"] if r["shape"] == "round" else "%gx%g mm" % (r["w"], r["h"])) if r["kind"] == "duct" else "DN%d" % r["dn"]


def flows(S: dict, sys_id: str) -> dict:
    out: dict = {}
    for s in analyse(S, sys_id)["sections"]:
        cur = out.setdefault(s["run"], {"flow": 0.0, "least": 0})
        cur["flow"] = max(cur["flow"], s["flow"])
        cur["least"] = max(cur["least"], s.get("least_dn") or 0)
    return out
