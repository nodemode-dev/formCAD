import asyncio

from anyio import to_thread
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.core import busy

router = APIRouter(tags=["events"])
THREADS = 80


class Hub:
    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()
        self.loop: asyncio.AbstractEventLoop | None = None
        self.tasks: set[asyncio.Task] = set()

    def bind(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop
        limiter = to_thread.current_default_thread_limiter()
        limiter.total_tokens = max(limiter.total_tokens, THREADS)

    def publish(self, message: dict) -> None:
        loop = self.loop
        if loop is None or loop.is_closed() or not self.clients:
            return
        loop.call_soon_threadsafe(self.schedule, message)

    def schedule(self, message: dict) -> None:
        task = asyncio.ensure_future(self.send(message))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def send(self, message: dict) -> None:
        for client in list(self.clients):
            try:
                await client.send_json(message)
            except Exception:
                self.clients.discard(client)


hub = Hub()


@router.get("/busy")
def busy_list() -> dict:
    """The drawings that a command, a rebuild or another job holds right now. Never waits."""
    return {"items": busy.running(0.0)}


@router.post("/busy/{doc_id}/stop")
def busy_stop(doc_id: str) -> dict:
    lock = busy.find(doc_id)
    return {"stopping": lock is not None and lock.stop()}


@router.websocket("/events")
async def events(socket: WebSocket) -> None:
    await socket.accept()
    hub.clients.add(socket)
    try:
        while True:
            await socket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        hub.clients.discard(socket)
