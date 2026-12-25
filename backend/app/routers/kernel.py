from fastapi import APIRouter

from app.services import kernel

router = APIRouter(tags=["kernel"])


@router.get("/status")
def status() -> dict:
    kernel.soon()
    return kernel.status()


@router.post("/install")
def install() -> dict:
    return kernel.start_install()
