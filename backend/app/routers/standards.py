from fastapi import APIRouter, HTTPException

from app.cmd.commands import standards as C
from app.doc.service import DocumentFault, service
from app.standards.check import StandardsError

router = APIRouter(tags=["standards"])


class Reader:
    def __init__(self, doc):
        self.doc = doc
        self.d = doc.drawing


@router.get("/{doc_id}/standards")
def read_standards(doc_id: str) -> dict:
    """The drawing compared with the standard linked to it. Without one the path is empty."""
    try:
        doc = service.get(doc_id)
    except DocumentFault as err:
        raise HTTPException(err.status, err.message)
    with doc.lock:
        if not doc.drawing.header.get(C.FILE_KEY):
            return {"standard": "", "path": "", "problems": [], "count": 0, "names": {}}
        try:
            return C.report(Reader(doc), {})
        except StandardsError as err:
            raise HTTPException(400, str(err))
