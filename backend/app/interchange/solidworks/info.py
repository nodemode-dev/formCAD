"""What a SolidWorks file says about itself: configurations, properties, units, material."""

import re

from app.interchange import compound, safexml
from app.interchange.errors import InterchangeError

UNITS = {0: "mm", 1: "cm", 2: "m", 3: "in", 4: "ft", 5: "ft"}
FEATURES, WORDS, TREE = "swXmlContents/Features", "swXmlContents/KeyWords", "swXmlContents/COMPINSTANCETREE"
OWN = re.compile(r"^SW[-_]", re.I)


def xml(box, name):
    try:
        return safexml.parse(box.read(name))
    except InterchangeError:
        return None


def configurations(box):
    """Name, number and whether it is the current one, for each configuration; the ones with a stored solid are marked."""
    stored = {int(m.group(1)) for m in (re.fullmatch(r"Contents/Config-(\d+)-Partition", n) for n in box.names()) if m}
    rows, seen = [], set()
    for src in (FEATURES, TREE):
        for e in safexml.each(xml(box, src), "swConfiguration"):
            try:
                num = int(e.get("swID", ""))
            except ValueError:
                continue
            if num not in seen:
                seen.add(num)
                rows.append({"id": num, "name": e.get("swName") or str(num), "current": e.get("swMostRecentConfiguration") == "YES", "stored": num in stored})
    if not rows:
        for e in safexml.each(xml(box, WORDS), "Configuration"):
            if (e.get("id") or "").isdigit():
                num = int(e.get("id"))
                rows.append({"id": num, "name": e.get("Name") or str(num), "current": bool(e.get("Material")), "stored": num in stored})
    have = {r["id"] for r in rows}
    rows += [{"id": n, "name": "Configuration %d" % n, "current": False, "stored": True} for n in sorted(stored - have)]
    return rows


def sheets_of_properties(box, name):
    """Property rows of one stream: the newer XML form or the older OLE property set."""
    out = {}
    root = xml(box, "docProps/%s.xml" % name)
    if root is not None:
        for e in safexml.each(root, "property"):
            key, pid = e.get("name") or "", e.get("pid") or "0"
            if key and pid.isdigit() and int(pid) < 0x1000000 and len(e):
                out[key] = (e[0].text or "").strip()
        return out
    for raw in (name, "\x05" + name):
        if box.has(raw):
            for row in compound.properties(box.read(raw, 16 * 1024 * 1024)):
                for k, v in row.items():
                    if isinstance(k, str) and k and not isinstance(v, tuple):
                        out[k] = str(v)
    return out


def properties(box, config=None):
    """The user's own properties: those of the file, then those of the configuration over them."""
    out = {}
    for name in ("custom", "DocumentSummaryInformation") + (("Config-%d-Properties" % config,) if config is not None else ()):
        for k, v in sheets_of_properties(box, name).items():
            if not OWN.match(k) and v and k not in ("_PID_HLINKS", "_PID_GUID"):
                out[k] = v
    core = xml(box, "docProps/core.xml")
    if core is not None:
        for e in core:
            k = safexml.tag(e)
            if k in ("title", "subject", "creator", "keywords", "description") and (e.text or "").strip():
                out.setdefault({"creator": "author"}.get(k, k), e.text.strip())
    elif box.has("\x05SummaryInformation"):
        for row in compound.properties(box.read("\x05SummaryInformation", 16 * 1024 * 1024)):
            for pid, k in ((2, "title"), (3, "subject"), (4, "author"), (5, "keywords"), (6, "description")):
                if str(row.get(pid) or "").strip():
                    out.setdefault(k, str(row[pid]).strip())
    return out


def material(box, config):
    first = ""
    for e in safexml.each(xml(box, WORDS), "Configuration"):
        m = e.get("Material") or ""
        if m and "not specified" not in m.lower():
            if (e.get("id") or "") == str(config):
                return m
            first = first or m
    return first


def unit(box):
    v = sheets_of_properties(box, "ISolidWorksInformation").get("SW_UnitsLinear")
    try:
        return UNITS.get(int(v), "mm")
    except (TypeError, ValueError):
        return "mm"


def features(box):
    """The names and kinds in the feature list, which is all of the history that can be read without guessing."""
    out = []
    for e in xml(box, WORDS) if xml(box, WORDS) is not None else ():
        kind = safexml.tag(e)
        if kind in ("Feature", "Sketch"):
            out.append((e.get("Name") or "", e.get("Type") or kind))
    return out
