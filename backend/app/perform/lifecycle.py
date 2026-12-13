import csv
import math
import re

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


def materials(h: dict) -> list:
    by = {}
    for q in quantities(h):
        m = by.setdefault(q["material"] or "(none)", {"material": q["material"] or "(none)", "volume_m3": 0.0, "area_m2": 0.0, "elements": 0})
        m["volume_m3"] += q["volume_m3"]
        m["area_m2"] += q["area_m2"]
        m["elements"] += 1
    return sorted(({**v, "volume_m3": round(v["volume_m3"], 3), "area_m2": round(v["area_m2"], 3)} for v in by.values()), key=lambda r: -r["volume_m3"])


HINTS = {"concrete": ["ready-mix concrete c30/37", "ready-mix concrete"], "steel": ["reinforcement steel", "structural steel", "steel"], "timber": ["sawn timber", "timber"],
         "wood": ["sawn timber", "glued laminated timber"], "roof covering": ["bitumen", "roof"], "glass": ["float glass", "glass"], "brick": ["brick"], "insulation": ["mineral wool", "insulation"]}


def suggest(material: str, limit: int = 6) -> list:
    from app.perform import factors as F

    low = material.lower().strip()
    words = [w for w in re.findall(r"[a-zA-Z]{3,}", low) if w not in ("the", "and", "with")]
    queries = [q for k, qs in HINTS.items() if k in low for q in qs] + [" ".join(words[:k]) for k in range(len(words), 0, -1)]
    seen, out = set(), []
    for q in queries:
        found = F.search(q, limit=200)
        found.sort(key=lambda e: (-sum(1 for w in q.split() if re.search(r"\b%s\b" % re.escape(w), e["name"].lower())), len(e["name"])))
        for e in found[:limit]:
            if e["id"] not in seen:
                seen.add(e["id"])
                out.append(e)
        if len(out) >= limit:
            break
    return out[:limit]


def assess_mapped(h: dict, mapping: dict, owner: dict | None = None) -> dict:
    from app.perform import factors as F

    rows, missing, notes, used = [], [], [], {}
    for m in materials(h):
        mat = m["material"]
        f = (owner or {}).get(mat.lower())
        if f:
            if f["unit"] == "m3":
                amount, unit_ = m["volume_m3"], "m3"
            elif f["unit"] == "m2":
                amount, unit_ = m["area_m2"], "m2"
            elif f["density"]:
                amount, unit_ = m["volume_m3"] * f["density"], "kg"
            else:
                raise PerformError("%s is measured in kg, so the table needs its density." % f["material"])
            rows.append({"material": mat, "factor": "your table", "source": "owner", "unit": unit_, "amount": round(amount, 3), "kgco2e": round(amount * f["factor"], 1), "elements": m["elements"]})
            used["owner"] = "Your own factor table"
            continue
        eid = mapping.get(mat)
        e = F.get(eid) if eid else None
        if not e:
            missing.append(mat)
            continue
        amount, why = F.amount_for(e, m["volume_m3"], m["area_m2"], m["elements"])
        if amount is None:
            notes.append("%s: %s" % (mat, why))
            missing.append(mat)
            continue
        rows.append({"material": mat, "factor": e["name"], "source": e["source"], "unit": e["unit"], "amount": round(amount, 3), "kgco2e": round(amount * e["gwp_a1a3"], 1), "elements": m["elements"]})
        used[e["source"]] = "%s (%s)" % (F.SOURCES.get(e["source"], {}).get("name", e["source"]), F.SOURCES.get(e["source"], {}).get("licence", ""))
    rows.sort(key=lambda r: -r["kgco2e"])
    return {"total_kgco2e": round(sum(r["kgco2e"] for r in rows), 1), "modules": "A1-A3", "materials": rows, "missing": missing, "notes": notes, "sources": used}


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
