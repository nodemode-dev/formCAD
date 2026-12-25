import hashlib
import os
from datetime import datetime, timezone

_CACHE: dict = {}


def stamp(path: str) -> list | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return [st.st_mtime_ns, st.st_size]


def digest(path: str) -> str:
    """The hash of the file, or nothing when it cannot be read or changes while it is read."""
    before = stamp(path)
    if before is None:
        return ""
    known = _CACHE.get(path)
    if known and known[0] == before:
        return known[1]
    h = hashlib.blake2b(digest_size=20)
    try:
        with open(path, "rb") as fh:
            while part := fh.read(1 << 20):
                h.update(part)
    except OSError:
        return ""
    if stamp(path) != before:
        return ""
    if len(_CACHE) > 200:
        _CACHE.clear()
    _CACHE[path] = (before, h.hexdigest())
    return h.hexdigest()


def seen(path: str, before: list | None = None) -> dict:
    """What the file is now. `before` is its stamp from before it was read: a file that changed in between is not the one that was read."""
    now = stamp(path)
    if before is not None and before != now:
        return {"path": path, "stamp": before, "hash": ""}
    return {"path": path, "stamp": now, "hash": digest(path) if now else ""}


def same(record: dict | None, path: str) -> str:
    """"same", "changed" or "gone". A file only touched, with the same content, is the same."""
    if not record or not record.get("stamp") or record.get("path") != path:
        return "same"
    now = stamp(path)
    if now is None:
        return "gone"
    if now == record["stamp"]:
        return "same"
    if record.get("hash") and digest(path) == record["hash"]:
        return "same"
    return "changed"


def _owner(path: str) -> str:
    try:
        import pwd

        uid = os.stat(path).st_uid
        return "" if uid == os.getuid() else pwd.getpwuid(uid).pw_name
    except (ImportError, KeyError, OSError, AttributeError):
        return ""


def look(doc, path: str = "") -> dict:
    """What happened to the drawing's own file since it was opened or last saved here."""
    dest = os.path.realpath(os.path.expanduser(path or doc.path)) if path or doc.path else ""
    own = bool(dest) and bool(doc.path) and dest == os.path.realpath(doc.path)
    state = same(getattr(doc, "disk", None), dest) if own else "same"
    now = stamp(dest) if state == "changed" else None
    when = datetime.fromtimestamp(now[0] / 1e9, timezone.utc).isoformat(timespec="seconds") if now else ""
    agreed = state != "same" and getattr(doc, "disk_agreed", None) == [dest, stamp(dest)]
    return {"state": state, "path": dest, "name": os.path.basename(dest), "modified": when, "by": _owner(dest) if now else "", "agreed": agreed}


def refusal(doc, path: str) -> str:
    found = look(doc, path)
    if found["state"] == "same" or found["agreed"]:
        return ""
    if found["state"] == "gone":
        return "%s is no longer in its folder: it was moved, renamed or deleted since it was opened here. Nothing was written. Save under another name, or confirm in the window to write it there again." % found["name"]
    by = " by %s" % found["by"] if found["by"] else ""
    return "%s was changed%s outside this window since it was opened here (%s). Nothing was written. Save under another name, or confirm in the window to replace it." % (found["name"], by, datetime.fromisoformat(found["modified"]).astimezone().strftime("%Y-%m-%d %H:%M"))


def agree(doc, path: str = "") -> dict:
    """The person chose to replace what is there now; a later change asks again."""
    found = look(doc, path)
    doc.disk_agreed = [found["path"], stamp(found["path"])]
    return look(doc, path)


def note(doc, before: list | None = None) -> None:
    doc.disk = seen(os.path.realpath(doc.path), before) if doc.path else None
    doc.disk_agreed = None
