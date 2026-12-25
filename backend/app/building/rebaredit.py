import numpy as np

from app.building import model as M
from app.building import rebar as RB
from app.building import rebarfollow
from app.building import rebarvoids as RV

NEAR = 45.0
GRIPS = ("move", "first", "last", "head", "tail")


def _set(h: dict, eid: str) -> dict:
    e = M.get(h, eid)
    if e["kind"] != "rebar":
        raise RB.RebarError("%s is not a bar set." % eid)
    if any(len(b) > 40 for b in e["bars"]):
        raise RB.RebarError("A spiral is placed again from its host.")
    return e


def _long(bar: np.ndarray) -> int:
    return int(np.argmax(np.linalg.norm(np.diff(bar, axis=0), axis=1)))


def shape(e: dict) -> dict:
    """How the bars of a set lie: the way they run, the way they are spread, and the rows across that way."""
    bars = [np.asarray(b, float) for b in e["bars"]]
    top = max(bars, key=lambda b: float(np.linalg.norm(b[_long(b) + 1] - b[_long(b)])))
    k = _long(top)
    t = (top[k + 1] - top[k]) / np.linalg.norm(top[k + 1] - top[k])
    first = next((i for i in range(3) if abs(t[i]) > 1e-6), 0)
    t = t if t[first] > 0 else -t
    ring = len(top) >= 5 and float(np.linalg.norm(top[1] - top[-2])) < 60.0
    mid = np.array([b.mean(axis=0) for b in bars])
    rel = mid - mid.mean(axis=0)
    if ring:
        n = np.cross(top[2] - top[1], top[3] - top[2])
        r = n / (np.linalg.norm(n) or 1.0)
    else:
        rel = rel - np.outer(rel @ t, t)
        r = np.zeros(3) if len(bars) < 2 or np.abs(rel).max() < 1.0 else np.linalg.svd(rel, full_matrices=False)[2][0]
    if np.any(r):
        i = next(i for i in range(3) if abs(r[i]) > 1e-6)
        r = r if r[i] > 0 else -r
    rows: list = []
    for i in np.argsort(mid @ r, kind="stable"):
        o = float(mid[i] @ r)
        if rows and o - rows[-1]["at"] < NEAR:
            rows[-1]["bars"].append(int(i))
        else:
            rows.append({"at": o, "bars": [int(i)]})
    gaps = [b["at"] - a["at"] for a, b in zip(rows, rows[1:])]
    return {"t": t, "r": r, "ring": ring, "rows": rows, "bars": bars, "spacing": float(np.median(gaps)) if gaps else 0.0}


def _ends(s: dict) -> tuple:
    along = [(b[[_long(b), _long(b) + 1]] @ s["t"]) for b in s["bars"]]
    return min(float(v.min()) for v in along), max(float(v.max()) for v in along)


def grips(h: dict, eid: str) -> dict:
    e = _set(h, eid)
    s = shape(e)
    rows, bars = s["rows"], s["bars"]
    pick = lambda row: max((bars[i] for i in row["bars"]), key=lambda b: float(np.linalg.norm(np.diff(b, axis=0), axis=1).sum()))
    a, b, m = pick(rows[0]), pick(rows[-1]), pick(rows[len(rows) // 2])
    at = lambda q: ((q[1:-1] if s["ring"] and len(q) > 4 else q[[_long(q), _long(q) + 1]]).mean(axis=0))
    out = {"move": at(m)}
    if len(rows) > 1:
        out.update(first=at(a), last=at(b))
    if not s["ring"]:
        k = _long(m)
        lo, hi = sorted((m[k], m[k + 1]), key=lambda p: float(p @ s["t"]))
        out.update(head=lo, tail=hi)
    lines = [a, b] if len(rows) > 1 else [m]
    return {"id": eid, "host": e["host"], "mark": e.get("mark") or eid, "along": s["t"].tolist(), "spread": s["r"].tolist(), "rows": len(rows), "bars": len(bars), "spacing": round(s["spacing"], 1), "diameter": e["diameter"],
            "grips": {k: [round(float(c), 2) for c in v] for k, v in out.items()}, "lines": [[[round(float(c), 2) for c in p] for p in q] for q in lines]}


def _filled(s: dict, lo: float, hi: float, gap: float, again: bool) -> list:
    rows, bars = s["rows"], s["bars"]
    whole = max(rows, key=lambda r: sum(float(np.linalg.norm(np.diff(bars[i], axis=0), axis=1).sum()) for i in r["bars"]))
    out = []

    def put(row, at):
        out.extend(bars[i] + s["r"] * (at - row["at"]) for i in row["bars"])

    if again:
        n = max(1, int((hi - lo) / gap + 1e-6) + 1)
        start = lo + ((hi - lo) - (n - 1) * gap) / 2.0
        for k in range(n):
            put(whole, start + k * gap)
        return out
    kept = [r for r in rows if lo - 0.5 <= r["at"] <= hi + 0.5] or [min(rows, key=lambda r: min(abs(r["at"] - lo), abs(r["at"] - hi)))]
    for r in kept:
        put(r, r["at"])
    x = kept[0]["at"] - gap
    while gap > 0 and x >= lo - 0.5:
        put(whole, x)
        x -= gap
    x = kept[-1]["at"] + gap
    while gap > 0 and x <= hi + 0.5:
        put(whole, x)
        x += gap
    return out


def _tried(s: dict, grip: str, by: np.ndarray) -> list:
    if grip == "move":
        return [b + by for b in s["bars"]]
    if grip in ("first", "last"):
        if len(s["rows"]) < 2:
            raise RB.RebarError("A set of one row cannot be spread; give a spacing instead.")
        lo, hi, d = s["rows"][0]["at"], s["rows"][-1]["at"], float(by @ s["r"])
        lo, hi = (min(lo + d, hi), hi) if grip == "first" else (lo, max(hi + d, lo))
        return _filled(s, lo, hi, s["spacing"], False)
    if s["ring"]:
        raise RB.RebarError("Links take their size from the member.")
    lo, hi = _ends(s)
    d = float(by @ s["t"])
    out = []
    for b in s["bars"]:
        k = _long(b)
        up = float((b[k + 1] - b[k]) @ s["t"]) > 0
        q = b.copy()
        end = float(b[k + 1 if up else k] @ s["t"]) if grip == "tail" else float(b[k if up else k + 1] @ s["t"])
        if abs(end - (hi if grip == "tail" else lo)) < 1.0:
            far = (grip == "tail") == up
            q[k + 1:] += s["t"] * d if far else 0.0
            q[:k + 1] += 0.0 if far else s["t"] * d
            if float((q[k + 1] - q[k]) @ (b[k + 1] - b[k])) <= 0 or float(np.linalg.norm(q[k + 1] - q[k])) < 100.0:
                continue
        out.append(q)
    return out


def _broken(h: dict, e: dict, bars: list) -> int:
    host = h["elements"].get(e["host"])
    if host is None:
        return 0
    strict = {k: x + 0.49 for k, x in (e.get("covers") or RB.covers(e.get("cover"))).items()}
    lone = {**h, "elements": {**{k: x for k, x in h["elements"].items() if x["kind"] != "rebar"}, e["id"]: {**e, "bars": bars, "covers": strict}}}
    n = sum(c["bars"] for c in RB.cover_check(lone))
    if host["kind"] == "wall":
        v = RV.Voids(h, host)
        L, H = float(np.linalg.norm(np.subtract(host["end"], host["start"]))), M.top_z(h, host, host["height"]) - M.base_z(h, host)
        cov = e.get("covers") or RB.covers(e.get("cover"))
        cur = [v.flat(p) for b in bars for p in b]
        high = max((q[1] for q in (v.flat(p) for b in e["bars"] for p in b) if q), default=H)
        n += sum(1 for q in cur if q and not (cov["ends"] - 0.5 <= q[0] <= L - cov["ends"] + 0.5 and 0.0 <= q[1] <= max(H, high) + 0.5))
    return n


def _cut(h: dict, e: dict, bars: list) -> list:
    host = h["elements"].get(e["host"])
    bars = [[[round(float(c), 3) for c in p] for p in b] for b in bars]
    if host is None or host["kind"] not in ("slab", "wall"):
        return bars
    return RV.cut_all([RV.Voids(h, host)], bars, e["diameter"], e.get("covers") or RB.covers(e.get("cover")))


def _store(h: dict, e: dict, bars: list) -> None:
    if not bars:
        raise RB.RebarError("That leaves no bars.")
    if len(bars) > 5000:
        raise RB.RebarError("A bar set holds at most 5000 bars.")
    e["bars"], e["bar_marks"] = bars, []
    rebarfollow.by_hand(e)


def drag(h: dict, eid: str, grip: str, by) -> dict:
    """Moves a set, spreads its rows or changes the length of its bars, as far as the cover allows."""
    e = _set(h, eid)
    if grip not in GRIPS:
        raise RB.RebarError("A set is held at one of %s." % ", ".join(GRIPS))
    v = np.array([M.num(c, "by") for c in (list(by) + [0.0, 0.0])[:3]])
    s = shape(e)
    if grip == "move" and s["ring"]:
        v = s["r"] * float(v @ s["r"])
    was = _broken(h, e, e["bars"])

    def holds(f: float):
        got = _cut(h, e, _tried(s, grip, v * f))
        return got if got and _broken(h, e, got) <= was else None

    best, share = holds(1.0), 1.0
    if best is None:
        lo, hi, best = 0.0, 1.0, None
        for _ in range(14):
            mid = (lo + hi) / 2.0
            got = holds(mid)
            if got is None:
                hi = mid
            else:
                lo, best = mid, got
        share = lo
    if best is None:
        raise RB.RebarError("The cover leaves no room that way.")
    _store(h, e, best)
    return {"id": eid, "bars": len(best), "moved": [round(float(c), 1) for c in v * share], "stopped": share < 1.0}


def change(h: dict, eid: str, spacing=None, diameter=None) -> dict:
    """Another spacing or bar size for a set that is there; the rows keep their first and last place at most."""
    e = _set(h, eid)
    if diameter is not None:
        e["diameter"] = M.num(diameter, "bar diameter", 4, 60)
        rebarfollow.by_hand(e)
    if spacing is not None:
        gap = M.num(spacing, "spacing", 50, 1000)
        s = shape(e)
        if len(s["rows"]) < 2:
            raise RB.RebarError("A set of one row has no spacing.")
        _store(h, e, _cut(h, e, _filled(s, s["rows"][0]["at"], s["rows"][-1]["at"], gap, True)))
    return {"id": eid, "bars": len(e["bars"]), "cover": [c for c in RB.cover_check(h) if c["element"] == eid]}
