from fastapi import APIRouter, HTTPException

from app.services import updates

router = APIRouter(tags=["updates"])


@router.get("")
def last() -> dict:
    """What the last check found. Goes nowhere."""
    return updates.state()


@router.post("/check")
def check() -> dict:
    try:
        return updates.check()
    except updates.UpdateError as err:
        raise HTTPException(503, str(err)) from err
