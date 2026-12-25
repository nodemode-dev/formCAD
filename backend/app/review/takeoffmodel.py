SKIP = ("space", "mass", "opening")


def _measures(sh, h: dict, e: dict) -> tuple:
    """The name, the usual unit and every measure of one element, as the schedules and the IFC file give them."""
    from app.building import data

    k = e["kind"]
    m = data.measure(h, e, sh)
    v = {u: m[key] for u, key in (("m2", "area"), ("m3", "volume"), ("m", "length"), ("kg", "weight")) if key in m}
    if k in ("slab", "roof", "ceiling"):
        v["m"] = m.get("perimeter", 0.0)
    size = str((e.get("profile") or {}).get("name") or e.get("material") or "")
    name = {"curtain": "Curtain walls", "railing": "Railings"}.get(k, "%ss %s" % (k.capitalize(), size)).strip()
    if k == "wall":
        name += " %d mm" % round(e["thickness"])
    elif k in ("door", "window"):
        name = "%ss %dx%d" % (k.capitalize(), round(e["width"]), round(e["height"]))
    elif k not in ("slab", "roof", "ceiling", "beam", "column", "curtain", "railing"):
        name = "%ss" % k.capitalize()
    unit = {"wall": "m2", "slab": "m2", "roof": "m2", "ceiling": "m2", "curtain": "m2", "beam": "m", "railing": "m"}.get(k, "each")
    return name, unit, {**v, "each": 1.0}


def groups(h: dict) -> list:
    """The building's quantities by element type and storey: what is built new, and apart from it what is taken down."""
    from app.building import model as M
    from app.building import solids, steel

    sh = solids.Shapes(h)
    bars: dict = {}
    if any(e["kind"] == "rebar" for e in h["elements"].values()):
        for r in steel.bending_schedule(h)["rows"]:
            bars[r["element"]] = bars.get(r["element"], 0.0) + r["mass_kg"]
    names = {s["id"]: s["name"] for s in h["storeys"]}
    part = {"m": 1e3, "m2": 1e6, "m3": 1e9, "kg": 1.0, "each": 1.0}
    out: dict = {}
    for e in h["elements"].values():
        if e["kind"] in SKIP or e.get("status") == "existing" or not M.visible(h, e):
            continue
        name, unit, vals = _measures(sh, h, e)
        if e["kind"] == "rebar":
            name, unit, vals = "Reinforcement H%g" % e["diameter"], "kg", {"kg": bars.get(e["id"], 0.0), "each": 1.0}
        name = ("Take down: " if e.get("status") == "demolish" else "") + name.strip()
        key = (name, h_index(h, e["storey"]))
        g = out.setdefault(key, {"name": name, "storey": names.get(e["storey"], ""), "unit": unit, "values": {}, "ids": []})
        for u, v in vals.items():
            g["values"][u] = g["values"].get(u, 0.0) + v / part[u]
        g["ids"].append(e["id"])
    for g in out.values():
        g["values"] = {u: round(v, 6) for u, v in g["values"].items()}
    return [out[k] for k in sorted(out)]


def h_index(h: dict, sid: str) -> int:
    return next((i for i, s in enumerate(h["storeys"]) if s["id"] == sid), 0)


def compare(items: list) -> dict:
    """What was measured on the drawings beside what the building holds, by name and unit over every storey."""
    model: dict = {}
    for r in items:
        if r.get("source") == "model":
            g = model.setdefault(r["name"], {"name": r["name"], "unit": r["unit"], "model": 0.0, "measured": 0.0, "items": 0})
            g["model"] += r["quantity"] or 0.0
    loose = []
    for r in items:
        if r.get("source") == "model" or r["superseded"]:
            continue
        g = model.get(r.get("match") or r["name"])
        if g is None or r["quantity"] is None or g["unit"] != r["unit"]:
            if r.get("match") or g is not None:
                loose.append({"name": r["name"], "with": (g or {}).get("name", r.get("match")), "unit": r["unit"], "model_unit": (g or {}).get("unit", "")})
            continue
        g["measured"] += r["quantity"]
        g["items"] += 1
    rows = []
    for g in model.values():
        off = g["measured"] - g["model"]
        rows.append({"name": g["name"], "unit": g["unit"], "model": round(g["model"], 4), "measured": round(g["measured"], 4), "items": g["items"], "difference": round(off, 4),
                     "percent": round(off / g["model"] * 100.0, 2) if g["model"] else None, "ok": bool(g["items"]) and abs(off) <= 0.02 * max(g["model"], 1e-9)})
    return {"rows": rows, "unlike": loose}
