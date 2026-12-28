"""The bid letter and the proposal: what the client reads, as PDF or as a Word document that can still be edited."""

import datetime
import json
import os
import re
import zipfile
from xml.sax.saxutils import escape

from app.review import money as MN
from app.review import store as S
from app.review import takeoff as T
from app.review import takeoffbid as B
from app.review import takeoffgroups as G
from app.review.takeoffsheets import amount

FIELDS = {"from_company": 120, "from_address": 400, "from_contact": 200, "to_company": 120, "to_name": 120, "to_address": 400, "project": 200, "site": 200, "number": 40, "date": 20, "valid_days": 6, "intro": 4000,
          "inclusions": 6000, "exclusions": 6000, "terms": 6000, "schedule": 2000, "signed_by": 120, "breakdown": 20}
OWN = ("from_company", "from_address", "from_contact", "exclusions", "terms", "signed_by", "valid_days")
BREAKDOWN = ("none", "trade", "zone", "storey", "assembly")
KINDS = ("letter", "proposal")


def _path() -> str:
    from app.core import config

    return os.path.join(str(config.data_dir()), "takeoff-letter.json")


def fields(R: dict) -> dict:
    """The words of the letter: those of this job, else those of the last one that say who is writing."""
    try:
        with open(_path(), encoding="utf-8") as fh:
            had = json.load(fh)
    except (OSError, ValueError):
        had = {}
    mine = R.get("letter") or {}
    out = {k: str(mine.get(k, had.get(k, "") if k in OWN and isinstance(had, dict) else "")) for k in FIELDS}
    out["valid_days"] = out["valid_days"] or "30"
    out["breakdown"] = out["breakdown"] or "trade"
    return out


def edit(R: dict, raw: dict) -> dict:
    now = fields(R)
    for k, n in FIELDS.items():
        if raw.get(k) is not None:
            now[k] = str(raw[k]).replace("\r\n", "\n").strip()[:n]
    if now["breakdown"] not in BREAKDOWN:
        raise S.ReviewError("The price is broken down by %s." % ", ".join(BREAKDOWN))
    if not now["valid_days"].isdigit() or not 0 < int(now["valid_days"]) <= 3650:
        raise S.ReviewError("The offer is valid for a number of days.")
    if now["date"]:
        _date(now["date"])
    R["letter"] = dict(now)
    tmp = _path() + ".part"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({k: now[k] for k in OWN}, fh, indent=1, ensure_ascii=False)
    os.replace(tmp, _path())
    return now


def _date(v: str) -> datetime.date:
    try:
        return datetime.date.fromisoformat(v)
    except ValueError:
        raise S.ReviewError("Type the date as year-month-day, such as 2027-01-31.")


def _said(d: datetime.date) -> str:
    return "%d %s %d" % (d.day, ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")[d.month - 1], d.year)


def _list(text: str) -> list:
    return [re.sub(r"^[-*\u2022]\s*", "", x.strip()) for x in text.splitlines() if x.strip()]


def blocks(R: dict, kind: str) -> list:
    if kind not in KINDS:
        raise S.ReviewError("Write a letter or a proposal.")
    f = fields(R)
    b = T.bid(R)
    if not b["direct"]:
        raise S.ReviewError("The bid is empty: measure something and give it a price first.")
    cur = b["currency"]
    money = MN.written(cur)
    day = _date(f["date"]) if f["date"] else datetime.datetime.fromisoformat(S.now()).date()
    out: list = []
    if kind == "proposal":
        out.append(("title", "Proposal%s" % (": %s" % f["project"] if f["project"] else "")))
    if f["from_company"]:
        out.append(("strong", f["from_company"]))
    out += [("small", x) for x in _list(f["from_address"]) + _list(f["from_contact"])]
    out.append(("gap", ""))
    out += [("p", x) for x in ([f["to_name"]] if f["to_name"] else []) + ([f["to_company"]] if f["to_company"] else []) + _list(f["to_address"])]
    out += [("gap", ""), ("p", _said(day)), ("gap", "")]
    subject = " ".join(x for x in ("Bid %s" % f["number"] if f["number"] else "Bid", "for %s" % f["project"] if f["project"] else "", "at %s" % f["site"] if f["site"] else "") if x)
    out.append(("strong", subject))
    out.append(("p", "Dear %s," % (f["to_name"] or "Sir or Madam")))
    if f["intro"]:
        out += [("p", x) for x in f["intro"].split("\n") if x.strip()]
    else:
        out.append(("p", "Thank you for the opportunity to bid. We offer to carry out the work described below for %s %s%s." % (cur, money(b["total"]), ", including tax" if b["taxes"] else ", before tax")))
    by = f["breakdown"]
    if by != "none":
        groups = [(g["name"] if g["name"] != G.NONE else "Other work", g["total"]) for g in G.summary(R, by)["groups"]] + [(q["trade"], q["total"]) for q in b["quotes"]]
        merged: dict = {}
        for n, v in groups:
            merged[n] = round(merged.get(n, 0.0) + v, 2)
        parts = [(n, v) for n, v in merged.items() if v]
        rows = [[n, money(v)] for (n, _c), v in zip(parts, B.spread(b["subtotal"], [v for _n, v in parts]))]
        out += [("head", "Price"), ("table", [["Work", cur], *rows, ["Price before tax", money(b["subtotal"])]] + _taxes(b, money), {"last": 1 + bool(b["taxes"])})]
    else:
        out += [("head", "Price"), ("table", [["", cur], ["Price before tax", money(b["subtotal"])]] + _taxes(b, money), {"last": 1})]
    alts = b["alternates"]
    taken = [a["name"] for a in alts if a["accepted"]]
    if taken:
        out.append(("p", "The price includes: %s." % ", ".join(taken)))
    if any(not a["accepted"] for a in alts):
        out += [("head", "Alternates"), ("p", "Each is added to the price, or taken from it, if you choose it%s." % (", before tax" if b["taxes"] else "")),
                ("table", [["Alternate", cur], *[[a["name"] + (": " + a["note"] if a["note"] else ""), ("+" if a["price"] >= 0 else "-") + money(abs(a["price"]))] for a in alts if not a["accepted"]]], {"last": 0})]
    if kind == "proposal":
        lines = [[n["name"], amount(n["quantity"], n["unit"])] for g in G.summary(R, "name")["groups"] for n in g["lines"]]
        if lines:
            out += [("head", "Scope and quantities"), ("p", "The price is for these quantities, taken from the drawings."), ("table", [["Item", "Quantity"], *lines], {"last": 0})]
        sheets = [G.sheet_name(R, r) for r in G.counted(T.table(R)) if r.get("set") or r.get("file")]
        if sheets:
            out += [("head", "Drawings the price is based on"), *[("item", s) for s in dict.fromkeys(sheets)]]
    for key, title in (("inclusions", "Included"), ("exclusions", "Not included"), ("schedule", "Schedule"), ("terms", "Terms")):
        if f[key]:
            out += [("head", title), *[("item", x) for x in _list(f[key])]]
    until = day + datetime.timedelta(days=int(f["valid_days"]))
    out += [("gap", ""), ("p", "This offer is valid until %s." % _said(until)), ("p", "Yours sincerely,"), ("gap", ""), ("gap", ""), ("p", f["signed_by"] or " "), ("p", f["from_company"] or " ")]
    if kind == "proposal":
        out += [("head", "Accepted by the client"), ("gap", ""), ("p", "Name: ______________________________    Date: ____________________"), ("gap", ""), ("p", "Signature: ______________________________")]
    return out


def _taxes(b: dict, money) -> list:
    if not b["taxes"]:
        return []
    return [["%s %g%%" % (x["name"], x["percent"]) if x["percent"] else x["name"], money(x["value"])] for x in b["lines"] if x["tax"] and x["value"]] + [["Total", money(b["total"])]]


SIZE = {"title": 18.0, "head": 12.0, "strong": 11.0, "p": 10.5, "small": 9.0, "item": 10.5}


def pdf(rows: list, path: str) -> int:
    from pypdf import PdfWriter

    from app.review import takeoffsheets as TS

    left, right, top, foot = 62.0, TS.A4[0] - 62.0, TS.A4[1] - 60.0, 60.0
    w = PdfWriter()
    ops: list = []
    y = top

    def flush() -> None:
        nonlocal ops, y
        TS._overlay(w, w.add_blank_page(*TS.A4), ops)
        ops, y = [], top

    def room(h: float) -> None:
        if y - h < foot and ops:
            flush()

    def wrap(text: str, size: float, wide: float) -> list:
        out, line = [], ""
        for word in text.split():
            while TS.width(word, size) > wide:
                n = max(1, next((i for i in range(len(word), 0, -1) if TS.width(word[:i], size) <= wide), 1))
                if line:
                    out.append(line)
                    line = ""
                out.append(word[:n])
                word = word[n:]
            if line and TS.width(line + " " + word, size) > wide:
                out.append(line)
                line = word
            else:
                line = (line + " " + word).strip()
        return out + [line] if line or not out else out

    def rule(at: float, ink: str = "0.75 0.75 0.75") -> None:
        ops.append("q %s RG 0.6 w %s m %s l S Q" % (ink, TS._n(left, at), TS._n(right, at)))

    for i, (what, body, *more) in enumerate(rows):
        if what == "gap":
            y -= 12.0
        elif what == "table":
            wide = right - left - 130.0
            for j, cells in enumerate(body):
                said = wrap(cells[0], 10.0, wide)
                h = 13.0 * len(said) + 5.0
                room(h + (40.0 if j == 0 else 0.0))
                strong = j == 0 or j >= len(body) - more[0]["last"]
                for n, x in enumerate(said):
                    _bold(ops, TS, x, left + 2.0, y - 10.0 - 13.0 * n, 10.0, strong)
                _bold(ops, TS, cells[1], right - 2.0 - TS.width(cells[1], 10.0) * (1.06 if strong else 1.0), y - 10.0, 10.0, strong)
                y -= h
                rule(y + 1.0, "0.35 0.35 0.35" if j == 0 else "0.82 0.82 0.82")
            y -= 6.0
        else:
            size = SIZE[what]
            if what in ("head", "title"):
                y -= 8.0
                room(size * 1.4 + 46.0)
            for n, x in enumerate(wrap(body, size, right - left - (12.0 if what == "item" else 0.0))):
                room(size * 1.4)
                if what == "item" and not n:
                    ops.append("q 0.3 0.3 0.3 rg %s Q" % TS._dot((left + 4.0, y - size * 0.62), 1.4))
                _bold(ops, TS, x, left + (12.0 if what == "item" else 0.0), y - size, size, what in ("head", "title", "strong"))
                y -= size * 1.4
            y -= 3.0 if what in ("p", "item", "head", "title") else 0.0
    flush()
    w.add_metadata({"/Title": next((b for k, b, *_ in rows if k in ("title", "strong")), "Bid"), "/Producer": "FormCAD"})
    tmp = path + ".part"
    with open(tmp, "wb") as fh:
        w.write(fh)
    os.replace(tmp, path)
    return len(w.pages)


def _bold(ops: list, TS, text: str, x: float, y: float, size: float, on: bool) -> None:
    if on and TS._plain(text):
        ops.append("q 2 Tr 0.35 w 0 0 0 RG %s Q" % TS.say(text, x, y, size))
    else:
        ops.append(TS.say(text, x, y, size))


NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def docx(rows: list, path: str) -> int:
    top = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    out = []

    def clean(s: str) -> str:
        return escape(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", s))

    def run(s: str, bold: bool = False) -> str:
        return '<w:r>%s<w:t xml:space="preserve">%s</w:t></w:r>' % ("<w:rPr><w:b/></w:rPr>" if bold else "", clean(s))

    for what, body, *more in rows:
        if what == "table":
            out.append('<w:tbl><w:tblPr><w:tblW w:w="9360" w:type="dxa"/><w:tblBorders><w:top w:val="single" w:sz="4" w:color="808080"/><w:bottom w:val="single" w:sz="4" w:color="808080"/><w:insideH w:val="single" w:sz="4" w:color="D0D0D0"/></w:tblBorders></w:tblPr><w:tblGrid><w:gridCol w:w="7160"/><w:gridCol w:w="2200"/></w:tblGrid>')
            for j, (a, b) in enumerate(body):
                strong = j == 0 or j >= len(body) - more[0]["last"]
                out.append('<w:tr>%s<w:tc><w:tcPr><w:tcW w:w="7160" w:type="dxa"/></w:tcPr><w:p><w:pPr><w:spacing w:after="40"/></w:pPr>%s</w:p></w:tc><w:tc><w:tcPr><w:tcW w:w="2200" w:type="dxa"/></w:tcPr><w:p><w:pPr><w:spacing w:after="40"/><w:jc w:val="right"/></w:pPr>%s</w:p></w:tc></w:tr>'
                           % ("<w:trPr><w:tblHeader/></w:trPr>" if j == 0 else "", run(a, strong), run(b, strong)))
            out.append("</w:tbl><w:p/>")
        elif what == "gap":
            out.append("<w:p/>")
        elif what in ("title", "head"):
            out.append('<w:p><w:pPr><w:pStyle w:val="%s"/></w:pPr>%s</w:p>' % ("Title" if what == "title" else "Heading1", run(body)))
        elif what == "item":
            out.append('<w:p><w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr><w:spacing w:after="40"/></w:pPr>%s</w:p>' % run(body))
        else:
            out.append('<w:p>%s%s</w:p>' % ('<w:pPr><w:spacing w:after="0"/></w:pPr>' if what in ("small", "strong") else "", run(body, what == "strong")))
    kind = "application/vnd.openxmlformats-officedocument.wordprocessingml."
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    pack = "http://schemas.openxmlformats.org/package/2006"
    style = ('<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri"/><w:sz w:val="21"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="120"/></w:pPr></w:pPrDefault></w:docDefaults>'
             '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
             '<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/><w:rPr><w:b/><w:sz w:val="36"/></w:rPr></w:style>'
             '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:pPr><w:keepNext/><w:spacing w:before="240" w:after="80"/><w:outlineLvl w:val="0"/></w:pPr><w:rPr><w:b/><w:sz w:val="24"/></w:rPr></w:style>')
    tmp = path + ".part"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", top + '<Types xmlns="%s/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>' % pack
                   + "".join('<Override PartName="/word/%s.xml" ContentType="%s%s+xml"/>' % (n, kind, t) for n, t in (("document", "document.main"), ("styles", "styles"), ("numbering", "numbering"))) + "</Types>")
        z.writestr("_rels/.rels", top + '<Relationships xmlns="%s/relationships"><Relationship Id="rId1" Type="%s/officeDocument" Target="word/document.xml"/></Relationships>' % (pack, rel))
        z.writestr("word/_rels/document.xml.rels", top + '<Relationships xmlns="%s/relationships"><Relationship Id="rId1" Type="%s/styles" Target="styles.xml"/><Relationship Id="rId2" Type="%s/numbering" Target="numbering.xml"/></Relationships>' % (pack, rel, rel))
        z.writestr("word/styles.xml", top + "<w:styles %s>%s</w:styles>" % (NS, style))
        z.writestr("word/numbering.xml", top + '<w:numbering %s><w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="bullet"/><w:lvlText w:val="\u2022"/><w:lvlJc w:val="left"/><w:pPr><w:ind w:left="360" w:hanging="260"/></w:pPr></w:lvl></w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>' % NS)
        z.writestr("word/document.xml", top + '<w:document %s><w:body>%s<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1200" w:right="1273" w:bottom="1200" w:left="1273" w:header="600" w:footer="600" w:gutter="0"/></w:sectPr></w:body></w:document>' % (NS, "".join(out)))
    os.replace(tmp, path)
    return 1


def write(R: dict, kind: str, path: str) -> dict:
    rows = blocks(R, kind)
    b = T.bid(R)
    pages = pdf(rows, path) if path.lower().endswith(".pdf") else docx(rows, path)
    return {"path": path, "kind": kind, "pages": pages if path.lower().endswith(".pdf") else None, "total": b["total"], "currency": b["currency"], "uncounted": b["uncounted"]}
