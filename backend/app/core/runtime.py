import json
import logging
import os
import sys
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_NAME = "formcad-engine.log"
LOCK_NAME = "engine.lock"
LOG_BYTES = 1_048_576
LOG_KEEP = 3
STARTED = time.time()
_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"
_LOGGERS = ("formcad", "uvicorn", "uvicorn.error", "uvicorn.access")


class AlreadyRunning(RuntimeError):
    pass


def apply_switches(argv: list[str]) -> list[str]:
    rest: list[str] = []
    items = list(argv)
    valued = {"--user-data-dir": "FORMCAD_DATA_DIR", "--port": "FORMCAD_PORT", "--log-level": "FORMCAD_LOG_LEVEL", "--control-port": "FORMCAD_CONTROL_PORT"}
    flags = {"--portable": ("FORMCAD_PORTABLE", "1")}
    i = 0
    while i < len(items):
        arg = items[i]
        name, eq, value = arg.partition("=")
        if name in valued:
            if not eq:
                i += 1
                value = items[i] if i < len(items) else ""
            if value:
                os.environ[valued[name]] = value
        elif arg in flags:
            os.environ[flags[arg][0]] = flags[arg][1]
        else:
            rest.append(arg)
        i += 1
    return rest


def switches() -> dict:
    return {
        "portable": os.environ.get("FORMCAD_PORTABLE") == "1",
        "logLevel": os.environ.get("FORMCAD_LOG_LEVEL", "INFO").upper(),
    }


def log_path(data: Path) -> Path:
    folder = data / "Logs"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / LOG_NAME


def start_logging(data: Path) -> Path:
    path = log_path(data)
    reopened = any(h.get_name() == "formcad-file" and h.baseFilename == os.path.abspath(path) for h in logging.getLogger("formcad").handlers)
    stop_logging()
    try:
        size = int(os.environ.get("FORMCAD_LOG_BYTES", "") or LOG_BYTES)
    except ValueError:
        size = LOG_BYTES
    level = getattr(logging, os.environ.get("FORMCAD_LOG_LEVEL", "INFO").upper(), logging.INFO)
    handler = RotatingFileHandler(path, maxBytes=max(size, 1024), backupCount=LOG_KEEP, encoding="utf-8")
    handler.setFormatter(logging.Formatter(_FORMAT))
    handler.set_name("formcad-file")
    for name in _LOGGERS:
        log = logging.getLogger(name)
        log.addHandler(handler)
        if name == "formcad" or log.level == logging.NOTSET or log.level > level:
            log.setLevel(level)
    if not reopened:
        logging.getLogger("formcad").info("engine started, pid %s, data folder %s", os.getpid(), data)
    return path


def stop_logging() -> None:
    for name in _LOGGERS:
        log = logging.getLogger(name)
        for handler in list(log.handlers):
            if handler.get_name() == "formcad-file":
                log.removeHandler(handler)
                handler.close()


def _alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes

        kernel = ctypes.windll.kernel32
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        code = ctypes.c_ulong(0)
        try:
            known = kernel.GetExitCodeProcess(handle, ctypes.byref(code))
        finally:
            kernel.CloseHandle(handle)
        return not known or code.value == 259
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:
        with open(f"/proc/{pid}/stat") as handle:
            return handle.read().rpartition(")")[2].split()[0] != "Z"
    except (OSError, IndexError):
        return True


def born(pid: int) -> str:
    """When that process began, as the system writes it down; a later process with the same number has another. Empty where the system does not say."""
    try:
        if sys.platform == "win32":
            import ctypes

            kernel = ctypes.windll.kernel32
            kernel.OpenProcess.restype = ctypes.c_void_p
            handle = kernel.OpenProcess(0x1000, False, pid)
            if not handle:
                return ""
            times = [ctypes.c_ulonglong(0) for _ in range(4)]
            try:
                known = kernel.GetProcessTimes(ctypes.c_void_p(handle), *[ctypes.byref(t) for t in times])
            finally:
                kernel.CloseHandle(ctypes.c_void_p(handle))
            return str(times[0].value) if known else ""
        if sys.platform == "darwin":
            import subprocess

            told = subprocess.run(["/bin/ps", "-o", "lstart=", "-p", str(int(pid))], capture_output=True, text=True, timeout=5, env={"LC_ALL": "C", "TZ": "UTC"})
            return told.stdout.strip()
        with open(f"/proc/{int(pid)}/stat") as handle:
            return handle.read().rpartition(")")[2].split()[19]
    except Exception:
        return ""


_LEAVING: list = []


def before_leaving(fn) -> None:
    if fn not in _LEAVING:
        _LEAVING.append(fn)


STARTING_GRACE = 30.0
PORT_NAME = "engine.port"


def _answers(data: Path, pid: int) -> bool | None:
    try:
        info = json.loads((data / PORT_NAME).read_text(encoding="utf-8"))
        port = int(info.get("port", 0))
    except (OSError, ValueError, AttributeError, TypeError):
        return None
    if int(info.get("pid", 0) or 0) != pid or not 0 < port < 65536:
        return None
    import urllib.request

    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1.5) as res:
            body = json.loads(res.read(4096) or b"{}")
            return body.get("ok") is True and "version" in body
    except (OSError, ValueError, AttributeError, TypeError):
        return False


def _held_by_engine(data: Path, pid: int, started: float) -> bool:
    if not _alive(pid):
        return False
    answer = _answers(data, pid)
    if answer is not None:
        return answer
    return 0 <= time.time() - started < STARTING_GRACE


def claim(data: Path) -> Path:
    lock = data / LOCK_NAME
    try:
        record = json.loads(lock.read_text())
        held = int(record.get("pid", 0))
        started = float(record.get("started", 0) or 0)
        held_shell = int(record.get("shell", 0) or 0)
    except (OSError, ValueError, AttributeError, TypeError):
        held, started, held_shell = 0, 0.0, 0
    orphan = held_shell > 0 and not _alive(held_shell)
    if held and held != os.getpid() and not orphan and _held_by_engine(data, held, started):
        raise AlreadyRunning(f"FormCAD is already running on {data} (engine process {held}).")
    shell = os.environ.get("FORMCAD_SHELL_PID", "")
    mine = {"pid": os.getpid(), "started": int(STARTED)}
    if shell.isdigit() and int(shell) > 0:
        mine["shell"] = int(shell)
    lock.write_text(json.dumps(mine))
    return lock


def release(data: Path) -> None:
    for fn in list(_LEAVING):
        try:
            fn()
        except Exception:
            logging.getLogger("formcad").exception("a last step before leaving failed")
    lock = data / LOCK_NAME
    try:
        if int(json.loads(lock.read_text()).get("pid", 0)) == os.getpid():
            lock.unlink()
    except (OSError, ValueError, AttributeError):
        pass
