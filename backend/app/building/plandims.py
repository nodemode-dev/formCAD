"""Dimensions that belong to the plan of a storey: typed into they move what they measure, locked they hold it."""
import math

from app.building import annotate as N
from app.building import authoring, cutting, holding, moving, walls
from app.building import model as M

CLOSE = 0.5
FAR = 60000.0


def notes(h: dict, storey: str) -> list:
    return ((h.get("plan") or {}).get("notes") or {}).get(storey) or []


def _find(h: dict, nid: str) -> tuple:
    for sid, rows in ((h.get("plan") or {}).get("notes") or {}).items():
        for i, n in enumerate(rows):
            if n["id"] == nid:
                return sid, rows, i
    raise KeyError("The plans have no dimension %s." % nid)


def _square(h: dict, raw: dict) -> dict:
    """Between parallel walls a dimension runs straight across, wherever along them they were clicked."""
    refs = [dict(r) if isinstance(r, dict) else r for r in raw.get("refs") or []]
    if raw.get("dir") or len(refs) < 2 or not all(isinstance(r, dict) and r.get("t") == "face" and r.get("e") in h["elements"] for r in refs):
        return raw
    ws = [M.get(h, r["e"]) for r in refs]
    if len({w["id"] for w in ws}) < 2 or any(abs(w.get("bulge") or 0.0) > 1e-9 for w in ws):
        return raw
    u, _ = _axis(h, ws[0])
    if any(abs(u[0] * v[1] - u[1] * v[0]) > 1e-4 for v in (_axis(h, w)[0] for w in ws)):
        return raw
    p = N.spot(h, N._ref(refs[0]))
    for r, w in zip(refs[1:], ws[1:]):
        v, _ = _axis(h, w)
        d = (p[0] - w["start"][0]) * v[0] + (p[1] - w["start"][1]) * v[1]
        r["d"] = d if not r.get("end") else math.dist(w["start"], w["end"]) - d
    return {**raw, "refs": refs}


def add(h: dict, storey: str, raw: dict, scale: float = 100.0) -> dict:
    M.storey(h, storey)
    v = {"type": "plan", "storey": storey, "scale": scale}
    if raw.get("type", "dim") == "row":
        p0, p1 = M.pt(raw.get("p0"), "p0"), M.pt(raw.get("p1"), "p1")
        raw = {"refs": N.row_of(h, v, p0, p1), "at": raw.get("at") or p0, "dir": raw.get("dir")}
    raw = _square(h, raw)
    n = N.normal(h, v, {k: x for k, x in raw.items() if k in ("refs", "at", "dir", "s")} | {"type": "dim"})
    plan = h.setdefault("plan", {})
    plan["next"] = int(plan.get("next", 1))
    n["id"] = "PD%d" % plan["next"]
    plan["next"] += 1
    rows = plan.setdefault("notes", {}).setdefault(storey, [])
    if len(rows) >= 2000:
        raise M.BuildingError("A plan holds at most 2000 dimensions.")
    rows.append(n)
    if raw.get("locked"):
        lock(h, n["id"], True)
    return n


def edit(h: dict, nid: str, raw: dict) -> dict:
    sid, rows, i = _find(h, nid)
    old = rows[i]
    n = N.normal(h, {"type": "plan", "storey": sid, "scale": 100.0}, {k: x for k, x in raw.items() if k in ("refs", "at", "dir", "s")} | {"type": "dim"}, old)
    n["id"] = nid
    if old.get("held") and "refs" not in raw:
        n["held"] = old["held"]
    rows[i] = n
    if "locked" in raw:
        lock(h, nid, bool(raw["locked"]))
    return rows[i]


def drop(h: dict, nid: str) -> dict:
    _, rows, i = _find(h, nid)
    del rows[i]
    return {"removed": nid}


def spans(h: dict, n: dict, storey: str = "") -> list:
    """The parts of a dimension from left to right: the two references, their places and the distance between them."""
    v = {"type": "plan", "storey": storey}
    got = [(N.place(h, v, r), r) for r in n["refs"]]
    if any(q is None for q, _ in got):
        return []
    u, _ = N._axes(n["dir"], [q for q, _ in got])
    row = []
    for q, r in sorted(got, key=lambda x: x[0][0] * u[0] + x[0][1] * u[1]):
        if not row or abs((q[0] - row[-1][0][0]) * u[0] + (q[1] - row[-1][0][1]) * u[1]) >= CLOSE:
            row.append((q, r))
    return [{"a": a, "b": b, "pa": p, "pb": q, "u": u, "value": (q[0] - p[0]) * u[0] + (q[1] - p[1]) * u[1]} for (p, a), (q, b) in zip(row, row[1:])]


def lock(h: dict, nid: str, on: bool = True) -> dict:
    sid, rows, i = _find(h, nid)
    n = rows[i]
    if not on:
        n.pop("held", None)
        return n
    got = spans(h, n, sid)
    if not got:
        raise M.BuildingError("What this dimension measured is gone, so it cannot be locked.")
    n["held"] = [[s["a"], s["b"], round(s["value"], 4)] for s in got]
    return n


def _axis(h: dict, w: dict) -> tuple:
    u = walls._unit(w["start"], w["end"])
    return u, (-u[1], u[0])


def owner(h: dict, r: dict, u: tuple) -> str:
    """What moves when a reference moves along u: the id of an element or of a grid line."""
    t = r.get("t")
    if t == "corner":
        return max((r["a"][0], r["b"][0]), key=lambda i: abs(sum(p * q for p, q in zip(_axis(h, M.get(h, i))[1], u))))
    if t == "grid":
        def across(g):
            q = authoring.geom(g)
            d = walls._unit(q[0], q[-1])
            return abs(d[0] * u[1] - d[1] * u[0])
        gs = [g for g in h["grids"] if g["id"] in (r.get("g"), r.get("g2"))]
        if gs:
            return max(gs, key=across)["id"]
    if r.get("e"):
        return r["e"]
    raise M.BuildingError("This end of the dimension is a free point. Type the length at a dimension between walls, openings or grid lines.")


def _push(h: dict, r: dict, u: tuple, d: float) -> None:
    eid = owner(h, r, u)
    g = next((x for x in h["grids"] if x["id"] == eid), None)
    if g is not None:
        kind = g.get("kind") or "axis"
        if kind == "axis":
            authoring.move_grid(h, eid, {"offset": g["offset"] + d * (u[0] if g["axis"] == "x" else u[1])})
        elif kind == "line":
            authoring.move_grid(h, eid, {k: [g[k][0] + u[0] * d, g[k][1] + u[1] * d] for k in ("p0", "p1")})
        else:
            raise M.BuildingError("Grid line %s is an arc or a ray. Change it in its own settings." % g["name"])
        return
    e = M.get(h, eid)
    if e.get("host") and isinstance(e.get("at"), (int, float)):
        host = M.get(h, e["host"])
        _, t, _ = walls.at(host, e["at"])
        k = t[0] * u[0] + t[1] * u[1]
        if abs(k) < 0.1:
            raise M.BuildingError("The %s sits in %s and can only slide along it." % (holding.name_of(e), host["id"]))
        M.edit(h, eid, {"at": e["at"] + d / k})
        return
    if e["kind"] in moving.LINES:
        t, n = _axis(h, e)
        k = n[0] * u[0] + n[1] * u[1]
        if abs(k) > 0.05:
            moving.move(h, [eid], n[0] * d / k, n[1] * d / k)
            return
        if r.get("t") == "face":
            end = "end" if r.get("end") else "start"
            way = (t[0] * u[0] + t[1] * u[1]) * (1.0 if end == "end" else -1.0)
            cutting.lengthen(h, eid, math.dist(e["start"], e["end"]) + way * d, end)
            return
    moving.move(h, [eid], u[0] * d, u[1] * d)


def _between(h: dict, a: dict, b: dict, u: tuple) -> float | None:
    v = {"type": "plan"}
    p, q = N.place(h, v, a), N.place(h, v, b)
    return None if p is None or q is None else (q[0] - p[0]) * u[0] + (q[1] - p[1]) * u[1]


def size(h: dict, a: dict, b: dict, value, move: str = "", way: str = "") -> dict:
    """Gives the distance between two references a typed value by moving one of them; the other stays."""
    a, b = N._ref(a), N._ref(b)
    L = M.num(value, "distance", 0.0, 1e7)
    v = {"type": "plan"}
    p, q = N.place(h, v, a), N.place(h, v, b)
    if p is None or q is None:
        raise M.BuildingError("One of the points is gone.")
    u, _ = N._axes(way if way in ("h", "v") else "a", [p, q])
    now = (q[0] - p[0]) * u[0] + (q[1] - p[1]) * u[1]
    if now < 0:
        a, b, u, now, p, q = b, a, (-u[0], -u[1]), -now, q, p
        move = {"a": "b", "b": "a"}.get(move, move)
    d = L - now
    if abs(d) < 1e-6:
        return {"moved": "", "value": L}
    if a.get("t") == "jamb" and b.get("t") == "jamb" and a["e"] == b["e"]:
        e = M.get(h, a["e"])
        _, t, _ = walls.at(M.get(h, e["host"]), e["at"])
        k = 1.0 if t[0] * u[0] + t[1] * u[1] > 0 else -1.0
        M.edit(h, e["id"], {"width": e["width"] + d, "at": e["at"] + d / 2.0 * k * (-1.0 if move == "a" else 1.0)})
        return {"moved": e["id"], "value": L}
    ends = {}
    for k, r in (("a", a), ("b", b)):
        try:
            ends[k] = owner(h, r, u)
        except M.BuildingError:
            ends[k] = ""
    if ends["a"] and ends["a"] == ends["b"]:
        w = M.get(h, ends["a"])
        if w["kind"] in moving.LINES and a.get("t") == b.get("t") == "face" and a.get("end") != b.get("end"):
            _push(h, a if move == "a" else b, u, -d if move == "a" else d)
            return {"moved": w["id"], "value": L}
        raise M.BuildingError("Both ends belong to %s. Change its size in its settings." % ends["a"])
    side = move if move in ("a", "b") else next((k for k in ("b", "a") if move and ends[k] == move), "b" if ends["b"] else "a")
    if not ends[side]:
        side = "a" if side == "b" else "b"
    _push(h, a if side == "a" else b, u, -d if side == "a" else d)
    got = _between(h, a, b, u)
    if got is None or abs(got - L) > CLOSE:
        raise M.BuildingError("%s cannot move that far: something else holds it at %d mm." % (ends[side] or "It", round(got or 0.0)))
    return {"moved": ends[side], "value": L}


def size_note(h: dict, nid: str, value, part: int = 0, move: str = "") -> dict:
    sid, rows, i = _find(h, nid)
    n = rows[i]
    got = spans(h, n, sid)
    if not 0 <= int(part) < len(got):
        raise M.BuildingError("This dimension has %d parts." % len(got))
    s = got[int(part)]
    held = n.pop("held", None)
    out = size(h, s["a"], s["b"], value, move, n["dir"])
    if held:
        lock(h, nid, True)
    return out


def hold(before: dict, h: dict) -> None:
    """After a change every locked dimension still has its length: what was not touched follows, or the change is refused."""
    rows = [(sid, n) for sid, ns in ((h.get("plan") or {}).get("notes") or {}).items() for n in ns if n.get("held")]
    if not rows:
        return
    old = before if isinstance(before, dict) and before.get("elements") is not None else h
    if old.get("elements") == h["elements"] and old.get("grids") == h.get("grids"):
        return
    done: set = set()
    for _ in range(len(rows) + 2):
        off = 0
        for sid, n in rows:
            kept = []
            for a, b, L in n["held"]:
                v = {"type": "plan", "storey": sid}
                p, q = N.place(h, v, a), N.place(h, v, b)
                if p is None or q is None:
                    continue
                kept.append([a, b, L])
                p0, q0 = N.place(old, v, a), N.place(old, v, b)
                u, _ = N._axes(n["dir"], [p0 or p, q0 or q])
                now = (q[0] - p[0]) * u[0] + (q[1] - p[1]) * u[1]
                if abs(now - L) <= CLOSE:
                    continue
                off += 1
                key = (n["id"], len(kept))
                went = [0.0 if o is None else abs((x[0] - o[0]) * u[0] + (x[1] - o[1]) * u[1]) for x, o in ((p, p0), (q, q0))]
                side = "a" if went[0] < went[1] else "b"
                if key in done or min(went) > CLOSE:
                    raise M.BuildingError("The dimension of %d mm is locked. Unlock it first, or move both sides together." % round(L))
                done.add(key)
                try:
                    _push(h, a if side == "a" else b, u, (now - L) if side == "a" else (L - now))
                except (M.BuildingError, KeyError) as err:
                    raise M.BuildingError("The dimension of %d mm is locked, and the other side cannot follow. %s" % (round(L), err.args[0] if err.args else ""))
                holding.say(h, "%s followed, because its distance of %d mm is locked." % (owner(h, a if side == "a" else b, u), round(L)))
            if kept:
                n["held"] = kept
            else:
                n.pop("held", None)
        if not off:
            return
    raise M.BuildingError("The locked dimensions contradict each other after this change. Unlock one of them first.")


def turned(h: dict, change) -> None:
    for rows in ((h.get("plan") or {}).get("notes") or {}).values():
        for n in rows:
            n["refs"] = [change(r) for r in n["refs"]]
            if n.get("held"):
                n["held"] = [[change(a), change(b), L] for a, b, L in n["held"]]


def _facing(h: dict, w: dict, storey: str) -> list:
    """The nearest wall face on each side of a straight wall."""
    u, n = _axis(h, w)
    L = math.dist(w["start"], w["end"])
    best: dict = {}
    for o in h["elements"].values():
        if o["kind"] != "wall" or o["id"] == w["id"] or o["storey"] != storey or abs(o.get("bulge") or 0.0) > 1e-9 or not M.visible(h, o):
            continue
        v, m = _axis(h, o)
        if abs(u[0] * v[1] - u[1] * v[0]) > 0.01:
            continue
        s = sorted((p[0] - w["start"][0]) * u[0] + (p[1] - w["start"][1]) * u[1] for p in (o["start"], o["end"]))
        lo, hi = max(0.0, s[0]), min(L, s[1])
        if hi - lo < 100.0:
            continue
        gap = (o["start"][0] - w["start"][0]) * n[0] + (o["start"][1] - w["start"][1]) * n[1]
        side = 1 if gap > 0 else -1
        clear = abs(gap) - w["thickness"] / 2.0 - o["thickness"] / 2.0
        if clear > 1.0 and (side not in best or clear < best[side][0]):
            best[side] = (clear, o, (lo + hi) / 2.0, -side if m[0] * n[0] + m[1] * n[1] > 0 else side)
    out = []
    for side, (_, o, at, so) in best.items():
        v, _ = _axis(h, o)
        c = [w["start"][0] + u[0] * at, w["start"][1] + u[1] * at]
        d = (c[0] - o["start"][0]) * v[0] + (c[1] - o["start"][1]) * v[1]
        out.append(({"t": "face", "e": w["id"], "s": side, "end": 0, "d": at}, {"t": "face", "e": o["id"], "s": so, "end": 0, "d": d}, "clear"))
    return out


def _beside(h: dict, e: dict) -> list:
    """What bounds an opening on both sides along its wall: another opening, a wall that meets it, or the wall's end."""
    host = M.get(h, e["host"])
    L = walls.length(host)
    lo, hi = e["at"] - e["width"] / 2.0, e["at"] + e["width"] / 2.0
    side = 1 if e.get("side") != "right" else -1
    stops = [(0.0, 0.0, {"t": "face", "e": host["id"], "s": side, "end": 0, "d": 0.0}, None), (L, L, None, {"t": "face", "e": host["id"], "s": side, "end": 1, "d": 0.0})]
    for o in h["elements"].values():
        if o["id"] == e["id"] or not M.visible(h, o):
            continue
        if o.get("host") == host["id"] and isinstance(o.get("at"), (int, float)) and o.get("width"):
            stops.append((o["at"] - o["width"] / 2.0, o["at"] + o["width"] / 2.0, {"t": "jamb", "e": o["id"], "x": 1, "s": side}, {"t": "jamb", "e": o["id"], "x": -1, "s": side}))
        elif o["kind"] == "wall" and o["id"] != host["id"] and o["storey"] == host["storey"] and abs(host.get("bulge") or 0.0) < 1e-9 and abs(o.get("bulge") or 0.0) < 1e-9:
            u, n = _axis(h, host)
            v, _ = _axis(h, o)
            if walls._meet(host["start"], u, o["start"], v) is None:
                continue
            q = [host["start"][i] + n[i] * host["thickness"] / 2.0 * side for i in (0, 1)]
            hits = []
            for so in (-1, 1):
                f, _ = N._face(o, so)
                hit = walls._meet(q, u, f, v)
                k = (hit[0] - o["start"][0]) * v[0] + (hit[1] - o["start"][1]) * v[1]
                if -host["thickness"] - 1.0 <= k <= math.dist(o["start"], o["end"]) + host["thickness"] + 1.0:
                    hits.append(((hit[0] - q[0]) * u[0] + (hit[1] - q[1]) * u[1], so))
            along = [((p[0] - host["start"][0]) * n[0] + (p[1] - host["start"][1]) * n[1]) * side for p in (o["start"], o["end"])]
            if len(hits) == 2 and max(along) > host["thickness"] * 0.6:
                hits.sort()
                stops.append((hits[0][0], hits[1][0], {"t": "corner", "a": [host["id"], side], "b": [o["id"], hits[1][1]]}, {"t": "corner", "a": [host["id"], side], "b": [o["id"], hits[0][1]]}))
    left = max((s for s in stops if s[2] and s[1] <= lo + 1.0), key=lambda s: s[1])
    right = min((s for s in stops if s[3] and s[0] >= hi - 1.0), key=lambda s: s[0])
    j = lambda x: {"t": "jamb", "e": e["id"], "x": x, "s": side}  # noqa: E731
    return [(left[2], j(-1), "clear"), (j(-1), j(1), "width"), (j(1), right[3], "clear")]


def _round(h: dict, e: dict, storey: str) -> list:
    """The nearest wall faces left, right, below and above a column, an object or a stair."""
    p = N.spot(h, {"t": "at", "e": e["id"]}) or (tuple(e["start"]) if e.get("start") else None)
    if p is None:
        return []
    me = {"t": "at", "e": e["id"]} if isinstance(e.get("at"), (list, tuple)) else {"t": "vert", "e": e["id"], "i": 0}
    if N.spot(h, me) is None:
        return []
    out = []
    for u in ((1.0, 0.0), (0.0, 1.0)):
        best: dict = {}
        for w in h["elements"].values():
            if w["kind"] != "wall" or w["storey"] != storey or abs(w.get("bulge") or 0.0) > 1e-9 or not M.visible(h, w):
                continue
            v, _ = _axis(h, w)
            if abs(u[0] * v[1] - u[1] * v[0]) < 0.98:
                continue
            for s in (-1, 1):
                q, _ = N._face(w, s)
                hit = walls._meet(p, u, q, v)
                k = (hit[0] - p[0]) * u[0] + (hit[1] - p[1]) * u[1]
                d = (hit[0] - w["start"][0]) * v[0] + (hit[1] - w["start"][1]) * v[1]
                side = 1 if k > 0 else -1
                if -1.0 <= d <= math.dist(w["start"], w["end"]) + 1.0 and 1.0 < abs(k) < FAR and (side not in best or abs(k) < best[side][0]):
                    best[side] = (abs(k), {"t": "face", "e": w["id"], "s": s, "end": 0, "d": d})
        out += [(me, r, "clear") for _, r in best.values()]
    return out


def near(h: dict, eid: str) -> list:
    """The distances around an element that can be typed into while it is picked."""
    e = h["elements"].get(eid)
    if e is None or not M.visible(h, e):
        return []
    got: list = []
    if e["kind"] == "wall" and abs(e.get("bulge") or 0.0) < 1e-9:
        got = _facing(h, e, e["storey"])
        got.append(({"t": "face", "e": eid, "s": 0, "end": 0, "d": 0.0}, {"t": "face", "e": eid, "s": 0, "end": 1, "d": 0.0}, "length"))
    elif e.get("host") and isinstance(e.get("at"), (int, float)) and e.get("width"):
        got = _beside(h, e)
    elif e["kind"] in ("column", "object"):
        got = _round(h, e, e["storey"])
    v = {"type": "plan"}
    out = []
    for a, b, what in got:
        p, q = N.place(h, v, a), N.place(h, v, b)
        if p and q and math.dist(p, q) > CLOSE:
            out.append({"a": a, "b": b, "pa": [round(p[0], 3), round(p[1], 3)], "pb": [round(q[0], 3), round(q[1], 3)], "value": round(math.dist(p, q), 2), "what": what})
    return out
