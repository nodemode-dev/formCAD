import csv
import os
import zipfile
from xml.sax.saxutils import escape

from app.doc import xlsxwrite as X
from app.review import store as S
from app.review import takeoff as T
from app.review import takeoffcalc as C
from app.review import takeoffgroups as G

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
          "openings": "The openings are larger than the wall", "height": "Not counted: type the height", "width": "Not counted: type the width", "formula": "A formula has no result"}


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


COLUMNS = ["Id", "Item", "Kind", "Trade", "Storey", "Zone", "Bid group", "Sheet", "Measured", "Times", "Quantity", "Unit", "Waste %", "Pack", "To order", "Unit cost", "Labour per unit", "Material", "Labour", "Total", "Remark"]


def lines(R: dict, t: dict) -> list:
    """One line per item and one per material of its recipe, with plain values in the order of COLUMNS."""
    out = []
    for r in t["items"]:
        if r["superseded"]:
            continue
        same = [r["trade"] or G.NONE, r["storey"] or G.NONE, r["zone"] or G.NONE, r["assembly"] or r["name"], G.sheet_name(R, r)]
        times = 1.0 if r["times"] is None else r["times"]
        said = "; ".join(ISSUES[i] for i in r["issue"] if i in ISSUES)
        if r["quantity"] is None:
            out.append([r["id"], r["name"], r["kind"], *same, None, times, None, r["unit"], r["waste"], r["pack"] or None, None, r["unit_cost"], r["labour"], None, None, None, said])
            continue
        one = C.convert(r["one"], r["base"], r["unit"])
        out.append([r["id"], r["name"], r["kind"], *same, one, times, r["quantity"], r["unit"], r["waste"], r["pack"] or None, r["order"], r["unit_cost"], r["labour"], r["material"], r["labour_cost"], r["total"], said])
        for m in r["materials"]:
            out.append([r["id"], "%s: %s" % (r["name"], m["name"]), "material", *same, m["need"] / times if times else 0.0, times, m["need"], m["unit"], None, m["pack"] or None, m["quantity"] if m["pack"] else m["need"], m["unit_cost"], m["labour"],
                        m["material"], m["labour_cost"], m["total"], m.get("note", "")])
    return out


def _live(row: list, n: int) -> list:
    v = list(row)
    if row[10] is not None:
        need = "K%d*(1+M%d/100)" % (n, n)
        v[10] = F("I%d*J%d" % (n, n), row[10])
        v[14] = F("IF(N%d>0,ROUNDUP(ROUND(%s/N%d,9),0)*N%d,%s)" % (n, need, n, n, need), row[14])
        v[17] = F("ROUND(O%d*P%d,2)" % (n, n), row[17])
        v[18] = F("ROUND(%s*Q%d,2)" % (need, n), row[18])
        v[19] = F("R%d+S%d" % (n, n), row[19])
    style = {8: NUM, 9: NUM, 10: NUM, 12: NUM, 13: NUM, 14: NUM, 15: MONEY, 16: MONEY, 17: MONEY, 18: MONEY, 19: MONEY}
    return [(x, style.get(i, 0)) for i, x in enumerate(v)]


def _picked(key: str, col: str, last: int, row: int, value) -> F:
    return F("SUMPRODUCT(EXACT(Takeoff!%s$2:%s$%d,A%d)*Takeoff!%s$2:%s$%d)" % (key, key, last, row, col, col, last), value)


def workbook(R: dict, path: str) -> dict:
    t = T.table(R)
    rows = lines(R, t)
    last = max(2, len(rows) + 1)
    cur = t["currency"]
    names = [c + " (%s)" % cur if c in ("Material", "Labour", "Total") else c for c in COLUMNS]
    table = [head(names)] + [_live(r, i + 2) for i, r in enumerate(rows)]
    b = T.bid(R)
    total = [("Total", BOLD)] + [None] * 16 + [(F("SUM(%s2:%s%d)" % (c, c, last), v) if rows else 0.0, BOLDMONEY) for c, v in zip("RST", (sum(r[17] or 0.0 for r in rows), sum(r[18] or 0.0 for r in rows), t["total"]))]
    table.append(total)
    book = [("Takeoff", table, [7, 34, 10, 14, 14, 14, 22, 22, 11, 8, 12, 8, 9, 8, 12, 11, 14, 14, 14, 14, 40])]
    for by, col in (("trade", "D"), ("storey", "E"), ("zone", "F")):
        s = G.summary(R, by)
        if by != "trade" and [g["name"] for g in s["groups"]] in ([], [G.NONE]):
            continue
        out = [head([by.capitalize(), "Material (%s)" % cur, "Labour (%s)" % cur, "Total (%s)" % cur])]
        for g in s["groups"]:
            n = len(out) + 1
            pair = [(_picked(col, c, last, n, g[k]), MONEY) for c, k in (("R", "material"), ("S", "labour"))]
            out.append([g["name"], *pair, (F("B%d+C%d" % (n, n), g["total"]), MONEY)])
        out.append([("Total", BOLD)] + [(F("SUM(%s2:%s%d)" % (c, c, len(out)), s[k]) if s["groups"] else 0.0, BOLDMONEY) for c, k in zip("BCD", ("material", "labour", "total"))])
        book.append(("By %s" % by, out, [30, 16, 16, 16]))
    buy = G.summary(R)["order"]
    book.append(("Order list", [head(["Material", "Unit", "Needed with waste", "Pack", "To order", "Unit cost (%s)" % cur, "Cost as taken off (%s)" % cur])]
                 + [[g["name"], g["unit"], (g["need"], NUM), (g["pack"] or None, NUM), (F("IF(D%d>0,ROUNDUP(ROUND(C%d/D%d,9),0)*D%d,C%d)" % ((i,) * 5), g["order"]), NUM), (g["price"], MONEY), (g["total"], MONEY)] for i, g in enumerate(buy, 2)], [34, 8, 18, 8, 12, 16, 22]))
    out = [head(["Bid", "Material (%s)" % cur, "Labour (%s)" % cur, "Total (%s)" % cur])]
    for g in b["groups"]:
        n = len(out) + 1
        out.append([g["name"], *[(_picked("G", c, last, n, g[k]), MONEY) for c, k in (("R", "material"), ("S", "labour"))], (F("B%d+C%d" % (n, n), g["total"]), MONEY)])
    n = len(out) + 1
    out.append([("Direct cost", BOLD), None, None, (F("SUM(D2:D%d)" % (n - 1) if n > 2 else "0", b["direct"]), BOLDMONEY)])
    for i, k in enumerate(("overhead", "profit", "tax"), 1):
        out.append(["%s %%" % k.capitalize(), None, (b["rates"][k], NUM), (F("ROUND(SUM(D%d:D%d)*C%d/100,2)" % (n, n + i - 1, n + i), b[k]), MONEY)])
    out.append([("Bid", BOLD), None, None, (F("SUM(D%d:D%d)" % (n, n + 3), b["total"]), BOLDMONEY)])
    book.append(("Bid", out, [34, 16, 16, 16]))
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

    rows = lines(R, t)
    with open(path + ".part", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow([*COLUMNS, "Currency"])
        for r in rows:
            w.writerow([*(("%.2f" % v if i in (17, 18, 19) and v is not None else cell(v)) for i, v in enumerate(r)), t["currency"]])
        w.writerow(["", "Total", *[""] * 15, "%.2f" % sum(r[17] or 0.0 for r in rows), "%.2f" % sum(r[18] or 0.0 for r in rows), "%.2f" % t["total"], "", t["currency"]])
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
