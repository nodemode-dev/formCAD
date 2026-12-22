import asyncio
import json
import os

ENGINE_HOST = "127.0.0.1:8290"


class Bridge:
    def __init__(self) -> None:
        self.app = None
        self.life = None
        self.sockets: dict = {}
        self.next = 1

    async def start(self, data_dir: str) -> dict:
        os.environ.setdefault("FORMCAD_DATA_DIR", data_dir)
        kernel = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "kernel", "formcad_kernel.py")
        if os.path.isfile(kernel):
            os.environ.setdefault("FORMCAD_KERNEL", "inprocess:" + kernel)
        from app.web import compat

        compat.install()
        from app import __version__, main
        from app.core import config
        from app.web import limits

        limits.apply(os.path.join(os.path.dirname(os.path.dirname(kernel)), "bim", "formcad_bim.py"))
        limits.tidy(str(config.autosave_dir()))
        self.app = main.app
        self.life = main.lifespan(self.app)
        await self.life.__aenter__()
        return {"version": __version__}

    def wants_ifc(self) -> bool:
        from app.web import bim_inproc

        return bim_inproc.wanted()

    def autosave(self) -> dict:
        from app.doc.service import service

        saved = service.saver.save_now()
        return {"saved": saved, "dirty": sum(1 for d in list(service.docs.values()) if d.dirty and d.state_id != d.autosaved_state)}

    def _headers(self, given: dict) -> list:
        from app.core import guard, window_key

        h = {str(k).lower(): str(v) for k, v in given.items() if str(k).lower() not in ("host", guard.HEADER, window_key.HEADER)}
        h["host"] = ENGINE_HOST
        h[guard.HEADER] = guard.TOKEN
        h[window_key.HEADER] = window_key.KEY
        return [(k.encode("latin-1"), v.encode("latin-1")) for k, v in h.items()]

    async def request(self, method: str, path: str, query: str, headers_json: str, body) -> tuple:
        raw = body.to_bytes() if hasattr(body, "to_bytes") else bytes(body or b"")
        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method.upper(), "scheme": "http", "path": path,
                 "raw_path": path.encode("utf-8"), "query_string": query.encode("latin-1"), "root_path": "", "headers": self._headers(json.loads(headers_json or "{}")),
                 "client": ("127.0.0.1", 0), "server": ("127.0.0.1", 8290)}
        sent = {"body": False}

        async def receive():
            if sent["body"]:
                await asyncio.sleep(3600)
                return {"type": "http.disconnect"}
            sent["body"] = True
            return {"type": "http.request", "body": raw, "more_body": False}

        out = {"status": 500, "headers": [], "body": []}

        async def send(msg):
            if msg["type"] == "http.response.start":
                out["status"] = msg["status"]
                out["headers"] = [[k.decode("latin-1"), v.decode("latin-1")] for k, v in msg.get("headers", [])]
            elif msg["type"] == "http.response.body":
                out["body"].append(bytes(msg.get("body", b"")))

        await self.app(scope, receive, send)
        return out["status"], json.dumps(out["headers"]), b"".join(out["body"])

    def socket_open(self, path: str, query: str, on_message, on_close) -> int:
        from app.core import guard, window_key

        sid = self.next
        self.next += 1
        inbox: asyncio.Queue = asyncio.Queue()
        self.sockets[sid] = inbox
        q = "&".join(p for p in (query, "token=" + guard.TOKEN, "key=" + window_key.KEY) if p)
        scope = {"type": "websocket", "asgi": {"version": "3.0"}, "http_version": "1.1", "scheme": "ws", "path": path, "raw_path": path.encode("utf-8"),
                 "query_string": q.encode("latin-1"), "root_path": "", "headers": self._headers({}), "client": ("127.0.0.1", 0), "server": ("127.0.0.1", 8290),
                 "subprotocols": []}
        inbox.put_nowait({"type": "websocket.connect"})

        async def receive():
            return await inbox.get()

        async def send(msg):
            if msg["type"] == "websocket.send":
                text = msg.get("text")
                if text is None and msg.get("bytes") is not None:
                    text = bytes(msg["bytes"]).decode("utf-8", "replace")
                if text is not None:
                    on_message(text)
            elif msg["type"] == "websocket.close":
                self.sockets.pop(sid, None)
                on_close(int(msg.get("code", 1000)))

        async def run():
            try:
                await self.app(scope, receive, send)
            finally:
                if self.sockets.pop(sid, None) is not None:
                    on_close(1000)

        asyncio.ensure_future(run())
        return sid

    def socket_send(self, sid: int, text: str) -> None:
        inbox = self.sockets.get(sid)
        if inbox is not None:
            inbox.put_nowait({"type": "websocket.receive", "text": text})

    def socket_close(self, sid: int) -> None:
        inbox = self.sockets.get(sid)
        if inbox is not None:
            inbox.put_nowait({"type": "websocket.disconnect", "code": 1000})


BRIDGE = Bridge()
