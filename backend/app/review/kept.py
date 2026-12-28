"""Files that belong to a review (voice notes, pictures, attached files) are kept inside the project file, so they are there after closing, moving or Save As."""

import datetime
import os
import re

from app.core import reach

DIR = "review/"
MOST = 20 * 1024 * 1024
TOTAL = 200 * 1024 * 1024
NAME = re.compile(r"review/[0-9a-f]{24}\.[a-z0-9]{1,8}\Z")
FIELDS = ("image", "file")


def put(d, data: bytes, ext: str) -> str:
    from app.solid import blobs

    ext = re.sub(r"[^a-z0-9]", "", ext.lower())[:8] or "bin"
    name = "%s%s.%s" % (DIR, blobs.digest(data), ext)
    d.blobs.setdefault(name, data)
    return name


def in_use(header) -> set:
    """The names that the review of a project still needs; the rest is left out when it is saved."""
    R = header.get("REVIEW") if hasattr(header, "get") else None
    if not isinstance(R, dict):
        return set()
    return {str(x["kept"]) for key in ("voice", "marks", "request_files") for x in R.get(key) or [] if isinstance(x, dict) and x.get("kept")}


def _room(d) -> int:
    return TOTAL - sum(len(v) for k, v in d.blobs.items() if k.startswith(DIR))


def stow(R: dict, d) -> None:
    """Takes into the project what is only named by a path. A file that is too large, or not for this caller, stays a link."""
    room = None
    for m in R["marks"]:
        path = next((m[k] for k in FIELDS if m.get(k)), "")
        if not path or m.get("kept") or m.get("linked"):
            continue
        room = _room(d) if room is None else room
        try:
            size = os.path.getsize(path)
            if size > min(MOST, room) or reach.linked(path, reach.HOST.get()):
                m["linked"] = True
                continue
            with open(path, "rb") as fh:
                m["kept"] = put(d, fh.read(), os.path.splitext(path)[1])
            room -= size
        except OSError:
            continue
    for v in R["voice"]:
        if not v.get("kept") and not v.get("lost"):
            data = old_voice(v)
            if data is None:
                v["lost"] = True
            else:
                v["kept"] = put(d, data, os.path.splitext(v["file"])[1])


def old_voice(v: dict) -> bytes | None:
    """A voice note of version 0.85 and earlier lies in a folder of the session that recorded it: it is known by its name and its time."""
    from app.core import config

    top = os.path.join(str(config.data_dir()), "voice")
    name = os.path.basename(str(v.get("file") or ""))
    try:
        when = datetime.datetime.fromisoformat(v["when"]).timestamp()
        found = [p for p in (os.path.join(top, s, name) for s in os.listdir(top)) if os.path.isfile(p) and abs(os.path.getmtime(p) - when) < 10.0]
        if len(found) != 1:
            return None
        with open(found[0], "rb") as fh:
            return fh.read(MOST + 1)
    except (OSError, KeyError, ValueError, TypeError):
        return None


def path_of(d, m: dict) -> str:
    """Where the file of a markup can be read: the copy in the project, laid out on disk under its own name, or the file it was made from."""
    name = str(m.get("kept") or "")
    data = d.blobs.get(name) if NAME.match(name) else None
    path = next((m[k] for k in FIELDS if m.get(k)), "")
    if data is None:
        return path
    from app.core import config

    folder = os.path.join(str(config.data_dir()), "review")
    out = os.path.join(folder, os.path.basename(name))
    try:
        if os.path.getsize(out) == len(data):
            return out
    except OSError:
        pass
    os.makedirs(folder, exist_ok=True)
    tmp = "%s.%s.part" % (out, os.urandom(4).hex())
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, out)
    return out


def lay_out(R: dict, d) -> None:
    """For work on a copy of the review: the markups name files that are there."""
    for m in R["marks"]:
        if m.get("kept"):
            key = next((k for k in FIELDS if m.get(k)), None)
            if key:
                m[key] = path_of(d, m)
