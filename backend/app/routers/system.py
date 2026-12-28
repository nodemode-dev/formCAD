import os
import sys
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import PlainTextResponse

from app.cmd import barred
from app.core import config
from app.interchange import foreign
from app.services import bim, kernel
from app.sysvars import registry as sysvars

router = APIRouter(tags=["system"])

KINDS = {
    ".fcad": "project",
    ".dxf": "dxf",
    ".dwg": "dwg",
    ".step": "step",
    ".stp": "step",
    ".iges": "iges",
    ".igs": "iges",
    ".3dm": "3dm",
    **{ext: ext[1:] for ext in foreign.EXT},
    ".stl": "stl",
    ".3mf": "3mf",
    ".obj": "obj",
    ".svg": "svg",
    ".pdf": "pdf",
    ".ifc": "ifc",
    ".ifczip": "ifc",
    ".glb": "gltf",
    ".gltf": "gltf",
    ".ply": "ply",
    ".dwt": "dwt",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
}
MAX_ITEMS = 500
MAX_RECENT = 100
MAX_DEPTH = 4
NOTICES_CAP = 16 * 1024 * 1024


@router.get("/health")
def health() -> dict:
    return {"ok": True, "version": config.VERSION}


@router.get("/notices", response_class=PlainTextResponse)
def notices() -> PlainTextResponse:
    try:
        with open(config.notices_path(), encoding="utf-8") as handle:
            text = handle.read(NOTICES_CAP + 1)
    except OSError:
        raise HTTPException(404, detail="The third-party notices are not in this build")
    if len(text) > NOTICES_CAP:
        raise HTTPException(500, detail="The third-party notices file is larger than expected")
    return PlainTextResponse(text, headers={"Cache-Control": "no-store"})


@router.get("/capabilities")
def capabilities() -> dict:
    return {
        "version": config.VERSION,
        "platform": sys.platform,
        "dataDir": str(config.data_dir()),
        "dataDirSource": config.data_dir_source(),
        "kernel": kernel.describe(),
        "ifc": bim.offer(),
        "desktop": config.is_desktop(),
        "projectsDir": str(config.projects_dir()),
        "newDrawings": {"chosen": sysvars.chosen("MEASUREINIT"), "metric": bool(sysvars.session_value("MEASUREINIT"))},
    }


def listing(folder: Path, kinds: set[str] | None = None, limit: int = MAX_ITEMS) -> list[dict]:
    items: list[dict] = []
    base = folder.resolve()

    def walk(current: Path, depth: int) -> None:
        try:
            entries = sorted(current.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            return
        for entry in entries:
            if entry.name.startswith("."):
                continue
            if entry.is_dir():
                if depth < MAX_DEPTH:
                    walk(entry, depth + 1)
                continue
            kind = KINDS.get(entry.suffix.lower())
            if kind is None or (kinds is not None and kind not in kinds):
                continue
            try:
                info = entry.stat()
            except OSError:
                continue
            items.append({"name": entry.name, "path": str(entry), "size": info.st_size, "modified": info.st_mtime, "kind": kind})

    walk(base, 0)
    items.sort(key=lambda item: item["modified"], reverse=True)
    return items[:limit]


@router.get("/files/there")
def file_there(path: str) -> dict:
    """Whether a full path names something already, for the question before it is replaced."""
    if "\x00" in path or not os.path.isabs(os.path.expanduser(path)):
        raise HTTPException(400, detail="Give the full path of the file.")
    why = barred.path_refusal(os.path.expanduser(path))
    if why:
        raise HTTPException(403, detail=why)
    return {"there": os.path.lexists(os.path.expanduser(path))}


@router.get("/recent")
def recent() -> dict:
    from app.doc.service import service

    items: list[dict] = []
    for path in map(Path, service.recent()):
        kind = KINDS.get(path.suffix.lower())
        if kind is None or kind == "image":
            continue
        try:
            info = path.stat()
        except OSError:
            continue
        items.append({"name": path.name, "path": str(path), "size": info.st_size, "modified": info.st_mtime, "kind": kind})
    known = {item["path"] for item in items}
    rest = [item for item in listing(config.projects_dir(), {"project"}, MAX_RECENT) if item["path"] not in known]
    return {"items": (items + rest)[:MAX_RECENT]}


@router.get("/library")
def library() -> dict:
    return {"items": listing(config.projects_dir())}


@router.get("/outputs")
def outputs() -> dict:
    return {"items": listing(config.outputs_dir())}
