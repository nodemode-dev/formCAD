import re
import xml.etree.ElementTree as ET

from app.interchange.errors import InterchangeError

MAX_XML = 256 * 1024 * 1024
HEAD = re.compile(rb"<\?xml|<[A-Za-z]")


def parse(data):
    """An XML tree from bytes, or None for an empty text. Declared entities are refused: they can blow a small file up."""
    if not data or not data.strip(b"\0 \r\n\t"):
        return None
    if len(data) > MAX_XML:
        raise InterchangeError("An XML part of the file is larger than allowed.", "toobig")
    m = HEAD.search(data[:64])
    if m and not data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        data = data[m.start():]
    if b"<!ENTITY" in data or b"<!DOCTYPE" in data[:4096] or b"<\0!\0E\0" in data:
        raise InterchangeError("An XML part of the file declares entities, which FormCAD does not read.", "refused")
    try:
        return ET.fromstring(data)
    except (ET.ParseError, ValueError, LookupError):
        raise InterchangeError("An XML part of the file is damaged.", "damaged")


def tag(e):
    return e.tag.rsplit("}", 1)[-1]


def each(root, name):
    return (e for e in root.iter() if tag(e) == name) if root is not None else iter(())
