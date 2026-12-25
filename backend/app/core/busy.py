"""Who holds a drawing, for how long, and what may go on meanwhile.

A thread that works on a drawing holds its lock. While that thread only waits for another program (the 3D kernel, the
mesher, the BIM worker, a converter) it lends the lock: Save and autosave may then read the drawing as it was before
the running command. A request of the window or an agent does not wait for ever: it says what it waits for, and a
person can stop the work."""

import contextlib
import contextvars
import sys
import threading
import time
import weakref

from fastapi import HTTPException

PATIENCE = 25.0
SAVE_PATIENCE = 0.8
READ_PATIENCE = 0.4
CROWD = 12
SHOWN_AFTER = 1.0
SLICE = 0.25
GUEST_LIMIT = 120.0
POOL = "AnyIO worker"
STOPPED = "The work was stopped. The drawing is as it was before."

ROUTE = contextvars.ContextVar("formcad_route", default="")
# The window asks again by itself for what it only reads, so such a request gives its connection back soon.
RETURNS = contextvars.ContextVar("formcad_returns", default=False)
ROUTES = {"plot": "Plot", "plots": "Plot", "export": "Export", "import": "Import", "scene": "3D view", "display": "Drawing view", "snapshot": "Reading the drawing", "views": "Drawing views",
          "interchange": "File exchange", "bim": "BIM work", "coord": "Clash check", "cam": "Machining", "sim": "Simulation", "part": "Part rebuild", "assembly": "Assembly", "xrefs": "Loading references", "mates": "Mates"}

_mine = threading.local()
_guard = threading.Lock()
_held: dict = {}
_crowd = 0
_watching = False


class Stopped(ValueError):
    pass


class Errand:
    """What one request met on its way: a worker that died under it, and whether it had changed a drawing before that."""

    __slots__ = ("gone", "committed")

    def __init__(self) -> None:
        self.gone = False
        self.committed = False


ERRAND: contextvars.ContextVar = contextvars.ContextVar("formcad_errand", default=None)


class Busy(HTTPException):
    def __init__(self, lock: "DocLock") -> None:
        self.what, self.seconds = lock.what(), int(lock.seconds())
        super().__init__(423, "%s is still running in %s (%d s). Wait for it or stop it, then try again." % (self.what, lock.title(), self.seconds), {"X-FormCAD-Busy": lock.ident()})

    def __str__(self) -> str:
        return self.detail


def _held_here() -> list:
    found = getattr(_mine, "locks", None)
    if found is None:
        found = _mine.locks = []
    return found


class DocLock:
    """A re-entrant lock that knows its holder and can be lent while the holder waits for another program."""

    def __init__(self, doc=None) -> None:
        self._lock = threading.RLock()
        self._turn = threading.Condition(threading.Lock())
        self._doc = weakref.ref(doc) if doc is not None else lambda: None
        self.owner = 0
        self.depth = 0
        self.since = 0.0
        self.turns = 0
        self.lends = 0
        self.guest = 0
        self.stopping = False
        self.breaker = None
        self.route = ""
        self.starts: dict = {}
        self.broken = ""

    def ident(self) -> str:
        return str(getattr(self._doc(), "id", ""))

    def title(self) -> str:
        return str(getattr(self._doc(), "name", "") or "the drawing")

    def what(self) -> str:
        doc = self._doc()
        name = doc.at_work().rstrip(". ") if doc is not None else ""
        if name:
            return name
        return next((ROUTES[part] for part in self.route.split("/") if part in ROUTES), "Other work")

    def seconds(self) -> float:
        return time.monotonic() - self.since if self.owner else 0.0

    def _entered(self) -> None:
        self.depth += 1
        if self.depth == 1:
            self.owner = threading.get_ident()
            self.since = time.monotonic()
            self.turns += 1
            self.route = ROUTE.get()
            _held_here().append(self)
            _held[id(self)] = self

    def mine(self) -> bool:
        return self.owner == threading.get_ident()

    def acquire(self, blocking: bool = True, timeout: float = -1) -> bool:
        if self._lock.acquire(False):
            self._entered()
            return True
        if not blocking:
            return False
        if timeout is not None and timeout >= 0:
            got = self._lock.acquire(True, timeout)
        elif threading.current_thread().name.startswith(POOL):
            got = self._in_the_queue()
        else:
            _watch()
            got = self._lock.acquire()
        if got:
            self._entered()
        return got

    def _in_the_queue(self) -> bool:
        global _crowd
        _watch()
        end = time.monotonic() + (SAVE_PATIENCE if ROUTE.get().endswith("/save") else READ_PATIENCE if RETURNS.get() else PATIENCE)
        soon = time.monotonic() + SAVE_PATIENCE
        with _guard:
            _crowd += 1
        try:
            while not self._lock.acquire(True, SLICE):
                now = time.monotonic()
                if now >= end or now >= soon and _crowd > CROWD:
                    raise Busy(self)
            return True
        finally:
            with _guard:
                _crowd -= 1

    def release(self) -> None:
        if not self.mine():
            raise RuntimeError("cannot release un-acquired lock")
        self.depth -= 1
        if self.depth == 0:
            self._left()
        self._lock.release()

    def _left(self) -> None:
        self.owner = 0
        self.stopping = False
        self.breaker = None
        self.starts = {}
        self.broken = ""
        here = _held_here()
        if self in here:
            here.remove(self)
        _held.pop(id(self), None)

    def __enter__(self) -> "DocLock":
        self.acquire()
        return self

    def __exit__(self, *_exc) -> None:
        self.release()

    def _release_save(self) -> int:
        depth = self.depth
        for _ in range(depth):
            self.release()
        return depth

    def _acquire_restore(self, depth: int) -> None:
        for _ in range(depth):
            self.acquire()

    @contextlib.contextmanager
    def soon(self, patience: float = SAVE_PATIENCE):
        """The lock within a moment, or the reason why not."""
        if not self.acquire(True, patience):
            _watch()
            raise Busy(self)
        try:
            yield self
        finally:
            self.release()

    @contextlib.contextmanager
    def reading(self, patience: float = SAVE_PATIENCE):
        """The lock itself, or the drawing at rest while its holder waits for another program."""
        end = time.monotonic() + patience
        got = self.acquire(False)
        while not got:
            with self._turn:
                if self.lends and not self.guest:
                    self.guest = threading.get_ident()
                    break
            if time.monotonic() >= end:
                _watch()
                raise Busy(self)
            got = self.acquire(True, 0.02)
        try:
            yield got
        finally:
            if got:
                self.release()
            else:
                with self._turn:
                    self.guest = 0
                    self._turn.notify_all()

    def _lend(self, breaker) -> None:
        with self._turn:
            self.lends += 1
            if breaker is not None:
                self.breaker = breaker

    def _take_back(self) -> None:
        with self._turn:
            self.lends -= 1
            if self.lends == 0:
                self.breaker = None
                self._turn.wait_for(lambda: not self.guest, GUEST_LIMIT)

    def stop(self) -> bool:
        """Asks the holder to stop; what it changed is taken back."""
        with self._turn:
            if not self.owner:
                return False
            self.stopping = True
            breaker = self.breaker
        if breaker is not None:
            breaker()
        return True

    def view(self) -> dict:
        return {"id": self.ident(), "name": self.title(), "what": self.what(), "seconds": round(self.seconds(), 1), "stopping": self.stopping}


def stopping() -> bool:
    return any(lock.stopping for lock in _held_here())


def check(error=Stopped) -> None:
    if stopping():
        raise error(STOPPED)


def lost(why: str) -> None:
    """A worker died, and with it all shapes or models this piece of work had made there. What follows would mix two starts of
    the worker, so the whole piece ends here and nothing of it is kept."""
    for lock in _held_here():
        lock.broken = lock.broken or why
    errand = ERRAND.get()
    if errand is not None:
        errand.gone = True


def intact(worker: str, start: int, why: str, error=Stopped) -> None:
    """Raises when this piece of work has already met another start of the same worker."""
    for lock in _held_here():
        if lock.broken or lock.starts.setdefault(worker, start) != start:
            lost(why)
            raise error(lock.broken)


def committed() -> None:
    errand = ERRAND.get()
    if errand is not None:
        errand.committed = True


@contextlib.contextmanager
def lent(breaker=None):
    """Around the time a thread only waits for another program. `breaker` ends that wait from outside."""
    mine = list(_held_here())
    for lock in mine:
        lock._lend(breaker)
    _watch()
    try:
        yield
    finally:
        for lock in reversed(mine):
            lock._take_back()


def in_turn(gate, timeout: float, error=Stopped) -> bool:
    """Waits for a worker that serves another drawing; a stop ends the wait."""
    if sys.platform == "emscripten":
        return gate.acquire(False)
    end = time.monotonic() + timeout
    while not gate.acquire(timeout=max(0.0, min(SLICE, end - time.monotonic()))):
        check(error)
        if time.monotonic() >= end:
            return False
    return True


def running(least: float = SHOWN_AFTER) -> list:
    return [lock.view() for lock in list(_held.values()) if lock.owner and lock.seconds() >= least]


def find(doc_id: str):
    return next((lock for lock in list(_held.values()) if lock.ident() == doc_id), None)


def _watch() -> None:
    global _watching
    if _watching or sys.platform == "emscripten":
        return
    with _guard:
        if _watching:
            return
        _watching = True
    threading.Thread(target=_tell, name="formcad-busy", daemon=True).start()


def _tell() -> None:
    """Keeps the window's list of running jobs true, and rests when nothing runs."""
    global _watching
    from app.doc import events

    shown: dict = {}
    idle = 0
    try:
        while idle < 20:
            time.sleep(SLICE)
            now = {row["id"]: row for row in running() if row["id"]}
            for ident, row in now.items():
                key = (row["what"], row["stopping"])
                if shown.get(ident) != key:
                    shown[ident] = key
                    events.publish({"type": "job", "id": "busy-" + ident, "doc": ident, "stop": True, "state": "running", "label": "%s: %s" % (row["name"], row["what"]), "message": "Stopping" if row["stopping"] else ""})
            for ident in [i for i in shown if i not in now]:
                del shown[ident]
                events.publish({"type": "job", "id": "busy-" + ident, "doc": ident, "state": "done"})
            idle = 0 if now or _held else idle + 1
    finally:
        _watching = False


class SecondTry:
    """A request that lost its worker before it changed anything runs once more with the new worker. The person notices a
    short pause instead of an error. Lines typed into an open command are left out, because the command has ended."""

    LIMIT = 4 << 20

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        path = scope.get("path", "")
        length = next((v for k, v in scope.get("headers") or [] if k == b"content-length"), b"0")
        if scope["type"] != "http" or not path.startswith("/api/") or path.endswith("/input") or not length.isdigit() or int(length) > self.LIMIT:
            await self.app(scope, receive, send)
            return
        read: list = []

        async def reading():
            message = await receive()
            if message["type"] == "http.request":
                read.append(message)
            return message

        errand = Errand()
        dropped = False

        async def sending(message) -> None:
            nonlocal dropped
            if message["type"] == "http.response.start" and errand.gone and not errand.committed:
                dropped = True
            if not dropped:
                await send(message)

        mark = ERRAND.set(errand)
        try:
            await self.app(dict(scope), reading, sending)
        finally:
            ERRAND.reset(mark)
        if dropped:
            left = iter(read)

            async def again():
                return next(left, None) or await receive()

            await self.app(scope, again, send)
