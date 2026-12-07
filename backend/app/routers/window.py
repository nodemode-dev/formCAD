from fastapi import APIRouter, HTTPException, Request

from app.automation.views import window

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
