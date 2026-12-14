import os
import re
from datetime import datetime

PATTERN = re.compile(r"%\{([a-z_]+)(?::([^}]*))?\}")
MISSING = "####"
NAMES = ("filename", "path", "date", "author", "title", "prop", "var", "area", "length", "count", "layer")


def _measure(doc, handle: str):
    from app.doc import measure

    key = handle.strip()
    ent = doc.drawing.ents.get(int(key)) if key.isdigit() else None
    if ent is None:
        try:
            ent = doc.drawing.ents.get(int(key, 16))
        except ValueError:
            ent = None
    if ent is None:
        return None
    try:
        out = measure.entity_measure(ent)
    except Exception:
        return None
    return out if isinstance(out, tuple) else None


def value(doc, name: str, arg: str) -> str:
    if name == "filename":
        return os.path.basename(doc.path) if doc.path else (doc.name or "")
    if name == "path":
        return doc.path or ""
    if name == "date":
        return datetime.now().strftime(arg or "%Y-%m-%d")
    if name in ("author", "title", "prop"):
        from app.drawann import titleblock

        props = titleblock.props(doc.drawing)
        key = arg if name == "prop" else {"author": "drawn"}.get(name, name)
        v = props.get(key)
        return MISSING if v in (None, "") else str(v)
    if name == "var":
        v = doc.drawing.header.get(arg.upper()) if arg else None
        return MISSING if v is None else str(v)
    if name in ("area", "length"):
        m = _measure(doc, arg or "")
        if m is None:
            return MISSING
        v = m[0] if name == "area" else m[1]
        return MISSING if v is None else "%.2f" % v
    if name == "count":
        if not arg:
            return MISSING
        return str(sum(1 for e in doc.drawing.ents.values() if e.kind == "insert" and getattr(e, "name", "") == arg))
    if name == "layer":
        return str(sum(1 for e in doc.drawing.ents.values() if getattr(e, "layer", "") == arg))
    return MISSING


def expand(text: str, doc) -> str:
    if not text or "%{" not in text or doc is None:
        return text
    return PATTERN.sub(lambda m: value(doc, m.group(1), m.group(2) or ""), text)


def used(text: str) -> list:
    return [m.group(1) for m in PATTERN.finditer(text or "")]
