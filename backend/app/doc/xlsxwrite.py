import re
import zipfile
from xml.sax.saxutils import escape

MAX_SHEETS = 64
MAX_ROWS = 1048576
_BAD = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _col(i: int) -> str:
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def _cell(ref: str, v) -> str:
    if v is None or v == "":
        return ""
    if isinstance(v, bool):
        return '<c r="%s" t="b"><v>%d</v></c>' % (ref, int(v))
    if isinstance(v, (int, float)) and v == v and v not in (float("inf"), float("-inf")):
        return '<c r="%s"><v>%r</v></c>' % (ref, v)
    return '<c r="%s" t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>' % (ref, escape(_BAD.sub("", str(v))[:32767]))


def _sheet(rows: list) -> str:
    out = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>']
    for r, row in enumerate(rows[:MAX_ROWS]):
        cells = "".join(_cell("%s%d" % (_col(c), r + 1), v) for c, v in enumerate(row))
        out.append('<row r="%d">%s</row>' % (r + 1, cells))
    out.append("</sheetData></worksheet>")
    return "".join(out)


def _name(n: str, taken: set) -> str:
    base = re.sub(r"[\[\]\*\?/\\:]", " ", str(n or "Sheet")).strip()[:31] or "Sheet"
    name, k = base, 2
    while name.lower() in taken:
        name = (base[:28] + " %d" % k)
        k += 1
    taken.add(name.lower())
    return name


def write(path: str, sheets: list) -> str:
    if not sheets or len(sheets) > MAX_SHEETS:
        raise ValueError("A workbook holds 1 to %d sheets." % MAX_SHEETS)
    taken: set = set()
    named = [(_name(n, taken), rows) for n, rows in sheets]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>' + "".join('<Override PartName="/xl/worksheets/sheet%d.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' % (i + 1) for i in range(len(named))) + "</Types>")
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>' + "".join('<sheet name="%s" sheetId="%d" r:id="rId%d"/>' % (escape(n, {'"': "&quot;"}), i + 1, i + 1) for i, (n, _) in enumerate(named)) + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + "".join('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet%d.xml"/>' % (i + 1, i + 1) for i in range(len(named))) + "</Relationships>")
        for i, (_, rows) in enumerate(named):
            z.writestr("xl/worksheets/sheet%d.xml" % (i + 1), _sheet(rows))
    return path
