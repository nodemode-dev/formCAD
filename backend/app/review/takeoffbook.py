import csv
import os
import zipfile
from xml.sax.saxutils import escape

from app.doc import xlsxwrite as X
from app.review import money as MN
from app.review import store as S
from app.review import takeoff as T
from app.review import takeoffbid as B
from app.review import takeoffcalc as C
from app.review import takeoffformula as formula
from app.review import takeoffgroups as G
from app.review import takeoffprices as P

LEAD = ("=", "+", "-", "@", "\t", "\r")
NUM, MONEY, HEAD, BOLD, BOLDMONEY = 1, 2, 3, 4, 5
STYLES = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><numFmts count="1"><numFmt numFmtId="164" formatCode="#,##0.###"/></numFmts>'
          '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
          '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FFE5E7EB"/><bgColor indexed="64"/></patternFill></fill></fills>'
          '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
          '<cellXfs count="6"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
          '<xf numFmtId="4" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/><xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/>'
          '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/><xf numFmtId="4" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1" applyNumberFormat="1"/></cellXfs></styleSheet>')
MAIN = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
ISSUES = {"scale": "Not counted: the sheet has no scale", "region": "Lies partly in an area drawn at another scale", "crossed": "The outline crosses itself", "holes": "Cut-outs overlap or reach outside; counted once",
          "openings": "The openings are larger than the wall", "height": "Not counted: type the height", "width": "Not counted: type the width", "formula": "A formula has no result", "output": "No labour cost: type what the crew does in an hour"}


class F:
    """A live formula with the value it has now."""

    def __init__(self, text: str, value):
        self.text, self.value = text, value


def _cell(ref: str, v, style: int = 0) -> str:
    s = ' s="%d"' % style if style else ""
    if isinstance(v, F):
        return '<c r="%s"%s><f>%s</f><v>%r</v></c>' % (ref, s, escape(v.text), v.value)
    if v is None or v == "":
        return ""
    if isinstance(v, (int, float)):
        return '<c r="%s"%s><v>%r</v></c>' % (ref, s, v)
    return '<c r="%s"%s t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>' % (ref, s, escape(X._BAD.sub("", str(v))[:32767]))


def _sheet(rows: list, widths: list, frozen: bool = True) -> str:
    out = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet %s><sheetViews><sheetView workbookViewId="0">%s</sheetView></sheetViews><cols>' % (MAIN, '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>' if frozen else "")]
    out += ['<col min="%d" max="%d" width="%g" customWidth="1"/>' % (i + 1, i + 1, w) for i, w in enumerate(widths)]
    out.append("</cols><sheetData>")
    for r, row in enumerate(rows, 1):
        out.append('<row r="%d">%s</row>' % (r, "".join(_cell("%s%d" % (X._col(c), r), *(v if isinstance(v, tuple) else (v,))) for c, v in enumerate(row))))
    out.append("</sheetData></worksheet>")
    return "".join(out)


def head(names: list) -> list:
    return [(n, HEAD) for n in names]


def write(path: str, sheets: list) -> None:
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    pack = "http://schemas.openxmlformats.org/package/2006"
    top = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    kind = "application/vnd.openxmlformats-officedocument.spreadsheetml."
    n = len(sheets)
    tmp = path + ".part"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", top + '<Types xmlns="%s/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="%ssheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="%sstyles+xml"/>' % (pack, kind, kind)
                   + "".join('<Override PartName="/xl/worksheets/sheet%d.xml" ContentType="%sworksheet+xml"/>' % (i + 1, kind) for i in range(n)) + "</Types>")
        z.writestr("_rels/.rels", top + '<Relationships xmlns="%s/relationships"><Relationship Id="rId1" Type="%s/officeDocument" Target="xl/workbook.xml"/></Relationships>' % (pack, rel))
        z.writestr("xl/workbook.xml", top + '<workbook %s xmlns:r="%s"><sheets>' % (MAIN, rel) + "".join('<sheet name="%s" sheetId="%d" r:id="rId%d"/>' % (s[0], i + 1, i + 1) for i, s in enumerate(sheets)) + '</sheets><calcPr calcId="191029" fullCalcOnLoad="1"/></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", top + '<Relationships xmlns="%s/relationships">' % pack + "".join('<Relationship Id="rId%d" Type="%s/worksheet" Target="worksheets/sheet%d.xml"/>' % (i + 1, rel, i + 1) for i in range(n))
                   + '<Relationship Id="rId%d" Type="%s/styles" Target="styles.xml"/></Relationships>' % (n + 1, rel))
        z.writestr("xl/styles.xml", STYLES)
        for i, (_name, rows, widths) in enumerate(sheets):
            z.writestr("xl/worksheets/sheet%d.xml" % (i + 1), _sheet(rows, widths))
    os.replace(tmp, path)


COLUMNS = ["Id", "Item", "Kind", "Trade", "Storey", "Zone", "Bid group", "Sheet", "Measured", "Times", "Quantity", "Unit", "Waste %", "Pack", "To order", "Unit cost", "Labour per unit", "Material", "Labour", "Total", "Remark",
           "Equipment per unit", "Subcontract per unit", "Equipment", "Subcontract", "Crew", "Hours"]
MEASURES = ("q", "l", "a", "v", "p", "h", "d", "t", "o")
BEHIND = ["Order key", "With waste", "q (measured)", "l (length, m)", "a (area, m2)", "v (volume, m3)", "p (outline, m)", "h (cut-outs, m)", "d (depth, m)", "t (width, m)", "o (openings, m2)"]
AT = {k: X._col(len(COLUMNS) + 2 + i) for i, k in enumerate(MEASURES)}
KEY, WASTED = X._col(len(COLUMNS)), X._col(len(COLUMNS) + 1)
WIDTHS = [7, 34, 10, 14, 14, 14, 22, 22, 11, 8, 12, 8, 9, 8, 12, 11, 14, 14, 14, 14, 40, 14, 14, 14, 14, 18, 10, 30, 12, *[11] * 9]
STATES = {"alternate": "Alternate, not in the bid", "omitted": "Left out by an alternate", "quoted": "Covered by a quote"}


def lines(R: dict, t: dict, rows: list | None = None) -> list:
    """One line per item and one per material of its recipe, with plain values in the order of COLUMNS."""
    out = []
    for r in G.counted(t) if rows is None else rows:
        same = [r["trade"] or G.NONE, r["storey"] or G.NONE, r["zone"] or G.NONE, r["assembly"] or r["name"], G.sheet_name(R, r)]
        times = 1.0 if r["times"] is None else r["times"]
        said = "; ".join(ISSUES[i] for i in r["issue"] if i in ISSUES)
        if r["state"]:
            said = "; ".join(x for x in ("%s%s" % (STATES[r["state"]], ": %s" % (r["alternate"] or r["omitted_by"]) if r["state"] != "quoted" else ""), said) if x)
        per = [r["plant"] or None, r["sub"] or None]
        if r["quantity"] is None:
            out.append([r["id"], r["name"], r["kind"], *same, None, times, None, r["unit"], r["waste"], r["pack"] or None, None, r["unit_cost"], r["labour"], None, None, None, said, *per, None, None, r["crew"] or "", None])
            continue
        one = C.convert(r["one"], r["base"], r["unit"])
        out.append([r["id"], r["name"], r["kind"], *same, one, times, r["quantity"], r["unit"], r["waste"], r["pack"] or None, r["order"], r["unit_cost"], r["labour"], r["material"], r["labour_cost"], r["total"], said,
                    *per, r["plant_cost"] or None, r["sub_cost"] or None, r["crew"] or "", r.get("hours")])
        for m in r["materials"]:
            out.append([r["id"], "%s: %s" % (r["name"], m["name"]), "material", *same, m["need"] / times if times else 0.0, times, m["need"], m["unit"], None, m["pack"] or None, m["quantity"] if m["pack"] else m["need"], m["unit_cost"], m["labour"],
                        m["material"], m["labour_cost"], m["total"], m.get("note", ""), m["plant"] or None, m["sub"] or None, m["plant_cost"] or None, m["sub_cost"] or None, m["crew"], m.get("hours")])
    return out


def behind(R: dict, rows: list) -> list:
    """What the formulas need beside each line of lines(): the key of the order list, and the measures of an item or the formula of its material."""
    out = []
    by = {it["id"]: it for it in R["items"]}
    for r in rows:
        q = T.quantity(R, by[r["id"]])
        out.append({"key": G.order_key(r["name"], r["unit"]) if r["quantity"] is not None and G.orders_itself(r) else "", "names": q.get("names") or {}, "base": q["base"], "factor": C.UNITS[q["base"]][q["unit"]]})
        if r["quantity"] is not None:
            out += [{"key": G.order_key(m["name"], m["unit"]), "expr": "" if m.get("note") else m["expr"]} for m in r["materials"]]
    return out


def _live(row: list, n: int, more: dict, top: int) -> list:
    v = [*row, more["key"], None, *[None] * len(MEASURES)]
    if row[10] is not None:
        need = "K%d*(1+M%d/100)" % (n, n)
        wasted = row[10] * (1.0 + (row[12] or 0.0) / 100.0)
        if more.get("expr") and row[9]:
            cells = {k: "%s%d" % (AT[k], top) for k in MEASURES}
            cells.update(n="J%d" % top, w="(1+M%d/100)" % top, lf="(%s/0.3048)" % cells["l"], sf="(%s/0.3048^2)" % cells["a"], cy="(%s/0.9144^3)" % cells["v"])
            v[8] = F(formula.excel(more["expr"], cells), row[8])
        v[10] = F("I%d*J%d" % (n, n), row[10])
        v[14] = F("IF(N%d>0,ROUNDUP(ROUND(%s/N%d,9),0)*N%d,%s)" % (n, need, n, n, need), row[14])
        v[17] = F("ROUND(O%d*P%d,2)" % (n, n), row[17])
        v[18] = F("ROUND(%s*Q%d,2)" % (need, n), row[18])
        v[19] = F("R%d+S%d" % (n, n) + "".join("+%s%d" % (c, n) for c, i in (("X", 23), ("Y", 24)) if row[i - 2]), row[19])
        for i, c in ((23, "V"), (24, "W")):
            if row[i - 2]:
                v[i] = F("ROUND(%s*%s%d,2)" % (need, c, n), row[i] or 0.0)
        if row[26] is not None and wasted:
            v[26] = F("%s*%.12g" % (need, row[26] / wasted), row[26])
        v[28] = F(need, wasted)
        names = more.get("names") or {}
        if names:
            own = {"m": "l", "m2": "a", "m3": "v"}.get(more["base"])
            for i, k in enumerate(MEASURES):
                if k == "q" and row[2] == "length" and more["base"] != "m":
                    v[29] = names["q"]
                elif k == "q":
                    v[29] = F("I%d" % n if more["factor"] == 1.0 else "I%d/%.15g" % (n, more["factor"]), names["q"])
                elif k == own and names.get(k) == names["q"]:
                    v[29 + i] = F("%s%d" % (AT["q"], n), names[k])
                else:
                    v[29 + i] = names.get(k) or None
    style = {8: NUM, 9: NUM, 10: NUM, 12: NUM, 13: NUM, 14: NUM, 15: MONEY, 16: MONEY, 17: MONEY, 18: MONEY, 19: MONEY, 21: MONEY, 22: MONEY, 23: MONEY, 24: MONEY, **{i: NUM for i in (26, *range(28, 38))}}
    return [(x, style.get(i, 0)) for i, x in enumerate(v)]


def _table(R: dict, t: dict, items: list) -> list:
    out, top = [], 2
    for i, (row, more) in enumerate(zip(lines(R, t, items), behind(R, items)), 2):
        top = i if "names" in more else top
        out.append(_live(row, i, more, top))
    return out


def _picked(key: str, col: str, last: int, row: int, value, at: str = "A") -> F:
    return F("SUMPRODUCT(EXACT(Takeoff!%s$2:%s$%d,%s%d)*Takeoff!%s$2:%s$%d)" % (key, key, last, at, row, col, col, last), value)


def _sums(name: str, groups: list, key: str, last: int, cur: str, kinds: tuple) -> tuple:
    """Rows that add up the takeoff for each name, by kind of cost. Equipment and subcontract have a column when the job has any."""
    out = [head([name, "Material (%s)" % cur, "Labour (%s)" % cur, "Total (%s)" % cur, *["%s (%s)" % (k.capitalize(), cur) for k in kinds]])]
    for g in groups:
        n = len(out) + 1
        cells = {k: (_picked(key, c, last, n, g[k]), MONEY) for k, c in (("material", "R"), ("labour", "S"), ("equipment", "X"), ("subcontract", "Y"))}
        more = "".join("+%s%d" % (c, n) for c in "EF"[:len(kinds)])
        out.append([g["name"], cells["material"], cells["labour"], (F("B%d+C%d%s" % (n, n, more), g["total"]), MONEY), *[cells[k] for k in kinds]])
    return out


def _marked_up(out: list, b: dict, kinds: tuple) -> None:
    """The lines from the direct cost to the price, each on its own base, below the groups of the bid."""
    n = len(out) + 1
    column = {"material": "B", "labour": "C", "equipment": "E", "subcontract": "F"}
    out.append([("Direct cost", BOLD), None, None, (F("SUM(D2:D%d)" % (n - 1) if n > 2 else "0", b["direct"]), BOLDMONEY)])
    above = ["D%d" % n]
    fixed = any(x["fixed"] for x in b["lines"])
    if fixed:
        out[0] += [None] * (2 - len(kinds)) + head(["Amount added"])
    for x in b["lines"]:
        i = len(out) + 1
        on = "+".join(above) if x["on"] == "subtotal" else above[0] if x["on"] == "direct" else ("SUM(%s2:%s%d)" % (column[x["on"]], column[x["on"]], n - 1) if n > 2 and (x["on"] not in ("equipment", "subcontract") or kinds) else "0")
        text = "ROUND((%s)*C%d/100,2)" % (on, i) + ("+IF(D%d<>0,G%d,0)" % (n, i) if x["fixed"] else "")
        out.append(["%s %%" % x["name"] if not x["fixed"] or x["percent"] else x["name"], None, (x["percent"], NUM), (F(text, x["value"]), MONEY), *([None, None, (x["fixed"], MONEY)] if x["fixed"] else [])])
        if not x["tax"]:
            above.append("D%d" % i)
    last = len(out)
    out.append([("Bid", BOLD), None, None, (F("SUM(D%d:D%d)" % (n, last), b["total"]), BOLDMONEY)])
    for x in b["exchange"]:
        i = len(out) + 1
        out.append(["In %s, one is worth" % x["currency"], None, (x["rate"], NUM), (F("ROUND(D%d/C%d,2)" % (last + 1, i), x["total"]), MONEY)])


def _crews(R: dict, t: dict, last: int, cur: str) -> list:
    out = [head(["Crew", "Role", "People", "Rate per hour (%s)" % cur, "Hours", "Pay (%s)" % cur])]
    for g in G.crew_hours(R, G.counted(t))["crews"]:
        c = P.crew(R, g["name"])
        for m in c["members"]:
            n = len(out) + 1
            share = m["count"] / P.heads(c)
            hours = g["hours"] * share
            out.append([g["name"], m["role"], (m["count"], NUM), (m["rate"], MONEY), (F(_picked("Z", "AA", last, n, 0.0).text + "*%.12g" % share, hours), NUM), (F("ROUND(D%d*E%d,2)" % (n, n), C.cents(hours * m["rate"])), MONEY)])
    return out if len(out) > 1 else []


def _quotes(R: dict, cur: str) -> tuple:
    """Every quote on one footing, and the line of each in the sheet."""
    out, at = [head(["Trade", "Bidder", "Amount", "Currency", "Rate", "Adjustments (%s)" % cur, "Comparable (%s)" % cur, "Own cost (%s)" % cur, "In the bid", "Not priced or missing"])], {}
    for g in B.compare(R)["trades"]:
        for q in g["quotes"]:
            n = len(out) + 1
            at[q["id"]] = n
            out.append([g["trade"], q["bidder"], (q["amount"], MONEY), q["currency"], (P.exchange(R, q["currency"]), NUM), (q["adjusted"], MONEY),
                        (F("ROUND(C%d*E%d+F%d,2)" % (n, n, n), q["level"]), MONEY) if q["level"] is not None else None, (g["own"], MONEY), "yes" if q["chosen"] else "", "; ".join(x for x in (q["note"], ", ".join(q["missing"])) if x)])
    return (out if len(out) > 1 else []), at


def workbook(R: dict, path: str) -> dict:
    t = T.table(R)
    rows = lines(R, t)
    last = max(2, len(rows) + 1)
    cur = t["currency"]
    names = [c + " (%s)" % cur if c in ("Material", "Labour", "Total", "Equipment", "Subcontract") else c for c in COLUMNS] + BEHIND
    table = [head(names)] + _table(R, t, G.counted(t))
    b = T.bid(R)

    def summed(c: str, v: float) -> tuple:
        return F("SUM(%s2:%s%d)" % (c, c, last), v) if rows else 0.0, BOLDMONEY

    total = [("Total", BOLD)] + [None] * 16 + [summed(c, v) for c, v in zip("RST", (sum(r[17] or 0.0 for r in rows), sum(r[18] or 0.0 for r in rows), t["total"]))]
    total += [None] * 3 + [summed(c, sum(r[i] or 0.0 for r in rows)) for c, i in (("X", 23), ("Y", 24))] + [None, (F("SUM(AA2:AA%d)" % last, sum(r[26] or 0.0 for r in rows)) if rows else 0.0, NUM)]
    table.append(total)
    kinds = ("equipment", "subcontract") if b["kinds"]["equipment"] or b["kinds"]["subcontract"] else ()
    book = [("Takeoff", table, WIDTHS)]
    for by, col in (("trade", "D"), ("storey", "E"), ("zone", "F")):
        s = G.summary(R, by)
        if by != "trade" and [g["name"] for g in s["groups"]] in ([], [G.NONE]):
            continue
        out = _sums(by.capitalize(), s["groups"], col, last, cur, kinds)
        out.append([("Total", BOLD)] + [(F("SUM(%s2:%s%d)" % (c, c, len(out)), s[k]) if s["groups"] else 0.0, BOLDMONEY) for c, k in zip("BCDEF", ("material", "labour", "total", *kinds))])
        book.append(("By %s" % by, out, [30, *[16] * 5]))
    buy = G.summary(R)["order"]
    book.append(("Order list", [head(["Material", "Unit", "Needed with waste", "Pack", "To order", "Unit cost (%s)" % cur, "Cost as taken off (%s)" % cur, "Key"])]
                 + [[g["name"], g["unit"], (_picked(KEY, WASTED, last, i, g["need"], "H"), NUM), (g["pack"] or None, NUM), (F("IF(D%d>0,ROUNDUP(ROUND(C%d/D%d,9),0)*D%d,C%d)" % ((i,) * 5), g["order"]), NUM), (g["price"], MONEY),
                     (_picked(KEY, "T", last, i, g["total"], "H"), MONEY), g["key"]] for i, g in enumerate(buy, 2)], [34, 8, 18, 8, 12, 16, 22, 34]))
    crews = _crews(R, t, last, cur)
    if crews:
        book.append(("Labour hours", crews, [26, 26, 10, 14, 14, 16]))
    quotes, picked = _quotes(R, cur)
    out = _sums("Bid", [g for g in b["groups"] if not g.get("quote")], "G", last, cur, kinds)
    for g in b["groups"]:
        if g.get("quote"):
            n = len(out) + 1
            out.append([g["name"], (0.0, MONEY), (0.0, MONEY), (F("B%d+C%d+E%d+F%d" % ((n,) * 4), g["total"]), MONEY), (0.0, MONEY), (F("Quotes!G%d" % picked[g["quote"]], g["total"]), MONEY)])
    _marked_up(out, b, kinds)
    book.append(("Bid", out, [34, *[16] * 6]))
    if quotes:
        book.append(("Quotes", quotes, [24, 28, 14, 10, 12, 16, 18, 14, 14, 40]))
    if b["alternates"]:
        book.append(("Alternates", [head(["Alternate", "In the bid", "Adds (%s)" % cur, "Leaves out (%s)" % cur, "Direct cost (%s)" % cur, "Price before tax (%s)" % cur, "Price with tax (%s)" % cur, "Note"])]
                     + [[a["name"], "yes" if a["accepted"] else "no", *[(a[k], MONEY) for k in ("add", "omit", "direct", "price", "total")], a["note"]] for a in b["alternates"]], [34, 10, 16, 16, 18, 20, 20, 40]))
    aside = [r for r in t["items"] if r["state"] and not r["superseded"]]
    if aside:
        book.append(("Not in the bid", [head(names)] + _table(R, t, aside), WIDTHS))
    write(path, book)
    return {"path": path, "items": len(t["items"]) - t["superseded"], "total": t["total"]}


def table_csv(R: dict, path: str) -> dict:
    t = T.table(R)

    def cell(v):
        if v is None:
            return ""
        if isinstance(v, float):
            return ("%.6f" % v).rstrip("0").rstrip(".")
        s = str(v)
        return "'" + s if s.startswith(LEAD) else s

    rows, money = lines(R, t), MN.written(t["currency"], True)
    with open(path + ".part", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow([*COLUMNS, "Currency"])
        for r in rows:
            w.writerow([*((money(v) if i in (17, 18, 19, 23, 24) and v is not None else cell(v)) for i, v in enumerate(r)), t["currency"]])
        w.writerow(["", "Total", *[""] * 15, money(sum(r[17] or 0.0 for r in rows)), money(sum(r[18] or 0.0 for r in rows)), money(t["total"]), *[""] * 3, *(money(sum(r[i] or 0.0 for r in rows)) for i in (23, 24)), "", "", t["currency"]])
    os.replace(path + ".part", path)
    return {"path": path, "items": len(t["items"]) - t["superseded"], "total": t["total"]}


def export(R: dict, path: str) -> dict:
    if path.lower().endswith(".xlsx"):
        return workbook(R, path)
    if path.lower().endswith(".pdf"):
        from app.review import takeoffsheets

        return takeoffsheets.write(R, path)
    if path.lower().endswith(".csv"):
        return table_csv(R, path)
    raise S.ReviewError("Export to .xlsx, .csv or .pdf.")
