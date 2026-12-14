import base64
import os

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.core import outputs
from app.render import visualizer as V

router = APIRouter(tags=["visualizer"])


class SetupBody(BaseModel):
    url: str
    model: str = ""
    format: str = "images-edit"
    size: str = ""
    key: str = ""


class RenderBody(BaseModel):
    image: str
    prompt: str
    path: str = ""


def _fail(err: V.VisualizerError):
    raise HTTPException(err.status, str(err))


@router.get("/visualizer")
def get_settings() -> dict:
    return V.settings()


@router.put("/visualizer")
def put_settings(body: SetupBody) -> dict:
    try:
        return V.configure(body.model_dump())
    except V.VisualizerError as err:
        _fail(err)


@router.delete("/visualizer/key")
def forget_key() -> dict:
    return V.forget_key()


class SaveBody(BaseModel):
    image: str
    path: str


@router.post("/visualizer/render/save")
def save(body: SaveBody) -> dict:
    from app.cmd import barred

    try:
        data = base64.b64decode(body.image, validate=True)
    except ValueError:
        raise HTTPException(400, "The picture is not base64.")
    if not data.startswith(b"\x89PNG") and not data.startswith(b"\xff\xd8") and data[8:12] != b"WEBP":
        raise HTTPException(400, "The picture is not a PNG, JPEG or WebP image.")
    try:
        full = outputs.checked(body.path, (".png", ".jpg", ".jpeg", ".webp"), ".png")
    except outputs.OutputRefused as err:
        raise HTTPException(409, str(err))
    why = barred.path_refusal(full)
    if why:
        raise HTTPException(403, why)
    with open(full, "wb") as fh:
        fh.write(data)
    return {"path": full, "bytes": len(data)}


@router.post("/visualizer/render")
def render(body: RenderBody) -> dict:
    raw = body.image.split(",", 1)[-1] if body.image.startswith("data:") else body.image
    try:
        png = base64.b64decode(raw, validate=True)
    except ValueError:
        raise HTTPException(400, "The view picture is not base64.")
    try:
        out = V.render(png, body.prompt)
    except V.VisualizerError as err:
        _fail(err)
    res = {"image": base64.b64encode(out).decode(), "bytes": len(out)}
    if body.path:
        from app.cmd import barred

        try:
            full = outputs.checked(body.path, (".png", ".jpg", ".jpeg", ".webp"), ".png")
        except outputs.OutputRefused as err:
            raise HTTPException(409, str(err))
        why = barred.path_refusal(full)
        if why:
            raise HTTPException(403, why)
        with open(full, "wb") as fh:
            fh.write(out)
        os.chmod(full, 0o644)
        res["path"] = full
    return res
