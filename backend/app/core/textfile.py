import codecs
import ctypes
import locale
import os
import re

CHUNK = 1 << 20
DECLARED = re.compile(rb"""^\s*<\?xml[^>]*?encoding\s*=\s*["']([A-Za-z][\w.\-]*)["']""")
BY_PLACE = {"zh_tw": 950, "zh_hk": 950, "zh_mo": 950, "zh_hant": 950, "zh": 936, "ja": 932, "ko": 949, "th": 874,
            "ru": 1251, "uk": 1251, "sr": 1250, "pl": 1250, "cs": 1250, "hu": 1250, "el": 1253, "tr": 1254, "ar": 1256, "vi": 1258}
WIDER = {936: "gb18030"}


def _codec(name: str) -> str:
    try:
        return codecs.lookup(name).name
    except LookupError:
        return ""


def _page() -> int:
    if os.name == "nt":
        return int(ctypes.windll.kernel32.GetACP())
    here = (locale.getlocale()[0] or os.environ.get("LANG") or "").split(".")[0].replace("-", "_").lower()
    return BY_PLACE.get(here) or BY_PLACE.get(here.split("_")[0]) or 1252


def _tries(head: bytes) -> list:
    if head[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return ["utf-16"]
    named = DECLARED.match(head)
    page = _page()
    names = [_codec(named[1].decode("ascii")) if named else "", "utf-8-sig", _codec(WIDER.get(page, "cp%d" % page)), "cp1252"]
    return list(dict.fromkeys("utf-8-sig" if n == "utf-8" else n for n in names if n))


def _fits(path: str, name: str) -> bool:
    reader = codecs.getincrementaldecoder(name)()
    try:
        with open(path, "rb") as fh:
            while part := fh.read(CHUNK):
                reader.decode(part)
        reader.decode(b"", True)
    except UnicodeError:
        return False
    return True


def encoding_of(path: str) -> str:
    """The encoding of a text file somebody made: UTF-8 when it is that, else the code page of this computer, else Western."""
    with open(path, "rb") as fh:
        names = _tries(fh.read(512))
    return next((n for n in names if _fits(path, n)), "latin-1")


def decode(raw: bytes) -> str:
    """The same for bytes that are read already."""
    for name in _tries(raw[:512]):
        try:
            return raw.decode(name)
        except UnicodeError:
            continue
    return raw.decode("latin-1")
