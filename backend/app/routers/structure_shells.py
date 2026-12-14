from typing import Any, Optional

from fastapi import APIRouter
from pydantic import BaseModel

from app.building import model as bmodel
from app.routers.structure import _change, _get
from app.structure import frame as F
from app.structure import shell as SH

router = APIRouter(tags=["structure"])


class ShellSettings(BaseModel):
    on: Optional[bool] = None
    size: Optional[float] = None
    base: Optional[str] = None
    lines: Optional[list[dict[str, Any]]] = None
    openings: Optional[dict[str, list[list[list[float]]]]] = None
    exclude: Optional[list[str]] = None
    offsets: Optional[str] = None
    subgrade: Optional[float] = None
    roofs: Optional[bool] = None


def _view(S: dict) -> dict:
    return SH.settings(S) | {"supports_known": list(F.SUPPORTS), "offsets_known": list(SH.OFFSETS)}


@router.get("/docs/{doc_id}/structure/shells/settings")
def get_settings(doc_id: str) -> dict:
    return _get(doc_id, lambda S, doc: _view(S))


@router.put("/docs/{doc_id}/structure/shells/settings")
def put_settings(doc_id: str, body: ShellSettings) -> dict:
    def run(S, doc):
        cur = SH.settings(S)
        if body.on is not None:
            cur["on"] = bool(body.on)
        if body.size is not None:
            if not 50.0 <= body.size <= 5000.0:
                raise F.StructureError("The shell mesh size is 50 to 5000 mm.")
            cur["size"] = float(body.size)
        if body.base is not None:
            if body.base and body.base not in F.SUPPORTS:
                raise F.StructureError("A wall base is %s, or empty to follow the column bases." % ", ".join(F.SUPPORTS))
            cur["base"] = body.base
        if body.lines is not None:
            lines = []
            for ln in body.lines[:500]:
                try:
                    a = [float(v) for v in ln["a"]][:3]
                    b = [float(v) for v in ln["b"]][:3]
                except (KeyError, TypeError, ValueError):
                    raise F.StructureError("A line support is {a: [x, y, z], b: [x, y, z], kind}.")
                kind = str(ln.get("kind") or "pinned")
                if len(a) != 3 or len(b) != 3 or kind not in F.SUPPORTS:
                    raise F.StructureError("A line support is {a: [x, y, z], b: [x, y, z], kind} with kind %s." % ", ".join(F.SUPPORTS))
                lines.append({"a": a, "b": b, "kind": kind})
            cur["lines"] = lines
        if body.openings is not None:
            ops = {}
            for sid, polys in list(body.openings.items())[:2000]:
                good = [[[float(p[0]), float(p[1])] for p in poly] for poly in polys[:50] if len(poly) >= 3 and all(len(p) >= 2 for p in poly)]
                if len(good) != len(polys[:50]):
                    raise F.StructureError("A slab opening is a list of at least three [x, y] points.")
                if good:
                    ops[str(sid)[:40]] = good
            cur["openings"] = ops
        if body.exclude is not None:
            cur["exclude"] = [str(x)[:40] for x in body.exclude[:20000]]
        if body.offsets is not None:
            if body.offsets not in SH.OFFSETS:
                raise F.StructureError("Slab offsets are %s." % ", ".join(SH.OFFSETS))
            cur["offsets"] = body.offsets
        if body.subgrade is not None:
            if not 0.0 <= body.subgrade <= 1e6:
                raise F.StructureError("The subgrade modulus is 0 (off) to 1000000 kN/m3.")
            cur["subgrade"] = float(body.subgrade)
        if body.roofs is not None:
            cur["roofs"] = bool(body.roofs)
        S["shells"] = {k: cur[k] for k in SH.DEFAULTS}
        S["results"] = None
        return _view(S)

    return _change(doc_id, "STRUCTSHELLS", run)


@router.get("/docs/{doc_id}/structure/shells/model")
def shell_model(doc_id: str) -> dict:
    return _get(doc_id, lambda S, doc: SH.preview(bmodel.header(doc.drawing), S))


@router.get("/docs/{doc_id}/structure/shells/{rid}/summary")
def shell_summary(doc_id: str, rid: str) -> dict:
    return _get(doc_id, lambda S, doc: SH.summary(S, SH.record(S, rid)))


@router.get("/docs/{doc_id}/structure/shells/{rid}")
def shell_field(doc_id: str, rid: str, field: str = "w", top: bool = True) -> dict:
    return _get(doc_id, lambda S, doc: SH.field(S, SH.record(S, rid), field, top))
