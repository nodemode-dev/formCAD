from app.review import store as S
from app.review import takeoff as T
from app.review import takeoffbid as B
from app.review import takeoffcalc as C
from app.review import takeoffprices as P

BY = ("trade", "storey", "zone", "assembly", "name", "sheet")
NONE = "Not set"


def ink(R: dict, it: dict) -> str:
    own = str(it.get("colour") or "")
    if own.isdigit() and 1 <= int(own) <= len(C.COLOURS):
        return C.COLOURS[int(own) - 1]
    if len(own) == 7 and own[0] == "#" and all(c in "0123456789abcdef" for c in own[1:].lower()):
        return own.lower()
    names = list(dict.fromkeys(x["name"] for x in R["items"] if x.get("source") != "model"))
    return C.COLOURS[names.index(it["name"]) % len(C.COLOURS)] if it["name"] in names else C.COLOURS[0]


def sheet_name(R: dict, r: dict) -> str:
    st = R["sets"].get(r.get("set") or "")
    if st is None:
        return r.get("file") or "Building model" if r.get("source") == "model" else ""
    pg = next((p for p in st["pages"] if p["n"] == r["page"]), {})
    return "%s, %s" % (st["name"], pg.get("number") or pg.get("label") or r["page"])


def tag(R: dict, r: dict, by: str) -> str:
    return (sheet_name(R, r) if by == "sheet" else str(r.get(by) or "")) or NONE


def counted(t: dict) -> list:
    """The rows that make up the bid: not those of an earlier issue, of an alternate not taken, or covered by a quote."""
    return [r for r in t["items"] if not r["superseded"] and not r["state"]]


def crew_hours(R: dict, live: list) -> dict:
    """How long each crew works, and the hours and pay of each kind of worker."""
    crews: dict = {}
    for r in live:
        for x in (r, *r["materials"]):
            if x.get("crew_hours"):
                g = crews.setdefault(x["crew"], {"name": x["crew"], "crew_hours": 0.0, "hours": 0.0, "cost": 0.0})
                g["crew_hours"] += x["crew_hours"]
                g["hours"] += x["hours"]
                g["cost"] += x["labour_cost"] or 0.0
    roles: dict = {}
    for g in crews.values():
        for m in P.crew(R, g["name"])["members"]:
            w = roles.setdefault(m["role"], {"name": m["role"], "hours": 0.0, "cost": 0.0})
            w["hours"] += g["crew_hours"] * m["count"]
            w["cost"] += g["crew_hours"] * m["count"] * m["rate"]
    return {"crews": [{**g, "crew_hours": round(g["crew_hours"], 2), "hours": round(g["hours"], 2), "cost": round(g["cost"], 2)} for _n, g in sorted(crews.items())],
            "roles": [{**w, "hours": round(w["hours"], 2), "cost": round(w["cost"], 2)} for _n, w in sorted(roles.items())], "hours": round(sum(g["hours"] for g in crews.values()), 2)}


def summary(R: dict, by: str = "trade") -> dict:
    if by not in BY:
        raise S.ReviewError("Group by %s." % ", ".join(BY))
    t = T.table(R)
    live = counted(t)
    out: dict = {}
    for r in live:
        g = out.setdefault(tag(R, r, by), {**dict.fromkeys(B.KINDS, 0.0), "lines": {}})
        for k, v in B.kinds_of(r).items():
            g[k] += v
        n = g["lines"].setdefault((r["name"], r["unit"]), {"name": r["name"], "unit": r["unit"], "quantity": 0.0, "total": 0.0, "items": 0, "uncounted": 0})
        n["quantity"] += r["quantity"] or 0.0
        n["total"] += r["line_total"] or 0.0
        n["items"] += 1
        n["uncounted"] += r["quantity"] is None
    groups = []
    for k in sorted(out, key=lambda k: (k == NONE, k.lower())):
        g = out[k]
        lines = [{**n, "quantity": round(n["quantity"], 4), "total": round(n["total"], 2)} for _k, n in sorted(g["lines"].items())]
        groups.append({"name": k, **{x: round(g[x], 2) for x in B.KINDS}, "total": round(sum(g[x] for x in B.KINDS), 2), "lines": lines})
    return {"by": by, "groups": groups, **{x: round(sum(g[x] for g in groups), 2) for x in B.KINDS}, "total": round(sum(g["total"] for g in groups), 2),
            "currency": t["currency"], "units": t["units"], "uncounted": t["uncounted"], "superseded": t["superseded"], "order": order(live), "labour_hours": crew_hours(R, live)}


def order_key(name: str, unit: str) -> str:
    return "%s | %s" % (name.strip().lower(), unit)


def orders_itself(r: dict) -> bool:
    """An item with a recipe and no price of its own is only the measure of its materials; it is not bought."""
    return bool(not r["materials"] or r["unit_cost"] or r["labour"] or r.get("plant") or r.get("sub"))


def order(live: list) -> list:
    """What to buy over the whole job: each material once, rounded up to its pack over the sum and not room by room."""
    out: dict = {}

    def put(name, unit, need, pack, price, total):
        g = out.setdefault((name.strip().lower(), unit), {"name": name, "unit": unit, "need": 0.0, "pack": 0.0, "price": price, "total": 0.0})
        g["need"] += need
        g["pack"] = max(g["pack"], pack or 0.0)
        g["total"] += total

    for r in live:
        if r["quantity"] is None:
            continue
        if orders_itself(r):
            put(r["name"], r["unit"], r["quantity_with_waste"], r["pack"], r["unit_cost"], r["total"])
        for m in r["materials"]:
            put(m["name"], m["unit"], m["need"], m["pack"], m["unit_cost"], m["total"])
    return [{**g, "key": order_key(*k), "need": round(g["need"], 9), "order": round(C.packed(g["need"], g["pack"]), 4), "total": round(g["total"], 2)} for k, g in sorted(out.items())]
