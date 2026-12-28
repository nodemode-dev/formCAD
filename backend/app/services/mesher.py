import json
import os
import shutil
import tarfile
import tempfile
import threading
import time
from pathlib import Path

from app.core import busy, config
from app.routers.events import hub
from app.services import fetch, kernel, kernel_care

WORKER = "formcad-mesher"
EXE = WORKER + (".exe" if os.name == "nt" else "")
RECORD = Path(__file__).resolve().parents[1] / "data" / "mesher-licence.json"
RETRY_AFTER = 30.0
HELLO_TIMEOUT = 60.0
MAX_DOWNLOAD = 600 << 20


class MesherError(RuntimeError):
    pass


def record() -> dict:
    try:
        return json.loads(RECORD.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def root() -> Path:
    return config.data_dir() / "mesher"


def resolve() -> tuple[list[str], str, str] | None:
    raw = os.environ.get("FORMCAD_MESHER", "").strip()
    if raw:
        path = Path(raw).expanduser()
        if path.suffix == ".py" and path.is_file():
            command = kernel.script_command(path)
            if command:
                return command, str(path), "dev"
        elif path.is_file():
            return [str(path)], str(path), "env"
    folder = root()
    release = os.environ.get("FORMCAD_MESHER_RELEASE", "").strip()
    if not release:
        release = (kernel.releases(folder) or [""])[-1]
    if release:
        installed = folder / release / EXE
        if installed.is_file():
            return [str(installed)], str(installed), "installed"
    script = config.REPO_DIR / "mesher" / "formcad_mesher.py"
    if script.is_file():
        command = kernel.script_command(script)
        if command:
            return command, str(script), "dev"
    return None


_lock = threading.RLock()
_starting = threading.RLock()
_call_lock = threading.Lock()
_owner = None
_aborted = None
_worker = None
_info: dict | None = None
_found = None
_message = "No mesher is installed."
_failed_at = 0.0
_install = {"installing": False, "progress": 0.0, "message": ""}
_cancel = threading.Event()


def _drop() -> None:
    global _worker, _info
    if _worker is not None:
        _worker.stop()
    _worker, _info = None, None


def probe(force: bool = False):
    global _worker, _info, _found, _message, _failed_at
    worker, info = _worker, _info
    if worker is not None and info is not None and worker.alive() and not force:
        return info
    with _starting:
        if _worker is not None and _info is not None and _worker.alive() and not force:
            return _info
        _drop()
        if not force and _failed_at and time.monotonic() - _failed_at < RETRY_AFTER:
            return None
        _found = None if config.is_android() else resolve()
        if _found is None:
            _message = config.DESKTOP_ONLY.format(name="The mesher") if config.is_android() else "No mesher is installed."
            _failed_at = time.monotonic()
            return None
        _message = "The mesher is starting."
        worker = None
        try:
            worker, info = kernel.started(_found[0], "The mesher", HELLO_TIMEOUT)
        except (OSError, kernel.KernelError) as err:
            if worker is not None:
                worker.stop()
            _message = str(err)
            _failed_at = time.monotonic()
            return None
        _worker, _info, _failed_at = worker, info, 0.0
        _message = "Mesher ready, Netgen %s." % info.get("netgen-mesher", "unknown")
        return _info


def call(method: str, params: dict | None = None, timeout: float = 120.0, owner=None):
    global _owner
    owner = owner if owner is not None else object()
    with busy.lent(lambda: abort(owner)):
        if not busy.in_turn(_call_lock, timeout, MesherError):
            raise MesherError("The mesher is busy with another study.")
        try:
            # Every request names its files and none builds on an earlier one, so one that lost its worker can be asked again.
            for again in (True, False):
                if probe() is None or _worker is None:
                    raise MesherError(_message)
                with _lock:
                    worker = _worker
                    _owner = owner
                busy.check(MesherError)
                try:
                    return worker.call(method, params, timeout)
                except kernel.KernelError as err:
                    busy.check(MesherError)
                    if not again or _aborted is owner or not isinstance(err, kernel.WorkerGone):
                        raise MesherError(str(err))
        finally:
            _owner = None
            _call_lock.release()


def abort(owner) -> bool:
    global _aborted
    with _lock:
        if owner is not None and _owner is owner and _worker is not None and _worker.alive():
            _aborted = owner
            _worker.process.kill()
            return True
    return False


def status() -> dict:
    with _lock:
        ready = _info is not None and _worker is not None and _worker.alive()
        found = _found if ready else None
        message = _install["message"] if _install["installing"] or _install["message"] else _message
        return {
            "available": ready,
            "version": str(_info.get("netgen-mesher")) if ready else None,
            "path": found[1] if found else None,
            "source": found[2] if found else None,
            "installing": _install["installing"],
            "progress": _install["progress"],
            "message": message,
            "newer": kernel.newer(record(), root(), found[2], "FORMCAD_MESHER_RELEASE") if found else "",
            "removable": bool(kernel.releases(root())) and not _install["installing"],
            **kernel_care.sizes(record(), kernel.triple(), "mesher"),
        }


def refresh() -> dict:
    probe(force=True)
    return status()


def stop() -> None:
    kernel.stop_worker("The mesher",_starting, _call_lock, _drop)


def _set(message: str, progress: float | None = None, installing: bool | None = None) -> None:
    with _lock:
        _install["message"] = message
        if progress is not None:
            _install["progress"] = progress
        if installing is not None:
            _install["installing"] = installing
    hub.publish({"type": "mesher", **status()})


def run_install(rec: dict, release: str, target: str) -> None:
    try:
        base = root()
        base.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix=".partial-", dir=base))
        try:
            archive = work / "mesher.tar.gz"

            def progress(done: int, total: int) -> None:
                if _cancel.is_set():
                    raise kernel_care.Cancelled
                if total:
                    _set("Downloading the mesher.", min(0.9, done / total * 0.9))

            fetch.download(str(rec["url"]).format(release=release, triple=target), archive, MAX_DOWNLOAD, progress,
                           "the download is larger than the %d MB a mesher build can be" % (MAX_DOWNLOAD >> 20), base / ".mesher.tar.gz.part")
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
            worker = destination / EXE
            if worker.is_file() and os.name != "nt":
                worker.chmod(0o755)
        finally:
            shutil.rmtree(work, ignore_errors=True)
        with _call_lock:
            problem = kernel.settle(base, release, refresh)
        _set(problem or "Mesher installed.", 1.0, False)
    except kernel_care.Cancelled:
        _cancel.clear()
        fetch.discard(root() / ".mesher.tar.gz.part")
        _set("The download was cancelled. Nothing was installed.", 0.0, False)
    except Exception as err:
        _set("The mesher could not be installed (%s). Nothing was installed." % err, 0.0, False)


def cancel_install() -> dict:
    if _install["installing"]:
        _cancel.set()
    return status()


def remove() -> dict:
    """Takes the downloaded mesher away. Studies keep their results; a new solution needs it again."""
    global _found, _failed_at, _message
    with _lock:
        if _install["installing"]:
            raise MesherError("The mesher is being installed. Cancel that first.")
        if not kernel.releases(root()):
            raise MesherError("There is no downloaded mesher to remove.")
    if not _call_lock.acquire(timeout=10.0):
        raise MesherError("The mesher is busy. Try again when it has finished.")
    try:
        with _starting:
            _drop()
            try:
                freed = kernel_care.take_away(root())
            except OSError as err:
                raise MesherError("The mesher could not be removed completely (%s)." % err) from err
            _found, _failed_at, _message = None, 0.0, "No mesher is installed."
    finally:
        _call_lock.release()
    _set("The mesher was removed; %d MB are free again." % freed, 0.0, False)
    return status()


def start_install() -> dict:
    with _lock:
        if _install["installing"]:
            return status()
        if config.is_android():
            _install["message"] = config.DESKTOP_ONLY.format(name="The mesher")
            return status()
        rec = record()
        release = os.environ.get("FORMCAD_MESHER_RELEASE", "").strip() or rec.get("release")
        target = kernel.triple()
        if not release or not kernel.expected_files(rec, target):
            _install["message"] = "No mesher build is published yet. Downloads come from the formai-binaries releases and are checked against the shipped record before they are installed."
            return status()
        _cancel.clear()
        _install.update(installing=True, progress=0.0, message="Starting the download.")
    threading.Thread(target=run_install, args=(rec, str(release), target), name="formcad-mesher-install", daemon=True).start()
    return status()
