import math

from app.review import store as S

BID = {"overhead": 10.0, "profit": 8.0, "tax": 0.0}


def _line(name: str, expr: str, unit: str) -> dict:
    return {"name": name, "expr": expr, "unit": unit, "unit_cost": 0.0, "labour": 0.0}


RECIPES = [
    {"name": "Concrete slab", "kind": "area", "formulas": [_line("Concrete", "a*d*1.05", "m3"), _line("Edge formwork", "(p+h)*d", "m2"), _line("Mesh sheets 2.4 x 4.8", "ceil(a*1.1/11.52)", "each")]},
    {"name": "Tiled floor", "kind": "area", "formulas": [_line("Tiles", "a*1.1", "m2"), _line("Adhesive, 20 kg bags", "ceil(a*4/20)", "each"), _line("Skirting", "p", "m")]},
    {"name": "Painted surface, two coats", "kind": "area", "formulas": [_line("Paint", "a*2/11", "l")]},
    {"name": "Stud wall (depth is the wall height)", "kind": "length", "formulas": [_line("Studs at 600", "ceil(q/0.6)+1", "each"), _line("Plates", "q*3", "m"), _line("Board 1.2 x 2.4, both sides", "ceil(q*d*2*1.1/2.88)", "each")]},
    {"name": "Strip footing 600 wide", "kind": "length", "formulas": [_line("Concrete", "q*0.6*d*1.05", "m3"), _line("Side formwork", "q*d*2", "m2"), _line("Main bars, 4 rows", "q*4*1.1", "m")]},
]


def _area(pts: list) -> float:
    return abs(sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts)))) / 2.0


def _length(pts: list, closed: bool = False) -> float:
    n = len(pts)
    segs = [(pts[i], pts[(i + 1) % n]) for i in range(n if closed else n - 1)]
    return sum(math.dist(a, b) for a, b in segs)


def quantity(R: dict, it: dict) -> dict:
    if it.get("source") == "model":
        return {"value": float(it["value"]), "unit": it["unit"]}
    from app.review import plansets

    pg = S.page_of(R, it["set"], it["page"])
    k = plansets.scale_at(pg, it["pts"])
    if it["kind"] == "count":
        return {"value": float(len(it["pts"])), "unit": "each"}
    if not k:
        return {"value": None, "unit": "m" if it["kind"] == "length" else "m2", "note": "calibrate the sheet first"}
    slope = math.sqrt(1.0 + (float(it.get("slope", 0.0)) / 100.0) ** 2)
    if it["kind"] == "length":
        return {"value": _length(it["pts"]) * k / 1000.0 * slope, "unit": "m"}
    a = (_area(it["pts"]) - sum(_area(hole) for hole in it.get("holes") or [])) * k * k / 1e6 * slope
    if it.get("depth"):
        return {"value": a * float(it["depth"]) / 1000.0, "unit": "m3", "area_m2": a}
    return {"value": a, "unit": "m2"}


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
    if raw.get("symbol") and kind == "count":
        s = raw["symbol"]
        b = S._pts([s["box"][:2], s["box"][2:4]], 2)
        it["symbol"] = {"page": int(s.get("page") or it["page"]), "box": b[0] + b[1], "any_rotation": bool(s.get("any_rotation")), "scales": [float(x) for x in (s.get("scales") or [1.0])][:5]}
    _shape(it, raw)
    _prices(it, raw)
    R["items"].append(it)
    return it


def _shape(it: dict, raw: dict) -> None:
    if raw.get("holes") is not None:
        if it["kind"] != "area":
            raise S.ReviewError("Only an area takes cut-outs.")
        it["holes"] = [S._pts(h, 3) for h in raw["holes"][:200]]
    for key, hi in (("depth", 1e6), ("slope", 1000.0)):
        if raw.get(key) is not None:
            v = float(raw[key])
            if v < 0 or v > hi:
                raise S.ReviewError("%s is out of range." % key)
            it[key] = v
    if raw.get("colour") is not None:
        it["colour"] = str(raw["colour"])[:20]
    if raw.get("formulas") is not None:
        from app.review import plansets

        out = []
        for f in raw["formulas"][:40]:
            plansets.formula(f.get("expr", "q"), {"q": 1.0, "p": 1.0, "a": 1.0, "d": 1.0, "h": 1.0})
            out.append({"name": str(f.get("name") or "Material")[:80], "expr": str(f.get("expr") or "q")[:200], "unit": str(f.get("unit") or "")[:12],
                        "unit_cost": float(f.get("unit_cost") or 0.0), "labour": float(f.get("labour") or 0.0)})
        it["formulas"] = out


def materials(R: dict, it: dict, q: dict) -> list:
    from app.review import plansets

    if not it.get("formulas") or q["value"] is None:
        return []
    names = {"q": q["value"], "a": q.get("area_m2", q["value"]), "d": float(it.get("depth", 0.0)) / 1000.0, "p": 0.0, "h": 0.0}
    if it["kind"] == "area":
        pg = S.page_of(R, it["set"], it["page"])
        k = plansets.scale_at(pg, it["pts"]) or 0.0
        names["p"] = _length(it["pts"], True) * k / 1000.0
        names["h"] = sum(_length(hole, True) for hole in it.get("holes") or []) * k / 1000.0
    out = []
    for f in it["formulas"]:
        v = plansets.formula(f["expr"], names)
        out.append({"name": f["name"], "quantity": round(v, 4), "unit": f["unit"], "unit_cost": f["unit_cost"], "labour": f["labour"], "material": round(v * f["unit_cost"], 2), "labour_cost": round(v * f["labour"], 2),
                    "total": round(round(v * f["unit_cost"], 2) + round(v * f["labour"], 2), 2)})
    return out


def bid(R: dict, overhead: float | None = None, profit: float | None = None, tax: float | None = None) -> dict:
    t = table(R)
    use = rates(R, {"overhead": overhead, "profit": profit, "tax": tax})
    overhead, profit, tax = use["overhead"], use["profit"], use["tax"]
    groups = {}
    for r in t["items"]:
        if r["superseded"]:
            continue
        g = groups.setdefault(r.get("assembly") or r["name"], {"material": 0.0, "labour": 0.0})
        g["material"] += round(r.get("material") or 0.0, 2) + sum(m["material"] for m in r.get("materials") or [])
        g["labour"] += round(r.get("labour_cost") or 0.0, 2) + sum(m["labour_cost"] for m in r.get("materials") or [])
    direct = sum(g["material"] + g["labour"] for g in groups.values())
    oh = direct * overhead / 100.0
    pr = (direct + oh) * profit / 100.0
    tx = (direct + oh + pr) * tax / 100.0
    return {"groups": [{"name": k, "material": round(v["material"], 2), "labour": round(v["labour"], 2), "total": round(v["material"] + v["labour"], 2)} for k, v in sorted(groups.items())],
            "direct": round(direct, 2), "overhead": round(oh, 2), "profit": round(pr, 2), "tax": round(tx, 2), "total": round(direct + oh + pr + tx, 2), "currency": t["currency"], "rates": use}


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
    if raw.get("flag") is not None and not raw["flag"]:
        it.pop("flag", None)
        it.pop("flag_note", None)
    _shape(it, raw)
    _prices(it, {k: raw[k] if raw.get(k) is not None else it.get(k, 0.0) for k in ("unit_cost", "labour", "waste")})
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
    rows, total, old = [], 0.0, 0
    for it in R["items"]:
        q = quantity(R, it)
        c = cost(q, it)
        mats = materials(R, it, q) if it.get("source") != "model" else []
        line = None if c["total"] is None else round(round(c["material"], 2) + round(c["labour_cost"], 2) + sum(m["material"] + m["labour_cost"] for m in mats), 2)
        past = superseded(R, it)
        rows.append({**{k: it.get(k) for k in ("id", "name", "kind", "set", "page", "mark", "assembly", "unit_cost", "labour", "waste", "source", "colour", "depth", "slope", "formulas", "holes", "flag", "flag_note", "from")}, "pts": it.get("pts", [])[:2000],
                     "quantity": q["value"], "unit": q["unit"], "note": q.get("note", ""), "materials": mats, **c, "line_total": line, "superseded": past})
        if past:
            old += 1
        else:
            total += line or 0.0
    return {"items": rows, "total": round(total, 2), "currency": R.get("currency", "USD"), "superseded": old, "bid": rates(R)}


def superseded(R: dict, it: dict) -> bool:
    st = R["sets"].get(it.get("set") or "")
    if st is None:
        return False
    pg = next((p for p in st["pages"] if p["n"] == it.get("page")), None)
    return bool(pg and (pg.get("superseded") or {}).get("set") in R["sets"])


def rates(R: dict, raw: dict | None = None) -> dict:
    cur = {**BID, **(R.get("bid") or {})}
    for k in BID:
        if raw and raw.get(k) is not None:
            v = float(raw[k])
            if not 0.0 <= v <= 500.0:
                raise S.ReviewError("Overhead, profit and tax are percentages from 0 to 500.")
            cur[k] = v
    return cur


def recipes_path() -> str:
    import os

    from app.core import config

    return os.path.join(str(config.data_dir()), "takeoff-recipes.json")


def recipes() -> list:
    import json

    try:
        with open(recipes_path(), encoding="utf-8") as fh:
            own = json.load(fh)
        own = [r for r in own if isinstance(r, dict) and r.get("name") and isinstance(r.get("formulas"), list)]
    except (OSError, ValueError, TypeError):
        own = []
    names = {r["name"] for r in own}
    return [{**r, "own": True} for r in own] + [{**r, "own": False} for r in RECIPES if r["name"] not in names]


def save_recipe(name: str, kind: str, formulas: list) -> dict:
    import json
    import os

    name = str(name or "").strip()[:80]
    if not name:
        raise S.ReviewError("A recipe needs a name.")
    probe = {"kind": kind if kind in S.TAKE else "area"}
    _shape(probe, {"formulas": formulas})
    if not probe["formulas"]:
        raise S.ReviewError("A recipe needs at least one line.")
    rec = {"name": name, "kind": probe["kind"], "formulas": probe["formulas"]}
    own = [{k: r[k] for k in ("name", "kind", "formulas")} for r in recipes() if r["own"] and r["name"] != name] + [rec]
    _write_recipes(own[-500:], json, os)
    return rec


def drop_recipe(name: str) -> None:
    import json
    import os

    own = [{k: r[k] for k in ("name", "kind", "formulas")} for r in recipes() if r["own"]]
    if name not in {r["name"] for r in own}:
        raise KeyError("No recipe of yours is called %s." % name)
    _write_recipes([r for r in own if r["name"] != name], json, os)


def _write_recipes(rows: list, json, os) -> None:
    tmp = recipes_path() + ".part"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(rows, fh, indent=1)
    os.replace(tmp, recipes_path())


def export_rows(R: dict) -> list:
    t = table(R)
    names = {sid: s["name"] for sid, s in R["sets"].items()}
    rows = [["Id", "Item", "Kind", "Set", "Page", "Mark", "Assembly", "Quantity", "Unit", "Waste %", "Quantity with waste", "Unit cost", "Labour per unit", "Material", "Labour", "Total"]]
    for r in t["items"]:
        if r["superseded"]:
            continue
        rows.append([r["id"], r["name"], r["kind"], names.get(r["set"] or "", "model" if r.get("source") == "model" else ""), r["page"] or "", r["mark"], r["assembly"],
                     None if r["quantity"] is None else round(r["quantity"], 4), r["unit"], r["waste"], None if r.get("quantity_with_waste") is None else round(r["quantity_with_waste"], 4),
                     r["unit_cost"], r["labour"], None if r["material"] is None else round(r["material"], 2), None if r["labour_cost"] is None else round(r["labour_cost"], 2), None if r["total"] is None else round(r["total"], 2)])
        for m in r["materials"]:
            rows.append([r["id"], "%s: %s" % (r["name"], m["name"]), "recipe", "", "", "", r["assembly"], m["quantity"], m["unit"], "", "", m["unit_cost"], m["labour"], m["material"], m["labour_cost"], m["total"]])
    rows.append(["", "Total", "", "", "", "", "", "", "", "", "", "", "", "", "", t["total"]])
    return rows


def bid_rows(R: dict) -> list:
    b = bid(R)
    r = b["rates"]
    rows = [["Assembly", "Material", "Labour", "Total"]] + [[g["name"], g["material"], g["labour"], g["total"]] for g in b["groups"]]
    rows += [["Direct cost", "", "", b["direct"]], ["Overhead %g%%" % r["overhead"], "", "", b["overhead"]], ["Profit %g%%" % r["profit"], "", "", b["profit"]], ["Tax %g%%" % r["tax"], "", "", b["tax"]], ["Bid", "", "", b["total"]]]
    return rows
