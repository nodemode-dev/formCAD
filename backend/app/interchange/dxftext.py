import io
import re
import unicodedata
from dataclasses import dataclass

from ezdxf.lldxf.encoding import MIF_CODE_PAGE
from ezdxf.tools.codepage import toencoding

BINARY = b"AutoCAD Binary DXF"
CODEPAGE = re.compile(rb"\$DWGCODEPAGE[ \t]*\r?\n[ \t]*3[ \t]*\r?\n[ \t]*([\w-]+)")
VERSION = re.compile(rb"\$ACADVER[ \t]*\r?\n[ \t]*1[ \t]*\r?\n[ \t]*(AC\d{4})")
HEAD = 1 << 16
ESCAPES = re.compile(rb"\\U\+[dD][89a-fA-F]|\\M\+[0-9a-fA-F]")
UNITS = re.compile(r"(?:\\U\+[0-9a-fA-F]{4})+")
NAMED = rb"(?m)^([ \t]*(?:[23678]|1003)[ \t]*\r?\n)([^\r\n]*\\U\+[0-9a-fA-F]{4}[^\r\n]*)"
NAMES_RAW = re.compile(NAMED)
NAMES = re.compile(NAMED.decode("ascii"))
LITERAL = re.compile(r"\\U\+00(?:[01][0-9a-fA-F]|5[cC])")
MIF = re.compile(r"(?<!\\)\\M\+([1-5])([0-9a-fA-F]{4})")
MIF_BARE = re.compile(r"(?<!\\)\\M\+([89a-fA-F][0-9a-fA-F]{3})")
WIDE = {"cp932", "cp936", "cp949", "cp950", "gbk", "gb2312", "big5", "cp1361", "johab"}
SURE = 4
OTHER_PAGES = {"ansi_1361": "johab", "johab": "johab", "gb2312": "gbk", "big5": "cp950", "ksc5601": "cp949", "mac-roman": "mac-roman"}


@dataclass
class DxfText:
    text: str | None = None
    encoding: str = ""
    note: str = ""
    ascii: str | None = None

    def stream(self) -> io.StringIO:
        return io.StringIO(self.text, newline=None)

    def escaped(self) -> bytes:
        return re.sub(r"[^\x00-\x7f]+", lambda m: "".join("\\U+%04X" % u for u in _units(m.group())), self.text).encode("ascii")


def _units(s: str) -> list:
    raw = s.encode("utf-16-le", "replace")
    return [raw[i] | raw[i + 1] << 8 for i in range(0, len(raw), 2)]


def page_of(name: str) -> str:
    n = name.strip().lower()
    if n in OTHER_PAGES:
        return OTHER_PAGES[n]
    if re.fullmatch(r"dos\d{3}", n):
        return "cp" + n[3:]
    if re.fullmatch(r"iso8859[_-]\d{1,2}", n):
        return "iso8859_" + re.split("[_-]", n)[1]
    return toencoding(n)


def _strict(raw: bytes, encoding: str) -> str | None:
    try:
        return raw.decode(encoding)
    except (UnicodeDecodeError, LookupError):
        return None


def _loose(raw: bytes, encoding: str) -> str:
    try:
        s = raw.decode(encoding, "surrogateescape")
    except LookupError:
        s = raw.decode("cp1252", "surrogateescape")
    return re.sub("[\udc80-\udcff]", lambda m: bytes([ord(m.group()) - 0xDC00]).decode("cp1252", "replace"), s)


def _pick(raw: bytes, version: str, page: str) -> tuple:
    declared = "utf-8" if version >= "AC1021" else page
    as_utf8 = _strict(raw, "utf-8")
    if declared == "utf-8":
        if as_utf8 is not None:
            return as_utf8, "utf-8"
        other = _strict(raw, page)
        return (other, page) if other is not None else (_loose(raw, "utf-8"), "utf-8")
    as_page = _strict(raw, declared)
    if as_utf8 is None:
        return (as_page if as_page is not None else _loose(raw, declared)), declared
    if as_page is not None and declared in WIDE and sum(ord(c) > 0x7FF for c in as_utf8) < SURE:
        return as_page, declared
    return as_utf8, "utf-8"


def _pairs(m) -> str:
    codes = [int(x, 16) for x in m.group().split("\\U+")[1:]]
    if not any(0xD800 <= c < 0xE000 for c in codes):
        return m.group()
    out, i = [], 0
    while i < len(codes):
        c = codes[i]
        if 0xD800 <= c < 0xDC00 and i + 1 < len(codes) and 0xDC00 <= codes[i + 1] < 0xE000:
            out.append(chr(0x10000 + ((c - 0xD800) << 10) + codes[i + 1] - 0xDC00))
            i += 1
        else:
            out.append("�" if 0xD800 <= c < 0xE000 else "\\U+%04X" % c)
        i += 1
    return "".join(out)


def _name(m) -> str:
    """The name of a layer, block, style or view as it reads; a spelled backslash or control sign stays spelled."""
    if LITERAL.search(m[2]):
        return m[0]
    units = lambda u: b"".join(int(x, 16).to_bytes(2, "little") for x in u[0].split("\\U+")[1:]).decode("utf-16-le", "replace")
    return m[1] + UNITS.sub(units, m[2])


def _mif(digits: str, page: str, whole: str) -> str:
    raw = bytes.fromhex(digits)
    got = _strict(raw.lstrip(b"\0"), "johab" if page == "cp1361" else page)
    return got if got and got.isprintable() else whole


def is_binary(path: str) -> bool:
    with open(path, "rb") as fh:
        return fh.read(len(BINARY)) == BINARY


def load(path: str) -> DxfText:
    """The whole text of a DXF file where its bytes do not say what its header declares, or where it holds escapes the
    reader would leave as they are. An empty answer means the ordinary reading is right."""
    with open(path, "rb") as fh:
        raw = fh.read()
    if raw.startswith(BINARY):
        return DxfText()
    for mark, name in ((b"\xef\xbb\xbf", "utf-8-sig"), (b"\xff\xfe", "utf-16"), (b"\xfe\xff", "utf-16")):
        if raw.startswith(mark):
            return DxfText(raw.decode(name, "replace"), "utf-8")
    escapes = b"\\" in raw and ESCAPES.search(raw) is not None
    names = b"\\U+" in raw and NAMES_RAW.search(raw) is not None
    if raw.isascii() and not escapes and not names:
        return DxfText(ascii=raw.decode("ascii"))
    head = raw[:HEAD]
    found = VERSION.search(head)
    version = found.group(1).decode("ascii") if found else "AC1009"
    named = CODEPAGE.search(head)
    page = page_of(named.group(1).decode("ascii")) if named else "cp1252"
    declared = "utf-8" if version >= "AC1021" else page
    text, encoding = (raw.decode("ascii"), declared) if raw.isascii() else _pick(raw, version, page)
    if names:
        text = NAMES.sub(_name, text)
    if encoding == "cp1258":
        text = unicodedata.normalize("NFC", text)
    if escapes:
        text = UNITS.sub(_pairs, text)
        text = MIF.sub(lambda m: _mif(m.group(2), MIF_CODE_PAGE[m.group(1)], m.group()), text)
        if page in WIDE:
            text = MIF_BARE.sub(lambda m: _mif(m.group(1), page, m.group()), text)
    note = ""
    if encoding != declared:
        note = "The text is stored as %s although the file declares %s, so it was read as %s." % (encoding, declared, encoding)
    return DxfText(text, encoding, note)


ENDING = re.compile(rb"(?:^|[\r\n])[ \t]*0[ \t]*\r?\n[ \t]*EOF\b")
LAST = re.compile(rb"[\r\n][ \t]*0[ \t]*\r?\n[ \t]*ENDSEC\s*$")
OBJECTS_AT = re.compile(rb"[\r\n][ \t]*2[ \t]*\r?\n[ \t]*ENTITIES\b")


def cut_off(path: str) -> bool:
    """Whether the file stops before the mark that ends every DXF file."""
    with open(path, "rb") as fh:
        size = fh.seek(0, io.SEEK_END)
        fh.seek(max(0, size - 4096))
        tail = fh.read()
        if tail.startswith(BINARY) or is_binary(path):
            return b"EOF" not in tail
        if ENDING.search(tail):
            return False
        fh.seek(0)
        raw = fh.read()
    if b"SECTION" not in raw or b"\0" in raw[:HEAD]:
        return False
    return not (LAST.search(tail) and OBJECTS_AT.search(raw))


def mended(path: str, words: DxfText) -> DxfText:
    """A file that was cut off, up to its last whole object, with the ending it lacks."""
    text = words.text
    if text is None:
        with open(path, "rb") as fh:
            text = _loose(fh.read(), "utf-8")
    lines = text.splitlines()
    k = len(lines) // 2 * 2 - 2
    while k > 0 and lines[k].strip() != "0":
        k -= 2
    return DxfText("\n".join(lines[:max(k, 0)] + ["0", "ENDSEC", "0", "EOF"]) + "\n", words.encoding or "utf-8", words.note)


MARKERS = {
    "LWPOLYLINE": "AcDbPolyline", "SPLINE": "AcDbSpline", "MTEXT": "AcDbMText", "HATCH": "AcDbHatch", "LEADER": "AcDbLeader",
    "MLINE": "AcDbMline", "MESH": "AcDbSubDMesh", "MULTILEADER": "AcDbMLeader", "MLEADER": "AcDbMLeader",
    "PDFUNDERLAY": "AcDbUnderlayReference", "DGNUNDERLAY": "AcDbUnderlayReference", "DWFUNDERLAY": "AcDbUnderlayReference",
}
HEAD_CODES = {"5", "330", "360", "102"}
SHARED_CODES = {"8", "6", "62", "48", "60", "67", "284", "347", "348", "370", "390", "410", "420", "430", "440"}


def with_markers(path: str, words: DxfText) -> tuple:
    """Entities of R2000 and later name the class each run of values belongs to; some writers leave that out. The same
    text with the names put in, and how many entities needed them."""
    text = words.text
    if text is None:
        if is_binary(path):
            return words, 0
        with open(path, "rb") as fh:
            text = _loose(fh.read(), "utf-8")
    lines = text.splitlines()
    out, fixed, i = [], 0, 0
    pairs = len(lines) // 2
    while i < pairs:
        code, value = lines[2 * i].strip(), lines[2 * i + 1].strip()
        i += 1
        out += [lines[2 * i - 2], lines[2 * i - 1]]
        if code != "0" or value not in MARKERS:
            continue
        end = i
        while end < pairs and lines[2 * end].strip() != "0":
            end += 1
        rows = [(lines[2 * k].strip(), lines[2 * k + 1]) for k in range(i, end)]
        i = end
        if any(c == "100" for c, _v in rows):
            out += [x for row in rows for x in row]
            continue
        fixed += 1
        head, shared, own, group = [], [], [], False
        for c, v in rows:
            if c == "102" or group:
                head += [c, v]
                group = v.strip().startswith("{") if c == "102" else group
            elif c in HEAD_CODES:
                head += [c, v]
            else:
                (shared if c in SHARED_CODES else own).extend((c, v))
        out += head + ["100", "AcDbEntity"] + shared + ["100", MARKERS[value]] + own
    return DxfText("\n".join(out) + "\n", words.encoding or "utf-8", words.note), fixed
