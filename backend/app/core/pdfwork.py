"""PDF work in helper processes: a damaged or huge PDF can neither hold a lock of the engine nor run without end, because its process is stopped."""

import contextlib
import ctypes
import importlib
import os
import signal
import sys
import threading
import time

IDLE = 90.0
START = 60.0
QUICK = 30.0
LONG = 120.0


PDFIUM = threading.RLock()
_keys: dict = {}


class PdfError(ValueError):
    pass


class PdfSlow(PdfError):
    pass


class PdfLocked(PdfError):
    pass


def source(path: str) -> tuple:
    """The file and the password that was typed for it in this session; passwords are never written down."""
    return path, _keys.get(os.path.realpath(path), "")


def unlock(path: str, password: str) -> None:
    _keys[os.path.realpath(path)] = password


def limit_of(seconds: float) -> float:
    try:
        most = float(os.environ.get("FORMCAD_PDF_LIMIT", "") or 0.0)
    except ValueError:
        most = 0.0
    return min(seconds, most) if most > 0 else seconds


def run(task: str, *args, **kw):
    module, _, name = task.partition(":")
    return getattr(importlib.import_module(module), name)(*args, **kw)


def _own_process() -> bool:
    return os.environ.get("FORMCAD_PLATFORM") != "android" and sys.platform not in ("emscripten", "wasi")


def _said(err: BaseException) -> tuple:
    if isinstance(err, PdfLocked):
        return "locked", str(err)
    if isinstance(err, PdfError):
        return "said", str(err)
    if isinstance(err, MemoryError):
        return "said", "The PDF needs more memory than this computer can give it."
    if isinstance(err, OSError):
        return "said", "The file could not be read or written: %s" % (err.strerror or err)
    return "said", "The PDF is damaged or built in a way that is not read (%s)." % type(err).__name__


def _bound_memory() -> None:
    if not sys.platform.startswith("linux"):
        return
    with contextlib.suppress(Exception):
        import resource

        real = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
        most = max(2 << 30, int(real * 0.75))
        resource.setrlimit(resource.RLIMIT_AS, (most, most))


_here: list = []


def _serve(pipe) -> None:
    _here.append(True)
    with contextlib.suppress(Exception):
        signal.signal(signal.SIGINT, signal.SIG_IGN)
    with contextlib.suppress(Exception):
        null = os.open(os.devnull, os.O_RDWR)
        for fd in (0, 1, 2):
            os.dup2(null, fd)
    _bound_memory()
    end = [float("inf")]

    def watch() -> None:
        while True:
            time.sleep(1.0)
            if time.monotonic() > end[0]:
                os._exit(9)

    threading.Thread(target=watch, daemon=True).start()
    pipe.send(os.getpid())
    while True:
        try:
            job = pipe.recv()
        except (EOFError, OSError):
            return
        if job is None:
            return
        task, args, kw, limit = job
        end[0] = time.monotonic() + limit + 5.0
        try:
            out = ("ok", run(task, *args, **kw))
        except Exception as err:
            out = _said(err)
        end[0] = float("inf")
        try:
            pipe.send(out)
        except (OSError, EOFError):
            return


class _Helper:
    def __init__(self) -> None:
        import multiprocessing

        ctx = multiprocessing.get_context("spawn")
        self.pipe, far = ctx.Pipe()
        self.proc = ctx.Process(target=_serve, args=(far,), name="formcad-pdf", daemon=True)
        self.proc.start()
        far.close()
        self.since = time.monotonic()
        try:
            if not self.pipe.poll(START):
                raise EOFError
            self.pid = self.pipe.recv()
        except (EOFError, OSError):
            self.stop()
            raise PdfError("The helper program that reads PDF files did not start.")

    def stop(self) -> None:
        for quit_ in (self.pipe.close, self.proc.kill):
            with contextlib.suppress(Exception):
                quit_()
        with contextlib.suppress(Exception):
            self.proc.join(5.0)


MOST = max(2, min(4, os.cpu_count() or 2))
_turn = threading.Condition()
_idle: list = []
_count = {"all": 0, "heavy": 0, "reaper": False}


def _reap() -> None:
    while True:
        time.sleep(IDLE / 3.0)
        with _turn:
            old = [h for h in _idle if time.monotonic() - h.since > IDLE]
            for h in old:
                _idle.remove(h)
            _count["all"] -= len(old)
            if not _idle and not _count["all"]:
                _count["reaper"] = False
        for h in old:
            h.stop()
        with _turn:
            if not _count["reaper"]:
                return


def _take(heavy: bool, wait: float) -> _Helper:
    end = time.monotonic() + wait
    with _turn:
        while not ((_idle or _count["all"] < MOST) and (not heavy or _count["heavy"] < MOST - 1)):
            if not _turn.wait(max(0.0, end - time.monotonic())) and time.monotonic() >= end:
                raise PdfSlow("Other PDF work is still running. Try again when it is done.")
        if heavy:
            _count["heavy"] += 1
        helper = _idle.pop() if _idle else None
        if helper is None:
            _count["all"] += 1
        if not _count["reaper"]:
            _count["reaper"] = True
            threading.Thread(target=_reap, name="formcad-pdf-idle", daemon=True).start()
    if helper is not None and helper.proc.is_alive():
        return helper
    if helper is not None:
        helper.stop()
    try:
        return _Helper()
    except BaseException:
        with _turn:
            _count["all"] -= 1
            _count["heavy"] -= heavy
            _turn.notify_all()
        raise


def _give(helper: _Helper, heavy: bool, fit: bool) -> None:
    if not fit:
        helper.stop()
    with _turn:
        _count["heavy"] -= heavy
        if fit:
            helper.since = time.monotonic()
            _idle.append(helper)
        else:
            _count["all"] -= 1
        _turn.notify_all()


def loaded() -> None:
    for module in ("pypdfium2", "app.review.pdfread", "app.review.notes"):
        importlib.import_module(module)


def warm() -> bool:
    """Starts a helper in the background when none is there."""
    if not _own_process() or _here:
        return False
    with _turn:
        if _count["all"]:
            return False

    def work() -> None:
        with contextlib.suppress(PdfError):
            call("app.core.pdfwork:loaded")

    threading.Thread(target=work, name="formcad-pdf-warm", daemon=True).start()
    return True


def _slow(limit: float, doing: str) -> PdfSlow:
    return PdfSlow("%s took longer than %g seconds and was stopped. The PDF may be damaged or very large. Nothing was changed." % (doing, round(limit, 1)))


def call(task: str, *args, limit: float = QUICK, doing: str = "Reading the PDF", heavy: bool = False, **kw):
    """Run `module:function` on a PDF outside the engine's process and give back what it returns."""
    if _here:
        return run(task, *args, **kw)
    limit = limit_of(limit)
    if not _own_process():
        return _inside(task, args, kw, limit, doing)
    helper = _take(heavy, limit + 30.0)
    fit = False
    try:
        helper.pipe.send((task, args, kw, limit))
        if not helper.pipe.poll(limit):
            raise _slow(limit, doing)
        kind, value = helper.pipe.recv()
        fit = True
    except (EOFError, BrokenPipeError, ConnectionError):
        raise PdfError("%s failed: the PDF is damaged in a way that stopped the reader. Nothing was changed." % doing) from None
    finally:
        _give(helper, heavy, fit)
    if kind == "ok":
        return value
    raise (PdfLocked if kind == "locked" else PdfError)(value)


_one = threading.Lock()


def _inside(task: str, args: tuple, kw: dict, limit: float, doing: str):
    """Where no second process can be started: a thread that is told to stop at the limit."""
    out: list = []

    def work() -> None:
        try:
            out.append(("ok", run(task, *args, **kw)))
        except BaseException as err:
            out.append(_said(err))
        finally:
            _one.release()

    if not _one.acquire(timeout=limit + 30.0):
        raise PdfSlow("Other PDF work is still running. Try again when it is done.")
    t = threading.Thread(target=work, name="formcad-pdf", daemon=True)
    t.start()
    t.join(limit)
    if t.is_alive():
        ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_ulong(t.ident), ctypes.py_object(TimeoutError))
        t.join(2.0)
        raise _slow(limit, doing)
    kind, value = out[0]
    if kind == "ok":
        return value
    raise (PdfLocked if kind == "locked" else PdfError)(value)
