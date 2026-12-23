import csv
import io
import json
import math
import os
import re
import threading
from pathlib import Path

from app.core import config

FILE = "size-tables.json"
HEADER = "OWNSIZES"
SCHEMA = 1
MAX_BYTES = 4 * 1024 * 1024
MAX_ROWS = 5000
MAX_MM = 3000.0
DENSITY = 7850.0
INCH = 25.4
LOCK = threading.RLock()
KINDS = {
    "gauge": {"label": "Sheet metal gauge", "need": ("t",), "may": ()},
    "beam": {"label": "Beam (I or H)", "need": ("h", "b", "tw", "tf"), "may": ("r",)},
    "channel": {"label": "Channel", "need": ("h", "b", "tw", "tf"), "may": ("r",)},
    "tee": {"label": "Tee", "need": ("h", "b", "tw", "tf"), "may": ()},
    "round tube": {"label": "Round tube", "need": ("d", "t"), "may": ()},
    "angle": {"label": "Angle", "need": ("h", "b", "t"), "may": ("r",)},
    "hollow section": {"label": "Square or rectangular hollow section", "need": ("h", "b", "t"), "may": ("r",)},
}
WORDS = {"gauge": "gauge", "gage": "gauge", "sheet": "gauge", "beam": "beam", "i": "beam", "h": "beam", "channel": "channel", "u": "channel", "c": "channel", "tee": "tee", "t": "tee",
         "round tube": "round tube", "tube": "round tube", "pipe": "round tube", "chs": "round tube", "angle": "angle", "l": "angle", "hollow section": "hollow section", "hollow": "hollow section",
         "rhs": "hollow section", "shs": "hollow section"}
COLUMNS = ("type", "name", "unit", "h", "b", "d", "t", "tw", "tf", "r", "mass", "material", "source")
SIZES = ("h", "b", "d", "t", "tw", "tf", "r")
MEANING = {"type": "what it is", "name": "your name for the size", "unit": "mm or inch", "h": "depth or longer leg", "b": "width or shorter leg", "d": "outer diameter", "t": "thickness or wall",
           "tw": "web thickness", "tf": "flange thickness", "r": "root radius, for a hollow section the outer corner radius (may stay empty)", "mass": "kg per metre, only compared (may stay empty)",
           "material": "may stay empty", "source": "where you have the size from"}
EXAMPLES = (("beam", "MY BEAM 200", "mm", 200, 100, "", "", 6, 9, 12, "", "", "my supplier, sheet 4"), ("round tube", "MY TUBE 60", "mm", "", "", 60, 4, "", "", "", "", "", ""),
            ("gauge", "MY GAUGE 16", "inch", "", "", "", 0.06, "", "", "", "", "steel", ""))
_held: dict = {"at": None, "rows": {}}


class SizeError(ValueError):
    pass


def key(name) -> str:
    return re.sub(r"\s+", "", str(name or "")).upper()


def path() -> Path:
    return config.data_dir() / FILE


def blank() -> dict:
    return {k: {} for k in KINDS}


def _clean(raw) -> dict:
    out = blank()
    for kind in KINDS:
        rows = raw.get(kind) if isinstance(raw, dict) else None
        for name, row in (rows if isinstance(rows, dict) else {}).items():
            if isinstance(row, dict) and not problems(kind, row)[0]:
                out[kind][str(name)] = row
    return out


def mine() -> dict:
    """The sizes kept on this computer, by kind and name, in millimetres."""
    with LOCK:
        file = path()
        try:
            at = (str(file), file.stat().st_mtime_ns)
        except OSError:
            return blank()
        if _held["at"] != at:
            try:
                raw = json.loads(file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                raw = {}
            _held.update(at=at, rows=_clean((raw or {}).get("sizes") if isinstance(raw, dict) else {}))
        return _held["rows"]


def _write(rows: dict) -> None:
    from app.doc import container

    container.atomic_write(str(path()), json.dumps({"schema": SCHEMA, "sizes": rows}, indent=1, sort_keys=True).encode("utf-8"))
    _held["at"] = None


def of_project(d) -> dict:
    raw = d.header.get(HEADER)
    return _clean(raw) if isinstance(raw, dict) else blank()


def known(d=None) -> dict:
    """What can be picked: the sizes of this computer, and those that came with the open projects."""
    out = {k: dict(v) for k, v in mine().items()}
    if d is not None:
        projects = [d]
    else:
        from app.doc.service import service

        projects = [doc.drawing for doc in list(service.docs.values())]
    for p in projects:
        if isinstance(p.header.get(HEADER), dict):
            for kind, rows in of_project(p).items():
                for name, row in rows.items():
                    out[kind].setdefault(name, row)
    return out


def remember(d, kind: str, name: str) -> bool:
    """Copies a size into the project that uses it."""
    k = key(name)
    row = known(d).get(kind, {}).get(k)
    if row is None:
        raise SizeError("There is no %s called %s." % (kind, name))
    held = of_project(d)
    if held[kind].get(k) == row:
        return False
    held[kind][k] = row
    d.set_header(HEADER, held)
    return True


STEEL = {"beam": "i", "channel": "channel", "tee": "tee", "round tube": "circle", "angle": "angle", "hollow section": "rect"}


def steel_profile(kind: str, v: dict) -> dict:
    if kind == "round tube":
        return {"kind": "circle", "w": v["d"], "d": v["d"], "t": v["t"], "code": "RO", "own": True}
    out = {"kind": STEEL[kind], "d": v["h"], "w": v["b"], "own": True, "code": {"beam": "I", "channel": "U", "angle": "L", "hollow section": "M"}.get(kind, "T")}
    if kind in ("beam", "channel", "tee"):
        out.update(tw=v["tw"], tf=v["tf"])
        if v.get("r"):
            out["r"] = v["r"]
    else:
        out["t"] = v["t"]
        if kind == "angle" and v.get("r"):
            out.update(r=v["r"], r2=v["r"] / 2.0)
        if kind == "hollow section" and v.get("r"):
            out.update(ro=v["r"], ri=max(v["r"] - v["t"], 0.0))
    return out


def steel_profiles() -> dict:
    return {name: steel_profile(kind, row["values"]) for kind, rows in known().items() if kind in STEEL for name, row in rows.items()}


def follow_building(d, h: dict) -> None:
    """The project keeps every size of the user's own that one of its members has."""
    have = known(d)
    names = {n: kind for kind in STEEL for n in have[kind]}
    if not names:
        return
    for e in (h.get("elements") or {}).values():
        p = e.get("profile")
        n = p.get("name") if isinstance(p, dict) else None
        if n in names:
            remember(d, names[n], n)


WELD = {"beam": "beam", "channel": "channel", "tee": "tee", "round tube": "round_tube", "angle": "angle", "hollow section": "rect_tube"}


def weld_rows(shape: str) -> list:
    kind = next((k for k, v in WELD.items() if v == shape), None)
    if kind is None:
        return []
    out = []
    for name, row in sorted(known()[kind].items()):
        v = row["values"]
        if kind == "round tube":
            values = {"d": v["d"], "t": v["t"]}
        elif kind == "angle":
            values = {"a": v["h"], "b": v["b"], "t": v["t"]}
        elif kind == "hollow section":
            values = {"w": v["b"], "h": v["h"], "t": v["t"], "r": v.get("r") or 0.0}
        else:
            values = {"h": v["h"], "b": v["b"], "t": v["tw"], "tf": v["tf"]}
        out.append({"id": row["name"], "values": values, "area": area(kind, v), "source": "own", "title": row.get("source") or "Your own size", "status": "own", "own": kind})
    return out


def gauges() -> list:
    return [{"name": r["name"], "thickness_mm": r["values"]["t"], "material": r.get("material", ""), "source": r.get("source", "")} for _k, r in sorted(known()["gauge"].items(), key=lambda x: x[1]["values"]["t"])]


def area(kind: str, v: dict) -> float:
    from app.building import steel

    return 0.0 if kind == "gauge" else steel.area(steel_profile(kind, v))


def problems(kind: str, row: dict) -> tuple:
    """What makes a size impossible, and what only looks odd."""
    v = row.get("values")
    if not isinstance(v, dict):
        return ["it has no sizes"], []
    spec = KINDS[kind]
    bad, odd = [], []
    for n in spec["need"]:
        if v.get(n) is None:
            bad.append("%s is missing" % n)
    for n, x in v.items():
        if not isinstance(x, (int, float)) or not math.isfinite(x) or x <= 0:
            bad.append("%s is not above zero" % n)
        elif x > MAX_MM:
            bad.append("%s is over %g mm" % (n, MAX_MM))
    if bad:
        return bad, odd
    r = v.get("r") or 0.0
    if kind == "gauge":
        if v["t"] > 25.0:
            odd.append("a sheet of %g mm is thick; check the unit" % round(v["t"], 3))
        return bad, odd
    if kind in ("beam", "channel", "tee"):
        flanges = 1 if kind == "tee" else 2
        if flanges * v["tf"] >= v["h"]:
            bad.append("the flange leaves no web")
        if v["tw"] >= v["b"]:
            bad.append("the web is as wide as the flange")
        if not bad and r > min((v["h"] - flanges * v["tf"]) / 2.0, (v["b"] - v["tw"]) / (2.0 if kind == "beam" else 1.0)):
            bad.append("the root radius does not fit")
    elif kind == "round tube":
        if 2.0 * v["t"] >= v["d"]:
            bad.append("the wall fills the tube")
    elif kind == "angle":
        if v["t"] >= min(v["h"], v["b"]):
            bad.append("the thickness is as large as a leg")
        elif r > min(v["h"], v["b"]) - v["t"]:
            bad.append("the root radius does not fit")
    else:
        if 2.0 * v["t"] >= min(v["h"], v["b"]):
            bad.append("the wall fills the section")
        if r > min(v["h"], v["b"]) / 2.0:
            bad.append("the corner radius does not fit")
    big = v.get("d") or max(v.get("h", 0.0), v.get("b", 0.0))
    if big < 10.0:
        odd.append("it is only %g mm large; check the unit" % round(big, 3))
    thin = min(v[n] for n in ("t", "tw", "tf") if n in v)
    if thin < 0.5:
        odd.append("a thickness of %g mm; check the unit" % round(thin, 3))
    if not bad and row.get("mass"):
        got = area(kind, v) * 1e-6 * DENSITY
        if abs(got - row["mass"]) > 0.08 * row["mass"]:
            odd.append("it works out to %.2f kg/m, the table says %g" % (got, row["mass"]))
    return bad, odd


def _table(file: str) -> list:
    ext = os.path.splitext(file)[1].lower()
    if ext not in (".csv", ".tsv", ".txt", ".xlsx"):
        raise SizeError("A size table is a CSV or an Excel file (.xlsx).")
    try:
        if os.path.getsize(file) > MAX_BYTES:
            raise SizeError("The file is larger than %d MB." % (MAX_BYTES // (1024 * 1024)))
        if ext == ".xlsx":
            from app.doc import xlsxread

            try:
                return xlsxread.read_rows(file)
            except xlsxread.XlsxError as err:
                raise SizeError(str(err))
        raw = Path(file).read_bytes()
    except OSError:
        raise SizeError("The file cannot be read.")
    try:
        text = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
    if "\x00" in text:
        raise SizeError("The file is no text table. Save it as CSV or as an Excel file (.xlsx).")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    first = next((ln for ln in text.splitlines() if ln.strip() and not _note([ln])), "")
    try:
        return list(csv.reader(io.StringIO(text), delimiter=max((";", "\t", ","), key=first.count)))
    except csv.Error:
        raise SizeError("The file is no text table. Save it as CSV or as an Excel file (.xlsx).")


def _note(cells: list) -> bool:
    return not any(str(c).strip() for c in cells) or str(cells[0]).strip().lstrip('"').startswith("#")


def _number(raw: str):
    s = str(raw or "").strip().strip('"').replace(" ", "")
    if not s:
        return None
    if "," in s and "." not in s:
        s = s.replace(",", ".")
    m = re.fullmatch(r"(?:(\d+)-)?(\d+)/(\d+)", s)
    if m and int(m.group(3)):
        return float(m.group(1) or 0) + int(m.group(2)) / int(m.group(3))
    try:
        x = float(s)
    except ValueError:
        return s
    return x if math.isfinite(x) else s


def read(file: str, unit: str = "") -> dict:
    """The rows of a file with what is wrong or odd about each. Nothing is stored."""
    if unit not in ("", "mm", "inch"):
        raise SizeError("The unit is mm or inch.")
    table = _table(file)
    top = next((i for i, cells in enumerate(table) if not _note(cells)), None)
    if top is None:
        raise SizeError("The file has no rows. Save the template and fill it in.")
    head = [re.sub(r"\s*[\[(].*$", "", str(c)).strip().lower() for c in table[top]]
    where = {c: head.index(c) for c in COLUMNS if c in head}
    if "type" not in where or "name" not in where:
        raise SizeError("The first row names the columns, and type and name are among them. Save the template to see them all.")
    from app.building import steel

    builtin = {k for k, v in steel.catalogue().items() if not v.get("own")}
    have, seen, sizes, out = mine(), {}, {}, []
    for line, cells in enumerate(table[top + 1:], top + 2):
        get = lambda c: str(cells[where[c]]).strip() if c in where and where[c] < len(cells) else ""
        if _note(cells):
            continue
        if len(out) >= MAX_ROWS:
            raise SizeError("A file holds up to %d sizes." % MAX_ROWS)
        kind = WORDS.get(get("type").lower(), "")
        given = get("unit").lower().rstrip(".")
        one = {"mm": "mm", "in": "inch", "inch": "inch", "inches": "inch", "": unit or "mm"}.get(given, "")
        scale = INCH if one == "inch" else 1.0
        bad, odd, values = [], [], {}
        if not kind:
            bad.append("the type is none of %s" % ", ".join(KINDS))
        if not one:
            bad.append("the unit is mm or inch")
        if not get("name"):
            bad.append("the name is missing")
        for n in SIZES:
            x = _number(get(n))
            if isinstance(x, str):
                bad.append("%s is not a number: %s" % (n, x[:20]))
            elif x is not None and kind and n in KINDS[kind]["need"] + KINDS[kind]["may"]:
                values[n] = round(x * scale, 5)
        mass = _number(get("mass"))
        row = {"name": get("name")[:60], "values": values, "mass": mass if isinstance(mass, float) and mass > 0 else None, "material": get("material")[:60], "source": get("source")[:200]}
        k = key(row["name"])
        if kind and not bad:
            more, odd = problems(kind, row)
            bad += more
        if kind and k:
            if (kind, k) in seen:
                bad.append("the name stands in line %d too" % seen[(kind, k)])
            seen.setdefault((kind, k), line)
            if kind != "gauge" and (k in builtin or any(k in have[o] for o in STEEL if o != kind)):
                bad.append("another profile has this name already")
            mark = (kind, tuple(sorted(values.items())))
            if not bad and mark in sizes:
                odd.append("the same size as line %d" % sizes[mark])
            sizes.setdefault(mark, line)
        out.append({"line": line, "kind": kind, "key": k, "unit": one, "bad": bad, "odd": odd, "replaces": bool(kind) and k in have[kind], "area": round(area(kind, values), 1) if kind and not bad else None, **row})
    if not out:
        raise SizeError("The file has no rows. Save the template and fill it in.")
    return {"rows": out, "good": sum(1 for r in out if not r["bad"]), "bad": sum(1 for r in out if r["bad"])}


def take(file: str, unit: str = "") -> dict:
    """Keeps every possible size of a file on this computer."""
    found = read(file, unit)
    with LOCK:
        rows = {k: dict(v) for k, v in mine().items()}
        for r in found["rows"]:
            if not r["bad"]:
                rows[r["kind"]][r["key"]] = {"name": r["name"], "values": r["values"], "mass": r["mass"], "material": r["material"], "source": r["source"]}
        if sum(len(v) for v in rows.values()) > 4 * MAX_ROWS:
            raise SizeError("This computer keeps up to %d sizes; remove some first." % (4 * MAX_ROWS))
        _write(rows)
    return {"taken": found["good"], "left_out": found["bad"]}


def forget(kind: str, name: str = "") -> int:
    if kind not in KINDS:
        raise SizeError("The type is one of %s." % ", ".join(KINDS))
    with LOCK:
        rows = {k: dict(v) for k, v in mine().items()}
        gone = [k for k in rows[kind] if not name or k == key(name)]
        for k in gone:
            del rows[kind][k]
        _write(rows)
    return len(gone)


def listing(d=None) -> dict:
    here = mine()
    there = of_project(d) if d is not None else blank()
    out = []
    for kind in KINDS:
        for k in sorted({**here[kind], **there[kind]}, key=lambda n: [float(x) if x.replace(".", "", 1).isdigit() else 0.0 for x in re.split(r"[^\d.]+", n)] + [0.0]):
            row = here[kind].get(k) or there[kind][k]
            out.append({"kind": kind, "key": k, "name": row["name"], "values": row["values"], "material": row.get("material", ""), "source": row.get("source", ""), "here": k in here[kind], "project": k in there[kind]})
    return {"kinds": [{"kind": k, "label": v["label"], "need": v["need"], "may": v["may"]} for k, v in KINDS.items()], "rows": out}


def _lines(rows: list) -> list:
    return [list(COLUMNS)] + rows


def template() -> list:
    notes = [["# " + MEANING[c] if i == 0 else MEANING[c] for i, c in enumerate(COLUMNS)], ["# Types: " + ", ".join(KINDS)], ["# Lines that start with # are not read. Three made-up examples:"]]
    return _lines([list(r) for r in notes] + [["# " + str(e[0]), *e[1:]] for e in EXAMPLES])


def export_rows(d=None) -> list:
    rows = []
    for r in listing(d)["rows"]:
        v = r["values"]
        rows.append([r["kind"], r["name"], "mm", *[v.get(n, "") for n in SIZES], "", r["material"], r["source"]])
    return _lines(rows)


def write(target: str, rows: list) -> str:
    if target.lower().endswith(".xlsx"):
        from app.doc import xlsxwrite

        return xlsxwrite.write(target, [("Sizes", rows)])
    with open(target, "w", newline="", encoding="utf-8-sig") as fh:
        csv.writer(fh).writerows(rows)
    return target
