import mimetypes
import os

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from app.core import guard, reach
from app.core.outputs import OutputRefused, checked
from app.review import rfi as Q
from app.review import rfi_desk as D
from app.review import rfi_share as SH
from app.review import store as S
from app.review import submittal as SUB
from app.routers import review as RV
from app.routers.bim import _author

router = APIRouter(tags=["requests"])


class Body(BaseModel):
    model_config = {"extra": "allow"}


def values(body: Body) -> dict:
    return dict(body.model_extra or {})


def who_of(doc_id: str, v: dict) -> str:
    """The name that a person typed for themselves in this window. An agent always signs as an agent."""
    name = str(v.pop("who", "") or "").strip()[:120]
    return name if name and not guard.CALLER.get() else _author(doc_id)


def change(doc_id: str, label: str, fn) -> dict:
    def run(R, doc):
        out = fn(R, doc.drawing)
        Q.index(R)
        return out

    return RV.edit(doc_id, label, run)


def listing(doc_id: str, f: dict, me: str = "") -> dict:
    def run(R, doc):
        mine = me or _author(doc_id)
        path = SH.path_of(R)
        return {"rev": doc.rev, "me": mine, "items": [Q.view(R, x, mine) for x in Q.chosen(R, f, mine)], "summary": Q.summary(R, mine), "people": Q.people(R), "setup": {k: v for k, v in Q.setup(R).items() if k != "at"},
                "share": {"path": path, "there": bool(path) and os.path.isfile(path), "news": bool(path) and SH.stamp(path) != SH.SEEN.get(doc_id), "seen": doc_id in SH.SEEN},
                "words": {"stamps": list(SUB.STAMPS), "types": list(SUB.TYPES), "purposes": list(SUB.PURPOSES), "priorities": list(S.PRIORITY), "effects": list(Q.EFFECT)}}

    return RV.read(doc_id, run)


@router.get("/docs/{doc_id}/requests")
def get_all(doc_id: str, me: str = "") -> dict:
    return listing(doc_id, {}, me)


@router.post("/docs/{doc_id}/requests/find")
def find(doc_id: str, body: Body) -> dict:
    v = values(body)
    return listing(doc_id, v, str(v.pop("me", "") or ""))


def make(doc_id: str, v: dict) -> dict:
    who = who_of(doc_id, v)
    return change(doc_id, "REQUESTADD", lambda R, d: D.make(R, d, v, who))


@router.post("/docs/{doc_id}/requests")
def add(doc_id: str, body: Body) -> dict:
    return make(doc_id, values(body))


@router.put("/docs/{doc_id}/requests/setup")
def put_setup(doc_id: str, body: Body) -> dict:
    return change(doc_id, "REQUESTSETUP", lambda R, d: {k: v for k, v in Q.change_setup(R, values(body)).items() if k != "at"})


def alter(doc_id: str, key: str, v: dict) -> dict:
    who = who_of(doc_id, v)
    return change(doc_id, "REQUESTEDIT", lambda R, d: D.alter(R, d, key, v, who))


@router.patch("/docs/{doc_id}/requests/{key}")
def edit(doc_id: str, key: str, body: Body) -> dict:
    return alter(doc_id, key, values(body))


def step(doc_id: str, key: str, what: str, v: dict) -> dict:
    who = who_of(doc_id, v)
    return change(doc_id, "REQUESTSTEP", lambda R, d: D.act(R, d, key, what, v, who))


@router.post("/docs/{doc_id}/requests/{key}/do/{what}")
def do(doc_id: str, key: str, what: str, body: Body) -> dict:
    return step(doc_id, key, what, values(body))


@router.delete("/docs/{doc_id}/requests/{key}")
def remove(doc_id: str, key: str) -> dict:
    def run(R, d):
        x = Q.find(R, key)
        Q.remove(R, x)
        return {"id": x["id"]}

    return change(doc_id, "REQUESTREMOVE", run)


@router.get("/docs/{doc_id}/requests/{key}/letter")
def letter(doc_id: str, key: str) -> dict:
    return RV.read(doc_id, lambda R, d: Q.letter(R, Q.find(R, key)))


@router.get("/docs/{doc_id}/requests/{key}/files/{fid}")
def file(doc_id: str, key: str, fid: str) -> Response:
    def run(R, doc):
        f = next((f for f in Q.find(R, key)["files"] if f["id"] == fid), None)
        if f is None or f["kept"] not in doc.drawing.blobs:
            raise KeyError("That file is not in the project.")
        return f["name"], doc.drawing.blobs[f["kept"]]

    name, data = RV.read(doc_id, run)
    safe = "".join(c if c.isascii() and c.isalnum() or c in "._- " else "_" for c in name)
    kind = mimetypes.guess_type(name)[0] or ""
    shown = kind in ("image/png", "image/jpeg")
    return Response(data, media_type=kind if shown else "application/octet-stream", headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Content-Disposition": '%s; filename="%s"' % ("inline" if shown else "attachment", safe)})


@router.post("/docs/{doc_id}/requests/{key}/files/{fid}/save")
def save_file(doc_id: str, key: str, fid: str, body: Body) -> dict:
    v = values(body)

    def run(R, doc):
        f = next((f for f in Q.find(R, key)["files"] if f["id"] == fid), None)
        if f is None or f["kept"] not in doc.drawing.blobs:
            raise KeyError("That file is not in the project.")
        return doc.drawing.blobs[f["kept"]]

    data = RV.read(doc_id, run)
    full = os.path.abspath(os.path.expanduser(str(v.get("path") or "")))
    ext = os.path.splitext(full)[1].lower()
    _target(full, (ext,))
    with open(full, "wb") as fh:
        fh.write(data)
    return {"path": full}


def _target(path: str, kinds: tuple, default: str = "") -> str:
    try:
        full = checked(path, kinds, default)
    except OutputRefused as err:
        raise HTTPException(400, str(err))
    RV._guard(full)
    return full


def export(doc_id: str, v: dict) -> dict:
    path = _target(str(v.get("path") or ""), D.TYPES, ".pdf")
    R, ids, blobs = RV.read(doc_id, lambda R, doc: D.picked(R, doc.drawing, v, _author(doc_id)))
    try:
        with reach.host(RV._doc(doc_id)):
            return D.export(R, ids, blobs, v, path)
    except RV.FAILURES as err:
        RV._fail(err)
    except OSError as err:
        raise HTTPException(400, "The file could not be written: %s" % (err.strerror or err))


@router.post("/docs/{doc_id}/requests/export")
def write(doc_id: str, body: Body) -> dict:
    return export(doc_id, values(body))


@router.post("/docs/{doc_id}/requests/issues")
def issues(doc_id: str, body: Body) -> dict:
    """The requests as topics in Issues and checks; an answer changes the topic made for it before."""
    from app.bim import store as bstore
    from app.routers import bim as B

    v = values(body)

    def run(R, d):
        h = bstore.ensure(d)
        b = B._bcf(h)
        have = {t["guid"]: t for t in b["topics"]}
        told = {"added": 0, "updated": 0}
        for t in Q.topics(R, Q.chosen(R, v.get("filter"))):
            keep = have.get(t["guid"])
            if keep is None:
                b["topics"].append(t)
                told["added"] += 1
                continue
            own = {c["guid"] for c in t["comments"]}
            keep.update({k: t[k] for k in ("title", "description", "status", "priority", "assigned", "due", "labels")}, comments=t["comments"] + [c for c in keep.get("comments") or [] if c.get("guid") not in own])
            told["updated"] += 1
        if len(b["topics"]) > B.MAX_TOPICS:
            raise S.ReviewError("The project holds at most %d issues." % B.MAX_TOPICS)
        bstore.save(d, h)
        return told

    return change(doc_id, "REQUESTISSUES", run)


def share(doc_id: str, v: dict) -> dict:
    """Lays this project over the shared file. With a path it starts: the file is made when it is not there."""
    who = who_of(doc_id, v)
    R = RV.read(doc_id, lambda R, d: R)
    doc = RV._doc(doc_id)
    try:
        with reach.host(doc):
            path = D.shared_path(R, v)
            with SH.alone(path):
                job = D.share_ready(R, path)
                try:
                    out = RV.edit(doc_id, "REQUESTSHARE", lambda R, doc: D.share_join(R, doc.drawing, job, who, doc_id), undoable=False)
                except D.Same as same:
                    out = {"rev": doc.rev, "result": same.args[0]}
                D.share_done(job, doc_id)
                return out
    except RV.FAILURES as err:
        RV._fail(err)


@router.post("/docs/{doc_id}/requests/share")
def share_now(doc_id: str, body: Body) -> dict:
    return share(doc_id, values(body))


@router.delete("/docs/{doc_id}/requests/share/link")
def share_off(doc_id: str) -> dict:
    """This project goes on alone. The shared file stays as it is for the others."""
    def run(R, doc):
        desk = (R.pop("request_share", None) or {}).get("desk")
        if desk:
            SH.remember(desk, "")
        return {"path": ""}

    SH.SEEN.pop(doc_id, None)
    return RV.edit(doc_id, "REQUESTSHARE", run, undoable=False)


@router.get("/docs/{doc_id}/requests/share/state")
def share_state(doc_id: str) -> dict:
    def run(R, doc):
        path = SH.path_of(R)
        return {"path": path, "there": bool(path) and os.path.isfile(path), "news": bool(path) and SH.stamp(path) != SH.SEEN.get(doc_id)}

    return RV.read(doc_id, run)

