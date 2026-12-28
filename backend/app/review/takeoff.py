import copy
import math

from app.review import store as S
from app.review import takeoffbid as B
from app.review import takeoffcalc as C
from app.review import takeoffformula as formula
from app.review import takeoffprices as P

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


def scales(pg: dict, pts: list) -> tuple:
    """The scale across and up the sheet for these points, and whether they leave a region drawn at another scale."""
    from app.review import plansets

    k = plansets.scale_at(pg, pts or [[-1.0, -1.0]])
    for g in pg.get("regions") or [] if pts else []:
        x0, y0, x1, y1 = g["box"]
        inside = sum(x0 <= p[0] <= x1 and y0 <= p[1] <= y1 for p in pts)
        if inside == len(pts):
            return g["scale"], g["scale"], False
        if inside and g["scale"] != k:
            return k, k, True
    xy = pg.get("scale_xy") or {}
    if k and xy.get("base") == pg.get("scale") and xy.get("said") == pg.get("calibrated"):
        return xy["x"], xy["y"], False
    return k, k, False


def unit_of(R: dict, it: dict, base: str) -> str:
    own = it.get("show") or ""
    return own if C.DIMENSION.get(own) == base else C.IMPERIAL[base] if R.get("take_units") == "imperial" else base


def _base(it: dict) -> str:
    if it["kind"] == "count":
        return "each"
    gives = it.get("gives") or ("volume" if it["kind"] == "area" and it.get("depth") else it["kind"])
    return {"length": "m", "perimeter": "m", "area": "m2", "volume": "m3"}[gives]


def quantity(R: dict, it: dict) -> dict:
    times = float(it.get("times", 1.0))
    if it.get("source") == "model":
        base = it["unit"]
        have = it.get("values") or {}
        want = {"length": "m", "area": "m2", "volume": "m3", "weight": "kg", "count": "each"}.get(it.get("gives") or "", base)
        base, v = (want, have[want]) if want in have else (base, it["value"])
        unit = unit_of(R, it, base)
        names = {"q": float(v), "l": have.get("m", 0.0), "a": have.get("m2", 0.0), "v": have.get("m3", 0.0)}
        return {"value": C.convert(float(v) * times, base, unit), "unit": unit, "base": base, "one": float(v), "names": names}
    base = _base(it)
    unit = unit_of(R, it, base)
    if it["kind"] == "count":
        n = float(len(it["pts"]))
        return {"value": n * times, "unit": "each", "base": "each", "one": n, "names": {"q": n}}
    kx, ky, odd = scales(S.page_of(R, it["set"], it["page"]), it["pts"])
    if not kx:
        return {"value": None, "unit": unit, "base": base, "note": "calibrate the sheet first", "issue": ["scale"]}
    issue = ["region"] if odd else []
    slope = math.sqrt(1.0 + (float(it.get("slope", 0.0)) / 100.0) ** 2)
    depth, wide = float(it.get("depth", 0.0)) / 1000.0, float(it.get("width", 0.0)) / 1000.0
    gap = sum(o["w"] * o["h"] * o["n"] for o in it.get("openings") or []) / 1e6
    ring = C.flat(it["pts"], kx, ky)
    if it["kind"] == "length":
        run = C.length(ring) * slope + float(it.get("drop", 0.0)) / 1000.0 * float(it.get("drops", 1.0))
        a = run * depth * float(it.get("sides", 1)) - gap * float(it.get("sides", 1)) if base == "m2" else run * depth - gap
        if base != "m" and not depth or base == "m3" and not wide:
            return {"value": None, "unit": unit, "base": base, "note": "type the height" if not depth else "type the width", "issue": ["height" if not depth else "width"]}
        if a < 0 and base != "m":
            a, issue = 0.0, [*issue, "openings"]
        names = {"q": run, "l": run, "a": max(a, 0.0), "v": max(a, 0.0) * wide, "o": gap, "p": 0.0, "h": 0.0}
        one = {"m": run, "m2": a, "m3": a * wide}[base]
    else:
        holes = [C.flat(h, kx, ky) for h in it.get("holes") or []]
        got, seen = C.region(tuple(map(tuple, it["pts"])), tuple(tuple(map(tuple, h)) for h in it.get("holes") or []))
        a = got * kx * ky / 1e6 * slope - gap
        if a < 0:
            a, seen = 0.0, (*seen, "openings")
        issue += seen
        p = C.length(ring, True)
        one = {"m": p, "m2": a, "m3": a * depth}[base]
        names = {"q": one, "l": p, "a": a, "v": a * depth, "o": gap, "p": p, "h": sum(C.length(h, True) for h in holes)}
    out = {"value": C.convert(one * times, base, unit), "unit": unit, "base": base, "one": one, "names": {**names, "d": depth, "t": wide}, "issue": issue}
    if it["kind"] == "area":
        out["area_m2"] = names["a"]
    return out


def cost(q: dict, it: dict) -> dict:
    if q["value"] is None:
        return {"material": None, "labour_cost": None, "plant_cost": None, "sub_cost": None, "total": None}
    qty = q["value"] * (1.0 + it.get("waste", 0.0) / 100.0)
    order = C.packed(qty, it.get("pack", 0.0))
    mat = C.cents(order * it.get("unit_cost", 0.0))
    lab, eq, sub = (C.cents(qty * it.get(k, 0.0)) for k in ("labour", "plant", "sub"))
    return {"quantity_with_waste": qty, "order": order, "material": mat, "labour_cost": lab, "plant_cost": eq, "sub_cost": sub, "total": round(mat + lab + eq + sub, 2)}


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
    if it.get("symbol"):
        it["auto"] = True
    _shape(it, raw, R)
    why = _prices(R, it, {k: v for k, v in raw.items() if v is not None}, _per(R, it))
    _crew(R, it, raw)
    if any(raw.get(k) for k in P.COSTS):
        _remember(R, it)
    R["items"].append(it)
    return {**it, "price_note": why} if why else it


def _per(R: dict, it: dict) -> float:
    q = quantity(R, it)
    return C.UNITS[q["base"]][q["unit"]]


def _remember(R: dict, it: dict) -> None:
    q = quantity(R, it)
    P.remember(R, it, C.UNITS[q["base"]][q["unit"]], q["base"])


def _shape(it: dict, raw: dict, R: dict | None) -> None:
    if raw.get("holes") is not None:
        if it["kind"] != "area":
            raise S.ReviewError("Only an area takes cut-outs.")
        it["holes"] = [S._pts(h, 3) for h in raw["holes"][:200]]
    for key, hi, read in (("depth", 1e6, C.mm), ("slope", 1000.0, C.pitch)):
        if raw.get(key) is not None:
            it[key] = _size(raw[key], key, hi, read)
    if raw.get("colour") is not None:
        it["colour"] = str(raw["colour"])[:20]
    _more(it, raw, R)
    if raw.get("formulas") is not None:
        out = []
        for f in raw["formulas"][:40]:
            try:
                formula.value(str(f.get("expr") or "q"), dict.fromkeys(NAMES, 1.0))
            except ArithmeticError:
                pass
            pack = P.amount(f.get("pack"), "pack", 1e6)
            line = {"name": str(f.get("name") or "Material")[:80], "expr": str(f.get("expr") or "q")[:200], "unit": str(f.get("unit") or "")[:12],
                    "unit_cost": P.amount(f.get("unit_cost"), "unit_cost"), "labour": P.amount(f.get("labour"), "labour"), **({"pack": pack} if pack else {}), **{k: P.amount(f[k], k) for k in ("plant", "sub") if f.get(k)}}
            if f.get("crew"):
                _crew(R, line, {"crew": f["crew"], "output": f.get("output") or 0.0})
            out.append(line)
        it["formulas"] = out


NAMES = ("q", "l", "a", "v", "p", "h", "d", "t", "o", "n", "w", "lf", "sf", "cy")
GIVES = {"length": ("length", "area", "volume"), "area": ("area", "volume", "perimeter"), "count": ("count",)}
TAGS = ("trade", "storey", "zone")


def _size(raw, key: str, hi: float, read=C.mm) -> float:
    try:
        v = read(raw)
    except (TypeError, ValueError) as err:
        raise S.ReviewError(str(err) or "%s is a number." % key)
    if not math.isfinite(v) or v < 0 or v > hi:
        raise S.ReviewError("%s is out of range." % key)
    return v


def _more(it: dict, raw: dict, R: dict | None = None) -> None:
    if raw.get("gives") is not None:
        g = str(raw["gives"])
        if g and g not in GIVES.get(it["kind"], ()) and not (it.get("source") == "model" and g in ("length", "area", "volume", "weight", "count")):
            raise S.ReviewError("This kind of item gives %s." % " or ".join(GIVES.get(it["kind"], ("a count",))))
        it["gives"] = g
    for key, hi in (("width", 1e6), ("drop", 1e6)):
        if raw.get(key) is not None:
            it[key] = _size(raw[key], key, hi)
    for key, hi in (("times", 1e5), ("drops", 1e5), ("pack", 1e6)):
        if raw.get(key) is not None:
            it[key] = _size(raw[key], key, hi, float)
    if raw.get("sides") is not None:
        if int(raw["sides"]) not in (1, 2):
            raise S.ReviewError("A wall is measured on one side or on both.")
        it["sides"] = int(raw["sides"])
    if raw.get("openings") is not None:
        out = []
        for o in raw["openings"][:200]:
            n = _size(o.get("n", 1), "Number of openings", 1e5, float)
            out.append({"name": str(o.get("name") or "")[:60], "w": _size(o.get("w"), "Opening width", 1e6), "h": _size(o.get("h"), "Opening height", 1e6), "n": n})
        it["openings"] = out
    if raw.get("unit") is not None and it.get("kind") in S.TAKE:
        if raw["unit"] and raw["unit"] not in C.DIMENSION:
            raise S.ReviewError("A unit is one of %s." % ", ".join(C.DIMENSION))
        it["show"] = str(raw["unit"])
    if raw.get("pattern") is not None:
        if raw["pattern"] not in ("", *C.PATTERNS):
            raise S.ReviewError("A pattern is %s." % ", ".join(C.PATTERNS))
        it["pattern"] = str(raw["pattern"])
    for key in TAGS:
        if raw.get(key) is not None:
            it[key] = str(raw[key]).strip()[:60]
    if raw.get("match") is not None:
        it["match"] = str(raw["match"])[:120]
    for key in ("alternate", "omitted_by"):
        if raw.get(key) is not None and R is not None:
            it[key] = B.alternate(R, raw[key])
    if it.get("alternate") and it.get("alternate") == it.get("omitted_by"):
        raise S.ReviewError("An item cannot belong to an alternate and be left out by the same one.")


def materials(R: dict, it: dict, q: dict) -> list:
    if not it.get("formulas") or q["value"] is None:
        return []
    times = float(it.get("times", 1.0))
    names = {**dict.fromkeys(NAMES, 0.0), **(q.get("names") or {}), "n": times, "w": 1.0 + it.get("waste", 0.0) / 100.0}
    names.update(lf=names["l"] / 0.3048, sf=names["a"] / 0.3048 ** 2, cy=names["v"] / 0.9144 ** 3)
    out = []
    for f in it["formulas"]:
        why = ""
        try:
            need = formula.value(f["expr"], names) * times
        except (ArithmeticError, S.ReviewError, ValueError, TypeError):
            need, why = 0.0, "the formula has no result for this item"
        pack = f.get("pack") or 0.0
        v = C.packed(need, pack)
        mat, lab, eq, sub = C.cents(v * f["unit_cost"]), C.cents(need * f["labour"]), C.cents(need * f.get("plant", 0.0)), C.cents(need * f.get("sub", 0.0))
        out.append({"name": f["name"], "expr": f["expr"], "quantity": round(v, 4), "need": need, "pack": pack, "unit": f["unit"], "unit_cost": f["unit_cost"], "labour": f["labour"], "plant": f.get("plant", 0.0), "sub": f.get("sub", 0.0),
                    "crew": f.get("crew", ""), "material": mat, "labour_cost": lab, "plant_cost": eq, "sub_cost": sub, "total": round(mat + lab + eq + sub, 2), **hours(R, f, need), **({"note": why} if why else {})})
    return out


def bid(R: dict, overhead: float | None = None, profit: float | None = None, tax: float | None = None) -> dict:
    t = table(R)
    return B.of(R, t, rates(R, {"overhead": overhead, "profit": profit, "tax": tax}))


PRICED = ("unit_cost", "labour", "waste", "plant", "sub")


def _prices(R: dict, it: dict, raw: dict, per: float | None = None) -> str:
    """Prices as given. When none is given, and per says how many units go into a base unit, the price list is asked for the name; the two are never mixed. A waste is no price.
    Says why a price there does not fit."""
    known, why = P.known(R, it["name"], quantity(R, it)["base"]) if per and all(raw.get(k) is None for k in P.COSTS) else ({}, "")
    known.update({k: known[k] / per for k in P.COSTS if k in known})
    for k in PRICED:
        v = P.amount(raw.get(k, known.get(k, it.get(k, 0.0))) or 0.0, k, 500.0 if k == "waste" else 1e9)
        if v or k in ("unit_cost", "labour", "waste"):
            it[k] = v
        else:
            it.pop(k, None)
    if known:
        if known.get("pack") and raw.get("pack") is None and not it.get("pack"):
            it["pack"] = known["pack"] * per
        if known.get("trade") and not it.get("trade"):
            it["trade"] = known["trade"]
        if known.get("crew") and known.get("output") and raw.get("labour") is None and raw.get("crew") is None and P.crew(R, known["crew"]):
            _crew(R, it, {"crew": known["crew"], "output": known["output"] * per})
    return why


def _crew(R: dict | None, rec: dict, raw: dict) -> None:
    """Labour from a crew and what it does in an hour; a labour price that is typed takes the place of the crew."""
    if raw.get("crew") is not None:
        name = str(raw["crew"]).strip()[:80]
        if name:
            if R is None and P.crew(None, name) is None:
                raise S.ReviewError("There is no crew called %s. Make it under Crews first." % name)
            rec["crew"] = P.take_crew(R, name)["name"] if R is not None else name
        elif rec.pop("crew", None):
            rec.pop("output", None)
    if raw.get("output") is not None:
        rec["output"] = P.amount(raw["output"], "output")
    if raw.get("labour") is not None and not raw.get("crew") and raw.get("output") is None:
        rec.pop("crew", None)
        rec.pop("output", None)
    if rec.get("crew"):
        c = P.crew(R, rec["crew"])
        rec["labour"] = P.rate(c) / rec["output"] if c and rec.get("output") else 0.0


def put_crew(R: dict, raw: dict) -> dict:
    """A crew changed in the job: the list keeps it too, and every item it works on follows."""
    c = P.save_crew(raw)
    R["crews"] = [x for x in R.get("crews") or [] if x["name"] != c["name"]] + [c]
    done = 0
    for it in R["items"]:
        for rec in (it, *(it.get("formulas") or [])):
            if rec.get("crew") == c["name"]:
                _crew(R, rec, {})
                done += 1
    return {"crew": c, "items": done}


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
    if raw.get("seen") or raw.get("pts") is not None or raw.get("flag") is not None and not raw["flag"]:
        it["seen"] = it["id"]
    elif raw.get("seen") is not None:
        it["auto"] = True
        it.pop("seen", None)
    was = quantity(R, it)
    _shape(it, raw, R)
    _same_money(it, was, quantity(R, it))
    _prices(R, it, {k: raw[k] if raw.get(k) is not None else it.get(k, 0.0) for k in PRICED})
    _crew(R, it, raw)
    if any(raw.get(k) is not None for k in PRICED) and any(it.get(k) or raw.get(k) is not None for k in P.COSTS):
        _remember(R, it)
    return it


def _same_money(it: dict, was: dict, now: dict) -> None:
    """Shown in another unit of the same kind, an item keeps its cost: the price per unit and the pack follow the unit."""
    if was["base"] != now["base"] or was["unit"] == now["unit"]:
        return
    f = C.UNITS[now["base"]][now["unit"]] / C.UNITS[was["base"]][was["unit"]]
    it["unit_cost"], it["labour"] = it.get("unit_cost", 0.0) / f, it.get("labour", 0.0) / f
    for k in ("plant", "sub"):
        if it.get(k):
            it[k] /= f
    for k in ("pack", "output"):
        if it.get(k):
            it[k] *= f


def edit_many(R: dict, ids: list, raw: dict) -> dict:
    keep = {k: v for k, v in raw.items() if k not in ("id", "ids", "pts", "holes", "set", "page", "symbol")}
    if not ids:
        raise S.ReviewError("Pick at least one item.")
    for i in ids:
        edit_item(R, str(i), keep)
    return {"items": list(ids)}


def set_units(R: dict, system: str, currency: str | None = None, rate: float | None = None) -> dict:
    if system not in ("metric", "imperial"):
        raise S.ReviewError("The units are metric or imperial.")
    was = [quantity(R, it) for it in R["items"]]
    R["take_units"] = system
    for it, q in zip(R["items"], was):
        _same_money(it, q, quantity(R, it))
    if currency is not None:
        cur, old = P.currency(currency), R.get("currency", "USD")
        kept = sum(any(rec.get(k) for rec in (it, *(it.get("formulas") or [])) for k in P.COSTS) for it in R["items"]) if rate is None and cur != old else 0
        if rate is not None and cur != old:
            _exchanged(R, old, cur, _size(rate, "The exchange rate", 1e6, P.number))
        R["currency"] = cur
        R["exchange"] = {k: v for k, v in (R.get("exchange") or {}).items() if k != cur} if rate is not None or cur == old else {}
        if kept:
            return {"units": system, "currency": cur, "note": "No rate was given, so the prices of %d item%s keep their numbers and now count as %s. To turn them into %s, set the currency back to %s, then give rate: what one %s is worth in %s." % (kept, "" if kept == 1 else "s", cur, cur, old, old, cur)}
    return {"units": system, "currency": R.get("currency", "USD")}


def _exchanged(R: dict, old: str, cur: str, rate: float) -> None:
    """Every price of the job in another currency; one unit of the old one is worth rate of the new one."""
    if not rate:
        raise S.ReviewError("An exchange rate is more than zero.")
    for it in R["items"]:
        for rec in (it, *(it.get("formulas") or [])):
            for k in P.COSTS:
                if rec.get(k):
                    rec[k] *= rate
    for c in R.get("crews") or []:
        for m in c["members"]:
            m["rate"] *= rate
    for x in (R.get("bid") or {}).get("lines") or []:
        if x.get("fixed"):
            x["fixed"] = C.cents(x["fixed"] * rate)
    for q in R.get("quotes") or []:
        for a in q["adjust"]:
            a["amount"] = C.cents(a["amount"] * rate)
    R["exchange"] = {**{k: v * rate for k, v in (R.get("exchange") or {}).items()}, old: rate}


def copy_items(R: dict, ids: list, to: list, values: dict | None = None) -> dict:
    """The same shapes on other sheets, as separate items, for storeys or rooms that repeat."""
    by = {x["id"]: x for x in R["items"]}
    made, bare = [], []
    if not ids or not to:
        raise S.ReviewError("Pick the items and the sheets to copy them to.")
    for t in to[:S.MAX_ITEMS]:
        pg = S.page_of(R, str(t["set"]), int(t["page"]))
        for i in ids:
            it = by.get(str(i))
            if it is None:
                raise KeyError("No takeoff item %s." % i)
            if it.get("source") == "model" or (it["set"], it["page"]) == (str(t["set"]), int(t["page"])):
                continue
            if any(p[0] > pg["w"] + 1.0 or p[1] > pg["h"] + 1.0 for p in it["pts"]):
                raise S.ReviewError("%s does not fit on sheet %s, which is smaller." % (it["name"], pg.get("number") or pg["label"]))
            if len(R["items"]) >= S.MAX_ITEMS:
                raise S.ReviewError("A project holds at most %d takeoff items." % S.MAX_ITEMS)
            new = {k: copy.deepcopy(v) for k, v in it.items() if k not in ("symbol", "flag", "flag_note", "from", "seen")}
            new.update(id=S.new_id(R, "T"), set=str(t["set"]), page=int(t["page"]), when=S.now(), auto=True)
            _more(new, values or {}, R)
            R["items"].append(new)
            made.append(new["id"])
        if not pg.get("scale"):
            bare.append(pg.get("number") or pg["label"])
    return {"items": made, "unscaled": bare}


def set_scale(R: dict, sid: str, pages: list, raw: dict) -> dict:
    """The scale of the sheets named, with one of its own up the sheet when the print is stretched."""
    def one(v, name):
        v = float(v)
        if not 0.001 <= v <= 1e6:
            raise S.ReviewError("%s is a number such as 100 for 1:100." % name)
        return v

    out = []
    for n in pages:
        pg = S.page_of(R, sid, int(n))
        if raw.get("points"):
            a, b = S._pts(raw["points"], 2)[:2]
            axis = str(raw.get("axis") or "")
            d = abs(a[0] - b[0]) if axis == "x" else abs(a[1] - b[1]) if axis == "y" else math.dist(a, b)
            real = _size(raw.get("distance"), "The real distance", 1e9)
            if d < 1.0 or not real:
                raise S.ReviewError("Pick two points at least 1 mm apart on the sheet and give the real distance between them.")
            k = one(real / d, "The scale")
            old = scales(pg, [])
            x, y = (k, old[1] or k) if axis == "x" else (old[0] or k, k) if axis == "y" else (k, k)
            said = "two points, %.0f mm" % real
        else:
            x = one(raw.get("scale"), "A scale")
            y = one(raw["up"], "A scale") if raw.get("up") else x
            said = "typed (1:%g)" % x if x == y else "typed (1:%g across, 1:%g up)" % (x, y)
        pg["scale"], pg["calibrated"] = x, said
        pg.pop("scale_xy", None)
        if abs(x / y - 1.0) > 1e-9:
            pg["scale_xy"] = {"x": x, "y": y, "base": x, "said": said}
        out.append({"page": pg["n"], "x": x, "y": y})
    return {"pages": out}


def from_model(R: dict, h: dict) -> list:
    from app.review import takeoffmodel as TM

    return measured_of(R, TM.groups(h), "")


def measured_of(R: dict, groups: list, file: str, more: dict | None = None) -> list:
    """The quantities of a building or of a file as items. Read again, they take the place of the last ones and keep their prices."""
    def ours(x: dict) -> bool:
        return x.get("source") == "model" and (x.get("file") or "") == file

    had = [x for x in R["items"] if ours(x)]
    R["items"] = [x for x in R["items"] if not ours(x)]
    if len(R["items"]) + len(groups) > S.MAX_ITEMS:
        raise S.ReviewError("A project holds at most %d takeoff items." % S.MAX_ITEMS)
    out = []
    for g in groups:
        old = next((x for x in had if x["name"] == g["name"] and x.get("storey", "") == g["storey"]), None) or next((x for x in had if x["name"] == g["name"]), None)
        kept = {k: v for k, v in (old or {}).items() if k not in ("id", "value", "values", "elements", "when", "storey", "kind", "unit", "name")}
        kind = "count" if g["unit"] == "each" else "area" if g["unit"] == "m2" else "length"
        it = {"mark": "", "assembly": "", **kept, "id": S.new_id(R, "T"), "name": g["name"], "kind": kind, "source": "model", "value": g["values"][g["unit"]], "values": g["values"], "unit": g["unit"],
              "elements": g["ids"][:2000], "storey": g["storey"], "when": S.now(), **(more or {})}
        if file:
            it["file"], it["key"] = file, g["key"]
        _prices(R,it, {k: old[k] for k in ("unit_cost", "labour", "waste") if old}, _per(R, it))
        R["items"].append(it)
        out.append(it)
    return out


def table(R: dict) -> dict:
    rows, total, old, bare, fresh, spelled = [], 0.0, 0, 0, 0, {}
    for it in R["items"]:
        q = quantity(R, it)
        c = cost(q, it)
        mats = materials(R, it, q)
        line = None if c["total"] is None else round(c["total"] + sum(m["total"] for m in mats), 2)
        past = superseded(R, it)
        issue = [*q.get("issue", []), *(["formula"] if any(m.get("note") for m in mats) else []), *(["output"] if any(x.get("crew") and not x.get("output") for x in (it, *(it.get("formulas") or []))) else [])]
        tags = {k: spelled.setdefault((k, it[k].casefold()), it[k]) for k in TAGS if it.get(k)}
        state = B.standing(R, it)
        look = not past and unseen(it)
        rows.append({**{k: it.get(k) for k in SHOWN}, **tags, "pts": it.get("pts", [])[:2000], "state": state, "unseen": look,
                     "quantity": q["value"], "unit": q["unit"], "one": q.get("one"), "base": q["base"], "issue": issue, "note": q.get("note", ""), "materials": mats, **c, **hours(R, it, c.get("quantity_with_waste") or 0.0), "line_total": line, "superseded": past})
        fresh += look
        if past:
            old += 1
        elif not state:
            total += line or 0.0
            bare += q["value"] is None
    return {"items": rows, "total": round(total, 2), "currency": R.get("currency", "USD"), "units": R.get("take_units", "metric"), "superseded": old, "uncounted": bare, "unseen": fresh, "bid": {**rates(R), "lines": B.named(rates(R))},
            "alternates": R.get("alternates") or [], "crews": P.crews(R), "exchange": R.get("exchange") or {}, "quotes": len(R.get("quotes") or []), "letter": R.get("letter") or {}}


SHOWN = ("id", "name", "kind", "set", "page", "mark", "assembly", "unit_cost", "labour", "waste", "source", "colour", "pattern", "depth", "width", "slope", "formulas", "holes", "flag", "flag_note", "from",
         "gives", "times", "drop", "drops", "sides", "openings", "pack", "show", "match", "plant", "sub", "crew", "output", "alternate", "omitted_by", "file", "key", *TAGS)


def unseen(it: dict) -> bool:
    """Nobody has looked at it since the program made it: a counted symbol, a copy, a file, or a measurement carried to a new issue."""
    return bool(it.get("auto") or it.get("flag")) and it.get("seen") != it["id"]


def hours(R: dict, rec: dict, qty: float) -> dict:
    """The hours of a crew for a quantity: how long it works, and the hours of all its people together."""
    c = P.crew(R, rec["crew"]) if rec.get("crew") and rec.get("output") else None
    if c is None:
        return {}
    h = qty / rec["output"]
    return {"crew_hours": round(h, 4), "hours": round(h * P.heads(c), 4)}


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
    _shape(probe, {"formulas": formulas}, None)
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


def from_list(R: dict, ids: list | None = None, dry: bool = False) -> dict:
    """The prices of the job made those of the price list again, item by item and in the recipes: what would change, and the change itself."""
    want, before = set(map(str, ids or [])), table(R)["total"]
    trial = copy.deepcopy(R) if dry else R
    out, odd = [], set()
    for it in trial["items"]:
        if want and it["id"] not in want or superseded(trial, it):
            continue
        q = quantity(trial, it)
        rows = [(it, it["name"], q["base"], C.UNITS[q["base"]][q["unit"]])]
        rows += [(f, f["name"], C.DIMENSION[f["unit"]], C.UNITS[C.DIMENSION[f["unit"]]][f["unit"]]) for f in it.get("formulas") or [] if f["unit"] in C.DIMENSION]
        for rec, name, base, per in rows:
            new, why = P.known(trial, name, base)
            if why:
                odd.add(why)
            if not new:
                continue
            had = {k: rec.get(k) or 0.0 for k in P.COSTS}
            now = {k: new[k] / per for k in P.COSTS}
            if all(abs(had[k] - now[k]) < 1e-6 for k in P.COSTS):
                continue
            out.append({"id": it["id"], "item": it["name"], "name": name, "was": round(sum(had.values()), 4), "now": round(sum(now.values()), 4)})
            for k, v in now.items():
                if v or k in ("unit_cost", "labour"):
                    rec[k] = v
                else:
                    rec.pop(k, None)
            for k in ("crew", "output"):
                rec.pop(k, None)
            if new.get("crew") and new.get("output"):
                _crew(trial, rec, {"crew": new["crew"], "output": new["output"] * per})
    after = table(trial)["total"]
    return {"rows": out, "before": before, "after": after, "change": round(after - before, 2), "odd": sorted(odd), "dry": dry}
