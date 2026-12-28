import json

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response

from app.automation import agents
from app.automation import mcp as protocol
from app.core import shelf

shelf.install()

router = APIRouter(tags=["mcp"])
MAX_BODY = 8 * 1024 * 1024
HEADER_MISMATCH = -32020
META_CLIENT = "io.modelcontextprotocol/clientInfo"


def _mismatch(message: str) -> JSONResponse:
    return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": HEADER_MISMATCH, "message": message}}, status_code=400)


def _process(text: str, version: str, mode: str = "core", profile: str = "standard", who: agents.Caller | None = None, tab: bool = False) -> str | None:
    return protocol.Server(mode, profile, who.name if who else "", tab, who).handle_text(text, version or "2025-03-26")


def _said_name(text: str) -> tuple:
    """The name in the message itself, and whether the message opens a connection."""
    if '"initialize"' not in text and META_CLIENT not in text:
        return "", False
    try:
        msg = json.loads(text)
        params = msg.get("params") or {}
        info = params.get("clientInfo") or (params.get("_meta") or {}).get(META_CLIENT) or {}
        return str(info.get("name") or ""), msg.get("method") == "initialize"
    except (AttributeError, ValueError):
        return "", False


@router.post("/mcp")
async def post(request: Request) -> Response:
    raw = await request.body()
    if len(raw) > MAX_BODY:
        return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "The message is too large."}}, status_code=413)
    version = request.headers.get("mcp-protocol-version", "")
    text = raw.decode("utf-8", "replace")
    if version == protocol.MODERN:
        try:
            msg = json.loads(text)
        except ValueError:
            msg = None
        if isinstance(msg, dict):
            method = msg.get("method")
            if request.headers.get("mcp-method") != method:
                return _mismatch("The Mcp-Method header must match the request method.")
            if method in ("tools/call", "prompts/get"):
                name = (msg.get("params") or {}).get("name")
                if request.headers.get("mcp-name") != name:
                    return _mismatch("The Mcp-Name header must match the request name.")
    elif version and version not in protocol.SUPPORTED:
        return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": protocol.UNSUPPORTED_VERSION, "message": "Unsupported protocol version.", "data": {"supported": list(protocol.SUPPORTED), "requested": version}}}, status_code=400)
    tab = request.scope.get("formcad_caller") == "macro"
    try:
        profile = agents.choose_profile(request.headers.get(agents.PROFILE_HEADER) or request.query_params.get("profile") or "", tab)
    except agents.SettingError as err:
        return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": protocol.INVALID_PARAMS, "message": str(err)}}, status_code=400)
    said, opens = _said_name(text)
    who = agents.caller(request.headers, said)
    wanted = request.query_params.get("tools")
    mode = wanted if wanted in ("all", "more") else "core"
    reply = await run_in_threadpool(_process, text, version, mode, profile, who, tab)
    if reply is None:
        return Response(status_code=202)
    headers = {agents.SESSION_HEADER: agents.open_session(who.name)} if opens and not tab and not request.headers.get(agents.LINK_HEADER) else None
    return Response(content=reply, media_type="application/json", headers=headers)


@router.get("/mcp")
async def not_a_stream() -> Response:
    return Response(status_code=405, headers={"Allow": "POST"})


@router.delete("/mcp")
async def no_sessions() -> Response:
    return Response(status_code=405, headers={"Allow": "POST"})
