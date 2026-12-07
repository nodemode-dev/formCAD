from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from app.automation import agents

router = APIRouter(tags=["agents"])
WINDOW_ONLY = "Only the FormCAD window can change who may act on your drawings or answer an agent's request."
CLAIMED = "The window key was already given to a FormCAD window. Restart FormCAD to give it to this one."


class AgentSettings(BaseModel):
    choice: Optional[str] = None
    profile: Optional[str] = None
    headless: Optional[str] = None


class Answer(BaseModel):
    answer: str


def _is_window(request: Request) -> bool:
    return not request.scope.get("formcad_caller") and agents.window_ok(request.headers.get(agents.WINDOW_HEADER))


def _from_window(request: Request) -> None:
    if not _is_window(request):
        raise HTTPException(403, WINDOW_ONLY)


def _view(window: bool) -> dict:
    out = agents.state()
    if window:
        out["requests"] = agents.pending()
    return out


@router.post("/agents/window-key")
def window_key(request: Request) -> dict:
    if request.scope.get("formcad_caller") or not request.headers.get("origin"):
        raise HTTPException(403, WINDOW_ONLY)
    key = agents.claim_window_key()
    if key is None:
        raise HTTPException(409, CLAIMED)
    return {"key": key, "header": agents.WINDOW_HEADER}


@router.get("/agents")
def read(request: Request) -> dict:
    return _view(_is_window(request))


@router.put("/agents")
def write(body: AgentSettings, request: Request) -> dict:
    _from_window(request)
    changes = {k: v for k, v in body.model_dump().items() if v is not None}
    try:
        agents.update(changes)
    except agents.SettingError as err:
        raise HTTPException(400, str(err))
    return _view(True)


@router.post("/agents/consent/{rid}")
def answer(rid: str, body: Answer, request: Request) -> dict:
    _from_window(request)
    try:
        done = agents.answer(rid, body.answer)
    except agents.SettingError as err:
        raise HTTPException(400, str(err))
    if done is None:
        raise HTTPException(404, "That request is no longer waiting.")
    return done
