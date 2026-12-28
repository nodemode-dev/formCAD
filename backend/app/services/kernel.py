import hashlib
import itertools
import json
import os
import platform
import queue
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import weakref
from pathlib import Path

from app.core import busy, config
from app.routers.events import hub
from app.services import fetch, kernel_care, kernel_side

WORKER = "formcad-kernel"
EXE = WORKER + (".exe" if sys.platform.startswith("win") else "")
RECORD = Path(__file__).resolve().parents[1] / "data" / "kernel-licence.json"
RETRY_AFTER = 30.0
HELLO_TIMEOUT = 60.0
MAX_DOWNLOAD = 800 << 20
TOO_BIG = "The file needs more memory than this computer can give. It is very large or damaged."
TOO_MUCH = "This needs more memory than this computer can give and was stopped. The 3D kernel starts again by itself."
RESTARTED = "The 3D kernel had to start again in the middle of this. Nothing was changed; try the step once more."
STARTING = "The 3D kernel is starting."
WAITING = "The 3D kernel is installed and starts when it is first needed."
HEAVY = "The 3D kernel did not finish reading this file in %d minutes and was stopped. The file is very heavy. Nothing was changed; saving it in smaller parts in the program it comes from helps."
READ_BYTES_PER_SECOND = 40000
MAX_READ = 1800.0
OTHER = "The 3D kernel is still busy with other work. Wait for it or stop it, then try again."
PIPE_HOLDS = 4096
SHAPE = re.compile(r"s\d+")
STATUS_WAITS = 5.0
FILE_READS = ("threedm_info", "threedm_read", "xde_read", "shape_load", "open")


class KernelError(RuntimeError):
    pass


class WorkerGone(KernelError):
    """The worker ended by itself, with all it held."""


def memory_limit() -> int:
    try:
        return int(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") * 0.6) if sys.platform.startswith("linux") else 0
    except (AttributeError, OSError, ValueError):
        return 0


def resident(pid: int) -> int:
    try:
        with open("/proc/%d/statm" % pid, "rb") as fh:
            return int(fh.read().split()[1]) * os.sysconf("SC_PAGE_SIZE")
    except (OSError, ValueError, IndexError):
        return 0


def triple() -> str:
    machine = platform.machine().lower()
    arm = machine in ("arm64", "aarch64")
    if config.is_android():
        return "aarch64-linux-android"
    if sys.platform == "darwin":
        return "aarch64-apple-darwin" if arm else "x86_64-apple-darwin"
    if sys.platform.startswith("win"):
        return "x86_64-pc-windows-msvc"
    return "aarch64-unknown-linux-gnu" if arm else "x86_64-unknown-linux-gnu"


def record() -> dict:
    try:
        return json.loads(RECORD.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def kernel_root() -> Path:
    return config.data_dir() / "kernel"


def venv_python(folder: Path) -> Path | None:
    for rel in (("venv", "bin", "python"), ("venv", "Scripts", "python.exe")):
        candidate = folder.joinpath(*rel)
        if candidate.is_file():
            return candidate
    return None


def script_command(script: Path) -> list[str] | None:
    python = venv_python(script.parent)
    return [str(python), str(script)] if python else None


def order(release: str) -> tuple:
    return tuple(int(n) for n in re.findall(r"\d+", str(release)))


def releases(root: Path) -> list[str]:
    if not root.is_dir():
        return []
    return sorted((p.name for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")), key=lambda n: (order(n), n))


def newer(rec: dict, root: Path, source: str | None, env: str) -> str:
    release = str(rec.get("release") or "")
    if source != "installed" or not release or os.environ.get(env, "").strip() or not expected_files(rec, triple()):
        return ""
    have = releases(root)
    return release if have and order(release) > order(have[-1]) else ""


def settle(root: Path, release: str, refresh) -> str:
    older = [n for n in releases(root) if n != release and order(n) < order(release)]
    if refresh()["available"]:
        for n in older:
            shutil.rmtree(root / n, ignore_errors=True)
        return ""
    if older:
        shutil.rmtree(root / release, ignore_errors=True)
        refresh()
    return "The newer release did not start on this computer, so the one you had is back." if older else ""


def resolve() -> tuple[list[str], str, str] | None:
    raw = os.environ.get("FORMCAD_KERNEL", "").strip()
    if raw.startswith("inprocess:"):
        return [raw], raw.split(":", 1)[1], "browser"
    if raw:
        path = Path(raw).expanduser()
        if path.suffix == ".py" and path.is_file():
            command = script_command(path)
            if command:
                return command, str(path), "dev"
        elif path.is_file():
            return [str(path)], str(path), "env"
    root = kernel_root()
    release = os.environ.get("FORMCAD_KERNEL_RELEASE", "").strip()
    if not release:
        release = (releases(root) or [""])[-1]
    if release:
        installed = root / release / EXE
        if installed.is_file():
            return [str(installed)], str(installed), "installed"
    script = config.REPO_DIR / "kernel" / "formcad_kernel.py"
    if script.is_file():
        command = script_command(script)
        if command:
            return command, str(script), "dev"
    return None


class Worker:
    running: weakref.WeakSet = weakref.WeakSet()

    def __init__(self, command: list[str], name: str = "The kernel worker") -> None:
        self.name = name
        self.ended = False
        self.unwanted = False
        self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8", bufsize=1)
        self.lines: queue.Queue = queue.Queue()
        self.ids = itertools.count(1)
        Worker.running.add(self)
        threading.Thread(target=self.read, name="formcad-kernel-reader", daemon=True).start()

    def read(self) -> None:
        try:
            for line in self.process.stdout:
                self.lines.put(line)
        except (OSError, ValueError):
            pass
        self.ended = True
        self.lines.put(None)

    def alive(self) -> bool:
        return not self.ended and self.process.poll() is None

    def gone(self) -> "WorkerGone":
        self.kill()
        return WorkerGone(f"{self.name} exited in the middle of this and starts again by itself. Nothing was changed; try the step once more.")

    def kill(self) -> None:
        self.process.kill()
        try:
            self.process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            pass

    def call(self, method: str, params: dict | None = None, timeout: float = 30.0):
        ident = next(self.ids)
        deadline = time.monotonic() + timeout
        text = json.dumps({"id": ident, "method": method, "params": params or {}}) + "\n"
        # A worker that reads nothing fills the pipe, and a write to a full pipe has no time limit of its own.
        limit = threading.Timer(timeout, self.process.kill) if len(text) > PIPE_HOLDS else None
        if limit is not None:
            limit.daemon = True
            limit.start()
        try:
            self.process.stdin.write(text)
            self.process.stdin.flush()
        except (OSError, ValueError) as err:
            if time.monotonic() < deadline:
                raise self.gone() from err
            raise KernelError(f"{self.name} did not answer {method} in time ({timeout:.0f} seconds). It was stopped and starts again by itself.") from err
        finally:
            if limit is not None:
                limit.cancel()
        most = memory_limit()
        ceiling = most if method in FILE_READS or not most else max(most, resident(self.process.pid) * 1.2)
        while True:
            left = max(0.0, deadline - time.monotonic())
            try:
                line = self.lines.get(timeout=min(left, 0.25))
            except queue.Empty as err:
                if time.monotonic() < deadline:
                    # The end of the output can stay out when a program the worker started still holds it.
                    if not self.alive() and self.lines.empty():
                        raise self.gone() from err
                    if not most or resident(self.process.pid) < ceiling:
                        continue
                    self.kill()
                    raise KernelError(TOO_BIG if method in FILE_READS else TOO_MUCH) from err
                self.kill()
                if method in FILE_READS and timeout >= 60.0:
                    raise KernelError(HEAVY % round(timeout / 60.0)) from err
                raise KernelError(f"{self.name} did not answer {method} in time ({timeout:.0f} seconds). It was stopped and starts again by itself.") from err
            if line is None:
                self.lines.put(None)
                raise self.gone()
            try:
                reply = json.loads(line)
            except ValueError:
                continue
            if reply.get("id") != ident:
                continue
            if "error" in reply:
                raise KernelError(str((reply["error"] or {}).get("message", "The kernel worker reported an error.")))
            return reply.get("result")

    def stop(self) -> None:
        if self.alive():
            try:
                self.call("shutdown", timeout=3.0)
            except KernelError:
                pass
            try:
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.kill()
        for stream in (self.process.stdin, self.process.stdout):
            try:
                stream.close()
            except (OSError, ValueError, AttributeError):
                pass


def started(command: list[str], name: str, timeout: float) -> tuple[Worker, dict]:
    """A worker that has said hello. One that ends before that gets a second start."""
    for again in (True, False):
        worker = Worker(command, name)
        try:
            return worker, worker.call("hello", timeout=timeout)
        except WorkerGone:
            if not again or worker.unwanted:
                raise
        except BaseException:
            worker.stop()
            raise
    raise WorkerGone(f"{name} did not start.")


# _turn: one starts, uses or drops the worker at a time and may take long. _lock: the few values below, always short.
_turn = threading.RLock()
_lock = threading.RLock()
_serving = None
_starter: threading.Thread | None = None
_worker: Worker | None = None
_info: dict | None = None
_found: tuple[list[str], str, str] | None = None
_message = "No kernel is installed."
_failed_at = 0.0
_install = {"installing": False, "progress": 0.0, "message": ""}
_cancel = threading.Event()
_serial = 0


def serial() -> int:
    probe()
    return _serial if _worker is not None else 0


def _publish() -> None:
    hub.publish({"type": "kernel", **status()})


def _drop() -> None:
    global _worker, _info
    if _worker is not None:
        _worker.stop()
    _worker, _info = None, None


def probe(force: bool = False) -> dict | None:
    global _worker, _info, _found, _message, _failed_at, _serial
    worker, info = _worker, _info
    if worker is not None and info is not None and worker.alive() and not force:
        return info
    with _turn:
        if _worker is not None and _info is not None and _worker.alive() and not force:
            return _info
        died = _worker is not None
        _drop()
        if not force and _failed_at and time.monotonic() - _failed_at < RETRY_AFTER:
            return None
        _found = None if config.is_android() else resolve()
        if _found is None:
            _message = config.DESKTOP_ONLY.format(name="The modeling kernel") if config.is_android() else "No kernel is installed."
            _failed_at = time.monotonic()
            return None
        _message = STARTING
        worker = None
        info = None
        for attempt in range(2 if died else 1):
            try:
                if _found[2] == "browser":
                    from app.web.kernel_inproc import InProcess

                    worker = InProcess(_found[0])
                    info = worker.call("hello", timeout=HELLO_TIMEOUT)
                else:
                    worker, info = started(_found[0], "The kernel worker", HELLO_TIMEOUT)
                break
            except (OSError, KernelError) as err:
                if worker is not None:
                    worker.stop()
                worker = None
                _message = str(err)
        if info is None:
            _failed_at = time.monotonic()
            return None
        _worker, _info, _failed_at = worker, info, 0.0
        _serial += 1
        _message = f"Kernel ready, OpenCascade {info.get('occt', 'unknown')}."
        return _info


def soon(patience: float = STATUS_WAITS) -> dict | None:
    """What probe() finds, or nothing when the worker needs longer than a question about the state may take. The start goes
    on by itself and the window hears of its end."""
    global _starter
    if _worker is not None and _info is not None and _worker.alive():
        return _info
    if sys.platform == "emscripten":
        return probe()
    with _lock:
        if _starter is None or not _starter.is_alive():
            _starter = threading.Thread(target=_start, name="formcad-kernel-start", daemon=True)
            _starter.start()
        starter = _starter
    starter.join(patience)
    return None if starter.is_alive() else _info


def _start() -> None:
    began = time.monotonic()
    if probe() is not None and time.monotonic() - began >= 1.0:
        _publish()


def names_shapes(value) -> bool:
    if isinstance(value, str):
        return SHAPE.fullmatch(value) is not None
    if isinstance(value, dict):
        return any(names_shapes(v) for v in value.values())
    return isinstance(value, (list, tuple)) and any(names_shapes(v) for v in value)


def abort(ticket) -> None:
    """Ends the call that holds this ticket, and no other. The next call starts a fresh worker."""
    with _lock:
        if _serving is ticket and isinstance(_worker, Worker):
            _worker.process.kill()


def patience_for(method: str, params: dict | None, timeout: float) -> float:
    """A big file gets more time to be read; a person can stop it."""
    if method not in FILE_READS or timeout < 60.0:
        return timeout
    try:
        size = os.path.getsize(str((params or {}).get("path")))
    except OSError:
        return timeout
    return max(timeout, min(MAX_READ, size / READ_BYTES_PER_SECOND))


def call(method: str, params: dict | None = None, timeout: float = 30.0):
    global _serving
    ticket = object()
    timeout = patience_for(method, params, timeout)
    if kernel_side.wanted(method, params):
        found = _here()[1]
        if found and found[2] != "browser":
            return kernel_side.read(sys.modules[__name__], found[0], method, params, timeout)
    with busy.lent(lambda: abort(ticket)):
        busy.check(KernelError)
        if not busy.in_turn(_turn, timeout, KernelError):
            raise KernelError(OTHER)
        try:
            # A call that names no shape of the dead worker can be asked again.
            for again in (True, False):
                if probe() is None or _worker is None:
                    raise KernelError(_message)
                with _lock:
                    _serving = ticket
                busy.check(KernelError)
                busy.intact("kernel", _serial, RESTARTED, KernelError)
                try:
                    return _worker.call(method, params, timeout)
                except WorkerGone as err:
                    busy.check(KernelError)
                    if not again or names_shapes(params):
                        busy.lost(str(err))
                        raise
        except KernelError:
            busy.check(KernelError)
            raise
        finally:
            with _lock:
                _serving = None
            _turn.release()


def does(what: str) -> bool:
    return what in ((probe() or {}).get("does") or [])


def _here() -> tuple[bool, tuple[list[str], str, str] | None]:
    """Whether the worker runs, and the build that is used or would be, without starting it. A build that did not start
    counts as missing until it does."""
    if _info is not None and _worker is not None and _worker.alive():
        return True, _found
    if config.is_android() or (_failed_at and _found is not None and _worker is None):
        return False, None
    return False, resolve()


def _version(running: bool, found) -> str | None:
    if running:
        return str(_info.get("occt"))
    return ".".join(re.findall(r"\d+", Path(found[1]).parent.name)[:3]) or None if found and found[2] == "installed" else None


def describe() -> dict:
    with _lock:
        running, found = _here()
        return {
            "available": found is not None,
            "running": running,
            "version": _version(running, found),
            "path": found[1] if found else None,
            "source": found[2] if found else None,
            "newer": _newer(found),
        }


def _newer(found) -> str:
    return newer(record(), kernel_root(), found[2], "FORMCAD_KERNEL_RELEASE") if found else ""


def status() -> dict:
    with _lock:
        running, found = _here()
        message = _install["message"] if _install["installing"] or _install["message"] else WAITING if found and not running and _message != STARTING else _message
        return {
            "available": found is not None, "running": running, "version": _version(running, found), "installing": _install["installing"],
            "progress": _install["progress"], "message": message, "newer": _newer(found), "removable": bool(found and found[2] == "installed"),
            **kernel_care.sizes(record(), triple()),
        }


def why() -> str:
    """Why there is no worker, for a person who has just asked for a solid."""
    return _message


def refresh() -> dict:
    probe(force=True)
    return status()


def stop_worker(name: str, starting, calling, drop) -> None:
    """Lets a resting worker leave by itself. One that is in a call is ended, so that the engine can always close."""
    if calling.acquire(timeout=0.5):
        try:
            if starting.acquire(timeout=0.5):
                try:
                    drop()
                finally:
                    starting.release()
                return
        finally:
            calling.release()
    for worker in list(Worker.running):
        if worker.name == name:
            worker.unwanted = True
            worker.kill()


def stop() -> None:
    stop_worker("The kernel worker", _turn, _turn, _drop)


def expected_files(rec: dict, target: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for entry in rec.get("files", []):
        if entry.get("triple") == target:
            out[str(entry["path"])] = str(entry["sha256"]).lower()
    return out


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_tree(root: Path, expected: dict[str, str]) -> str | None:
    present = {p.relative_to(root).as_posix(): p for p in root.rglob("*") if p.is_file()}
    for rel, want in expected.items():
        if rel not in present:
            return f"{rel} is missing from the download."
        if sha256_of(present[rel]) != want:
            return f"{rel} does not match the recorded SHA-256."
    for rel in present:
        if rel not in expected:
            return f"{rel} is not in the shipped record."
    return None


def _set(message: str, progress: float | None = None, installing: bool | None = None) -> None:
    with _lock:
        _install["message"] = message
        if progress is not None:
            _install["progress"] = progress
        if installing is not None:
            _install["installing"] = installing
    _publish()


def go_on() -> None:
    if _cancel.is_set():
        raise kernel_care.Cancelled


def cancel_install() -> dict:
    if _install["installing"]:
        _cancel.set()
    return status()


def remove() -> dict:
    """Takes the downloaded kernel away. Drawings keep their solids; showing and changing them needs a kernel again."""
    global _found, _failed_at, _message
    with _lock:
        if _install["installing"]:
            raise KernelError("The kernel is being installed. Cancel that first.")
        if not status()["removable"]:
            raise KernelError("There is no downloaded kernel to remove.")
    if not _turn.acquire(timeout=10.0):
        raise KernelError(OTHER)
    try:
        _drop()
        try:
            freed = kernel_care.take_away(kernel_root())
        except OSError as err:
            raise KernelError(f"The kernel could not be removed completely ({err}).") from err
        _found, _failed_at, _message = None, 0.0, "No kernel is installed."
    finally:
        _turn.release()
    _set("The kernel was removed; %d MB are free again." % freed, 0.0, False)
    return status()


def download(url: str, target: Path) -> None:
    def progress(done: int, total: int) -> None:
        go_on()
        if total:
            _set("Downloading the kernel.", min(0.9, done / total * 0.9))

    fetch.download(url, target, MAX_DOWNLOAD, progress, "the download is larger than the %d MB a kernel build can be" % (MAX_DOWNLOAD >> 20), kernel_root() / ".kernel.tar.gz.part")


def run_install(rec: dict, release: str, target: str) -> None:
    try:
        root = kernel_root()
        root.mkdir(parents=True, exist_ok=True)
        kernel_care.leftovers(root)
        work =Path(tempfile.mkdtemp(prefix=".p-", dir=root))
        try:
            archive = work / "kernel.tar.gz"
            download(str(rec["url"]).format(release=release, triple=target), archive)
            go_on()
            _set("Checking every file.", 0.92)
            unpacked = work / "u"
            unpacked.mkdir()
            with tarfile.open(archive) as bundle:
                bundle.extractall(unpacked, filter="data")
            folder = unpacked / str(rec["folder"]).format(release=release, triple=target)
            if not folder.is_dir():
                _set("The download does not hold the expected folder. Nothing was installed.", 0.0, False)
                return
            problem = verify_tree(folder, expected_files(rec, target))
            if problem:
                _set(f"{problem} Nothing was installed.", 0.0, False)
                return
            go_on()
            destination = root / release
            if destination.exists():
                shutil.rmtree(destination)
            os.replace(folder, destination)
            worker = destination / EXE
            if worker.is_file() and not sys.platform.startswith("win"):
                worker.chmod(0o755)
        finally:
            shutil.rmtree(work, ignore_errors=True)
        problem = settle(root, release, refresh)
        _set(problem or "Kernel installed.", 1.0, False)
    except kernel_care.Cancelled:
        _cancel.clear()
        fetch.discard(kernel_root() / ".kernel.tar.gz.part")
        _set("The download was cancelled. Nothing was installed.", 0.0, False)
    except Exception as err:
        _set(f"The kernel could not be installed ({err}). Nothing was installed.", 0.0, False)


def start_install() -> dict:
    with _lock:
        if _install["installing"]:
            return status()
        if config.is_android():
            _install["message"] = config.DESKTOP_ONLY.format(name="The modeling kernel")
            return status()
        rec = record()
        release = os.environ.get("FORMCAD_KERNEL_RELEASE", "").strip() or rec.get("release")
        target = triple()
        if not release or not expected_files(rec, target):
            _install["message"] = "No kernel build is published yet. Downloads come from the formai-binaries releases and are checked against the shipped record before they are installed."
            return status()
        if release != rec.get("release"):
            _install["message"] = f"Release {release} is not the one this app ships a record for ({rec.get('release')}). Nothing was installed."
            return status()
        _cancel.clear()
        _install.update(installing=True, progress=0.0, message="Starting the download.")
    threading.Thread(target=run_install, args=(rec, str(release), target), name="formcad-kernel-install", daemon=True).start()
    return status()
