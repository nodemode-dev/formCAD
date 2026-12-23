"""Draws building views, each once. A view may take many seconds, so a thread of its own does it on a copy of the building while
the document stays free; whoever needs the same view meanwhile waits for that one drawing."""

import logging
import threading
import time
from collections import OrderedDict

from app.building import hlr
from app.building.drawings import DrawingError
from app.building.model import BuildingError

ROOM = 384 * 1024 * 1024
KEEP = 24
_guard = threading.Lock()
_kept: "OrderedDict[tuple, tuple]" = OrderedDict()
_jobs: dict = {}
_queue: list = []
_total = 0
_worker: threading.Thread | None = None


class Dropped(Exception):
    pass


class Job:
    def __init__(self, key: tuple, make, doc_id: str = ""):
        self.key, self.make, self.doc_id = key, make, doc_id
        self.over = threading.Event()
        self.part, self.gone, self.running = 0.0, False, False

    def tell(self, part: float) -> None:
        self.part = part
        if self.gone:
            raise Dropped()


def _weight(got) -> int:
    if isinstance(got, Exception):
        return 400
    return sum(420 + 130 * len(p.get("pts") or ()) for p in got[0])


def _keep(key: tuple, got) -> None:
    global _total
    size = _weight(got)
    with _guard:
        old = _kept.pop(key, None)
        _total += size - (old[1] if old else 0)
        _kept[key] = (got, size)
        while _total > ROOM and len(_kept) > KEEP:
            _total -= _kept.popitem(last=False)[1][1]


def known(key: tuple) -> bool:
    return key in _kept


def busy(key: tuple) -> bool:
    return key in _jobs


def _finish(job: Job) -> None:
    with _guard:
        if _jobs.get(job.key) is job:
            del _jobs[job.key]
    job.over.set()


def _draw(job: Job):
    hlr.WATCH.tell = job.tell
    try:
        got = job.make()
    except DrawingError as err:
        got = err
    finally:
        hlr.WATCH.tell = None
    _keep(job.key, got)
    return got


def body(key: tuple, make):
    """The drawing kept under a key, made now when it is not there yet."""
    while True:
        with _guard:
            hit = _kept.get(key)
            if hit is not None:
                _kept.move_to_end(key)
                got = hit[0]
                break
            job = _jobs.get(key)
            mine = job is None or not job.running
            if mine:
                if job is not None:
                    _queue.remove(job)
                else:
                    job = _jobs[key] = Job(key, make)
                job.running = True
        if not mine:
            job.over.wait()
            continue
        try:
            got = _draw(job)
            break
        except Dropped:
            continue
        finally:
            _finish(job)
    if isinstance(got, Exception):
        raise DrawingError(str(got))
    return got


def want(doc_id: str, state: str, jobs: list) -> None:
    """Asks for views, given as pairs of a key and what makes it. They come before those asked for earlier; those of an
    earlier state of the same document are given up."""
    global _worker
    with _guard:
        for old in list(_jobs.values()):
            if old.doc_id == doc_id and old.key[0] != state:
                old.gone = True
                if not old.running:
                    _queue.remove(old)
                    del _jobs[old.key]
                    old.over.set()
        fresh = []
        for key, make in jobs:
            job = _jobs.get(key)
            if job is None and key not in _kept:
                job = _jobs[key] = Job(key, make, doc_id)
            elif job is None or job.running:
                continue
            else:
                _queue.remove(job)
            fresh.append(job)
        _queue[:0] = fresh
        if _queue and _worker is None:
            _worker = threading.Thread(target=_work, name="building-views", daemon=True)
            _worker.start()


def _work() -> None:
    global _worker
    while True:
        with _guard:
            if not _queue:
                _worker = None
                return
            job = _queue.pop(0)
            job.running = True
        try:
            _draw(job)
        except Dropped:
            pass
        except (BuildingError, ValueError, KeyError) as err:
            _keep(job.key, DrawingError(str(err.args[0]) if err.args else "This view cannot be drawn."))
        except Exception:
            logging.getLogger("formcad").exception("A building view could not be drawn.")
            _keep(job.key, DrawingError("This view cannot be drawn."))
        finally:
            _finish(job)


def wait(keys: list, seconds: float) -> bool:
    """Waits until none of the views is being drawn; False when the time is over first."""
    end = time.monotonic() + seconds
    for key in keys:
        job = _jobs.get(key)
        if job is not None and not job.over.wait(max(0.0, end - time.monotonic())):
            return False
    return True


def part(keys: list) -> float:
    """How far the view is that is being drawn now."""
    return max((job.part for job in (_jobs.get(k) for k in keys) if job is not None), default=0.0)
