"""The file of a set as the review shows it: with other layers on or off and the form filled. The copies lie in the data folder and are made again when they are missing."""

import hashlib
import json
import os

from app.core import pdfwork
from app.review import pages as P
from app.review import store as S

KEEP = 12


def wants(R: dict, sid: str, layers: bool = True) -> tuple:
    st = S.get_set(R, sid)
    if st["kind"] != "pdf":
        return {}, {}
    return dict(st.get("form") or {}), dict(st.get("layers") or {}) if layers else {}


def copy(path: str, form: dict, layers: dict) -> str:
    """The path itself when nothing is changed, or that of a changed copy. Runs outside the lock of the drawing."""
    if not form and not layers:
        return path
    from app.core import config

    word = pdfwork.source(path)[1]
    try:
        at = os.stat(path)
    except OSError:
        raise P.PageError("The file was not found.")
    key = hashlib.sha1(json.dumps([os.path.realpath(path), at.st_mtime_ns, at.st_size, form, layers], sort_keys=True).encode()).hexdigest()[:24]
    folder = os.path.join(str(config.data_dir()), "review-view")
    out = os.path.join(folder, key + ".pdf")
    pdfwork.unlock(out, word)
    if os.path.isfile(out):
        return out
    os.makedirs(folder, mode=0o700, exist_ok=True)
    P.apart("app.review.pdfform:view", path, out, form, layers, limit=pdfwork.LONG, doing="Preparing the sheets", heavy=True)
    old = sorted((os.path.getmtime(p), p) for p in (os.path.join(folder, f) for f in os.listdir(folder) if f.endswith(".pdf")) if os.path.isfile(p) and p != out)
    for _t, p in old[:-KEEP]:
        try:
            os.unlink(p)
        except OSError:
            pass
    return out


def on_screen(R: dict, sid: str) -> str:
    return copy(S.file_of(R, sid), *wants(R, sid))


def to_write(R: dict, sid: str) -> str:
    """What a new file is made from: the form goes along, the choice of layers is only for looking."""
    return copy(S.file_of(R, sid), *wants(R, sid, False))
