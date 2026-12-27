"""From direct cost to a price: markups and taxes by kind of cost, alternates, and the quotes of subcontractors."""

from app.review import store as S
from app.review import takeoffcalc as C
from app.review import takeoffprices as P

KINDS = ("material", "labour", "equipment", "subcontract")
BASES = (*KINDS, "direct", "subtotal")
BUILT_IN = {"overhead": ("Overhead", "direct", False), "profit": ("Profit", "subtotal", False), "tax": ("Tax", "subtotal", True)}
MOST_LINES, MOST_ALTERNATES, MOST_QUOTES = 30, 60, 500


def named(rates: dict) -> list:
    """The markups and taxes in the order they are added. Overhead, profit and tax are always there."""
    rows = list(rates.get("lines") or [])
    for i, k in enumerate(BUILT_IN):
        if all(x.get("id") != k for x in rows):
            rows.insert(len(rows) if k == "tax" else i, {"id": k})
    out = []
    for x in rows:
        if x["id"] in BUILT_IN:
            name, on, tax = BUILT_IN[x["id"]]
            out.append({"id": x["id"], "name": name, "on": x.get("on") or on, "tax": tax, "percent": float(rates[x["id"]]), "fixed": 0.0})
        else:
            out.append(dict(x))
    return out


def set_lines(R: dict, raw: list) -> list:
    if len(raw) > MOST_LINES:
        raise S.ReviewError("A bid holds at most %d markups and taxes." % MOST_LINES)
    from app.review import takeoff as T

    cur = T.rates(R)
    bases = {r["id"]: r["on"] for r in named(cur)}
    rows, given, used = [], {}, set()
    top = max([0, *[int(str(x.get("id"))[1:]) for x in raw if str(x.get("id") or "")[1:].isdigit()]])
    for x in raw:
        key = str(x.get("id") or "")
        name = str(x.get("name") or "").strip()[:60]
        on = str(x.get("on") or bases.get(key) or "direct")
        if on not in BASES:
            raise S.ReviewError("A markup is worked out on %s." % ", ".join(BASES))
        percent = P.number(x.get("percent") or 0.0)
        fixed = P.number(x.get("fixed") or 0.0)
        if not -100.0 <= percent <= 500.0:
            raise S.ReviewError("A markup is -100 to 500 percent.")
        if abs(fixed) > 1e12:
            raise S.ReviewError("The amount is out of range.")
        if key in BUILT_IN:
            if key in given:
                raise S.ReviewError("%s is in the list twice." % BUILT_IN[key][0])
            given[key] = percent
            rows.append({"id": key, "on": on})
            continue
        if not name:
            raise S.ReviewError("A markup needs a name.")
        if not (key.startswith("m") and key[1:].isdigit()) or key in used:
            top += 1
            key = "m%d" % top
        used.add(key)
        rows.append({"id": key, "name": name, "on": on, "tax": bool(x.get("tax")), "percent": percent, "fixed": fixed})
    R["bid"] = {**T.rates(R, {**{k: cur[k] for k in BUILT_IN}, **given}), "lines": rows}
    return named(R["bid"])


def work(kinds: dict, rates: dict) -> dict:
    """The price above a direct cost: each line on its own base, rounded to the cent, taxes apart from the markups."""
    direct = round(sum(kinds.values()), 2)
    run, taxes, out = direct, 0.0, []
    for x in named(rates):
        base = kinds[x["on"]] if x["on"] in kinds else direct if x["on"] == "direct" else run
        v = C.cents(base * x["percent"] / 100.0) + (C.cents(x["fixed"]) if direct else 0.0)
        out.append({**x, "base": round(base, 2), "value": round(v, 2)})
        if x["tax"]:
            taxes = round(taxes + v, 2)
        else:
            run = round(run + v, 2)
    return {"direct": direct, "lines": out, "subtotal": run, "taxes": taxes, "total": round(run + taxes, 2)}


def kinds_of(r: dict) -> dict:
    """The cost of one row by kind, the lines of its recipe with it."""
    m = r.get("materials") or []
    return {k: round((r.get(key) or 0.0) + sum(x.get(key) or 0.0 for x in m), 2) for k, key in zip(KINDS, ("material", "labour_cost", "plant_cost", "sub_cost"))}


def add(rows: list) -> dict:
    out = dict.fromkeys(KINDS, 0.0)
    for r in rows:
        for k, v in kinds_of(r).items():
            out[k] += v
    return {k: round(v, 2) for k, v in out.items()}


def standing(R: dict, it: dict) -> str:
    """Why an item is not in the bid as it stands: it belongs to an alternate not taken, one taken drops it, or a quote covers it."""
    taken = {a["name"] for a in R.get("alternates") or [] if a.get("accepted")}
    if it.get("alternate") and it["alternate"] not in taken:
        return "alternate"
    if it.get("omitted_by") in taken:
        return "omitted"
    if (it.get("trade") or "").casefold() in (R.get("chosen") or {}):
        return "quoted"
    return ""


def alternate(R: dict, name: str) -> str:
    """The name as the job spells it; a new name makes a new alternate."""
    name = " ".join(str(name).split())[:60]
    if not name:
        return ""
    rows = R.setdefault("alternates", [])
    for a in rows:
        if a["name"].casefold() == name.casefold():
            return a["name"]
    if len(rows) >= MOST_ALTERNATES:
        raise S.ReviewError("A job holds at most %d alternates." % MOST_ALTERNATES)
    rows.append({"name": name, "note": "", "accepted": False})
    return name


def edit_alternate(R: dict, name: str, raw: dict) -> dict:
    a = next((x for x in R.get("alternates") or [] if x["name"] == name), None)
    if a is None:
        raise KeyError("There is no alternate called %s." % name)
    if raw.get("remove"):
        R["alternates"].remove(a)
        for it in R["items"]:
            if it.get("omitted_by") == name:
                it.pop("omitted_by")
        gone = [it["id"] for it in R["items"] if it.get("alternate") == name]
        R["items"] = [it for it in R["items"] if it.get("alternate") != name]
        return {"removed": name, "items": gone}
    if raw.get("name"):
        new = " ".join(str(raw["name"]).split())[:60]
        if new.casefold() != name.casefold() and any(x["name"].casefold() == new.casefold() for x in R["alternates"]):
            raise S.ReviewError("There is an alternate called %s already." % new)
        a["name"] = new
        for it in R["items"]:
            for k in ("alternate", "omitted_by"):
                if it.get(k) == name:
                    it[k] = new
    if raw.get("note") is not None:
        a["note"] = str(raw["note"])[:500]
    if raw.get("accepted") is not None:
        a["accepted"] = bool(raw["accepted"])
    return a


def _quoted(R: dict) -> list:
    """The chosen quotes as cost, in the money of the job."""
    out = []
    for key, qid in (R.get("chosen") or {}).items():
        q = next((x for x in R.get("quotes") or [] if x["id"] == qid), None)
        if q is not None:
            out.append({"trade": q["trade"], "bidder": q["bidder"], "total": level(R, q)["level"] or 0.0, "key": key, "id": qid})
    return sorted(out, key=lambda x: (x["trade"].casefold(), x["bidder"]))


def of(R: dict, t: dict, use: dict) -> dict:
    live = [r for r in t["items"] if not r["superseded"]]
    now = [r for r in live if not r["state"]]
    groups: dict = {}
    for r in now:
        g = groups.setdefault(r.get("assembly") or r["name"], dict.fromkeys(KINDS, 0.0))
        for k, v in kinds_of(r).items():
            g[k] += v
    rows = [{"name": k, **{x: round(v, 2) for x, v in g.items()}, "total": round(sum(g.values()), 2)} for k, g in sorted(groups.items())]
    quotes = _quoted(R)
    rows += [{"name": "%s: %s" % (q["trade"], q["bidder"]), "material": 0.0, "labour": 0.0, "equipment": 0.0, "subcontract": q["total"], "total": q["total"], "quote": q["id"]} for q in quotes]
    kinds = {k: round(sum(g[k] for g in rows), 2) for k in KINDS}
    done = work(kinds, use)
    alts = []
    for a in R.get("alternates") or []:
        plus = add([r for r in live if r["alternate"] == a["name"] and r["state"] != "quoted"])
        less = add([r for r in live if r["omitted_by"] == a["name"] and r["state"] != "quoted" and not r["alternate"]])
        sign = -1.0 if a["accepted"] else 1.0
        other = {k: round(kinds[k] + sign * (plus[k] - less[k]), 2) for k in KINDS}
        diff = work(other, use)
        alts.append({**a, "add": round(sum(plus.values()), 2), "omit": round(sum(less.values()), 2), "direct": round(sum(plus.values()) - sum(less.values()), 2), "price": round(sign * (diff["subtotal"] - done["subtotal"]), 2),
                     "total": round(sign * (diff["total"] - done["total"]), 2), "items": sum(r["alternate"] == a["name"] for r in live), "drops": sum(r["omitted_by"] == a["name"] for r in live)})
    by = {x["id"]: x["value"] for x in done["lines"]}
    rate = R.get("exchange") or {}
    return {"groups": rows, "kinds": kinds, "direct": done["direct"], "overhead": by["overhead"], "profit": by["profit"], "tax": by["tax"], "lines": done["lines"], "subtotal": done["subtotal"], "taxes": done["taxes"],
            "total": done["total"], "currency": t["currency"], "rates": use, "alternates": alts, "quotes": quotes, "uncounted": t["uncounted"], "exchange": [{"currency": c, "rate": k, "total": round(done["total"] / k, 2)} for c, k in rate.items()]}


def spread(price: float, parts: list) -> list:
    """A price shared out over parts in proportion to their cost, so that the shares add up to it to the cent."""
    whole = sum(parts)
    if not whole:
        return [0.0] * len(parts)
    cents = [price * 100.0 * p / whole for p in parts]
    low = [int(c // 1) for c in cents]
    left = round(price * 100.0) - sum(low)
    for i in sorted(range(len(parts)), key=lambda i: low[i] - cents[i])[:max(0, left)]:
        low[i] += 1
    return [v / 100.0 for v in low]


def _quote(R: dict, raw: dict, had: dict | None = None) -> dict:
    q = dict(had or {})
    for k, n in (("bidder", 100), ("trade", 60), ("note", 2000), ("date", 20), ("valid", 20)):
        if raw.get(k) is not None:
            q[k] = str(raw[k]).strip()[:n]
        q.setdefault(k, "")
    if not q["bidder"]:
        raise S.ReviewError("Say who the quote is from.")
    if not q["trade"]:
        raise S.ReviewError("Say which trade the quote is for, spelled as on the measured items.")
    if raw.get("amount") is not None:
        q["amount"] = P.amount(raw["amount"], "amount", 1e12) if raw["amount"] != "" else None
    q.setdefault("amount", None)
    if raw.get("currency"):
        q["currency"] = P.currency(raw["currency"])
    q.setdefault("currency", R.get("currency", "USD"))
    if raw.get("adjust") is not None:
        q["adjust"] = [{"name": str(a.get("name") or "Adjustment")[:100], "amount": P.number(a.get("amount"))} for a in raw["adjust"][:50]]
    q.setdefault("adjust", [])
    if raw.get("lines") is not None:
        q["lines"] = [{"name": str(x.get("name") or "")[:120], "unit": str(x.get("unit") or "")[:12], "price": P.amount(x.get("price"), "price")} for x in raw["lines"][:5000] if x.get("name")]
    q.setdefault("lines", [])
    return q


def add_quote(R: dict, raw: dict) -> dict:
    rows = R.setdefault("quotes", [])
    if len(rows) >= MOST_QUOTES:
        raise S.ReviewError("A job holds at most %d quotes." % MOST_QUOTES)
    q = {"id": S.new_id(R, "Q"), **_quote(R, raw), "when": S.now()}
    rows.append(q)
    return q


def _at(R: dict, qid: str) -> dict:
    q = next((x for x in R.get("quotes") or [] if x["id"] == qid), None)
    if q is None:
        raise KeyError("No quote %s." % qid)
    return q


def edit_quote(R: dict, qid: str, raw: dict) -> dict:
    q = _at(R, qid)
    chosen = R.setdefault("chosen", {})
    if raw.get("remove"):
        R["quotes"].remove(q)
        for k in [k for k, v in chosen.items() if v == qid]:
            del chosen[k]
        return {"removed": qid}
    was = q["trade"].casefold()
    new = _quote(R, raw, q)
    use = raw.get("chosen") if raw.get("chosen") is not None else chosen.get(was) == qid
    if use and level(R, new)["level"] is None:
        raise S.ReviewError(level(R, new)["why"] or "The quote has no amount yet.")
    q.update(new)
    if chosen.get(was) == qid:
        del chosen[was]
    if use:
        chosen[q["trade"].casefold()] = qid
    return q


def scope(R: dict, trade: str) -> list:
    """What a trade is asked to price: every item of it once by name and unit, with its quantity."""
    from app.review import takeoff as T

    out: dict = {}
    for r in T.table(R)["items"]:
        if r["superseded"] or r["state"] in ("alternate", "omitted") or (r.get("trade") or "").casefold() != trade.casefold() or r["quantity"] is None:
            continue
        g = out.setdefault((r["name"], r["unit"]), {"name": r["name"], "unit": r["unit"], "quantity": 0.0, "own": 0.0})
        g["quantity"] += r["quantity"]
        g["own"] += r["line_total"] or 0.0
    return [{**g, "quantity": round(g["quantity"], 4), "own": round(g["own"], 2)} for _k, g in sorted(out.items())]


def level(R: dict, q: dict, want: list | None = None) -> dict:
    """A quote on the same footing as the others: its lines times the measured quantities, or its sum, with the adjustments, in the money of the job."""
    k = P.exchange(R, q["currency"])
    want = scope(R, q["trade"]) if want is None else want
    lines, missing = [], []
    if q["lines"]:
        prices = {(x["name"].casefold(), x["unit"]): x["price"] for x in q["lines"]}
        for w in want:
            p = prices.get((w["name"].casefold(), w["unit"]))
            if p is None:
                missing.append(w["name"])
            lines.append({"name": w["name"], "unit": w["unit"], "price": p, "total": None if p is None else C.cents(p * w["quantity"])})
    amount = q["amount"] if q["amount"] is not None else round(sum(x["total"] or 0.0 for x in lines), 2) if any(x["total"] is not None for x in lines) else None
    extra = round(sum(a["amount"] for a in q["adjust"]), 2)
    note = "Type an exchange rate for %s." % q["currency"] if k is None else "The quote has no amount yet." if amount is None else ""
    return {"amount": amount, "adjusted": extra, "level": None if note else C.cents(amount * k + extra), "lines": lines, "missing": missing, "why": note}


def compare(R: dict) -> dict:
    """The quotes of each trade side by side with the cost of the job's own takeoff, all in the money of the job."""
    chosen = R.get("chosen") or {}
    spelled: dict = {}
    for q in R.get("quotes") or []:
        spelled.setdefault(q["trade"].casefold(), q["trade"])
    out = []
    for key, trade in sorted(spelled.items()):
        want = scope(R, trade)
        own = round(sum(w["own"] for w in want), 2)
        rows = []
        for q in R["quotes"]:
            if q["trade"].casefold() == key:
                v = level(R, q, want)
                rows.append({**q, **v, "amount": q["amount"], "worked": v["amount"], "against": None if v["level"] is None else round(v["level"] - own, 2), "chosen": chosen.get(key) == q["id"]})
        have = [r["level"] for r in rows if r["level"] is not None]
        for r in rows:
            r["lowest"] = bool(have) and r["level"] == min(have)
        rows.sort(key=lambda r: (r["level"] is None, r["level"] or 0.0, r["bidder"]))
        out.append({"trade": trade, "own": own, "scope": want, "quotes": rows, "spread": round(max(have) - min(have), 2) if have else None, "average": round(sum(have) / len(have), 2) if have else None})
    return {"trades": out, "currency": R.get("currency", "USD")}


def ask(R: dict, trade: str, path: str) -> dict:
    """A workbook that a subcontractor fills in: the items and quantities of one trade, with an empty price column."""
    from app.review import takeoffbook as B

    want = scope(R, trade)
    if not want:
        raise S.ReviewError("No measured item has the trade %s." % trade)
    n = len(want) + 1
    rows = [B.head(["Item", "Unit", "Quantity", "Price", "Amount"])] + [[w["name"], w["unit"], (w["quantity"], B.NUM), None, (B.F("ROUND(C%d*D%d,2)" % (i, i), 0.0), B.MONEY)] for i, w in enumerate(want, 2)]
    rows.append([("Total", B.BOLD), None, None, None, (B.F("SUM(E2:E%d)" % n, 0.0), B.BOLDMONEY)])
    B.write(path, [("Prices", rows, [44, 8, 14, 14, 16])])
    return {"path": path, "items": len(want)}


def read_quote(path: str, given: str = "", cur: str = "") -> dict:
    """The prices of a bidder's file and their currency. Words such as 'on request' are no price, and the comparison names that item; a number that cannot be read stops the file."""
    got, sep = P._table(path)
    top, cols = P.find_head(got, ("name", "unit_cost"))
    if not cols:
        raise S.ReviewError("No heading row was found. The file needs a row with at least Item and Price.")
    read = P.Reader(path, sep, [c for r in got[top + 1:] for i, c in enumerate(r) if cols.get(i) == "unit_cost"])
    out, seen, given = [], {}, P.currency(given) if given else ""
    for n, cells in enumerate(got[top + 1:], top + 2):
        raw = {k: str(cells[i]).strip() for i, k in cols.items() if i < len(cells)}
        text = raw.get("unit_cost") or ""
        if not raw.get("name") or not any(c.isdigit() for c in text) and text[:1] != "#":
            continue
        try:
            given, open_ = P.money_of([text], given, cur)
            if open_:
                raise S.ReviewError("%s Give the currency of the quote with it." % P.Y.unclear(open_))
            price, unit = read(text, "unit_cost")[0], P.unit(raw.get("unit"), False) or raw.get("unit", "")
            if seen.setdefault((raw["name"].casefold(), unit), price) != price:
                raise S.ReviewError("it is priced twice, and not alike")
        except S.ReviewError as err:
            raise S.ReviewError("Line %d, %s: %s" % (n, raw["name"][:120], err))
        out.append({"name": raw["name"], "unit": unit, "price": price})
    if not out:
        raise S.ReviewError("No line of the file has a price.")
    return {"lines": out, **({"currency": given} if given else {})}
