import os
import sys
import threading
import time
from collections import OrderedDict

MOST = 2000
WRITING = os.O_WRONLY | os.O_RDWR | os.O_CREAT
_seen: OrderedDict = OrderedDict()
_lock = threading.RLock()
_on = False


def _hook(event: str, args: tuple) -> None:
    if event == "open":
        name, mode, flags = args
        if not (set(mode) & set("wax+") if isinstance(mode, str) else (flags or 0) & WRITING):
            return
    elif event in ("os.rename", "shutil.move", "shutil.copyfile"):
        name = args[1]
    else:
        return
    if isinstance(name, (str, os.PathLike)):
        try:
            _keep(os.path.abspath(name))
        except (OSError, TypeError, ValueError):
            return


def _keep(path: str) -> None:
    with _lock:
        _seen.pop(path, None)
        _seen[path] = time.time()
        while len(_seen) > MOST:
            _seen.popitem(last=False)


def watch() -> None:
    """From the first lesson on, the names of the files this engine writes are remembered, whatever wrote them."""
    global _on
    with _lock:
        if _on:
            return
        _on = True
    sys.addaudithook(_hook)


def since(at: float) -> list:
    with _lock:
        return [p for p, when in _seen.items() if when >= at]
