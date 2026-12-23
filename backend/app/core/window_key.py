import hmac
import json
import os
import secrets
import threading
import time
from urllib.parse import parse_qs

HEADER = "x-formcad-window-key"
HANDOVER_HEADER = "x-formcad-handover"
INTERNAL_HEADER = "x-formcad-internal"
LINE = "formcad-window-key: "
TOKEN_LINE = "formcad-session-token: "
STDOUT_ENV = "FORMCAD_WINDOW_KEY_STDOUT"
OPEN_PATHS = {"/api/health", "/api/window/key"}
REFUSED = "Only the FormCAD window can do this. Agents reach FormCAD through /mcp, where you are asked first."
KEY = secrets.token_urlsafe(32)
INTERNAL = secrets.token_urlsafe(32)
STATE = {"claimed": False, "secondClaim": False}
GRACE = 3.0
_HAND = {"over": ""}
_ALIVE = {"sockets": 0, "seen": 0.0}
_LOCK = threading.Lock()


def stdout_mode() -> bool:
    return os.environ.get(STDOUT_ENV) == "1"


def _same(given, held: str) -> bool:
    return isinstance(given, str) and bool(given) and hmac.compare_digest(given.encode("utf-8"), held.encode("utf-8"))


def valid(given) -> bool:
    return _same(given, KEY)


def internal(given) -> bool:
    return _same(given, INTERNAL)


def held(headers) -> bool:
    return valid(headers.get(HEADER))


def brings_handover(path: str, method: str, given) -> bool:
    """A new page of the same browser has no session token yet; the secret the last page left there lets it ask."""
    return path == "/api/window/key" and method == "POST" and not stdout_mode() and _same(given, _HAND["over"])


def claim(handover: str = "") -> dict | None:
    """The key for the first page that asks, and after that only for a page that brings the handover secret the last
    page left in its browser, once that page is gone. `wait` is how long until it counts as gone, 0 while it is open."""
    global KEY
    if stdout_mode():
        return None
    with _LOCK:
        if STATE["claimed"]:
            if not _same(handover, _HAND["over"]):
                STATE["secondClaim"] = True
                return {"key": None, "wait": None}
            if _ALIVE["sockets"]:
                return {"key": None, "wait": 0.0}
            left = GRACE - (time.monotonic() - _ALIVE["seen"])
            if left > 0:
                return {"key": None, "wait": round(left, 2)}
            KEY = secrets.token_urlsafe(32)
        STATE["claimed"] = True
        _HAND["over"] = secrets.token_urlsafe(32)
        _ALIVE["seen"] = time.monotonic()
        return {"key": KEY, "handover": _HAND["over"]}


def _count(step: int) -> None:
    with _LOCK:
        _ALIVE["sockets"] += step
        _ALIVE["seen"] = time.monotonic()


def _needs_key(path: str) -> bool:
    return (path == "/api" or path.startswith("/api/")) and path not in OPEN_PATHS


class WindowKeyGuard:
    """Every /api route but the open ones answers only the window (its key), the engine's own in-process calls
    (the internal key), and macros and agent tabs whose scoped run token the outer guard already checked. The session
    token alone, which outside agents read from session.token, reaches /mcp and nothing else."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] not in ("http", "websocket") or not _needs_key(str(scope.get("path", ""))):
            await self.app(scope, receive, send)
            return
        if scope.get("formcad_caller") or (scope["type"] == "http" and scope.get("method") == "OPTIONS"):
            await self.app(scope, receive, send)
            return
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        if internal(headers.get(INTERNAL_HEADER)):
            await self.app(scope, receive, send)
            return
        if scope["type"] == "http" and valid(headers.get(HEADER)):
            _count(0)
            await self.app(scope, receive, send)
            return
        if scope["type"] == "websocket":
            query = parse_qs(scope.get("query_string", b"").decode("latin-1"))
            if valid(headers.get(HEADER)) or valid((query.get("key") or [None])[0]):
                _count(1)
                try:
                    await self.app(scope, receive, send)
                finally:
                    _count(-1)
                return
            await send({"type": "websocket.close", "code": 4403})
            return
        body = json.dumps({"detail": REFUSED}).encode("utf-8")
        await send({"type": "http.response.start", "status": 403, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})
