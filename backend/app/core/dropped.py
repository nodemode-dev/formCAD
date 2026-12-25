import os
import re
import shutil
import time

from app.core import config

MAX_FILE = 1 << 30
KEEP_DAYS = 30
GROUP = re.compile(r"[a-z0-9]{8,40}")
DEVICES = re.compile(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\.|$)")


def folder() -> str:
    return os.path.join(os.path.realpath(config.data_dir()), "dropped")


def inside(path: str) -> bool:
    return os.path.realpath(path).startswith(folder() + os.sep)


def safe(name: str) -> str:
    name = re.sub(r'[\x00-\x1f\x7f<>:"|?*]', "_", name.replace("\\", "/").rsplit("/", 1)[-1]).strip(" .")
    stem, ext = os.path.splitext(name)
    name = stem[:120] + ext[:20]
    return "_" + name if DEVICES.match(name) else name


def place(group: str, name: str) -> str:
    """Where a file dropped on the window is kept. Files of one drop share a folder, so an assembly finds its parts."""
    name = safe(name)
    if not GROUP.fullmatch(group) or not name:
        raise ValueError("The file has no usable name.")
    home = os.path.join(folder(), group)
    if not os.path.isdir(home):
        _sweep()
        os.makedirs(home, mode=0o700, exist_ok=True)
    return os.path.join(home, name)


def _sweep() -> None:
    old = time.time() - KEEP_DAYS * 86400
    try:
        for e in os.scandir(folder()):
            if e.is_dir(follow_symlinks=False) and e.stat(follow_symlinks=False).st_mtime < old and not any(n.lower().endswith((".ifc", ".ifczip", ".ifcxml", ".pdf")) for n in os.listdir(e.path)):
                shutil.rmtree(e.path, ignore_errors=True)
    except OSError:
        return
