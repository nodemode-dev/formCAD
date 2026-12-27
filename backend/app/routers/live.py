from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.doc.document import CommandFailed
from app.doc.service import DocumentFault, service
from app.team import live, past, wire
from app.team.wire import TeamError
from app.vault import registry, remote
from app.vault.base import VaultError

router = APIRouter(tags=["team"])
live.watch()


class HostBody(BaseModel):
    project: str
    host: str = "127.0.0.1"
    port: int = 8295
    tls: Optional[bool] = None
    renew: bool = False


class JoinBody(BaseModel):
    url: str
    token: str = ""
    user: str = ""
    fingerprint: str = ""


class UrlBody(BaseModel):
    url: str


class OpenBody(BaseModel):
    url: str
    doc: str


class ShareBody(BaseModel):
    url: str
    name: str = ""


class IdsBody(BaseModel):
    ids: list[str] = Field(default=[], max_length=2000)


class LookBody(BaseModel):
    space: Optional[str] = Field(default=None, max_length=120)
    mode: Optional[str] = Field(default=None, max_length=10)
    at: Optional[list[float]] = Field(default=None, max_length=3)
    view: Optional[list[float]] = Field(default=None, max_length=3)
    cam: Optional[list[float]] = Field(default=None, max_length=10)
    edit: Optional[list[str]] = Field(default=None, max_length=50)


class VersionBody(BaseModel):
    name: str
    note: str = ""


class RevBody(BaseModel):
    rev: int = Field(ge=0)
    title: str = ""


class VaultDocBody(BaseModel):
    doc: str


class VaultLockBody(BaseModel):
    doc: str
    on: bool = True
    note: str = ""
    force: bool = False


def _doc(doc_id: str):
    try:
        return service.get(doc_id)
    except DocumentFault as err:
        raise HTTPException(err.status, err.message)


def _run(fn, *args) -> Any:
    try:
        return fn(*args)
    except TeamError as err:
        raise HTTPException(err.status if 400 <= err.status < 500 or err.status in (501, 503, 507) else 502, str(err))
    except VaultError as err:
        raise HTTPException(err.status, err.message)
    except CommandFailed as err:
        raise HTTPException(409, str(err))


@router.get("/team/host")
def host_status() -> dict:
    from app.team import host

    return host.status()


@router.post("/team/host")
def host_start(body: HostBody) -> dict:
    from app.team import host

    try:
        return host.start(body.project, body.host, body.port, body.tls, body.renew)
    except (ValueError, OSError) as err:
        raise HTTPException(400, str(err))


@router.delete("/team/host")
def host_stop() -> dict:
    from app.team import host

    return host.stop()


@router.get("/team/servers")
def servers() -> dict:
    return {"servers": [{k: r.get(k, "") for k in ("url", "user", "role")} for r in wire.servers()]}


@router.post("/team/join")
def join(body: JoinBody) -> dict:
    got = _run(wire.enter, body.url, body.token, body.user, body.fingerprint)
    live.rejoined(got["url"])
    return {k: v for k, v in got.items() if k != "cert"} | _run(wire.request, got["url"], "GET", "/live/docs")


@router.post("/team/docs")
def shared_docs(body: UrlBody) -> dict:
    url = _run(wire.clean, body.url)
    return _run(wire.request, url, "GET", "/live/docs")


@router.post("/team/open")
def open_shared(body: OpenBody) -> dict:
    return _run(live.open_shared, body.url, body.doc)


@router.get("/docs/{doc_id}/team")
def status(doc_id: str) -> dict:
    return live.status(_doc(doc_id))


@router.post("/docs/{doc_id}/team/share")
def share(doc_id: str, body: ShareBody) -> dict:
    return _run(live.share, _doc(doc_id), body.url, body.name.strip())


@router.post("/docs/{doc_id}/team/leave")
def leave(doc_id: str) -> dict:
    return _run(live.leave, _doc(doc_id))


@router.post("/docs/{doc_id}/team/look")
def look(doc_id: str, body: LookBody) -> dict:
    s = live.of(service.docs.get(doc_id)) if doc_id in service.docs else None
    if s is not None:
        s.look(body.model_dump(exclude_none=True))
    return {"people": len(s.peers) if s is not None else 0}


def _hold_ids(ids: list) -> list:
    return [i if i[:2] in ("e/", "t/", "h/") else "e/" + i if i.isdigit() else "h/BUILDING/elements/" + i for i in (x.strip() for x in ids) if i]


@router.post("/docs/{doc_id}/team/reserve")
def reserve(doc_id: str, body: IdsBody) -> dict:
    return _run(lambda: live.need(_doc(doc_id)).reserve(_hold_ids(body.ids), True))


@router.post("/docs/{doc_id}/team/release")
def release(doc_id: str, body: IdsBody) -> dict:
    return _run(lambda: live.need(_doc(doc_id)).reserve(_hold_ids(body.ids), False))


@router.get("/docs/{doc_id}/team/history")
def history(doc_id: str, before: int = 0, limit: int = 100) -> dict:
    return _run(past.history, _doc(doc_id), max(0, before), max(1, min(limit, 1000)))


@router.post("/docs/{doc_id}/team/versions")
def name_version(doc_id: str, body: VersionBody) -> dict:
    return _run(past.name_version, _doc(doc_id), body.name.strip(), body.note)


@router.get("/docs/{doc_id}/team/compare")
def compare(doc_id: str, older: int, newer: int = -1) -> dict:
    return _run(past.compare, _doc(doc_id), older, newer)


@router.post("/docs/{doc_id}/team/restore")
def restore(doc_id: str, body: RevBody) -> dict:
    return _run(past.restore, _doc(doc_id), body.rev)


@router.post("/docs/{doc_id}/team/copy")
def open_copy(doc_id: str, body: RevBody) -> dict:
    return _run(past.open_copy, _doc(doc_id), body.rev, body.title)


def _vault(vid: str):
    return _run(registry.get, vid)


@router.get("/vault/{vid}/remote")
def vault_status(vid: str) -> dict:
    return _run(remote.status, _vault(vid))


@router.post("/vault/{vid}/remote")
def vault_connect(vid: str, body: JoinBody) -> dict:
    return _run(remote.connect, _vault(vid), body.url, body.token, body.user, body.fingerprint)


@router.delete("/vault/{vid}/remote")
def vault_disconnect(vid: str) -> dict:
    return _run(remote.disconnect, _vault(vid))


@router.post("/vault/{vid}/remote/push")
def vault_push(vid: str, body: VaultDocBody) -> dict:
    return _run(remote.push, _vault(vid), body.doc)


@router.post("/vault/{vid}/remote/pull")
def vault_pull(vid: str, body: VaultDocBody) -> dict:
    return _run(remote.pull, _vault(vid), body.doc)


@router.post("/vault/{vid}/remote/lock")
def vault_lock(vid: str, body: VaultLockBody) -> dict:
    return _run(remote.lock, _vault(vid), body.doc, body.on, body.note, body.force)
