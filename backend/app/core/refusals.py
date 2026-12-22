from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

NO_FILE = (FileNotFoundError, IsADirectoryError, NotADirectoryError, PermissionError)


async def _refused(_request: Request, err: Exception) -> JSONResponse:
    """A refusal a route did not catch itself is still an answer in plain words. An error that is not one of the
    engine's own is a fault and stays one."""
    if isinstance(err, NO_FILE):
        return JSONResponse({"detail": "The file cannot be read or written: %s." % (err.strerror or "it is not available")}, 400)
    if not type(err).__module__.startswith("app."):
        raise err
    status = getattr(err, "status", None)
    return JSONResponse({"detail": str(getattr(err, "message", "") or err)}, status if isinstance(status, int) and 400 <= status < 500 else 400)


async def _failed(_request: Request, err: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(err)}, 409)


def install(app: FastAPI) -> None:
    from app.doc.document import CommandFailed
    from app.doc.service import DocumentFault

    app.add_exception_handler(CommandFailed, _failed)
    for kind in (DocumentFault, ValueError, *NO_FILE):
        app.add_exception_handler(kind, _refused)
