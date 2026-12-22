import copy
import gc
import threading
from contextlib import contextmanager

ATOMS = frozenset((int, float, str, bool, type(None), bytes))
_gc_lock = threading.Lock()
_gc_state = {"depth": 0, "resume": False, "frozen": 0}
BULK = 40000
MAX_FREEZES = 200
THRESHOLD = 100000


def clone(v):
    t = type(v)
    if t in ATOMS:
        return v
    if t is list:
        return [x if type(x) in ATOMS else clone(x) for x in v]
    if t is dict:
        return {k: x if type(x) in ATOMS else clone(x) for k, x in v.items()}
    if t is tuple:
        return tuple([clone(x) for x in v])
    return copy.deepcopy(v)


def identical(a, b) -> bool:
    if a is b:
        return True
    t = type(a)
    if t is not type(b):
        return False
    if t is list or t is tuple:
        if len(a) != len(b):
            return False
        for x, y in zip(a, b):
            if x is not y and not identical(x, y):
                return False
        return True
    if t is dict:
        if len(a) != len(b):
            return False
        for (j, x), (k, y) in zip(a.items(), b.items()):
            if j != k or type(j) is not type(k) or x is not y and not identical(x, y):
                return False
        return True
    return False


@contextmanager
def no_collect():
    with _gc_lock:
        _gc_state["depth"] += 1
        if _gc_state["depth"] == 1 and gc.isenabled():
            _gc_state["resume"] = True
            gc.disable()
    try:
        yield
    finally:
        with _gc_lock:
            _gc_state["depth"] -= 1
            if _gc_state["depth"] == 0 and _gc_state["resume"]:
                _gc_state["resume"] = False
                if gc.get_count()[0] > BULK:
                    _gc_state["frozen"] += 1
                    if _gc_state["frozen"] > MAX_FREEZES:
                        _gc_state["frozen"] = 0
                        gc.unfreeze()
                    else:
                        gc.freeze()
                gc.enable()


def release_heap() -> None:
    with _gc_lock:
        if _gc_state["frozen"]:
            _gc_state["frozen"] = 0
            gc.unfreeze()


def tune() -> None:
    if gc.get_threshold()[0] and gc.get_threshold()[0] < THRESHOLD:
        gc.set_threshold(THRESHOLD, 50, 10)


tune()
