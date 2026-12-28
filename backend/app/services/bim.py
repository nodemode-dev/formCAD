import json
import os
import shutil
import sys
import tarfile
import tempfile
import threading
import time
from pathlib import Path

from app.core import busy, config
from app.routers.events import hub
from app.services import fetch, kernel, kernel_care

WORKER = "formcad-bim"
EXE = WORKER + (".exe" if os.name == "nt" else "")
RECORD = Path(__file__).resolve().parents[1] / "data" / "bim-licence.json"
RETRY_AFTER = 30.0
HELLO_TIMEOUT = 90.0
MAX_DOWNLOAD = 700 << 20
HELD = ("model", "models", "old", "new")
RESTARTED = "The BIM worker had to start again in the middle of this. Nothing was changed; try the step once more."


class BimError(RuntimeError):
    pass


def record() -> dict:
    try:
        return json.loads(RECORD.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def root() -> Path:
    return config.data_dir() / "bim"


def scratch() -> Path:
    folder = config.data_dir() / "bim-work"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def resolve() -> tuple[list[str], str, str] | None:
    raw = os.environ.get("FORMCAD_BIM", "").strip()
    if raw:
        path = Path(raw).expanduser()
        if path.suffix == ".py" and path.is_file():
            command = kernel.script_command(path)
            if command:
                return command, str(path), "dev"
        elif path.is_file():
            return [str(path)], str(path), "env"
    folder = root()
    release = os.environ.get("FORMCAD_BIM_RELEASE", "").strip()
    if not release:
        release = (kernel.releases(folder) or [""])[-1]
    if release:
        installed = folder / release / EXE
        if installed.is_file():
            return [str(installed)], str(installed), "installed"
    script = config.REPO_DIR / "bim" / "formcad_bim.py"
    if script.is_file():
        command = kernel.script_command(script)
        if command:
            return command, str(script), "dev"
    return None


_lock = threading.RLock()
_starting = threading.RLock()
_call_lock = threading.Lock()
_serving = None
_worker = None
_info: dict | None = None
_found = None
_message = "No BIM worker is installed."
_failed_at = 0.0
_generation = 0
_install = {"installing": False, "progress": 0.0, "message": ""}
_cancel = threading.Event()


def _drop() -> None:
    global _worker, _info, _generation
    if _worker is not None:
        _worker.stop()
        _generation += 1
    _worker, _info = None, None


def generation() -> int:
    worker = _worker
    return _generation + (1 if worker is not None and not worker.alive() else 0)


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
            _message = config.DESKTOP_ONLY.format(name="The BIM worker") if config.is_android() else "No BIM worker is installed."
            _failed_at = time.monotonic()
            return None
        _message = "The BIM worker is starting."
        worker = None
        try:
            worker, info = kernel.started(_found[0], "The BIM worker", HELLO_TIMEOUT)
        except (OSError, kernel.KernelError) as err:
            if worker is not None:
                worker.stop()
            _message = str(err)
            if _found[2] == "installed" and len(kernel.releases(root())) > 1 and not os.environ.get("FORMCAD_BIM_RELEASE", "").strip():
                shutil.rmtree(Path(_found[1]).parent, ignore_errors=True)
                return probe(True)
            _failed_at = time.monotonic()
            return None
        if _found[2] == "installed" and not os.environ.get("FORMCAD_BIM_RELEASE", "").strip():
            for older in kernel.releases(root())[:-1]:
                shutil.rmtree(root() / older, ignore_errors=True)
        _worker, _info, _failed_at = worker, info, 0.0
        _message = "BIM worker ready, IfcOpenShell %s." % info.get("ifcopenshell", "unknown")
        return _info


_edits: dict = {}
READS = ("props", "tree", "summary", "geometry", "georef_read", "checks", "native", "placement", "moved", "save", "ids_check")
OLD_NATIVE = "This BIM worker cannot make an IFC2X3 model editable. Download the newer BIM worker in the BIM models panel."


def edits(handle: str) -> int:
    return _edits.get(handle, 0)


def call(method: str, params: dict | None = None, timeout: float = 300.0):
    """One request to the BIM worker. Clash checks and compared versions are worked out in the engine from what the worker reads."""
    params = params or {}
    if method in ("clash", "diff"):
        from app.bim import clash, versions

        if probe() is None:
            raise BimError(_message)
        try:
            if method == "diff":
                return versions.run(_ask, scratch(), str(params.get("old") or ""), str(params.get("new") or ""))
            return clash.run(_ask, lambda h: (_generation, edits(h)), scratch(), params)
        except (ValueError, OSError, MemoryError) as err:
            raise BimError(str(err) or "There is not enough memory for this check.")
    ident = str(params.get("model") or "")
    if method == "close" and "app.bim.clash" in sys.modules:
        sys.modules["app.bim.clash"].forget(ident)
    if ident and method not in READS:
        _edits[ident] = _edits.get(ident, 0) + 1
    try:
        return _ask(method, params, timeout)
    except BimError as err:
        if method == "native" and "not found in schema" in str(err):
            raise BimError(OLD_NATIVE)
        raise


def _ask(method: str, params: dict | None = None, timeout: float = 300.0):
    global _serving
    ticket = object()
    with busy.lent(lambda: abort(ticket)):
        if not busy.in_turn(_call_lock, timeout, BimError):
            raise BimError("The BIM worker is busy with another model.")
        try:
            # A call that names no model of the dead worker can be asked again.
            free = not any(name in (params or {}) for name in HELD)
            for again in (free, False):
                if probe() is None or _worker is None:
                    raise BimError(_message)
                with _lock:
                    worker = _worker
                    _serving = ticket
                busy.check(BimError)
                if not free:
                    busy.intact("bim", _generation, RESTARTED, BimError)
                try:
                    return worker.call(method, params or {}, timeout)
                except kernel.KernelError as err:
                    busy.check(BimError)
                    if not isinstance(err, kernel.WorkerGone):
                        raise BimError(str(err))
                    if not again:
                        busy.lost(str(err))
                        raise BimError(str(err))
        finally:
            _serving = None
            _call_lock.release()


def abort(ticket) -> None:
    with _lock:
        if _serving is ticket and _worker is not None:
            _worker.process.kill()


def status() -> dict:
    with _lock:
        ready = _info is not None and _worker is not None and _worker.alive()
        found = _found if ready else None
        message = _install["message"] if _install["installing"] or _install["message"] else _message
        return {
            "available": ready,
            "version": str(_info.get("ifcopenshell")) if ready else None,
            "schemas": list(_info.get("schemas") or []) if ready else [],
            "path": found[1] if found else None,
            "source": found[2] if found else None,
            "licence": record().get("licence"),
            "installing": _install["installing"],
            "progress": _install["progress"],
            "message": message,
            "newer": kernel.newer(record(), root(), found[2], "FORMCAD_BIM_RELEASE") if found else "",
            "removable": bool(kernel.releases(root())) and not _install["installing"],
            **kernel_care.sizes(record(), kernel.triple(), "bim"),
        }


def offer() -> str:
    """What this computer can do with IFC: 'ready', 'install' when a worker is published for it, else 'none'."""
    if sys.platform == "emscripten" or resolve() is not None:
        return "ready"
    return "install" if not config.is_android() and kernel.expected_files(record(), kernel.triple()) else "none"


def refresh() -> dict:
    probe(force=True)
    return status()


def stop() -> None:
    kernel.stop_worker("The BIM worker",_starting, _call_lock, _drop)


def _set(message: str, progress: float | None = None, installing: bool | None = None) -> None:
    with _lock:
        _install["message"] = message
        if progress is not None:
            _install["progress"] = progress
        if installing is not None:
            _install["installing"] = installing
    hub.publish({"type": "bimworker", **status()})


def run_install(rec: dict, release: str, target: str) -> None:
    try:
        base = root()
        base.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix=".partial-", dir=base))
        try:
            archive = work / "bim.tar.gz"

            def progress(done: int, total: int) -> None:
                if _cancel.is_set():
                    raise kernel_care.Cancelled
                if total:
                    _set("Downloading the BIM worker.", min(0.9, done / total * 0.9))

            fetch.download(str(rec["url"]).format(release=release, triple=target), archive, MAX_DOWNLOAD, progress,
                           "the download is larger than the %d MB a BIM worker build can be" % (MAX_DOWNLOAD >> 20), base / ".bim.tar.gz.part")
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
        with _lock:
            running = _worker is not None and _worker.alive()
        if running:
            _set("The newer BIM worker is installed. FormCAD uses it from the next start, so changes to open models are kept.", 1.0, False)
            return
        _set(kernel.settle(base, release, refresh) or "BIM worker installed.", 1.0, False)
    except kernel_care.Cancelled:
        _cancel.clear()
        fetch.discard(root() / ".bim.tar.gz.part")
        _set("The download was cancelled. Nothing was installed.", 0.0, False)
    except Exception as err:
        _set("The BIM worker could not be installed (%s). Nothing was installed." % err, 0.0, False)


def cancel_install() -> dict:
    if _install["installing"]:
        _cancel.set()
    return status()


def remove() -> dict:
    """Takes the downloaded BIM worker away. Buildings stay as they are; IFC files need it again."""
    global _found, _failed_at, _message
    with _lock:
        if _install["installing"]:
            raise BimError("The BIM worker is being installed. Cancel that first.")
        if not kernel.releases(root()):
            raise BimError("There is no downloaded BIM worker to remove.")
    if not _call_lock.acquire(timeout=10.0):
        raise BimError("The BIM worker is busy. Try again when it has finished.")
    try:
        with _starting:
            _drop()
            try:
                freed = kernel_care.take_away(root())
            except OSError as err:
                raise BimError("The BIM worker could not be removed completely (%s)." % err) from err
            _found, _failed_at, _message = None, 0.0, "No BIM worker is installed."
    finally:
        _call_lock.release()
    _set("The BIM worker was removed; %d MB are free again." % freed, 0.0, False)
    return status()


def start_install() -> dict:
    with _lock:
        if _install["installing"]:
            return status()
        if config.is_android():
            _install["message"] = config.DESKTOP_ONLY.format(name="The BIM worker")
            return status()
        rec = record()
        release = os.environ.get("FORMCAD_BIM_RELEASE", "").strip() or rec.get("release")
        target = kernel.triple()
        if not release or not kernel.expected_files(rec, target):
            _install["message"] = "No BIM worker build is published yet. Downloads come from the formai-binaries releases and are checked against the shipped record before they are installed; until then run ./formCAD install-bim."
            return status()
        _cancel.clear()
        _install.update(installing=True, progress=0.0, message="Starting the download.")
    threading.Thread(target=run_install, args=(rec, str(release), target), name="formcad-bim-install", daemon=True).start()
    return status()
