"""The price list, the crews and their files: kept on this computer for every job, with a copy of the crews inside the job."""

import csv
import io
import json
import math
import os
import re

from app.review import money as Y
from app.review import store as S
from app.review import takeoffcalc as C

MOST, MOST_CREWS = 20000, 200
COSTS = ("unit_cost", "labour", "plant", "sub")
SAID = {"unit_cost": "The material price", "labour": "The labour price", "plant": "The equipment price", "sub": "The subcontract price", "waste": "The waste", "pack": "The pack size", "output": "The output", "hours": "The hours"}
WORDS = {"code": 40, "trade": 60, "supplier": 80, "note": 300, "origin": 300}
FIELDS = ("name", "code", "trade", "unit", "unit_cost", "labour", "plant", "sub", "waste", "pack", "crew", "output", "supplier", "currency", "origin", "note", "when")
HEADS = {"name": "Item", "code": "Code", "trade": "Trade", "unit": "Unit", "unit_cost": "Material price", "labour": "Labour price", "plant": "Equipment price", "sub": "Subcontract price", "waste": "Waste %", "pack": "Pack", "crew": "Crew",
         "output": "Output per hour", "supplier": "Supplier", "currency": "Currency", "origin": "Converted from", "note": "Note", "when": "Changed"}
KNOWN = {"name": "item name description material product article bezeichnung", "code": "code sku number no nr id pos position", "trade": "trade group category division gewerk", "unit": "unit uom units einheit me",
         "unit_cost": "materialprice price unitcost unitprice cost rate material materialcost costperunit einheitspreis preis", "labour": "labourprice laborprice labour labor labourperunit laborperunit labourcost laborcost",
         "plant": "equipmentprice equipment plant equipmentcost plantprice", "sub": "subcontractprice subcontract subcontractor sub", "waste": "waste wastage wastepercent loss", "pack": "pack packsize soldinpacksof", "crew": "crew gang",
         "output": "outputperhour output production productivity", "supplier": "supplier vendor source manufacturer", "currency": "currency", "origin": "convertedfrom", "note": "note notes remark remarks comment comments"}
UNITS = {"sf": "ft2", "sqft": "ft2", "squarefeet": "ft2", "squarefoot": "ft2", "lf": "ft", "lnft": "ft", "linft": "ft", "feet": "ft", "foot": "ft", "cy": "yd3", "cuyd": "yd3", "cf": "ft3", "cuft": "ft3", "sy": "yd2", "sqyd": "yd2",
         "ea": "each", "pc": "each", "pcs": "each", "no": "each", "nr": "each", "st": "each", "stk": "each", "stck": "each", "piece": "each", "pieces": "each", "lm": "m", "mtr": "m", "meter": "m", "metre": "m", "metres": "m", "sqm": "m2", "qm": "m2", "cum": "m3", "cbm": "m3",
         "square": "sq", "squares": "sq", "lbs": "lb", "tonne": "t", "tonnes": "t", "litre": "l", "liter": "l", "litres": "l", "liters": "l", "kilogram": "kg", "yard": "yd", "yards": "yd"}


def currency(v) -> str:
    cur = str(v or "").strip()
    cur = SIGNS.get(cur.lower()) or cur.upper()
    if not (len(cur) == 3 and cur.isascii() and cur.isalpha()):
        raise S.ReviewError("A currency is its three letters, such as EUR.")
    return cur


def unit(v, strict: bool = True) -> str:
    raw = str(v or "").strip()
    s = raw.lower().replace("²", "2").replace("³", "3")
    s = re.sub(r"[^a-z0-9]", "", s)
    s = UNITS.get(s, s)
    if s in C.DIMENSION or not raw or raw in NOTHING:
        return s
    if strict:
        raise S.ReviewError("%s is not a unit FormCAD knows. Use one of %s." % (raw, ", ".join(C.DIMENSION)))
    return ""


SIGNS = {"€": "EUR", "£": "GBP", "¥": "", "$": "", "₹": "INR", "₺": "TRY", "₽": "RUB", "₩": "KRW", "₪": "ILS", "₴": "UAH", "zł": "PLN", "kč": "CZK", "us$": "USD", "a$": "AUD", "au$": "AUD", "c$": "CAD", "ca$": "CAD", "mx$": "MXN", "nt$": "TWD", "nz$": "NZD", "r$": "BRL", "hk$": "HKD", "s$": "SGD", "fr": "CHF", "fr.": "CHF"}
MARK = r"(?:[A-Z]{3}|(?:[A-Za-z]{1,2})?\$|[€£¥₹₺₽₩₪₴]|(?i:zł|kč|kr\.?|fr\.?|rs\.?))"
MONEY = re.compile(r"(?P<a>%s)?\s*(?P<n>[-+]?\s*[\d.,'’ ]+(?:[eE][-+]?\d+)?)\s*(?P<b>%s)?\s*%%?" % (MARK, MARK))
SHAPE = re.compile(r"(?P<int>\d{1,3}(?:(?P<g>[.,_])\d{3})(?:(?P=g)\d{3})*|\d{1,2}(?:,\d{2})+,\d{3}|\d*)(?:(?P<d>[.,])(?P<dec>\d*))?(?P<e>[eE][-+]?\d+)?")
NOTHING = ("-", "--", "\u2013", "\u2014")


def _parts(v) -> dict:
    """A written number taken apart. `sure` is the sign that surely parts its decimals; `open` is set when 1,234 or 1.234 could be either."""
    raw = re.sub("[\u00a0\u202f\u2009\u2007]", " ", str(v)).strip().replace("\u2212", "-")
    s = raw[1:-1].strip() if raw[:1] == "(" and raw[-1:] == ")" else raw
    m = MONEY.fullmatch(re.sub(r"(?<=\d)[.,][-\u2013\u2014]+(?=\s|$|[^\d])", "", s))
    if m is None or m["a"] and m["b"]:
        raise S.ReviewError("%s is not a number." % raw[:40])
    n = m["n"].strip()
    sign = "-" if n[:1] == "-" or s != raw else ""
    n = re.sub(r"[ '’]", "_", n.lstrip("+-").strip())
    p = SHAPE.fullmatch(n)
    if p is None or not re.search(r"\d", n) or p["d"] and p["d"] == p["g"]:
        raise S.ReviewError("%s is not a number." % raw[:40])
    whole, dec, group, point = p["int"], p["dec"] or "", p["g"], p["d"]
    alone = group in (".", ",") and not point and n.count(group) == 1
    if alone and n[0] == "0":
        whole, dec = n.split(group)
        group, point, alone = None, group, False
    mark = (m["a"] or m["b"] or "").strip()
    sure = "" if alone else point or {",": ".", ".": ","}.get(group or "", "." if "," in whole else "")
    return {"sign": sign, "int": re.sub(r"\D", "", whole), "dec": dec, "exp": p["e"] or "", "open": group if alone else "", "sure": sure, "money": SIGNS.get(mark.lower(), mark if re.fullmatch("[A-Z]{3}", mark) else ""), "mark": mark}


def number(v, decimal: str = "") -> float:
    """A number as people write it: 1,234.50 or 1.234,50 or 1 234,50 or 12,5, with or without a currency sign. Other words are refused, never taken as zero.
    `decimal` is the sign that parts the decimals where the number alone does not show it."""
    if v is None or isinstance(v, str) and not v.strip():
        return 0.0
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        x = float(v)
    else:
        p = _parts(v)
        whole, dec = p["int"], p["dec"]
        if p["open"] and p["open"] == (decimal or "."):
            whole, dec = whole[:-3], whole[-3:]
        x = float("%s%s.%s%s" % (p["sign"], whole or "0", dec or "0", p["exp"]))
    if not math.isfinite(x):
        raise S.ReviewError("%s is not a number." % v)
    return x


def decimal_of(cells: list) -> str:
    """The sign that parts the decimals all through a table, or nothing when its numbers do not say or do not agree."""
    seen = set()
    for c in cells:
        try:
            seen.add(_parts(c)["sure"])
        except S.ReviewError:
            continue
    seen.discard("")
    return seen.pop() if len(seen) == 1 else ""


def amount(v, key: str, hi: float = 1e9, decimal: str = "") -> float:
    x = number(v, decimal)
    if key != "waste" and isinstance(v, str) and "%" in v:
        raise S.ReviewError("%s cannot be a percentage." % SAID.get(key, key))
    if x < 0 or x > hi:
        raise S.ReviewError("%s is 0 to %g." % (SAID.get(key, key), hi))
    return x


def _write(path: str, data) -> None:
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


_held: dict = {"stamp": None, "rows": {}}


def _rows() -> dict:
    """The price list as it is in the file, read again only when the file changed."""
    try:
        st = os.stat(S.prices_path())
        stamp = (S.prices_path(), st.st_mtime_ns, st.st_size, st.st_ino)
    except OSError:
        return {}
    if _held["stamp"] != stamp:
        _held.update(rows={str(k): v for k, v in S.prices().items() if isinstance(v, dict)}, stamp=stamp)
    return _held["rows"]


def book() -> dict:
    """The price list to change and write back."""
    return {k: dict(v) for k, v in _rows().items()}


def _per(u: str) -> float:
    return C.UNITS[C.DIMENSION[u]][u] if u else 1.0


def row(name: str, rec: dict) -> dict:
    """One price as people read it: per the unit of the row. The file holds it per metre, m2, m3 or kg."""
    u = str(rec.get("unit") or "")
    f = _per(u) if u in C.DIMENSION else 1.0
    out = {"name": name, "unit": u if u in C.DIMENSION else ""}
    for k in COSTS:
        out[k] = round(float(rec.get(k) or 0.0) / f, 6)
    for k in ("output", "pack"):
        out[k] = round(float(rec.get(k) or 0.0) * f, 6)
    out["waste"] = float(rec.get("waste") or 0.0)
    for k in ("code", "trade", "supplier", "note", "crew", "currency", "origin", "when"):
        out[k] = str(rec.get(k) or "")
    out["own"] = bool(rec.get("own"))
    return out


def rows(q: str = "", most: int = 0) -> dict:
    words = q.casefold().split()
    got = [row(k, v) for k, v in _rows().items()]
    got = [r for r in got if all(any(w in str(r[k]).casefold() for k in ("name", "code", "trade", "supplier", "note")) for w in words)]
    got.sort(key=lambda r: (r["trade"].casefold(), r["name"].casefold()))
    return {"rows": got[:most] if most else got, "found": len(got), "all": len(_rows()), "units": list(C.DIMENSION)}


def _record(raw: dict, had: dict | None = None) -> dict:
    now = row("", had) if had else {}
    v = {**now, **{k: x for k, x in raw.items() if x is not None}}
    u = unit(v.get("unit"))
    f = _per(u)
    rec = {"unit": u, "own": True, "when": S.now()}
    for k in COSTS:
        rec[k] = amount(v.get(k), k) * f
    for k in ("output", "pack"):
        rec[k] = amount(v.get(k), k) / f
    rec["waste"] = amount(v.get("waste"), "waste", 500.0)
    for k, n in WORDS.items():
        rec[k] = str(v.get(k) or "").strip()[:n]
    rec["crew"] = str(v.get("crew") or "").strip()[:80]
    rec["currency"] = currency(v["currency"]) if v.get("currency") else ""
    if rec["crew"] and rec["output"]:
        c = crew(None, rec["crew"])
        if c is None:
            raise S.ReviewError("There is no crew called %s. Make it under Crews first." % rec["crew"])
        rec["labour"] = rate(c) / rec["output"]
    return {k: x for k, x in rec.items() if x not in ("", 0.0) or k in ("unit_cost", "labour", "waste")}


def put(name: str, raw: dict, was: str = "") -> dict:
    name, was = str(name or "").strip()[:120], str(was or "").strip()
    if not name:
        raise S.ReviewError("A price needs the name of its item.")
    b = book()
    if was and was not in b:
        raise KeyError("The price list has no %s." % was)
    if name != was and name in b and (was or raw.get("new")):
        raise S.ReviewError("The price list has %s already." % name)
    had = b.get(was or name)
    if had is None and len(b) >= MOST:
        raise S.ReviewError("The price list holds at most %d items." % MOST)
    rec = _record(raw, had)
    if had and had.get("origin") and (any(abs(rec.get(k, 0.0) - float(had.get(k) or 0.0)) > 1e-6 for k in COSTS) or rec.get("currency") != had.get("currency")):
        rec.pop("origin", None)
    if was and was != name:
        b = {(name if k == was else k): v for k, v in b.items()}
    b[name] = rec
    _write(S.prices_path(), b)
    return row(name, rec)


def drop(names: list) -> int:
    b = book()
    gone = [n for n in dict.fromkeys(map(str, names)) if b.pop(n, None) is not None]
    if not gone:
        raise KeyError("The price list has none of these items.")
    _write(S.prices_path(), b)
    return len(gone)


def remember(R: dict, it: dict, f: float, base: str) -> None:
    """A price typed in a job goes into the list by itself, unless the list holds one that a person put there."""
    had = _rows().get(it["name"]) or {}
    if had.get("own"):
        return
    b = book()
    rec = {"unit_cost": it.get("unit_cost", 0.0) * f, "labour": it.get("labour", 0.0) * f, "waste": it.get("waste", 0.0), "when": S.now(), "currency": R.get("currency", "USD"),
           "unit": it.get("show") if C.DIMENSION.get(it.get("show") or "") == base else C.IMPERIAL[base] if R.get("take_units") == "imperial" else base}
    rec.update({k: it[k] * f for k in ("plant", "sub") if it.get(k)})
    if it.get("crew") and it.get("output"):
        rec.update(crew=it["crew"], output=it["output"] / f)
    b[it["name"]] = rec
    if len(b) > MOST:
        b.pop(next((k for k, v in b.items() if not v.get("own")), next(iter(b))))
    _write(S.prices_path(), b)


def exchange(R: dict, cur: str) -> float | None:
    """What one unit of another currency is worth in the money of the job, or nothing when no rate was given."""
    mine = R.get("currency", "USD")
    if not cur or cur == mine:
        return 1.0
    return (R.get("exchange") or {}).get(cur)


def known(R: dict, name: str, base: str) -> tuple:
    """The remembered price of an item per base unit in the money of the job, and why there is none when it does not fit."""
    rec = _rows().get(name)
    if rec is None:
        return {}, ""
    u = str(rec.get("unit") or "")
    if u and C.DIMENSION.get(u) != base:
        return {}, "The price list has %s per %s, which does not fit here." % (name, u)
    k = exchange(R, str(rec.get("currency") or ""))
    if k is None:
        return {}, "The price list has %s in %s. Type an exchange rate to use it." % (name, rec["currency"])
    out = {c: float(rec.get(c) or 0.0) * k for c in COSTS}
    out["waste"] = float(rec.get("waste") or 0.0)
    for c in ("pack", "output"):
        if rec.get(c):
            out[c] = float(rec[c])
    for c in ("crew", "trade", "code"):
        if rec.get(c):
            out[c] = rec[c]
    return out, ""


def set_exchange(R: dict, raw: dict) -> dict:
    out = {}
    for cur, v in list(raw.items())[:50]:
        x = number(v)
        cur = currency(cur)
        if cur == R.get("currency", "USD") or not x:
            continue
        if not 1e-6 <= x <= 1e6:
            raise S.ReviewError("An exchange rate is more than zero.")
        out[cur] = x
    R["exchange"] = out
    return out


def _crews_path() -> str:
    from app.core import config

    return os.path.join(str(config.data_dir()), "takeoff-crews.json")


def library() -> list:
    try:
        with open(_crews_path(), encoding="utf-8") as fh:
            got = json.load(fh)
        return [c for c in got if isinstance(c, dict) and c.get("name") and isinstance(c.get("members"), list)]
    except (OSError, ValueError, TypeError):
        return []


def crew(R: dict | None, name: str) -> dict | None:
    """The crew of this job, or of the library when the job has none by that name."""
    if R is not None:
        for c in R.get("crews") or []:
            if c["name"] == name:
                return c
    return next((c for c in library() if c["name"] == name), None)


def rate(c: dict) -> float:
    return sum(m["count"] * m["rate"] for m in c["members"])


def heads(c: dict) -> float:
    return sum(m["count"] for m in c["members"])


def crews(R: dict | None = None) -> list:
    own = {c["name"]: c for c in library()}
    own.update({c["name"]: c for c in (R or {}).get("crews") or []})
    return [{**c, "rate": round(rate(c), 4), "heads": heads(c)} for _n, c in sorted(own.items())]


def clean_crew(raw: dict) -> dict:
    name = str(raw.get("name") or "").strip()[:80]
    if not name:
        raise S.ReviewError("A crew needs a name.")
    members = []
    for m in (raw.get("members") or [])[:50]:
        role = str(m.get("role") or "").strip()[:60]
        count, pay = number(m.get("count", 1)), number(m.get("rate"))
        if not role:
            raise S.ReviewError("Say what each person of the crew does.")
        if not 0 < count <= 1000 or not 0 <= pay <= 1e6:
            raise S.ReviewError("A crew has a number of people above zero and an hourly rate of zero or more.")
        members.append({"role": role, "count": count, "rate": pay})
    if not members:
        raise S.ReviewError("A crew needs at least one person.")
    return {"name": name, "members": members}


def save_crew(raw: dict) -> dict:
    c = clean_crew(raw)
    had = library()
    if len(had) >= MOST_CREWS and c["name"] not in {x["name"] for x in had}:
        raise S.ReviewError("The list holds at most %d crews." % MOST_CREWS)
    _write(_crews_path(), [x for x in had if x["name"] != c["name"]] + [c])
    b = book()
    for rec in b.values():
        if rec.get("crew") == c["name"] and rec.get("output"):
            rec["labour"] = rate(c) / rec["output"]
    _write(S.prices_path(), b)
    return c


def drop_crew(name: str) -> None:
    had = library()
    if name not in {c["name"] for c in had}:
        raise KeyError("There is no crew called %s." % name)
    _write(_crews_path(), [c for c in had if c["name"] != name])


def take_crew(R: dict, name: str) -> dict:
    """The job keeps its own copy of a crew it uses, so that a later change of the list does not change an old bid."""
    c = crew(R, name)
    if c is None:
        raise S.ReviewError("There is no crew called %s. Make it under Crews first." % name)
    if all(x["name"] != name for x in R.setdefault("crews", [])):
        R["crews"].append({"name": c["name"], "members": [dict(m) for m in c["members"]]})
    return c


def _head(cells: list) -> dict:
    out = {}
    for i, c in enumerate(cells):
        word = re.sub(r"\([^)]*\)", "", str(c)).casefold()
        word = re.sub(r"[^a-z]", "", word)
        for k, names in KNOWN.items():
            if word and k not in out.values() and word in names.split():
                out[i] = k
                break
    return out


def table_rows(path: str, sheet: str = "") -> list:
    """The cells of a CSV or XLSX file, whichever sign parts its columns."""
    return _table(path, sheet)[0]


def _table(path: str, sheet: str = "") -> tuple:
    """The cells of a file, and the sign between the columns of a CSV file."""
    if path.lower().endswith(".csv"):
        with open(path, "rb") as fh:
            raw = fh.read(32 * 1024 * 1024 + 1)
        if len(raw) > 32 * 1024 * 1024:
            raise S.ReviewError("The file is larger than 32 MB.")
        for enc in ("utf-8-sig", "utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8", "cp1252"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            text = raw.decode("latin-1")
        best: tuple = (-1, [], ",")
        for sep in ";\t,":
            try:
                got = list(csv.reader(io.StringIO(text, newline=""), delimiter=sep))
            except csv.Error:
                continue
            fits = len(find_head(got, ("name",))[1]) * 1000 + min(999, max((len(r) for r in got[:30]), default=0))
            if fits > best[0]:
                best = (fits, got, sep)
        return [[c[1:] if c[:2] in ("'=", "'+", "'-", "'@") else c for c in r] for r in best[1]], best[2]
    if path.lower().endswith(".xlsx"):
        from app.doc import xlsxread

        try:
            return xlsxread.read_rows(path, sheet), ""
        except xlsxread.XlsxError as err:
            raise S.ReviewError(str(err))
    raise S.ReviewError("A price list is read from a .csv or .xlsx file.")


def find_head(got: list, need: tuple) -> tuple:
    best = (0, {})
    for i, cells in enumerate(got[:30]):
        cols = _head(cells)
        if all(n in cols.values() for n in need) and len(cols) > len(best[1]):
            best = (i, cols)
    return best


class Reader:
    """Reads the numbers of one file: the file as a whole says whether 1.234 is a thousand and more, or a little over one."""

    def __init__(self, path: str, sep: str, cells: list):
        self.book = path.lower().endswith(".xlsx")
        self.decimal = decimal_of([str(c) for c in cells if str(c).strip() and not (self.book and "," not in str(c))])
        self.said = bool(self.decimal)
        if not self.decimal and sep == ";":
            self.decimal = ","

    def __call__(self, text: str, key: str) -> tuple:
        """The number, and in words how it was read when it could be meant otherwise. A workbook holds true numbers with a point, which stays one."""
        decimal = "." if self.book and "," not in text else self.decimal
        try:
            x = amount(text, key, 500.0 if key == "waste" else 1e9, decimal)
        except S.ReviewError as err:
            raise S.ReviewError("%s: %s" % (HEADS[key], err))
        if self.said or self.book and "," not in text:
            return x, ""
        return x, "%s was read as %.10g" % (text, x) if _parts(text)["open"] else ""


NUMBERS = (*COSTS, "waste", "pack", "output")


def money_of(cells: list, given: str = "", cur: str = "", signs: dict | None = None) -> tuple:
    """The currency that the signs in the cells name, which must be one and that of the currency column, and the signs that several countries use and nothing here settles."""
    said, open_ = {given}, []
    for p in map(_parts, cells):
        one = p["money"] or (Y.clear(p["mark"], given, cur, signs) if p["mark"] else "")
        said.add(one)
        if p["mark"] and not one:
            open_.append(p["mark"])
    said.discard("")
    if len(said) > 1:
        raise S.ReviewError("it names more than one currency: %s" % ", ".join(sorted(said)))
    return said.pop() if said else "", open_


def _turned(v: dict, to: str, rates: dict, source: str) -> dict:
    """One line of a price list in another currency. What stood in the file is kept in words."""
    was = v["currency"]
    if not was or was == to:
        return v
    k = number(rates.get(was))
    if not 1e-6 <= k <= 1e6:
        raise S.ReviewError("Say what one %s is worth in %s." % (was, to))
    told = ", ".join("%s %.10g" % (HEADS[c], v[c]) for c in COSTS if v.get(c))
    first = "; before that %s" % v["origin"] if v.get("origin") else ""
    return {**v, **{c: round(v[c] * k, 6) for c in COSTS if v.get(c)}, "currency": to, "origin": ("%s %s, 1 %s = %.6g %s%s%s" % (told, was, was, k, to, ", %s" % source if source else "", first))[:300]}


def read_file(path: str, cur: str = "", signs: dict | None = None, to: str = "", rates: dict | None = None, source: str = "") -> dict:
    """The prices in a file, line by line, with what could not be read. Nothing is kept yet. cur: the currency of prices that name none. signs: what an unclear sign stands for. to: the currency everything is turned into, at the rates given."""
    signs = {str(k): currency(x) for k, x in (signs or {}).items() if x}
    to = currency(to) if to else ""
    asked, others, plain = {}, {}, 0
    got, sep = _table(path)
    top, cols = find_head(got, ("name",))
    if not cols or not set(cols.values()) & set(COSTS):
        raise S.ReviewError("No heading row was found. The file needs a row with at least Item and Price; Unit, Labour, Waste, Code, Trade, Supplier and Currency are read too.")
    found, wrong, unsure, seen = [], [], [], set()
    names = {c["name"] for c in (*library(), *_kits(path)[0])}
    read = Reader(path, sep, [c for r in got[top + 1:] for i, c in enumerate(r) if cols.get(i) in NUMBERS])
    for n, cells in enumerate(got[top + 1:], top + 2):
        raw = {k: str(cells[i]).strip() for i, k in cols.items() if i < len(cells) and str(cells[i]).strip()}
        raw = {k: x for k, x in raw.items() if x not in NOTHING or k in ("name", *WORDS)}
        if not raw.get("name") or not any(raw.get(k) for k in COSTS):
            if raw.get("name") and len(raw) > 1:
                wrong.append({"line": n, "name": raw["name"][:120], "why": "it has no price"})
            elif any(raw.get(k) for k in COSTS):
                wrong.append({"line": n, "name": "", "why": "it has a price but no name"})
            continue
        name = raw.pop("name")[:120]
        try:
            v, doubts = {k: x for k, x in raw.items() if k in WORDS}, []
            for k in NUMBERS:
                if k in raw:
                    v[k], doubt = read(raw[k], k)
                    doubts += ["%s: %s" % (HEADS[k], doubt)] if doubt else []
            v["unit"] = unit(raw.get("unit"))
            given = currency(raw["currency"]) if raw.get("currency") else ""
            said, open_ = money_of([raw[k] for k in COSTS if k in raw], given, cur, signs)
            v["currency"] = said if said or open_ else cur
            if raw.get("crew") in names:
                v["crew"] = raw["crew"]
            elif raw.get("crew"):
                doubts.append("there is no crew called %s; the labour price of the file is used" % raw["crew"][:80])
        except S.ReviewError as err:
            wrong.append({"line": n, "name": name, "why": str(err)})
            continue
        if name in seen:
            wrong.append({"line": n, "name": name, "why": "the name is in the file twice; the first one counts"})
            continue
        seen.add(name)
        found.append({"name": name, **v})
        unsure += [{"line": n, "name": name, "why": x} for x in doubts]
        plain += not said and not open_
        for m in open_[:1]:
            asked.setdefault(m, {"sign": m, "could": list(Y.choices(m)), "lines": 0, "first": "%s, %s" % (name, next(raw[k] for k in COSTS if m in raw.get(k, "")))})["lines"] += 1
        if v["currency"]:
            others[v["currency"]] = others.get(v["currency"], 0) + 1
    missing = sorted(c for c in others if to and c != to and not number((rates or {}).get(c)))
    if to and not missing:
        found = [_turned(r, to, rates or {}, source) for r in found]
    b = book()
    new = sum(r["name"] not in b for r in found)
    changed = sum(r["name"] in b and any(abs(row("", b[r["name"]]).get(k, 0.0) - r.get(k, 0.0)) > 1e-6 for k in COSTS if k in r) for r in found)
    return {"rows": found, "wrong": wrong[:200], "bad": len(wrong), "unsure": unsure[:200], "new": new, "changed": changed, "columns": [HEADS[k] for k in cols.values()], "currency": cur,
            "asked": list(asked.values()), "money": [{"currency": c, "lines": k} for c, k in sorted(others.items())], "plain": plain, "missing": missing}


def import_file(path: str, cur: str = "", replace: bool = False, signs: dict | None = None, to: str = "", rates: dict | None = None, source: str = "") -> dict:
    got = read_file(path, cur, signs, to, rates, source)
    if got["asked"]:
        raise S.ReviewError(Y.unclear([x["sign"] for x in got["asked"]]))
    if got["missing"]:
        raise S.ReviewError("Say what one %s is worth in %s." % (got["missing"][0], currency(to)))
    if not got["rows"]:
        first = got["wrong"][0] if got["wrong"] else None
        raise S.ReviewError("No price could be read from the file." + (" Line %d, %s: %s" % (first["line"], first["name"], first["why"]) if first else ""))
    kits = import_kits(path)
    b = {} if replace else book()
    for r in got["rows"]:
        v = dict(r)
        name = v.pop("name")
        b[name] = _record(v, None if replace else b.get(name))
    if len(b) > MOST:
        raise S.ReviewError("The price list holds at most %d items." % MOST)
    _write(S.prices_path(), b)
    return {"read": len(got["rows"]), "new": got["new"], "changed": got["changed"], "wrong": got["wrong"], "bad": got["bad"], "unsure": got["unsure"], "all": len(b), **kits}


def export_file(path: str) -> dict:
    """Prices, assemblies and crews: a workbook with three sheets, or the prices alone as CSV."""
    from app.review import takeoff as T
    from app.review import takeoffbook as B

    got = rows()["rows"]
    keys = FIELDS
    if path.lower().endswith(".csv"):
        tmp = path + ".part"
        with open(tmp, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh)
            w.writerow([HEADS[k] for k in keys])
            for r in got:
                w.writerow([("'" + str(r[k]) if isinstance(r[k], str) and r[k].startswith(B.LEAD) else ("%.6f" % r[k]).rstrip("0").rstrip(".") if isinstance(r[k], float) else r[k]) for k in keys])
        os.replace(tmp, path)
        return {"path": path, "prices": len(got)}
    lines = [[r["name"], r["kind"], f["name"], f["expr"], f["unit"], (f["unit_cost"], B.MONEY), (f["labour"], B.MONEY), (f.get("plant") or 0.0, B.MONEY), f.get("pack") or None, f.get("crew") or "", f.get("output") or None] for r in T.recipes() if r["own"] for f in r["formulas"]]
    people = [[c["name"], m["role"], m["count"], (m["rate"], B.MONEY)] for c in library() for m in c["members"]]
    B.write(path, [("Prices", [B.head([HEADS[k] for k in keys])] + [[(r[k], B.MONEY if k in COSTS else 0) for k in keys] for r in got], [34, 12, 16, 8, 14, 14, 14, 14, 9, 8, 18, 12, 20, 10, 30, 26]),
                   ("Assemblies", [B.head(["Assembly", "Kind", "Material", "Formula", "Unit", "Material price", "Labour price", "Equipment price", "Pack", "Crew", "Output per hour"])] + lines, [30, 10, 30, 30, 8, 14, 14, 14, 8, 18, 14]),
                   ("Crews", [B.head(["Crew", "Role", "People", "Rate per hour"])] + people, [24, 24, 10, 14])])
    return {"path": path, "prices": len(got), "assemblies": len({x[0] for x in lines}), "crews": len({x[0] for x in people})}


def _kits(path: str) -> tuple:
    """The crews and assemblies of a workbook that export_file wrote, or one filled in the same way. Nothing is kept yet."""
    from app.doc import xlsxread

    if not path.lower().endswith(".xlsx"):
        return [], {}
    try:
        names = xlsxread.sheet_names(path)
    except (xlsxread.XlsxError, OSError, ValueError) as err:
        raise S.ReviewError(str(err) or "The file is not an Excel workbook.")

    def read(sheet: str, n: int, cells: list, i: int, usual: float = 0.0) -> float:
        text = cells[i].strip()
        try:
            return usual if not text or text in NOTHING else number(text, "" if "," in text else ".")
        except S.ReviewError as err:
            raise S.ReviewError("%s, line %d, %s: %s" % (sheet, n, cells[0].strip(), err))

    people: dict = {}
    for n, c in enumerate(table_rows(path, "Crews")[1:], 2) if "Crews" in names else []:
        c = [*c, "", "", "", ""]
        if c[0].strip() and c[1].strip():
            people.setdefault(c[0].strip(), []).append({"role": c[1], "count": read("Crews", n, c, 2, 1.0), "rate": read("Crews", n, c, 3)})
    kits: dict = {}
    for n, c in enumerate(table_rows(path, "Assemblies")[1:], 2) if "Assemblies" in names else []:
        c = [*c, *[""] * 11]
        if c[0].strip() and c[2].strip():
            kits.setdefault((c[0].strip(), c[1].strip() or "area"), []).append(
                {"name": c[2], "expr": c[3] or "q", "unit": c[4], "crew": c[9].strip(), **{k: read("Assemblies", n, c, i) for k, i in (("unit_cost", 5), ("labour", 6), ("plant", 7), ("pack", 8), ("output", 10))}})
    return [clean_crew({"name": k, "members": v}) for k, v in people.items()], kits


def import_kits(path: str) -> dict:
    from app.review import takeoff as T

    people, kits = _kits(path)
    for c in people:
        save_crew(c)
    for (name, kind), lines in kits.items():
        T.save_recipe(name, kind, lines)
    return {"assemblies": len(kits), "crews": len(people)}
