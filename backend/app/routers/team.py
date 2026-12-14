from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.doc.service import DocumentFault, service as docs
from app.team import client as team

router = APIRouter(tags=["team"])


class JoinBody(BaseModel):
    url: str
    token: str
    user: str
    fingerprint: str = ""


class IdsBody(BaseModel):
    ids: list[str] = []


def _doc(doc_id: str):
    try:
        return docs.get(doc_id)
    except DocumentFault as err:
        raise HTTPException(err.status, err.message)


def _err(err: team.TeamError):
    raise HTTPException(err.status if err.status in (400, 401, 403, 409) else 503, str(err))


class HostBody(BaseModel):
    project: str
    host: str = "127.0.0.1"
    port: int = 8295
    tls: Optional[bool] = None


@router.get("/team/host")
def host_status() -> dict:
    from app.team import host

    return host.status()


@router.post("/team/host")
def host_start(body: HostBody) -> dict:
    from app.team import host

    try:
        return host.start(body.project, body.host, body.port, body.tls)
    except (ValueError, OSError) as err:
        raise HTTPException(400, str(err))


@router.delete("/team/host")
def host_stop() -> dict:
    from app.team import host

    return host.stop()


@router.get("/docs/{doc_id}/team")
def team_status(doc_id: str) -> dict:
    doc = _doc(doc_id)
    try:
        return team.status(doc.drawing)
    except team.TeamError as err:
        return {"linked": True, "error": str(err), **{k: v for k, v in (team.link(doc.drawing) or {}).items() if k != "cert"}}


@router.post("/docs/{doc_id}/team/join")
def team_join(doc_id: str, body: JoinBody) -> dict:
    doc = _doc(doc_id)
    with doc.lock:
        try:
            with doc.transaction("TEAMJOIN", undoable=False):
                from app.bim import store as bstore

                if not bstore.is_bim(doc.drawing):
                    bstore.ensure(doc.drawing)
                return team.join(doc.drawing, body.url.strip(), body.token.strip(), body.user.strip(), body.fingerprint.strip())
        except team.TeamError as err:
            _err(err)


@router.post("/docs/{doc_id}/team/leave")
def team_leave(doc_id: str) -> dict:
    doc = _doc(doc_id)
    with doc.lock:
        with doc.transaction("TEAMLEAVE", undoable=False):
            return team.leave(doc.drawing)


@router.post("/docs/{doc_id}/team/sync")
def team_sync(doc_id: str, wait: float = 0.0) -> dict:
    try:
        return team.pull(_doc(doc_id), min(max(wait, 0.0), 20.0))
    except team.TeamError as err:
        _err(err)


@router.post("/docs/{doc_id}/team/reserve")
def team_reserve(doc_id: str, body: IdsBody) -> dict:
    try:
        return team.reserve(_doc(doc_id).drawing, body.ids, True)
    except team.TeamError as err:
        _err(err)


@router.post("/docs/{doc_id}/team/release")
def team_release(doc_id: str, body: IdsBody) -> dict:
    try:
        return team.reserve(_doc(doc_id).drawing, body.ids, False)
    except team.TeamError as err:
        _err(err)
