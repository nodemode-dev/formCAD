import functools
import gc
import threading

_lock = threading.Lock()
_held = [0, False]


def steady(fn):
    """Runs a function that builds one large drawing without stopping for the collector of unreachable objects."""

    @functools.wraps(fn)
    def run(*args, **kwargs):
        with _lock:
            if not _held[0]:
                _held[1] = gc.isenabled()
                gc.disable()
            _held[0] += 1
        try:
            return fn(*args, **kwargs)
        finally:
            with _lock:
                _held[0] -= 1
                if not _held[0] and _held[1]:
                    gc.enable()

    return run
