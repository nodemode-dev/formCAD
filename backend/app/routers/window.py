import os

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from app.automation import agents
from app.automation.views import window
from app.core import dropped, guard, window_key

router = APIRouter(tags=["window"])
MAX_BODY = 32 << 20


@router.post("/window/replies/{rid}")
async def reply(rid: str, request: Request) -> dict:
    raw = await request.body()
    if len(raw) > MAX_BODY:
        raise HTTPException(413, "The reply is too large.")
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(400, "The reply is not JSON.")
    if not isinstance(body, dict):
        raise HTTPException(400, "The reply is a JSON object.")
    if not window.answer(rid, body):
        raise HTTPException(404, "Nothing is waiting for that reply.")
    return {"ok": True}


@router.post("/window/drop")
async def drop(request: Request, group: str, name: str) -> dict:
    if request.scope.get("formcad_caller"):
        raise HTTPException(403, window_key.REFUSED)
    try:
        path = dropped.place(group, name)
    except ValueError as err:
        raise HTTPException(400, str(err))
    size = 0
    try:
        with open(path, "wb") as f:
            async for chunk in request.stream():
                size += len(chunk)
                if size > dropped.MAX_FILE:
                    raise HTTPException(413, "This file is larger than 1 GB. Use Open instead of dropping it.")
                f.write(chunk)
    except OSError as err:
        os.path.exists(path) and os.remove(path)
        raise HTTPException(507, "The dropped file could not be kept: %s." % (err.strerror or "the disk refused it"))
    except HTTPException:
        os.remove(path)
        raise
    return {"path": path, "size": size}


@router.post("/window/key", response_model=None)
def claim_key(request: Request) -> dict | JSONResponse:
    if window_key.stdout_mode():
        raise HTTPException(404, "Not Found")
    if request.scope.get("formcad_caller") or not request.headers.get("origin"):
        raise HTTPException(403, window_key.REFUSED)
    if agents.HEADLESS["on"]:
        raise HTTPException(409, "FormCAD is running without its window, so there is no window to hand a key to.")
    got = window_key.claim(request.headers.get(window_key.HANDOVER_HEADER) or "") or {}
    if got.get("key"):
        return {"key": got["key"], "header": window_key.HEADER, "handover": got["handover"], "token": guard.TOKEN}
    if got.get("wait") is None:
        raise HTTPException(409, "This engine already has its window, and this page did not come from it. Use that page, open a new one in the same browser after closing it, or restart FormCAD.")
    return JSONResponse({"detail": "FormCAD is open in another tab. Close that tab, and this one takes over.", "wait": got["wait"]}, 409)


@router.get("/window/key")
def key_state(request: Request) -> dict:
    s = window_key.STATE
    return {"claimed": s["claimed"], "secondClaim": s["secondClaim"], "packaged": window_key.stdout_mode(), "held": window_key.held(request.headers)}
