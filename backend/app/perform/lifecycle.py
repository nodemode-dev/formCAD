import csv
import math

from app.building import model as M
from app.perform.thermal import PerformError

UNITS = ("m3", "m2", "kg")


def read_factors(path: str) -> dict:
    out = {}
    with open(path, newline="", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            r = {str(k or "").strip().lower(): str(v or "").strip() for k, v in row.items()}
            mat, unit = r.get("material", ""), r.get("unit", "m3").lower()
            if not mat:
                continue
            if unit not in UNITS:
                raise PerformError("Factor table units are m3, m2 or kg (row %s)." % mat)
            try:
                f = float(r.get("factor", ""))
                dens = float(r["density"]) if r.get("density") else None
            except ValueError:
                raise PerformError("The factor for %s is not a number." % mat)
            out[mat.lower()] = {"material": mat, "unit": unit, "factor": f, "density": dens}
    if not out:
        raise PerformError("The factor table has no rows; it needs columns material, unit (m3, m2 or kg), factor and, for kg factors, density.")
    return out


def quantities(h: dict) -> list:
    rows = []
    for e in h["elements"].values():
        if not M.visible(h, e):
            continue
        k = e["kind"]
        vol = area = 0.0
        if k == "wall":
            L = math.dist(e["start"], e["end"])
            holes = sum(o["width"] * o["height"] for o in h["elements"].values() if o["kind"] in ("door", "window") and o.get("host") == e["id"])
            area = max(L * e["height"] - holes, 0.0)
            vol = area * e["thickness"]
        elif k in ("slab", "roof"):
            r = e["outline"]
            area = abs(sum(r[i][0] * r[(i + 1) % len(r)][1] - r[(i + 1) % len(r)][0] * r[i][1] for i in range(len(r)))) / 2.0
            vol = area * e["thickness"]
        elif k in ("column", "beam"):
            p = e["profile"]
            sec = p.get("area") or (math.pi * (p["w"] / 2.0) ** 2 if p["kind"] == "circle" else p["w"] * p["d"])
            L = e["height"] if k == "column" else math.dist(e["start"], e["end"])
            vol = sec * L
        else:
            continue
        rows.append({"id": e["id"], "kind": k, "material": e.get("material") or "", "volume_m3": vol / 1e9, "area_m2": area / 1e6})
    return rows


def assess(h: dict, factors: dict) -> dict:
    by = {}
    missing = set()
    for q in quantities(h):
        f = factors.get(q["material"].lower())
        if not f:
            missing.add(q["material"] or "(none)")
            continue
        if f["unit"] == "m3":
            amount = q["volume_m3"]
        elif f["unit"] == "m2":
            amount = q["area_m2"]
        else:
            if not f["density"]:
                raise PerformError("%s is measured in kg, so the table needs its density." % f["material"])
            amount = q["volume_m3"] * f["density"]
        b = by.setdefault(f["material"], {"material": f["material"], "unit": f["unit"], "amount": 0.0, "kgco2e": 0.0, "elements": 0})
        b["amount"] += amount
        b["kgco2e"] += amount * f["factor"]
        b["elements"] += 1
    rows = sorted(({**v, "amount": round(v["amount"], 3), "kgco2e": round(v["kgco2e"], 1)} for v in by.values()), key=lambda r: -r["kgco2e"])
    return {"total_kgco2e": round(sum(r["kgco2e"] for r in rows), 1), "materials": rows, "missing": sorted(missing)}
