from app.review import store as S
from app.review import takeoff as T
from app.review import takeoffcalc as C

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
        return "Building model" if r.get("source") == "model" else ""
    pg = next((p for p in st["pages"] if p["n"] == r["page"]), {})
    return "%s, %s" % (st["name"], pg.get("number") or pg.get("label") or r["page"])


def tag(R: dict, r: dict, by: str) -> str:
    return (sheet_name(R, r) if by == "sheet" else str(r.get(by) or "")) or NONE


def costs(r: dict) -> tuple:
    return (r["material"] or 0.0) + sum(m["material"] for m in r["materials"]), (r["labour_cost"] or 0.0) + sum(m["labour_cost"] for m in r["materials"])


def summary(R: dict, by: str = "trade") -> dict:
    if by not in BY:
        raise S.ReviewError("Group by %s." % ", ".join(BY))
    t = T.table(R)
    live = [r for r in t["items"] if not r["superseded"]]
    out: dict = {}
    for r in live:
        g = out.setdefault(tag(R, r, by), {"material": 0.0, "labour": 0.0, "lines": {}})
        mat, lab = costs(r)
        g["material"] += mat
        g["labour"] += lab
        n = g["lines"].setdefault((r["name"], r["unit"]), {"name": r["name"], "unit": r["unit"], "quantity": 0.0, "total": 0.0, "items": 0, "uncounted": 0})
        n["quantity"] += r["quantity"] or 0.0
        n["total"] += r["line_total"] or 0.0
        n["items"] += 1
        n["uncounted"] += r["quantity"] is None
    groups = []
    for k in sorted(out, key=lambda k: (k == NONE, k.lower())):
        g = out[k]
        lines = [{**n, "quantity": round(n["quantity"], 4), "total": round(n["total"], 2)} for _k, n in sorted(g["lines"].items())]
        groups.append({"name": k, "material": round(g["material"], 2), "labour": round(g["labour"], 2), "total": round(g["material"] + g["labour"], 2), "lines": lines})
    return {"by": by, "groups": groups, "material": round(sum(g["material"] for g in groups), 2), "labour": round(sum(g["labour"] for g in groups), 2), "total": round(sum(g["total"] for g in groups), 2),
            "currency": t["currency"], "units": t["units"], "uncounted": t["uncounted"], "superseded": t["superseded"], "order": order(live)}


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
        if not r["materials"] or r["unit_cost"] or r["labour"]:
            put(r["name"], r["unit"], r["quantity_with_waste"], r["pack"], r["unit_cost"], r["total"])
        for m in r["materials"]:
            put(m["name"], m["unit"], m["need"], m["pack"], m["unit_cost"], m["total"])
    return [{**g, "need": round(g["need"], 4), "order": round(C.packed(g["need"], g["pack"]), 4), "total": round(g["total"], 2)} for _k, g in sorted(out.items())]
