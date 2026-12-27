import contextlib
import contextvars
import os
import threading
import time

from app.core import guard, reach
from app.sheetset import store

FORCED = contextvars.ContextVar("sheetset", default=None)
SPACE = contextvars.ContextVar("sheetspace", default="")
LOOK_AGAIN = 2.0
UP = 3
SHEET_KEYS = ("number", "title", "group", "index", "count", "layout")
OWN_KEYS = ("scale", "paper")
_found: dict = {}
_lock = threading.Lock()


@contextlib.contextmanager
def using(st):
    tok = FORCED.set(st)
    try:
        yield
    finally:
        FORCED.reset(tok)


@contextlib.contextmanager
def at(space: str):
    tok = SPACE.set(space)
    try:
        yield
    finally:
        SPACE.reset(tok)


def holds(st, full: str) -> bool:
    return any(store.file_of(st, s) == full for s in st["sheets"])


def _search(full: str):
    paths = []
    folder = os.path.dirname(full)
    for _ in range(UP):
        try:
            with os.scandir(folder) as it:
                paths.extend(sorted(e.path for e in it if e.name.lower().endswith(store.EXT)))
        except OSError:
            break
        up = os.path.dirname(folder)
        if up == folder:
            break
        folder = up
    for p in paths + [p for p in store.recent() if p not in paths]:
        if reach.linked(p, full):
            continue
        try:
            st = store.load(p, True)
        except store.SheetSetError:
            continue
        if holds(st, full):
            return p
    return ""


def set_for(doc):
    st = FORCED.get()
    if st is not None:
        return st
    if not getattr(doc, "path", ""):
        return None
    full = os.path.realpath(doc.path)
    now = time.monotonic()
    key = (full, bool(guard.CALLER.get()))
    with _lock:
        hit = _found.get(key)
    if hit is None or now - hit[0] > LOOK_AGAIN:
        hit = (now, _search(full))
        with _lock:
            _found[key] = hit
    if not hit[1]:
        return None
    try:
        return store.load(hit[1], True)
    except store.SheetSetError:
        return None


def forget() -> None:
    with _lock:
        _found.clear()


def stamp(doc) -> str:
    if not getattr(doc, "sheet_fields", False):
        return ""
    from app.doc import layouts
    from app.doc.kinds import scalefollow

    d, st = doc.drawing, set_for(doc)
    own = [(n, layouts.page_setup(d, n).get("paper"), scalefollow.main_scale(d, "layout:" + n)) for n in layouts.names(d)]
    return "%s %s" % ("%s %d" % (st["id"], st["rev"]) if st else "", own)


def sheet_here(st, doc):
    space = SPACE.get()
    if not space.startswith("layout:") or not getattr(doc, "path", ""):
        return None
    name = space.split(":", 1)[1].casefold()
    full = os.path.realpath(doc.path)
    return next((s for s in st["sheets"] if s["layout"].casefold() == name and store.file_of(st, s) == full), None)


def group_name(st, sheet) -> str:
    return next((g["name"] for g in st["groups"] if g["id"] == sheet["group"]), "")


def own_value(doc, key: str):
    """What a layout knows of itself, also when its drawing is in no sheet set."""
    from app.doc import layouts
    from app.doc.kinds import scalefollow

    space = SPACE.get()
    if not space.startswith("layout:"):
        return None
    d, here = doc.drawing, space.split(":", 1)[1]
    names = layouts.names(d)
    at = next((i for i, n in enumerate(names) if n.casefold() == here.casefold()), None)
    if at is None:
        return None
    if key == "scale":
        return scalefollow.main_scale(d, space) or None
    if key == "paper":
        return str(layouts.page_setup(d, here).get("paper", "")).split(" (")[0] or None
    return {"layout": names[at], "title": names[at], "number": str(at + 1), "index": str(at + 1), "count": str(len(names))}.get(key)


def value(doc, name: str, arg: str):
    doc.sheet_fields = True
    st = set_for(doc)
    key = (arg or ("number" if name == "sheet" else "name")).strip()
    low = key.casefold()
    if name == "sheet" and (low in OWN_KEYS or st is None or sheet_here(st, doc) is None):
        return own_value(doc, low)
    if st is None:
        return None
    if name == "set":
        if low in ("name", "description"):
            return st[low] or None
        if low == "count":
            return str(len(st["sheets"]))
        return next((v for k, v in st["props"].items() if k.casefold() == low), None) or None
    s = sheet_here(st, doc)
    if s is None:
        return None
    if low == "index":
        return str(st["sheets"].index(s) + 1)
    if low == "count":
        return str(len(st["sheets"]))
    if low == "group":
        return group_name(st, s) or None
    if low in SHEET_KEYS:
        return s[low] or None
    own = next((v for k, v in s["props"].items() if k.casefold() == low), None)
    return own or next((v for k, v in st["props"].items() if k.casefold() == low), None) or None
