import hmac
import json
import os
import secrets
from urllib.parse import parse_qs

HEADER = "x-formcad-window-key"
INTERNAL_HEADER = "x-formcad-internal"
LINE = "formcad-window-key: "
TOKEN_LINE = "formcad-session-token: "
STDOUT_ENV = "FORMCAD_WINDOW_KEY_STDOUT"
OPEN_PATHS = {"/api/health", "/api/window/key"}
REFUSED = "Only the FormCAD window can do this. Agents reach FormCAD through /mcp, where you are asked first."
KEY = secrets.token_urlsafe(32)
INTERNAL = secrets.token_urlsafe(32)
STATE = {"claimed": False, "secondClaim": False}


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


def claim() -> str | None:
    if stdout_mode():
        return None
    if STATE["claimed"]:
        STATE["secondClaim"] = True
        return None
    STATE["claimed"] = True
    return KEY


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
        if valid(headers.get(HEADER)) or internal(headers.get(INTERNAL_HEADER)):
            await self.app(scope, receive, send)
            return
        if scope["type"] == "websocket":
            query = parse_qs(scope.get("query_string", b"").decode("latin-1"))
            if valid((query.get("key") or [None])[0]):
                await self.app(scope, receive, send)
                return
            await send({"type": "websocket.close", "code": 4403})
            return
        body = json.dumps({"detail": REFUSED}).encode("utf-8")
        await send({"type": "http.response.start", "status": 403, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})
