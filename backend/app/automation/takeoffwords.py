"""What each job of the takeoff command takes: checked before the job runs, and told to an agent."""

import difflib

PRICES = {
    "code": "the item's code", "trade": "the trade", "unit": "m, m2, m3, kg, ft, count or another unit the price is for", "unit_cost": "material price per unit", "labour": "labour price per unit",
    "plant": "equipment price per unit", "sub": "subcontract price per unit", "waste": "percent", "pack": "units in one pack", "crew": "a crew's name", "output": "units the crew does in an hour", "supplier": "who sells it",
    "currency": "such as EUR", "note": "a remark",
}
ITEM = {
    "name": "the new name", "mark": "a short mark", "assembly": "the assembly", "trade": "the trade", "storey": "the storey", "zone": "the zone", "unit": "the unit shown", "unit_cost": "material price per unit",
    "labour": "labour price per unit", "plant": "equipment price per unit", "sub": "subcontract price per unit", "waste": "percent", "crew": "a crew's name", "output": "units in an hour", "pack": "units in one pack", "gives": "length, area, volume, perimeter or count",
    "width": "mm", "drop": "mm", "drops": "how many", "times": "how often it repeats", "sides": "1 or 2", "depth": "mm", "slope": "percent", "openings": "[{name, w, h in mm, n}]", "pattern": "how pieces are laid", "match": "the item it is compared with",
    "alternate": "the alternate it belongs to", "omitted_by": "the alternate that leaves it out", "colour": "the colour", "formulas": "[{name, expr, unit, unit_cost, labour, pack}]", "holes": "cut-outs as [[points in mm]]",
}
QUOTE = {
    "bidder": "who quotes", "trade": "the trade, as on the items", "amount": "the total", "currency": "such as EUR", "date": "2026-12-31", "valid": "valid until, 2026-12-31", "note": "a remark",
    "adjust": "[{name, amount}] added or taken off", "lines": "[{name, unit, price}]",
}
FILE = "a file in a granted folder"
JOBS = {
    "list": {}, "bid": {}, "quotes": {}, "file": {"path": "the DXF, DWG or IFC file", "look": "true only shows what is in it", "keys": "the quantities to take, by key; all when left out"},
    "file_again": {"file": "the file's name as in the takeoff", "path": "where it is now, when it moved"}, "prices": {"q": "words to look for", "most": "the most rows"},
    "price": {"name": "the item", **PRICES, "was": "its old name, to rename it", "new": "true refuses to replace a price", "origin": "what a converted price was before, as the list gives it"}, "price_remove": {"names": "[names of the items]"},
    "price_import": {"path": FILE, "currency": "the currency of prices that name none, such as EUR", "look": "true only shows the change", "replace": "true drops the prices there were",
                     "signs": "{sign: currency} for a sign of several countries, such as $: CAD; look lists them under asked", "to": "turn every price into this currency", "rates": "{currency: how much one of it is in that currency}", "source": "where the rates come from"}, "price_export": {"path": "the .xlsx or .csv file"},
    "job_prices": {"ids": "[item ids]; all when left out", "look": "true only shows the change"}, "crew": {"name": "the crew", "members": "[{role, count, rate per hour}]"},
    "exchange": {"rates": "{currency: how much one of it is in the job's currency}"}, "currency": {"currency": "such as EUR", "rate": "what one of the old currency is worth in the new one; without it the prices keep their numbers", "units": "metric or imperial"},
    "units": {"units": "metric or imperial", "currency": "such as EUR", "rate": "what one of the old currency is worth in the new one; without it the prices keep their numbers"},
    "markups": {"lines": "[{id overhead, profit or tax, or name for one of your own; percent; fixed amount; on direct, subtotal or a kind of cost; tax true}]; the whole list, others of your own go"},
    "alternate": {"name": "the alternate", "rename": "its new name", "note": "a remark", "accepted": "true or false", "remove": "true removes it with its items"},
    "quote": {**QUOTE, "path": "an .xlsx or .csv file with the prices"}, "quote_edit": {"id": "the quote", **QUOTE, "chosen": "true takes this quote for the bid", "remove": "true removes it"},
    "ask": {"trade": "the trade", "path": "the .xlsx file to write"}, "letter_write": {"kind": "letter or proposal", "path": "the .pdf or .docx file to write"},
    "letter": {
        **{k: "text" for k in ("from_company", "from_address", "from_contact", "to_company", "to_name", "to_address", "project", "site", "number", "intro", "inclusions", "exclusions", "terms", "schedule", "signed_by")},
        "date": "2026-12-31", "valid_days": "days the offer stands", "breakdown": "none, trade, zone, storey or assembly",
    },
    "seen": {"ids": "[item ids]; all new ones when left out"}, "summary": {"by": "trade, storey, zone, assembly, name or sheet"}, "compare": {},
    "copy": {"ids": "[item ids]", "to": "[{set, page}]", "values": "changes for the copies, as edit takes them"}, "export": {"path": "the .xlsx, .csv or .pdf file"},
}
INSIDE = {
    ("markups", "lines"): ("id", "name", "percent", "fixed", "on", "tax"), ("crew", "members"): ("role", "count", "rate"), ("copy", "to"): ("set", "page"), ("copy", "values"): tuple(ITEM),
    ("quote", "adjust"): ("name", "amount"), ("quote_edit", "adjust"): ("name", "amount"), ("quote", "lines"): ("name", "unit", "price"), ("quote_edit", "lines"): ("name", "unit", "price"),
}
ANSWERED = {"price": ("own", "when"), "quote_edit": ("when",), ("markups", "lines"): ("amount", "built_in"), ("crew", "members"): ()}
MEANT = {
    "price": "unit_cost", "cost": "unit_cost", "material": "unit_cost", "rate": "unit_cost", "labor": "labour", "equipment": "plant", "subcontract": "sub", "uom": "unit", "percentage": "percent", "value": "amount", "total": "amount",
    "company": "bidder", "file": "path", "filename": "path", "item": "name", "items": "ids", "id": "ids", "query": "q", "search": "q", "limit": "most", "people": "members", "group": "by", "new_name": "rename",
}
LISTS = frozenset({"names", "ids", "lines", "members", "adjust", "keys"})
LISTS_HERE = frozenset({("copy", "to")})

SUMS = frozenset({"unit_cost", "labour", "plant", "sub", "waste", "percent", "fixed", "amount", "price", "count", "rate", "pack", "output"})


def _sum(value) -> bool:
    return not isinstance(value, bool) and (isinstance(value, (int, float)) or value == "" or isinstance(value, str) and any(c.isdigit() for c in value))


def near(name: str, known) -> str:
    word = str(name).lower()
    if MEANT.get(word) in known:
        return MEANT[word]
    return next(iter(difflib.get_close_matches(word, list(known), 1, 0.6)), "")


def _odd(given: dict, known, answered, place: str) -> str:
    odd = [k for k in given if k not in known and k not in answered]
    if not odd:
        return ""
    said = " ".join("%s does not know %s%s" % (place, k, "; did you mean %s?" % near(k, known) if near(k, known) else ".") for k in odd)
    return "%s It takes %s. Nothing was changed." % (said, ", ".join(known) or "no values")


def refusal(args: dict) -> str:
    """Why a job is refused before it runs: a word it does not know, or a list or number that is none. Empty when all is well."""
    if "inputs" in args:
        return ""
    what, vals = str(args.get("what") or "list"), args.get("values")
    if what not in JOBS:
        return ""
    if vals is not None and not isinstance(vals, dict):
        return "values is an object with names, such as {%s}. Nothing was changed." % ", ".join(JOBS[what])
    beside = [k for k in args if k not in ("what", "values")]
    if beside:
        return "%s belongs inside values. Nothing was changed." % ", ".join(beside)
    known = JOBS[what]
    for (job, place), inner in INSIDE.items():
        lost = [k for k in vals or {} if job == what and k not in known and near(k, inner)]
        if lost and not near(lost[0], known):
            return "%s does not know %s; did you mean %s, inside %s? Nothing was changed." % (what, lost[0], near(lost[0], inner), place)
    why = _odd(vals or {}, known, ANSWERED.get(what, ()), what)
    if why:
        return why
    if what == "price" and vals and not any(k in vals for k in (*PRICES, "was")):
        return "price: say what %s costs, such as unit_cost or labour per unit. Nothing was changed." % (vals.get("name") or "the item")
    if what == "markups" and "lines" not in (vals or {}):
        return "markups needs lines, the whole list, such as [{id: overhead, percent: 10}]. Nothing was changed."
    for key, value in (vals or {}).items():
        if value is None:
            continue
        if key in SUMS and not _sum(value):
            return "%s: %s is a number, not %r. Nothing was changed." % (what, key, value)
        if (key in LISTS or (what, key) in LISTS_HERE) and not isinstance(value, list):
            return "%s: %s is a list. Nothing was changed." % (what, key)
        inner = INSIDE.get((what, key))
        for row in value if isinstance(value, list) else [value] if isinstance(value, dict) else []:
            if inner is None:
                continue
            if not isinstance(row, dict):
                return "%s: each of %s is an object with %s. Nothing was changed." % (what, key, ", ".join(inner))
            wrong = next((k for k in row if k in SUMS and row[k] is not None and not _sum(row[k])), "")
            if wrong:
                return "%s: %s in %s is a number, not %r. Nothing was changed." % (what, wrong, key, row[wrong])
            why = _odd(row, inner, ANSWERED.get((what, key), ()), "%s in %s" % (what, key))
            if why:
                return why
    return ""


def told() -> str:
    return " ".join("%s {%s}." % (what, "; ".join("%s: %s" % kv for kv in row.items())) if row else "%s takes nothing." % what for what, row in JOBS.items())
