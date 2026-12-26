"""Keeps what was worked out about a steel frame while one task reads it, so that a list of a thousand joints does not look at all of them for every joint."""
import functools
import threading

_now = threading.local()


def of(h: dict) -> dict | None:
    """The notes of the running task on this model, or nothing outside such a task."""
    return getattr(_now, "by", {}).get(id(h))


def shared() -> dict | None:
    """Notes that do not depend on the model, for the length of the outermost task."""
    return getattr(_now, "all", None) if getattr(_now, "by", None) else None


def steady(fn):
    """For functions that take the model first and leave its members and connections as they are."""
    @functools.wraps(fn)
    def run(h, *args, **kw):
        by = getattr(_now, "by", None)
        if by is None:
            by = _now.by = {}
        if id(h) in by:
            return fn(h, *args, **kw)
        if not by:
            _now.all = {}
        by[id(h)] = {}
        try:
            return fn(h, *args, **kw)
        finally:
            by.pop(id(h), None)
    return run


def kept(h: dict, name: str, make):
    notes = of(h)
    if notes is None:
        return make()
    if name not in notes:
        notes[name] = make()
    return notes[name]
