import json
import os
import shutil
import tarfile
import tempfile
import threading
from pathlib import Path

from app.core import config
from app.routers.events import hub
from app.services import fetch, kernel

EXE = "energyplus" + (".exe" if os.name == "nt" else "")
SHIPPED = Path(__file__).resolve().parents[1] / "data" / "energyplus-licence.json"
MAX_DOWNLOAD = 400 << 20
LICENCE = "EnergyPlus licence (BSD-3-Clause terms with a clause on the use of the EnergyPlus name)"

_lock = threading.RLock()
_install = {"installing": False, "progress": 0.0, "message": ""}


def record() -> dict:
    path = Path(os.environ.get("FORMCAD_ENERGYPLUS_RECORD", "").strip() or SHIPPED)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def root() -> Path:
    return config.data_dir() / "tools" / "energyplus"


def installed() -> dict | None:
    folder = root()
    if not folder.is_dir():
        return None
    for release in sorted((p.name for p in folder.iterdir() if p.is_dir() and not p.name.startswith(".")), reverse=True):
        exe = folder / release / EXE
        if exe.is_file():
            return {"release": release, "path": str(exe)}
    return None


def _chosen_file() -> Path:
    return config.data_dir() / "energyplus.json"


def chosen() -> str:
    """The program the person at this computer named. It is kept beside the settings and never in a drawing, because a
    drawing comes from other people and must not name a program to start."""
    try:
        got = json.loads(_chosen_file().read_text(encoding="utf-8"))
        return got["path"] if isinstance(got, dict) and isinstance(got.get("path"), str) else ""
    except (OSError, ValueError, KeyError):
        return ""


def choose(path: str) -> str:
    _chosen_file().write_text(json.dumps({"path": path}), encoding="utf-8")
    return path


def size_mb(rec: dict, target: str) -> float:
    total = sum(int(e.get("bytes") or 0) for e in rec.get("files", []) if e.get("triple") == target and not e.get("link"))
    return round(total / 1e6, 1)


def status() -> dict:
    from app.perform import energy

    with _lock:
        rec = record()
        target = kernel.triple()
        published = bool(rec.get("release")) and bool(kernel.expected_files(rec, target))
        own = installed()
        found = energy.find("")
        failed = "" if _install["installing"] else found.get("failed", "")
        return {
            "found": bool(found.get("path")),
            "version": found.get("version"),
            "path": found.get("path"),
            "own": own is not None,
            "installable": published and own is None and not _install["installing"] and not config.is_android(),
            "release": own["release"] if own else rec.get("release"),
            "size_mb": size_mb(rec, target) if published else None,
            "licence": LICENCE if rec else "",
            "name": "EnergyPlus version %s" % (own["release"] if own else rec.get("release") or "").split("-")[0],
            "installing": _install["installing"],
            "progress": _install["progress"],
            "message": " ".join(filter(None, (_install["message"], failed))) or (config.DESKTOP_ONLY.format(name="EnergyPlus") if config.is_android() else ""),
        }


def _set(message: str, progress: float | None = None, installing: bool | None = None) -> None:
    with _lock:
        _install["message"] = message
        if progress is not None:
            _install["progress"] = progress
        if installing is not None:
            _install["installing"] = installing
    hub.publish({"type": "energyplus", **status()})


def _download(url: str, archive: Path) -> None:
    def progress(done: int, total: int) -> None:
        if total:
            _set("Downloading EnergyPlus.", min(0.9, done / total * 0.9))

    fetch.download(url, archive, MAX_DOWNLOAD, progress,
                   "the download is larger than the %d MB EnergyPlus can be" % (MAX_DOWNLOAD >> 20), root() / ".energyplus.tar.gz.part")


def run_install(rec: dict, release: str, target: str) -> None:
    try:
        base = root()
        base.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix=".partial-", dir=base))
        try:
            archive = work / "energyplus.tar.gz"
            _download(str(rec["url"]).format(release=release, triple=target), archive)
            _set("Checking every file.", 0.92)
            unpacked = work / "unpacked"
            unpacked.mkdir()
            with tarfile.open(archive) as bundle:
                bundle.extractall(unpacked, filter="data")
            folder = unpacked / str(rec["folder"]).format(release=release, triple=target)
            if not folder.is_dir():
                _set("The download does not hold the expected folder. Nothing was installed.", 0.0, False)
                return
            problem = kernel.verify_tree(folder, kernel.expected_files(rec, target))
            if problem:
                _set("%s Nothing was installed." % problem, 0.0, False)
                return
            destination = base / release
            if destination.exists():
                shutil.rmtree(destination)
            os.replace(folder, destination)
        finally:
            shutil.rmtree(work, ignore_errors=True)
        _set("EnergyPlus version %s installed." % release.split("-")[0], 1.0, False)
    except Exception as err:
        _set("EnergyPlus could not be installed (%s). Nothing was installed." % err, 0.0, False)


def start_install() -> dict:
    with _lock:
        if _install["installing"]:
            return status()
        if config.is_android():
            _install["message"] = config.DESKTOP_ONLY.format(name="EnergyPlus")
            return status()
        rec = record()
        release = str(rec.get("release") or "")
        target = kernel.triple()
        if not release or not kernel.expected_files(rec, target):
            _install["message"] = "No EnergyPlus build is published for this computer. Install EnergyPlus yourself and give its path in the Perform panel."
            return status()
        _install.update(installing=True, progress=0.0, message="Starting the download.")
    threading.Thread(target=run_install, args=(rec, release, target), name="formcad-energyplus-install", daemon=True).start()
    return status()


def remove() -> dict:
    with _lock:
        if _install["installing"]:
            return status()
        folder = root()
        if folder.is_dir():
            shutil.rmtree(folder, ignore_errors=True)
        _install.update(progress=0.0, message="EnergyPlus removed.")
    return status()
