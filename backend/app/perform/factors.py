import json
import os
import re
import time
from functools import lru_cache
from pathlib import Path

from app.core import textfile
from app.perform.thermal import PerformError

UNITS = {"kg": "kg", "t": "t", "tonne": "t", "metric ton": "t", "m3": "m3", "m³": "m3", "cubic meter": "m3", "cubic metre": "m3", "m2": "m2", "m²": "m2",
         "square meter": "m2", "square metre": "m2", "m": "m", "piece": "piece", "pcs": "piece", "item": "piece", "unit": "piece", "ea": "piece"}
BUILTIN = Path(__file__).resolve().parent.parent / "data" / "lca" / "oekobaudat.json"
SOURCES = {
    "oekobaudat": {"name": "ÖKOBAUDAT generic datasets", "region": "Germany, Europe", "licence": "Free; unmodified data may be redistributed with the source named (BMWSB)", "bundled": True},
    "clf": {"name": "CLF North American Material Baselines", "region": "North America", "licence": "CC BY-SA 4.0, Carbon Leadership Forum", "bundled": False},
    "openepd": {"name": "openEPD declarations", "region": "as declared", "licence": "as stated by each declaration's owner", "bundled": False},
}


def unit(raw: str) -> str | None:
    s = str(raw or "").strip().lower().replace("1 ", "").replace("per ", "")
    s = re.sub(r"\s+", " ", s)
    if s in UNITS:
        return UNITS[s]
    for k, v in UNITS.items():
        if re.fullmatch(r"[\d.]*\s*" + re.escape(k), s):
            return v
    return None


def store_dir() -> Path:
    from app.core import config

    d = Path(str(config.data_dir())) / "lca"
    d.mkdir(parents=True, exist_ok=True)
    return d


@lru_cache(maxsize=1)
def _builtin() -> list:
    if not BUILTIN.is_file():
        return []
    raw = json.loads(BUILTIN.read_text(encoding="utf-8"))
    out = []
    for d in raw["datasets"]:
        amt = float(d["declared_amount"] or 1.0)
        out.append({"id": "oekobaudat:" + d["uuid"], "source": "oekobaudat", "name": d["name_en"] or d["name_de"], "name_local": d["name_de"], "category": d["classification"],
                    "unit": d["declared_unit"], "gwp_a1a3": d["gwp_total"]["A1-A3"] / amt, "gwp_c3c4": (d["gwp_total"].get("C3", 0.0) + d["gwp_total"].get("C4", 0.0)) / amt,
                    "gwp_d": d["gwp_total"].get("D", 0.0) / amt, "density": d.get("density_kg_m3"), "grammage": d.get("grammage_kg_m2"), "thickness_m": d.get("layer_thickness_m"),
                    "valid_until": d.get("valid_until"), "url": d.get("url"), "release": raw.get("release")})
    return out


def _imported() -> list:
    out = []
    for f in sorted(store_dir().glob("*.json")):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out += data.get("entries", [])
    return out


def all_entries() -> list:
    return _builtin() + _imported()


def sources() -> list:
    counts = {}
    for e in all_entries():
        counts[e["source"]] = counts.get(e["source"], 0) + 1
    imports = []
    for f in sorted(store_dir().glob("*.json")):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            imports.append({"file": f.name, "source": data.get("source"), "from": data.get("from"), "entries": len(data.get("entries", [])), "imported": data.get("imported")})
        except (OSError, ValueError):
            pass
    return [{"id": k, **v, "entries": counts.get(k, 0)} for k, v in SOURCES.items()] + [{"id": "imports", "files": imports}]


def search(q: str = "", source: str = "", unit_: str = "", limit: int = 50) -> list:
    words = [w for w in re.split(r"\s+", q.lower().strip()) if w]
    out = []
    for e in all_entries():
        if source and e["source"] != source:
            continue
        if unit_ and e["unit"] != unit_:
            continue
        hay = " ".join(str(e.get(k) or "") for k in ("name", "name_local", "category")).lower()
        if all(w in hay for w in words):
            out.append(e)
    return out[:max(1, min(limit, 500))]


def get(eid: str) -> dict | None:
    return next((e for e in all_entries() if e["id"] == eid), None)


def _save(source: str, origin: str, entries: list) -> dict:
    if not entries:
        raise PerformError("No usable rows were found: each needs a name, a declared unit and a GWP value for A1-A3.")
    name = "%s-%s.json" % (source, time.strftime("%Y%m%d-%H%M%S"))
    payload = {"source": source, "from": os.path.basename(origin), "imported": time.strftime("%Y-%m-%d %H:%M"), "licence": SOURCES[source]["licence"], "entries": entries}
    (store_dir() / name).write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"file": name, "source": source, "entries": len(entries), "sample": entries[:3]}


def _rows(path: str) -> list:
    ext = os.path.splitext(path)[1].lower()
    if ext == ".xlsx":
        from app.doc import xlsxread

        best = []
        for sheet in xlsxread.sheet_names(path):
            rows = xlsxread.read_rows(path, sheet)
            if _header_index(rows) is not None and len(rows) > len(best):
                best = rows
        return best
    if ext == ".csv":
        import csv

        with open(path, newline="", encoding=textfile.encoding_of(path)) as fh:
            return [list(r) for r in csv.reader(fh)]
    raise PerformError("Import a spreadsheet as .xlsx or .csv.")


def _cols(row: list) -> dict:
    found = {}
    for i, c in enumerate(row):
        s = str(c or "").strip().lower()
        if not s:
            continue
        if "name" not in found and any(k in s for k in ("product type", "material", "product", "category", "name")):
            found["name"] = i
        if "unit" not in found and ("declared unit" in s or s in ("unit", "functional unit", "du")):
            found["unit"] = i
        if "gwp" not in found and ("baseline" in s or ("gwp" in s and "a1" in s) or ("a1-a3" in s) or "kgco2e" in s.replace(" ", "")):
            found["gwp"] = i
        if "region" not in found and ("geograph" in s or "region" in s):
            found["region"] = i
    return found


def _header_index(rows: list) -> int | None:
    for i, r in enumerate(rows[:40]):
        c = _cols(r)
        if {"name", "unit", "gwp"} <= set(c):
            return i
    return None


def import_table(path: str, source: str) -> dict:
    if source not in ("clf",):
        raise PerformError("Spreadsheet imports are for the CLF baselines.")
    rows = _rows(path)
    hi = _header_index(rows)
    if hi is None:
        raise PerformError("No header row with a product name, a declared unit and a baseline or A1-A3 GWP column was found in the first 40 rows.")
    c = _cols(rows[hi])
    entries = []
    for n, r in enumerate(rows[hi + 1:], 1):
        try:
            name = str(r[c["name"]]).strip()
            u = unit(r[c["unit"]])
            g = float(str(r[c["gwp"]]).replace(",", "").strip())
        except (IndexError, ValueError, TypeError):
            continue
        if not name or not u:
            continue
        amount = 1.0
        m = re.match(r"\s*([\d.]+)\s*", str(r[c["unit"]]))
        if m:
            try:
                amount = float(m.group(1)) or 1.0
            except ValueError:
                amount = 1.0
        if u == "t":
            u, amount = "kg", amount * 1000.0
        region = str(r[c["region"]]).strip() if "region" in c and c["region"] < len(r) else ""
        entries.append({"id": "%s:%d:%s" % (source, n, re.sub(r"[^a-z0-9]+", "-", name.lower())[:40]), "source": source, "name": name + (" (%s)" % region if region else ""),
                        "name_local": "", "category": region, "unit": u, "gwp_a1a3": g / amount, "gwp_c3c4": None, "gwp_d": None, "density": None, "grammage": None, "thickness_m": None,
                        "valid_until": "", "url": "", "release": os.path.basename(path)})
    out = _save(source, path, entries)
    out["columns"] = {k: str(rows[hi][v]) for k, v in c.items()}
    return out


def import_openepd(path: str) -> dict:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        raise PerformError("The openEPD file cannot be read: %s" % err)
    docs = raw if isinstance(raw, list) else raw.get("epds") or raw.get("results") or [raw]
    entries = []
    for d in docs[:5000]:
        if not isinstance(d, dict):
            continue
        du = d.get("declared_unit") or {}
        u = unit(du.get("unit")) if isinstance(du, dict) else None
        qty = float(du.get("qty") or 1.0) if isinstance(du, dict) else 1.0
        gwp = None
        for method in ((d.get("impacts") or {}).values()):
            m = ((method or {}).get("gwp") or {}).get("A1A2A3") or {}
            if isinstance(m, dict) and m.get("mean") is not None:
                gwp = float(m["mean"])
                break
        if u is None or gwp is None:
            continue
        if u == "t":
            u, qty = "kg", qty * 1000.0
        kg = d.get("kg_per_declared_unit") or {}
        mass = float(kg.get("qty")) if isinstance(kg, dict) and kg.get("qty") else None
        name = str(d.get("product_name") or d.get("name") or d.get("id") or "EPD")[:160]
        maker = ((d.get("manufacturer") or {}).get("name") or "") if isinstance(d.get("manufacturer"), dict) else ""
        entries.append({"id": "openepd:" + str(d.get("id") or len(entries)), "source": "openepd", "name": name + (" · %s" % maker if maker else ""), "name_local": "",
                        "category": str((d.get("category") or {}).get("display_name") or "") if isinstance(d.get("category"), dict) else "", "unit": u, "gwp_a1a3": gwp / qty,
                        "gwp_c3c4": None, "gwp_d": None, "density": (mass / qty) if (mass and u == "m3") else None, "grammage": (mass / qty) if (mass and u == "m2") else None,
                        "thickness_m": None, "valid_until": str(d.get("valid_until") or ""), "url": str(d.get("doc") or ""), "release": os.path.basename(path)})
    return _save("openepd", path, entries)


def amount_for(entry: dict, volume_m3: float, area_m2: float, count: int = 1) -> tuple:
    u = entry["unit"]
    if u == "m3":
        return volume_m3, None
    if u == "m2":
        return area_m2, None
    if u == "piece":
        return float(count), None
    if u == "kg":
        if entry.get("density"):
            return volume_m3 * float(entry["density"]), None
        if entry.get("grammage"):
            return area_m2 * float(entry["grammage"]), None
        return None, "the factor is per kg and has no density; give one in your own table"
    return None, "unit %s cannot be taken from the model" % u
