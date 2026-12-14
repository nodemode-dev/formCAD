from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.knowledge import store as K

router = APIRouter(tags=["knowledge"])


class SpaceBody(BaseModel):
    name: str
    folder: str


class IndexBody(BaseModel):
    name: str = ""


def _run(fn):
    try:
        return fn()
    except K.KnowledgeError as err:
        raise HTTPException(400, str(err))
    except KeyError as err:
        raise HTTPException(404, str(err).strip("'\""))


@router.get("/knowledge")
def listing() -> dict:
    return _run(K.listing)


@router.post("/knowledge/spaces")
def add(body: SpaceBody) -> dict:
    return _run(lambda: K.add_space(body.name, body.folder))


@router.delete("/knowledge/spaces/{name}")
def remove(name: str) -> dict:
    return _run(lambda: K.remove_space(name))


@router.post("/knowledge/index")
def reindex(body: IndexBody) -> dict:
    return _run(lambda: K.index(body.name))


@router.get("/knowledge/search")
def search(q: str, space: str = "", limit: int = 10) -> dict:
    return _run(lambda: K.search(q, space, limit))


@router.get("/knowledge/read")
def read(path: str, part: int = -1) -> dict:
    return _run(lambda: K.read(path, part))
