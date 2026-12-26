"""Settings that routines and scripts read or set although FormCAD has no function behind them, and values worked out on demand."""

import locale
import math
import re
import time
from datetime import datetime

from app.cmd import ucs

KEPT = {
    "ATTDIA": 0, "BLIPMODE": 0, "CMDDIA": 1, "DELOBJ": 1, "DRAGMODE": 2, "EXPERT": 0, "MENUECHO": 0, "MODEMACRO": "", "NOMUTT": 0, "PEDITACCEPT": 0, "PLINETYPE": 2,
    "PROXYNOTICE": 1, "PROXYSHOW": 1, "QTEXTMODE": 0, "RASTERPREVIEW": 1, "REGENMODE": 1, "SDI": 0, "STARTUP": 0, "TOOLTIPS": 1, "TREEDEPTH": 3020, "UCSFOLLOW": 0,
    "VISRETAIN": 1, "XREFCTL": 0, "MAXSORT": 1000, "FRAMESELECTION": 1, "TEXTQLTY": 50, "SPLFRAME": 0, "SURFTAB1": 6, "SURFTAB2": 6, "ISOLINES": 4, "ERRNO": 0,
}
USER = re.compile(r"^USER([IRS])([1-5])$")
WORKED = ("CDATE", "DATE", "TDUPDATE", "TDCREATE", "TDINDWG", "MILLISECS", "SCREENSIZE", "LASTANGLE", "UCSORG", "UCSXDIR", "UCSYDIR", "WORLDUCS", "VIEWDIR", "VIEWTWIST", "WORLDVIEW", "LOCALE", "PRODUCT", "PROGRAM", "HANDLES", "LOGINNAME", "TARGET")


def known(name: str) -> bool:
    n = name.strip().upper()
    return n in KEPT or n in WORKED or USER.match(n) is not None


def _julian(t: datetime) -> float:
    day = t.toordinal() + 1721425
    return day + (t.hour * 3600 + t.minute * 60 + t.second + t.microsecond / 1e6) / 86400.0


def _when(text) -> datetime:
    try:
        t = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
        return t.astimezone().replace(tzinfo=None) if t.tzinfo else t
    except ValueError:
        return datetime.now()


def get(doc, name: str):
    n = name.strip().upper()
    m = USER.match(n)
    if m:
        return doc.drawing.header.get(n, {"I": 0, "R": 0.0, "S": ""}[m.group(1)])
    if n in KEPT:
        return doc.get_runner().memory.get("morevars", {}).get(n, KEPT[n])
    now = datetime.now()
    if n == "DATE":
        return _julian(now)
    if n == "CDATE":
        return float(now.strftime("%Y%m%d.%H%M%S"))
    if n == "TDCREATE":
        return _julian(_when(getattr(doc, "created", "")))
    if n == "TDUPDATE":
        return _julian(_when(getattr(doc, "modified", "")))
    if n == "TDINDWG":
        return max(0.0, _julian(now) - _julian(_when(getattr(doc, "created", ""))))
    if n == "MILLISECS":
        return int(time.monotonic() * 1000) & 0x7FFFFFFF
    if n == "SCREENSIZE":
        return [round(900.0 * getattr(doc, "aspect", 1.6)), 900.0]
    if n == "LASTANGLE":
        last = max((e for e in doc.drawing.entities(doc.current_space) if e.kind in ("line", "arc")), key=lambda e: e.handle, default=None)
        if last is None:
            return 0.0
        if last.kind == "arc":
            return (last.end_angle + math.pi / 2.0) % math.tau
        return math.atan2(last.end[1] - last.start[1], last.end[0] - last.start[0]) % math.tau
    p = ucs.current(doc)
    if n == "UCSORG":
        return [p.x, p.y, p.z]
    if n in ("UCSXDIR", "UCSYDIR"):
        return p.axes()[0 if n == "UCSXDIR" else 1]
    if n == "WORLDUCS":
        return 1 if p.world else 0
    if n == "VIEWDIR":
        return [0.0, 0.0, 1.0]
    if n == "LOCALE":
        return (locale.getlocale()[0] or "en")[:2]
    if n in ("PRODUCT", "PROGRAM"):
        return "FormCAD"
    if n == "LOGINNAME":
        return ""
    if n == "TARGET":
        return [0.0, 0.0, 0.0]
    return {"HANDLES": 1, "WORLDVIEW": 1}.get(n, 0)


def put(doc, name: str, value):
    n = name.strip().upper()
    if n in WORKED:
        raise ValueError("%s is read-only" % n)
    m = USER.match(n)
    try:
        if m:
            v = {"I": lambda x: int(float(x)), "R": float, "S": str}[m.group(1)](value)
            if doc.in_tx():
                doc.drawing.set_header(n, v)
            else:
                with doc.transaction("SETVAR"):
                    doc.drawing.set_header(n, v)
            return v
        old = KEPT[n]
        v = str(value) if isinstance(old, str) else int(float(value))
    except (TypeError, ValueError):
        raise ValueError("invalid value for %s" % n)
    doc.get_runner().memory.setdefault("morevars", {})[n] = v
    return v

