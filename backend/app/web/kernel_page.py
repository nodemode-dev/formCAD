"""The modeling kernel in a page: where the engine may not start a program of its own, the window runs the WebAssembly kernel in
a worker of its own. That worker keeps one socket open; the engine's calls go out on it and the answers come back."""

import asyncio
import json
import os
import threading
import time
import uuid
from pathlib import Path

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

FOLDER = "kernel-web"
MANIFEST = "kernel-manifest.json"
ATTACH_WAIT = 90.0
FRESH = 10.0
BEGINS = 3
OFF = "3D modeling could not start on this device and stays off for now. Drawing in 2D works as before. The reason: %s."
PIECE = 1 << 20
CLOSED = "The 3D kernel of this window was closed. It starts again by itself."

router = APIRouter(prefix="/api/kernel/page", tags=["kernel"])


def carried(params, ticket: str) -> tuple:
    """The page has no view of the engine's folders, so every file a call names travels with it and what it writes comes back."""
    files: list[Path] = []

    def walk(value):
        if isinstance(value, dict):
            return {k: walk(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [walk(v) for v in value]
        if isinstance(value, str) and 1 < len(value) < 4096 and "\n" not in value and os.path.isabs(value):
            path = Path(value)
            try:
                named = path.is_file() or (path.suffix != "" and path.parent.is_dir() and not path.exists())
            except OSError:
                named = False
            if named:
                files.append(path)
                return "/carried/%s/%d/%s" % (ticket, len(files) - 1, path.name)
        return value

    return walk(params), files


class Job:
    def __init__(self, method: str, params: dict) -> None:
        self.id = uuid.uuid4().hex
        self.method = method
        self.params, self.files = carried(params, self.id)
        self.answer: dict | None = None
        self.done = threading.Event()


class Page:
    """One open socket. Jobs come from the engine's threads, everything else happens on the socket's own loop."""

    def __init__(self, loop) -> None:
        self.loop = loop
        self.jobs: asyncio.Queue = asyncio.Queue()
        self.closed = asyncio.Event()
        self.open = True
        self.job: Job | None = None
        self.lock = threading.Lock()

    def give(self, job: Job) -> None:
        self.tell(self.jobs.put_nowait, job)

    def tell(self, what, *args) -> None:
        try:
            self.loop.call_soon_threadsafe(what, *args)
        except RuntimeError:
            self.open = False

    def close(self) -> None:
        self.open = False
        self.tell(self.closed.set)
        job = self.job
        if job is not None:
            job.done.set()


class Desk:
    def __init__(self) -> None:
        self.turn = threading.Condition()
        self.page: Page | None = None
        self.wanted = False
        self.asked = False
        self.begun = 0
        self.trouble = ""
        self.told = 0.0

    def attach(self, page: Page) -> None:
        with self.turn:
            old, self.page = self.page, page
            self.trouble = ""
            self.turn.notify_all()
        if old is not None:
            old.close()

    def leave(self, page: Page | None, trouble: str = "") -> None:
        with self.turn:
            if page is None or self.page is page:
                self.page = None
                self.trouble = trouble[:300]
                self.told = time.monotonic()
            self.turn.notify_all()
        if page is not None:
            page.close()


DESK = Desk()


class PageWorker:
    def __init__(self, page: Page) -> None:
        self.page = page

    def alive(self) -> bool:
        return self.page.open and DESK.page is self.page

    def call(self, method: str, params: dict | None = None, timeout: float = 30.0):
        from app.services.kernel import KernelError, WorkerGone

        page = self.page
        with page.lock:
            if not self.alive():
                raise WorkerGone(CLOSED)
            job = Job(method, json.loads(json.dumps(params or {})))
            page.job = job
            try:
                page.give(job)
                heard = job.done.wait(timeout)
            finally:
                page.job = None
        if not heard:
            DESK.leave(page)
            raise KernelError("The 3D kernel did not answer %s in time (%.0f seconds). It was stopped and starts again by itself." % (method, timeout))
        if job.answer is None:
            raise WorkerGone(CLOSED)
        if "error" in job.answer:
            raise KernelError(str(job.answer["error"]))
        return job.answer.get("result")

    def stop(self) -> None:
        return None


def started(_command: list, _name: str, timeout: float) -> tuple[PageWorker, dict]:
    from app.routers.events import hub
    from app.services import kernel
    from app.services.kernel import KernelError

    ends = time.monotonic() + ATTACH_WAIT
    with DESK.turn:
        if DESK.trouble and time.monotonic() - DESK.told > FRESH:
            DESK.trouble = ""
        DESK.asked, DESK.begun = True, 0
    hub.publish({"type": "kernel", **kernel.status()})
    with DESK.turn:
        while DESK.page is None and not DESK.trouble and time.monotonic() < ends:
            DESK.turn.wait(1.0)
        DESK.asked = False
        page, trouble = DESK.page, DESK.trouble
    if page is None:
        raise KernelError(OFF % (trouble or "the window did not answer").rstrip("."))
    worker = PageWorker(page)
    return worker, worker.call("hello", timeout=max(timeout, 60.0))


def present(dist: str | os.PathLike) -> bool:
    return (Path(dist) / FOLDER / MANIFEST).is_file()


def install(dist: str | os.PathLike) -> bool:
    """Makes the page the home of the kernel. Without the kernel's files beside the window nothing changes."""
    if not present(dist):
        return False
    from app.core import config
    from app.services import kernel
    from app.web.limits import Stand

    where = str(Path(dist) / FOLDER)
    kernel.config = Stand(config, is_android=lambda: False)
    kernel.resolve = lambda: (["page:" + where], where, "page")
    kernel.started = started
    kernel.start_install = again
    kernel.triple = lambda: "aarch64-linux-android"
    DESK.wanted = True
    return True


def again() -> dict:
    """The kernel came with the app, so there is nothing to download: asking for it tries the start once more."""
    from app.services import kernel

    if kernel._failed_at:
        kernel._failed_at = 0.0
        DESK.trouble = ""
        threading.Thread(target=kernel._start, name="formcad-kernel-page", daemon=True).start()
    return kernel.status()


@router.get("/state")
def state() -> dict:
    return {"wanted": DESK.wanted, "asked": DESK.asked, "attached": DESK.page is not None, "folder": FOLDER}


@router.post("/begin")
def begin() -> dict:
    """The page asks before it loads the kernel. A page that was lost while loading it does not try for ever."""
    with DESK.turn:
        if not DESK.asked or DESK.page is not None or DESK.trouble:
            return {"go": False}
        DESK.begun += 1
        if DESK.begun <= BEGINS:
            return {"go": True}
    DESK.leave(None, "the window ran out of memory while it loaded the kernel")
    return {"go": False}


async def _send(ws: WebSocket, job: Job) -> None:
    files = [{"name": f.name, "size": f.stat().st_size if f.is_file() else -1} for f in job.files]
    await ws.send_text(json.dumps({"id": job.id, "method": job.method, "params": job.params, "files": files}))
    for path, entry in zip(job.files, files):
        left = entry["size"]
        if left <= 0:
            continue
        with path.open("rb") as src:
            while left > 0:
                piece = src.read(min(PIECE, left))
                if not piece:
                    piece = bytes(min(PIECE, left))
                left -= len(piece)
                await ws.send_bytes(piece)


async def _receive(ws: WebSocket, job: Job) -> dict:
    while True:
        said = json.loads(await ws.receive_text())
        if said.get("id") != job.id:
            continue
        if "file" not in said:
            return said
        n = int(said["file"])
        if not 0 <= n < len(job.files):
            raise ValueError("The page sent a file nobody asked for.")
        path, left = job.files[n], int(said["size"])
        part = path.with_name(path.name + ".part")
        with part.open("wb") as out:
            while left > 0:
                piece = await ws.receive_bytes()
                out.write(piece)
                left -= len(piece)
        os.replace(part, path)


async def _serve(ws: WebSocket, page: Page) -> None:
    while page.open:
        job = await page.jobs.get()
        await _send(ws, job)
        job.answer = await _receive(ws, job)
        job.done.set()


@router.websocket("/socket")
async def socket(ws: WebSocket) -> None:
    from app.services import kernel

    if not DESK.wanted:
        await ws.close(4404)
        return
    await ws.accept()
    page = Page(asyncio.get_running_loop())
    trouble = ""
    try:
        first = json.loads(await ws.receive_text())
        if first.get("trouble"):
            trouble = str(first["trouble"])
            DESK.leave(None, trouble)
            return
        DESK.attach(page)
        kernel._failed_at = 0.0
        threading.Thread(target=kernel._start, name="formcad-kernel-page", daemon=True).start()
        tasks = [asyncio.ensure_future(_serve(ws, page)), asyncio.ensure_future(page.closed.wait())]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
    except (WebSocketDisconnect, RuntimeError, ValueError, OSError):
        pass
    finally:
        DESK.leave(page, trouble)
        try:
            await ws.close()
        except RuntimeError:
            pass
