import asyncio
import concurrent.futures
import threading

DESKTOP_ONLY = ("formcad-autosave", "graph-shape-sweeper", "formcad-kernel-reader", "pty-", "formcad-control", "team-host", "formcad-local",
                "first-message-", "install-", "formcad-mesher-install", "formcad-bim-install", "formcad-dwg-install", "formcad-kernel-install")


def _later(fn) -> None:
    try:
        asyncio.get_event_loop().call_soon(fn)
    except RuntimeError:
        fn()


def _start(self) -> None:
    if getattr(self, "_web_started", False):
        raise RuntimeError("threads can only be started once")
    self._web_started = True
    if any(self.name.startswith(p) for p in DESKTOP_ONLY):
        self._web_done = True
        self._web_pending = False
        return
    self._web_done = False
    self._web_pending = True

    def go() -> None:
        if self._web_pending:
            self._web_pending = False
            try:
                self.run()
            finally:
                self._web_done = True

    _later(go)


def _is_alive(self) -> bool:
    return bool(getattr(self, "_web_started", False)) and not getattr(self, "_web_done", True)


def _join(self, timeout=None) -> None:
    if getattr(self, "_web_pending", False):
        self._web_pending = False
        try:
            self.run()
        finally:
            self._web_done = True


def _submit(self, fn, /, *args, **kwargs):
    fut = concurrent.futures.Future()

    def go() -> None:
        if not fut.set_running_or_notify_cancel():
            return
        try:
            fut.set_result(fn(*args, **kwargs))
        except BaseException as err:
            fut.set_exception(err)

    _later(go)
    return fut


async def _inline(func, *args, abandon_on_cancel=False, cancellable=None, limiter=None):
    return func(*args)


def install() -> None:
    import anyio.to_thread

    anyio.to_thread.run_sync = _inline
    threading.Thread.start = _start
    threading.Thread.is_alive = _is_alive
    threading.Thread.join = _join
    concurrent.futures.ThreadPoolExecutor.submit = _submit
