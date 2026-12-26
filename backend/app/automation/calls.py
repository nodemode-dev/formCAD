"""The calls agents have running, so that a cancelled one can be stopped: the work it does on a drawing ends and is taken back."""

import contextvars
import threading
import time

from app.core import busy

CURRENT: contextvars.ContextVar = contextvars.ContextVar("formcad_agent_call", default=None)
CANCELLED = "The call was cancelled. What it had not finished was taken back."
_lock = threading.Lock()
_running: dict = {}


class Cancelled(Exception):
    pass


class Call:
    def __init__(self, key: tuple):
        self.key = key
        self.thread = threading.get_ident()
        self.stop = threading.Event()
        self.over = threading.Event()
        self.path = ""
        self.job = None

    def _works(self, lock) -> bool:
        if lock.owner == self.thread:
            return True
        return bool(self.path) and lock.route == self.path and "/%s/" % lock.ident() in self.path + "/"

    def halt(self) -> None:
        while not self.over.is_set():
            for lock in list(busy._held.values()):
                if lock.owner and not lock.stopping and self._works(lock):
                    lock.stop()
            self.over.wait(0.05)


def begin(key: tuple) -> Call:
    call = Call(key)
    with _lock:
        _running[key] = call
    return call


def end(call: Call) -> None:
    call.over.set()
    with _lock:
        if _running.get(call.key) is call:
            del _running[call.key]


def cancel(key: tuple) -> bool:
    with _lock:
        call = _running.get(key)
    if call is None or call.stop.is_set():
        return False
    call.stop.set()
    threading.Thread(target=call.halt, name="formcad-cancel", daemon=True).start()
    return True


def stopped() -> bool:
    call = CURRENT.get()
    return call is not None and call.stop.is_set()


def check() -> None:
    if stopped():
        raise Cancelled(CANCELLED)


def wait(event, seconds: float) -> bool:
    """Waits for an event and gives up as soon as the call is cancelled."""
    call = CURRENT.get()
    if call is None:
        return event.wait(seconds)
    end_at = time.monotonic() + seconds
    while not event.wait(max(0.0, min(0.1, end_at - time.monotonic()))):
        if call.stop.is_set() or time.monotonic() >= end_at:
            return False
    return True
