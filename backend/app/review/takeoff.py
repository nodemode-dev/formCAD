import math

from app.review import store as S


def _area(pts: list) -> float:
    return abs(sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts)))) / 2.0


def _length(pts: list, closed: bool = False) -> float:
    n = len(pts)
    segs = [(pts[i], pts[(i + 1) % n]) for i in range(n if closed else n - 1)]
    return sum(math.dist(a, b) for a, b in segs)


def quantity(R: dict, it: dict) -> dict:
    if it.get("source") == "model":
        return {"value": float(it["value"]), "unit": it["unit"]}
    pg = S.page_of(R, it["set"], it["page"])
    k = pg.get("scale")
    if it["kind"] == "count":
        return {"value": float(len(it["pts"])), "unit": "each"}
    if not k:
        return {"value": None, "unit": "m" if it["kind"] == "length" else "m2", "note": "calibrate the sheet first"}
    if it["kind"] == "length":
        return {"value": _length(it["pts"]) * k / 1000.0, "unit": "m"}
    return {"value": _area(it["pts"]) * k * k / 1e6, "unit": "m2"}


def cost(q: dict, it: dict) -> dict:
    if q["value"] is None:
        return {"material": None, "labour_cost": None, "total": None}
    qty = q["value"] * (1.0 + it.get("waste", 0.0) / 100.0)
    mat = qty * it.get("unit_cost", 0.0)
    lab = qty * it.get("labour", 0.0)
    return {"quantity_with_waste": qty, "material": mat, "labour_cost": lab, "total": mat + lab}


def add_item(R: dict, raw: dict) -> dict:
    if len(R["items"]) >= S.MAX_ITEMS:
        raise S.ReviewError("A project holds at most %d takeoff items." % S.MAX_ITEMS)
    kind = str(raw.get("kind") or "")
    if kind not in S.TAKE:
        raise S.ReviewError("A takeoff item is a length, an area or a count.")
    S.page_of(R, str(raw.get("set") or ""), int(raw.get("page") or 1))
    pts = S._pts(raw.get("pts"), 1 if kind == "count" else 2 if kind == "length" else 3)
    it = {"id": S.new_id(R, "T"), "name": str(raw.get("name") or kind.capitalize())[:120], "kind": kind, "set": str(raw["set"]), "page": int(raw.get("page") or 1), "pts": pts,
          "mark": str(raw.get("mark") or "")[:40], "assembly": str(raw.get("assembly") or "")[:80], "when": S.now()}
    _prices(it, raw)
    R["items"].append(it)
    return it


def _prices(it: dict, raw: dict) -> None:
    known = S.prices().get(it["name"], {})
    for k in ("unit_cost", "labour", "waste"):
        v = raw.get(k, known.get(k, it.get(k, 0.0)))
        try:
            v = float(v or 0.0)
        except (TypeError, ValueError):
            raise S.ReviewError("%s is a number." % k)
        if v < 0 or v > 1e9 or (k == "waste" and v > 500):
            raise S.ReviewError("%s is out of range." % k)
        it[k] = v


def edit_item(R: dict, iid: str, raw: dict) -> dict:
    it = next((x for x in R["items"] if x["id"] == iid), None)
    if it is None:
        raise KeyError("No takeoff item %s." % iid)
    if raw.get("name") is not None:
        it["name"] = str(raw["name"])[:120]
    if raw.get("mark") is not None:
        it["mark"] = str(raw["mark"])[:40]
    if raw.get("assembly") is not None:
        it["assembly"] = str(raw["assembly"])[:80]
    if raw.get("pts") is not None and it.get("source") != "model":
        it["pts"] = S._pts(raw["pts"], 1 if it["kind"] == "count" else 2 if it["kind"] == "length" else 3)
    _prices(it, {k: raw[k] for k in ("unit_cost", "labour", "waste") if raw.get(k) is not None})
    if any(raw.get(k) is not None for k in ("unit_cost", "labour", "waste")):
        S.remember_price(it["name"], it["unit_cost"], it["labour"], it["waste"])
    return it


def from_model(R: dict, h: dict) -> list:
    from app.building import data as BD

    R["items"] = [x for x in R["items"] if x.get("source") != "model"]
    groups: dict = {}
    for e in h["elements"].values():
        k = e["kind"]
        if k in ("space", "mass"):
            continue
        m = BD.measure(h, e)
        if k == "wall":
            key, unit, val = ("Walls %s %d mm" % (e.get("material", ""), round(e["thickness"])), "m2", m.get("area", 0.0) / 1e6)
        elif k in ("slab", "roof"):
            key, unit, val = ("%s %s" % ("Slabs" if k == "slab" else "Roofs", e.get("material", "")), "m2", m.get("area", 0.0) / 1e6)
        elif k in ("door", "window"):
            key, unit, val = ("%s %dx%d" % (k.capitalize() + "s", round(e["width"]), round(e["height"])), "each", 1.0)
        elif k in ("beam", "railing"):
            key, unit, val = ("%ss" % k.capitalize(), "m", (m.get("length") or 0.0) / 1000.0 if k == "railing" else math.dist(e["start"], e["end"]) / 1000.0)
        else:
            key, unit, val = ("%ss" % k.capitalize(), "each", 1.0)
        g = groups.setdefault(key, {"value": 0.0, "unit": unit, "ids": []})
        g["value"] += val
        g["ids"].append(e["id"])
    out = []
    for name, g in sorted(groups.items()):
        it = {"id": S.new_id(R, "T"), "name": name.strip(), "kind": "count" if g["unit"] == "each" else "area" if g["unit"] == "m2" else "length", "source": "model", "value": round(g["value"], 4), "unit": g["unit"],
              "elements": g["ids"][:2000], "mark": "", "assembly": "", "when": S.now()}
        _prices(it, {})
        R["items"].append(it)
        out.append(it)
    return out


def table(R: dict) -> dict:
    rows, total = [], 0.0
    for it in R["items"]:
        q = quantity(R, it)
        c = cost(q, it)
        rows.append({**{k: it.get(k) for k in ("id", "name", "kind", "set", "page", "mark", "assembly", "unit_cost", "labour", "waste", "source")}, "pts": it.get("pts", [])[:2000], "quantity": q["value"], "unit": q["unit"], "note": q.get("note", ""), **c})
        total += c["total"] or 0.0
    return {"items": rows, "total": round(total, 2), "currency": R.get("currency", "USD")}


def export_rows(R: dict) -> list:
    t = table(R)
    names = {sid: s["name"] for sid, s in R["sets"].items()}
    rows = [["Id", "Item", "Kind", "Set", "Page", "Mark", "Assembly", "Quantity", "Unit", "Waste %", "Quantity with waste", "Unit cost", "Labour per unit", "Material", "Labour", "Total"]]
    for r in t["items"]:
        rows.append([r["id"], r["name"], r["kind"], names.get(r["set"] or "", "model" if r.get("source") == "model" else ""), r["page"] or "", r["mark"], r["assembly"],
                     None if r["quantity"] is None else round(r["quantity"], 4), r["unit"], r["waste"], None if r.get("quantity_with_waste") is None else round(r["quantity_with_waste"], 4),
                     r["unit_cost"], r["labour"], None if r["material"] is None else round(r["material"], 2), None if r["labour_cost"] is None else round(r["labour_cost"], 2), None if r["total"] is None else round(r["total"], 2)])
    rows.append(["", "Total", "", "", "", "", "", "", "", "", "", "", "", "", "", t["total"]])
    return rows
