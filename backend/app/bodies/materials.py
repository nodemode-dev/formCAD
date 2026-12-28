import copy
import functools
import json
import math
import os
import re
import tempfile
import threading
from pathlib import Path

from app.core import config

TABLE = "materials"
SHIPPED = Path(__file__).resolve().parents[1] / "data" / "materials.json"
COMMON = SHIPPED.with_name("materials-common.json")
OWN = "Your materials"
USER_NAME = "materials-user.json"
MAX_ROWS = 2000
MAX_TEXT = 2000
UNITS = {"density": "kg/m3", "youngs_modulus": "GPa", "poissons_ratio": "1"}
FIELDS = ("name", "grade", "density", "youngs_modulus", "poissons_ratio", "provenance", "single_source_fields", "single_source")
_lock = threading.Lock()


class MaterialError(ValueError):
    pass


def user_path() -> Path:
    return config.data_dir() / USER_NAME


def read_rows(path: Path) -> list:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    rows = data.get("materials") if isinstance(data, dict) else None
    return [r for r in rows if isinstance(r, dict)][:MAX_ROWS] if isinstance(rows, list) else []


def number(row: dict, key: str, low: float, high: float, label: str, inclusive_low: bool = False) -> float:
    try:
        v = float(row.get(key))
    except (TypeError, ValueError):
        raise MaterialError("%s needs a number." % label)
    if not math.isfinite(v) or v > high or v < low or (v == low and not inclusive_low):
        raise MaterialError("%s must be between %g and %g." % (label, low, high))
    return v


def clean_row(row: dict) -> dict:
    name = str(row.get("name") or "").strip()
    if not name or len(name) > 80 or any(ord(c) < 32 for c in name) or name.startswith("@"):
        raise MaterialError("A material needs a name of 1 to 80 characters.")
    out = {
        "name": name,
        "grade": str(row.get("grade") or "")[:120],
        "density": number(row, "density", 0.0, 30000.0, "Density (kg/m3)"),
        "youngs_modulus": number(row, "youngs_modulus", 0.0, 2000.0, "Young's modulus (GPa)"),
        "poissons_ratio": number(row, "poissons_ratio", -1.0, 0.5, "Poisson's ratio"),
        "provenance": str(row.get("provenance") or "").strip()[:MAX_TEXT] or "Entered by the user; no external source recorded.",
        "single_source_fields": [f for f in (row.get("single_source_fields") or []) if f in ("density", "youngs_modulus", "poissons_ratio")],
        "single_source": bool(row.get("single_source", False)),
    }
    return out


@functools.lru_cache(maxsize=1)
def shipped() -> tuple:
    return tuple(dict(clean_row(r), origin="shipped", id=str(r.get("id") or ""), category=str(r.get("category") or "")) for path in (COMMON, SHIPPED) for r in read_rows(path))


def shipped_rows() -> list:
    return copy.deepcopy(list(shipped()))


def user_rows() -> list:
    out = []
    for r in read_rows(user_path()):
        try:
            out.append(dict(clean_row(r), origin="user", id="", category=OWN))
        except MaterialError:
            continue
    return out


def library() -> dict:
    own = {r["name"].casefold(): r for r in reversed(user_rows())}
    rows = [r for r in shipped_rows() if r["name"].casefold() not in own]
    order = {c: i for i, c in enumerate(dict.fromkeys(r["category"] for r in rows))}
    rows.sort(key=lambda r: order[r["category"]])
    return {"units": dict(UNITS), "materials": rows + list(reversed(own.values()))}


def names_of(row: dict) -> list:
    found = [row["name"], row.get("id") or ""] + re.sub(r"\(.*?\)", "", row["grade"]).split(",")
    found += [re.sub(r"^\s*(AISI|ASTM|EN|EN AC|UNS)[ -]", "", t) for t in found]
    return [t.strip().casefold() for t in found if t.strip()]


def named(name: str):
    want = str(name).strip().casefold()
    return next((r for r in library()["materials"] if r["name"].casefold() == want), None)


def find(name: str):
    """The material of this name, or the only one with this id, grade or number, as in S235, 1.4301 or C45."""
    want = str(name).strip().casefold()
    hits = [r for r in library()["materials"] if want in names_of(r)] if want else []
    return named(name) or (hits[0] if len(hits) == 1 else None)


def close_to(name: str) -> list:
    words = [w.casefold() for w in re.findall(r"\w{2,}", str(name))]
    rows = [(sum(w in ("%s %s %s" % (r["name"], r["grade"], r["category"])).casefold() for w in words), r["name"]) for r in library()["materials"]]
    best = max((n for n, _name in rows), default=0)
    return [name for n, name in rows if n == best and best]


def write_user(rows: list) -> None:
    path = user_path()
    payload = {"format": "formcad-materials", "version": 1, "units": dict(UNITS), "materials": [{k: r[k] for k in FIELDS if k in r} for r in rows]}
    fd, tmp = tempfile.mkstemp(prefix="materials-", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2)
        os.replace(tmp, path)
    except OSError as err:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise MaterialError("The materials file could not be written (%s)." % err.strerror)


def add_user(row: dict) -> dict:
    clean = clean_row(row)
    with _lock:
        if named(clean["name"]) is not None:
            raise MaterialError("A material called %s already exists." % clean["name"])
        rows = [dict(r) for r in user_rows()]
        if len(rows) >= MAX_ROWS:
            raise MaterialError("The materials library is full.")
        rows.append(clean)
        write_user(rows)
    return dict(clean, origin="user")


def update_user(name: str, row: dict) -> dict:
    with _lock:
        rows = [dict(r) for r in user_rows()]
        at = next((i for i, r in enumerate(rows) if r["name"].casefold() == name.casefold()), None)
        if at is None:
            raise MaterialError("Only materials you added can be changed; %s is not one of them." % name)
        merged = dict(rows[at])
        merged.update({k: v for k, v in row.items() if k in FIELDS})
        clean = clean_row(merged)
        if clean["name"].casefold() != name.casefold() and named(clean["name"]) is not None:
            raise MaterialError("A material called %s already exists." % clean["name"])
        rows[at] = clean
        write_user(rows)
    return dict(clean, origin="user")


def delete_user(name: str) -> dict:
    with _lock:
        rows = [dict(r) for r in user_rows()]
        keep = [r for r in rows if r["name"].casefold() != name.casefold()]
        if len(keep) == len(rows):
            raise MaterialError("Only materials you added can be removed; %s is not one of them." % name)
        write_user(keep)
    return {"removed": name}


def doc_rows(d) -> list:
    t = d.tables.get(TABLE)
    return t.values() if t is not None else []


def doc_row(d, name: str):
    t = d.tables.get(TABLE)
    return t.get(name) if (t is not None and name) else None


def bring_in(d, name: str, refresh: bool = False) -> dict:
    have = doc_row(d, name)
    if have is not None and not refresh:
        return have
    src = find(name)
    if src is None:
        if have is not None:
            return have
        near = close_to(name)
        raise MaterialError("There is no material called %s in the library. %s" % (name, "Close to it: %s." % ", ".join(near[:12]) if near else "MATERIALLIB lists all of them."))
    held = doc_row(d, src["name"])
    if held is not None and not refresh:
        return held
    rec = {k: copy.deepcopy(src[k]) for k in FIELDS if k in src}
    d.table_set(TABLE, rec)
    return rec


def assign(d, body, name: str, refresh: bool = False) -> dict:
    if not name:
        target = d.modify(body.handle)
        target.material = ""
        return {"handle": body.handle, "material": ""}
    rec = bring_in(d, name, refresh)
    target = d.modify(body.handle)
    target.material = rec["name"]
    return {"handle": body.handle, "material": rec["name"], "density": rec["density"]}


def density_of(d, body):
    rec = doc_row(d, getattr(body, "material", ""))
    return float(rec["density"]) if rec is not None else None
