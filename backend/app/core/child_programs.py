"""The environment that programs started by the packaged engine get.

PyInstaller's starter puts the engine's own folder on the library path, and an AppImage's starter adds its folders to many
variables. Both are read when a process starts, so the engine no longer needs them once it runs, but every program it
starts would load the engine's libraries instead of the system's. restore() cleans os.environ once, at engine start."""

from __future__ import annotations

import os
import re
import sys

LIBRARY_VARS = ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH", "DYLD_FALLBACK_LIBRARY_PATH")
KEPT = ("APPDIR", "APPIMAGE", "ARGV0", "OWD", "PWD", "OLDPWD", "_")


def _inside(entry: str, folder: str) -> bool:
    if not folder or not os.path.isabs(entry):
        return False
    for path, root in ((os.path.normpath(entry), os.path.normpath(folder)), (os.path.realpath(entry), os.path.realpath(folder))):
        if path == root or path.startswith(root.rstrip(os.sep) + os.sep):
            return True
    return False


def cleaned(env: dict, engine: str) -> dict:
    """env without what the packaging added. engine is the folder that holds the engine's own libraries."""
    appdir = env.get("APPDIR", "")
    if not _inside(engine, appdir) or os.path.realpath(appdir) == os.sep:
        appdir = ""
    out = {}
    for name, value in env.items():
        # With these left in, the engine started again takes its library path as already set and does not set it.
        if name.startswith("_PYI_"):
            continue
        library = name in LIBRARY_VARS or name.endswith("_ORIG") and name[:-5] in LIBRARY_VARS
        if not library and (not appdir or name in KEPT or name.startswith("FORMCAD_")):
            out[name] = value
            continue
        if name in LIBRARY_VARS:
            value = env.get(name + "_ORIG", value)
        parts = re.split("[: ]" if name == "LD_PRELOAD" else ":", value)
        left = [p for p in parts if not (library if _inside(p, engine) else _inside(p, appdir))]
        if len(left) != len(parts):
            value = ":".join(p for p in left if p)
            if not value:
                continue
        out[name] = value
    return out


def _windows_library_folder(engine: str) -> None:
    """Programs inherit the folder PyInstaller names with SetDllDirectory. The engine keeps it as a folder of its own."""
    import ctypes

    os.add_dll_directory(engine)
    ctypes.windll.kernel32.SetDllDirectoryW("")


def restore() -> None:
    engine = getattr(sys, "_MEIPASS", "")
    if not getattr(sys, "frozen", False) or not engine:
        return
    if os.name == "nt":
        for name in [n for n in os.environ if n.startswith("_PYI_")]:
            del os.environ[name]
        _windows_library_folder(engine)
        return
    wanted = cleaned(dict(os.environ), engine)
    for name in list(os.environ):
        if name not in wanted:
            del os.environ[name]
        elif os.environ[name] != wanted[name]:
            os.environ[name] = wanted[name]
