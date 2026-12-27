"""Giving a build plate to the slicer the person uses: the program they chose, or the one the system opens 3MF files with."""

import configparser
import json
import os
import shlex
import shutil
import subprocess
import sys

from app.additive.jobs import AdditiveError
from app.core import config

TYPES = ("model/3mf", "application/vnd.ms-3mfdocument", "application/vnd.ms-package.3dmanufacturing-3dmodel+xml")
WAIT = 0.7


def folder() -> str:
    path = os.path.join(str(config.data_dir()), "print")
    os.makedirs(path, exist_ok=True)
    return path


def _settings() -> str:
    return os.path.join(folder(), "slicer.json")


def chosen() -> str:
    try:
        with open(_settings(), "r", encoding="utf-8") as fh:
            got = json.load(fh)
        return str(got.get("program") or "") if isinstance(got, dict) else ""
    except (OSError, ValueError):
        return ""


def choose(program: str) -> dict:
    path = os.path.expanduser(str(program or "").strip())
    if path:
        if not os.path.isabs(path):
            path = shutil.which(path) or path
        bundle = sys.platform == "darwin" and path.endswith(".app") and os.path.isdir(path)
        if not bundle and not (os.path.isfile(path) and os.access(path, os.X_OK)):
            raise AdditiveError("%s is not a program that can be started." % (os.path.basename(path) or "That"))
        path = os.path.abspath(path)
    tmp = _settings() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"program": path}, fh)
    os.replace(tmp, _settings())
    return view()


def _places() -> list:
    home = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    rest = (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
    more = [os.path.join(home, "flatpak/exports/share"), "/var/lib/flatpak/exports/share", "/var/lib/snapd/desktop"]
    out = []
    for p in [home, *rest, *more]:
        full = os.path.join(p, "applications")
        if p and full not in out:
            out.append(full)
    return out


def _entry(path: str) -> dict | None:
    got = configparser.ConfigParser(interpolation=None, strict=False, delimiters=("=",), comment_prefixes=("#",))
    got.optionxform = str
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            got.read_file(fh)
    except (OSError, configparser.Error):
        return None
    if not got.has_section("Desktop Entry"):
        return None
    row = got["Desktop Entry"]
    kinds = [x.strip() for x in row.get("MimeType", "").split(";")]
    if row.get("Hidden", "").lower() == "true" or not any(k in TYPES for k in kinds) or not row.get("Exec"):
        return None
    return {"name": row.get("Name") or os.path.basename(path)[:-8], "exec": row["Exec"], "id": os.path.basename(path)}


def _preferred() -> str:
    """The program the desktop opens 3MF files with, by the name of its entry."""
    tool = shutil.which("xdg-mime")
    if not tool:
        return ""
    for kind in TYPES:
        try:
            got = subprocess.run([tool, "query", "default", kind], capture_output=True, text=True, timeout=5).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return ""
        if got:
            return got
    return ""


def programs() -> list:
    """Installed programs that say they open 3MF files, the preferred one first. FormCAD itself is no slicer."""
    if not sys.platform.startswith("linux"):
        return []
    out, seen = [], set()
    for place in _places():
        try:
            names = sorted(os.listdir(place))
        except OSError:
            continue
        for name in names:
            if not name.endswith(".desktop") or name in seen or "formcad" in name.lower():
                continue
            row = _entry(os.path.join(place, name))
            if row:
                seen.add(name)
                out.append(row)
    if len(out) > 1:
        first = _preferred()
        out.sort(key=lambda r: (r["id"] != first, r["name"].casefold()))
    return out


def view() -> dict:
    own = chosen()
    found = programs()
    system = "" if sys.platform.startswith("linux") else "system"
    name = os.path.splitext(os.path.basename(own))[0] if own else found[0]["name"] if found else ""
    return {"program": own, "found": [r["name"] for r in found], "name": name, "ready": bool(own or found or system)}


def words_of(line: str, path: str) -> list:
    out = []
    for w in shlex.split(line):
        if w in ("%f", "%F", "%u", "%U"):
            out.append(path)
        elif w.startswith("@@") or w in ("%i", "%c", "%k"):
            continue
        else:
            out.append(w.replace("%f", path).replace("%u", path).replace("%%", "%"))
    return out if path in " ".join(out) else out + [path]


def send(path: str) -> dict:
    own = chosen()
    if own and not os.path.exists(own):
        raise AdditiveError("The slicer that was chosen, %s, is no longer there. The plate is in %s." % (os.path.basename(own), path))
    if own:
        words = ["open", "-a", own, path] if own.endswith(".app") else [own, path]
        name = os.path.splitext(os.path.basename(own))[0]
    elif sys.platform == "darwin":
        words, name = ["open", path], ""
    elif os.name == "nt":
        try:
            os.startfile(path)
        except OSError:
            raise AdditiveError("No program on this computer opens 3MF files. Install a slicer or choose one here. The plate is in %s." % path)
        return {"path": path, "program": ""}
    else:
        found = programs()
        if not found:
            raise AdditiveError("No program on this computer opens 3MF files. Install a slicer or choose one here. The plate is in %s." % path)
        words, name = words_of(found[0]["exec"], path), found[0]["name"]
    try:
        run = subprocess.Popen(words, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=os.path.dirname(path), start_new_session=True)
    except OSError as err:
        raise AdditiveError("The slicer could not be started (%s). The plate is in %s." % (err.strerror or err, path))
    try:
        if run.wait(WAIT):
            raise AdditiveError("The slicer ended at once with the code %d. The plate is in %s." % (run.returncode, path))
    except subprocess.TimeoutExpired:
        pass
    return {"path": path, "program": name}
