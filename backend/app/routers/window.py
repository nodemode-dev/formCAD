from fastapi import APIRouter, HTTPException, Request

from app.automation import agents
from app.automation.views import window
from app.core import window_key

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


@router.post("/window/key")
def claim_key(request: Request) -> dict:
    if window_key.stdout_mode():
        raise HTTPException(404, "Not Found")
    if request.scope.get("formcad_caller") or not request.headers.get("origin"):
        raise HTTPException(403, window_key.REFUSED)
    if agents.HEADLESS["on"]:
        raise HTTPException(409, "FormCAD is running without its window, so there is no window to hand a key to.")
    key = window_key.claim()
    if key is None:
        raise HTTPException(409, "This engine already has its window. Close the other FormCAD page, or reload that one.")
    return {"key": key, "header": window_key.HEADER}


@router.get("/window/key")
def key_state(request: Request) -> dict:
    s = window_key.STATE
    return {"claimed": s["claimed"], "secondClaim": s["secondClaim"], "packaged": window_key.stdout_mode(), "held": window_key.held(request.headers)}
