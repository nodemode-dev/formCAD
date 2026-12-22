import csv
import io
import json
import os
import re

from app.cam import limits, tools
from app.cam.limits import CamError

MAX_TEXT = 4 * 1024 * 1024
FORMAT = "formcad-tools"
COLUMNS = ("number", "name", "kind", "diameter", "flutes", "flute_length", "overall_length", "shank_diameter", "corner_radius", "tip_angle", "taper_angle", "tip_diameter", "stickout", "length_offset", "diameter_offset", "rpm_max", "coolant", "notes")
WHOLE = ("number", "flutes", "length_offset", "diameter_offset")
WORDS = ("name", "kind", "coolant", "notes")
TABLE_WORD = re.compile(r"([A-Za-z])\s*([-+]?(?:\d+\.?\d*|\.\d+))")
GUESSES = (("ball", "ball"), ("bull", "bull"), ("drill", "drill"), ("chamfer", "chamfer"), ("engrav", "engraver"), ("tap", "thread"), ("thread", "thread"), ("probe", "probe"))


def out(rows, fmt: str) -> dict:
    fmt = str(fmt or "json").lower()
    if fmt == "json":
        return {"format": fmt, "extension": ".json", "text": json.dumps({"format": FORMAT, "version": 1, "units": "mm", "tools": rows}, indent=1) + "\n"}
    if fmt == "csv":
        buf = io.StringIO(newline="")
        w = csv.writer(buf, lineterminator="\r\n")
        w.writerow(COLUMNS)
        for r in rows:
            w.writerow([safe(r.get(c, "")) for c in COLUMNS])
        return {"format": fmt, "extension": ".csv", "text": buf.getvalue()}
    if fmt == "tbl":
        lines = ["; %s" % FORMAT]
        for r in sorted(rows, key=lambda r: r["number"]):
            lines.append("T%d P%d D%g Z%g ; %s" % (r["number"], r["number"], r["diameter"], 0.0, re.sub(r"[\r\n;]", " ", r["name"])))
        return {"format": fmt, "extension": ".tbl", "text": "\n".join(lines) + "\n"}
    raise CamError("A tool file is json, csv or tbl.")


def safe(v):
    s = ("%g" % v) if isinstance(v, float) else str(v)
    return "'" + s if s[:1] in ("=", "+", "@") or s[:1] == "-" and not re.fullmatch(r"-?[\d.]+", s) else s


def number(text, name):
    try:
        v = float(str(text).strip().replace(",", "."))
    except ValueError:
        raise CamError("%s is not a number for %s." % (text, name))
    return int(v) if name in WHOLE else v


def from_csv(text: str, scale: float) -> list:
    head = text.lstrip("\ufeff")
    first = head.splitlines()[0] if head.splitlines() else ""
    delim = max(";,\t", key=first.count)
    rows = list(csv.reader(io.StringIO(head), delimiter=delim))
    if not rows:
        raise CamError("The tool file is empty.")
    names = [re.sub(r"[\s\-]+", "_", c.strip().lower()) for c in rows[0]]
    if "diameter" not in names:
        raise CamError("The first line of a tool table names its columns, one of them diameter. Known columns: %s." % ", ".join(COLUMNS))
    found = []
    for raw in rows[1:]:
        if not any(c.strip() for c in raw):
            continue
        rec = {}
        for name, cell in zip(names, raw):
            cell = cell.strip()
            if name not in COLUMNS or cell == "":
                continue
            if name in WORDS:
                rec[name] = cell[1:] if cell[:1] == "'" else cell
            else:
                v = number(cell, name)
                rec[name] = v * scale if name.endswith(("diameter", "length", "radius")) or name == "stickout" else v
        found.append(rec)
    return found


def from_tbl(text: str, scale: float) -> list:
    """The plain tool table of an open machine control: T, P, D and Z words with a remark after a semicolon."""
    found = []
    for line in text.splitlines():
        code, _sep, remark = line.partition(";")
        words = {k.upper(): float(v) for k, v in TABLE_WORD.findall(code)}
        if "T" not in words or words.get("D", 0.0) <= 0.0:
            continue
        remark = remark.strip()
        kind = next((k for word, k in GUESSES if word in remark.lower()), "flat")
        found.append({"number": int(words["T"]), "diameter": words["D"] * scale, "kind": kind, "name": remark or "T%d" % int(words["T"])})
    return found


def read(text: str, fmt: str = "", units: str = "mm") -> list:
    if not isinstance(text, str) or not text.strip():
        raise CamError("The tool file is empty.")
    if len(text) > MAX_TEXT:
        raise CamError("The tool file is larger than %d MB." % (MAX_TEXT // 1048576))
    if units not in ("mm", "in"):
        raise CamError("Units must be mm or in.")
    scale = 25.4 if units == "in" else 1.0
    fmt = str(fmt or "").lower().lstrip(".")
    if not fmt:
        fmt = "json" if text.lstrip()[:1] in ("{", "[") else "tbl" if re.search(r"^\s*T\d+\s+P?\d*", text, re.M) else "csv"
    if fmt == "json":
        try:
            data = json.loads(text)
        except ValueError as err:
            raise CamError("The tool file is not valid JSON: %s" % err)
        rows = data.get("tools") if isinstance(data, dict) else data
        if not isinstance(rows, list):
            raise CamError("The tool file holds no list of tools.")
        return rows
    if fmt == "csv":
        return from_csv(text, scale)
    if fmt == "tbl":
        return from_tbl(text, scale)
    raise CamError("A tool file is json, csv or tbl.")


EXTS = (".json", ".csv", ".tbl", ".txt")


def load(path: str) -> tuple:
    from app.cmd import barred

    raw = os.path.expanduser(str(path or "").strip())
    why = barred.path_refusal(raw, None) if barred.caller() else ""
    if why:
        raise CamError(why)
    full = os.path.realpath(raw)
    ext = os.path.splitext(full)[1].lower()
    if ext not in EXTS:
        raise CamError("A tool file is a %s file." % ", ".join(EXTS))
    if not os.path.isfile(full):
        raise CamError("The file %s is not there." % os.path.basename(raw))
    if os.path.getsize(full) > MAX_TEXT:
        raise CamError("The tool file is larger than %d MB." % (MAX_TEXT // 1048576))
    with open(full, "rb") as fh:
        data = fh.read()
    if b"\x00" in data[:4096]:
        raise CamError("The file is not a text file.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    return text, "" if ext == ".txt" else ext[1:]


def save(path: str) -> dict:
    from app.core import outputs

    try:
        full = outputs.checked(path, (".json", ".csv", ".tbl"), ".json")
    except outputs.OutputRefused as err:
        raise CamError(str(err))
    rows = tools.load_all()
    with open(full, "w", encoding="utf-8", newline="") as fh:
        fh.write(out(rows, os.path.splitext(full)[1][1:])["text"])
    return {"path": full, "tools": len(rows)}


def merge(text: str, fmt: str = "", units: str = "mm", replace: bool = False) -> dict:
    """Add the tools of a file to the library; a tool with a number that is taken replaces it or gets the next free one."""
    have = tools.load_all()
    by = {r["number"]: i for i, r in enumerate(have)}
    added, changed, refused = [], [], []
    for n, rec in enumerate(read(text, fmt, units)):
        try:
            row = tools.clean(rec if isinstance(rec, dict) else {}, keep_id=False) if isinstance(rec, dict) else None
            if row is None:
                raise CamError("A tool is an object.")
        except CamError as err:
            refused.append("Tool %d: %s" % (n + 1, err))
            continue
        at = by.get(row["number"])
        if at is not None and replace:
            row["id"] = have[at]["id"]
            have[at] = row
            changed.append(row["number"])
            continue
        if at is not None:
            row["number"] = max(by) + 1
        by[row["number"]] = len(have)
        have.append(row)
        added.append(row["number"])
    limits.need(len(have), "tools", "Tool library")
    if added or changed:
        tools.save_all(have)
    return {"added": added, "changed": changed, "refused": refused, "total": len(have)}
