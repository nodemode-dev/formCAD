from fastapi import APIRouter, HTTPException

from app.services import kernel

router = APIRouter(tags=["kernel"])


@router.get("/status")
def status() -> dict:
    return kernel.status()


@router.post("/wake")
def wake() -> dict:
    """Starts an installed kernel in the background, shortly before it is needed."""
    if kernel.status()["available"]:
        kernel.soon(0.0)
    return kernel.status()


@router.post("/install")
def install() -> dict:
    return kernel.start_install()


@router.post("/install/cancel")
def cancel() -> dict:
    return kernel.cancel_install()


@router.post("/remove")
def remove() -> dict:
    try:
        return kernel.remove()
    except kernel.KernelError as err:
        raise HTTPException(409, str(err)) from err
