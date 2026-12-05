"""Swing radar (SPEC §18, N025). One settings row, written by the `swing_radar` job."""

from fastapi import APIRouter

from app.analytics import frames

router = APIRouter()


@router.get("/swing/radar")
def radar() -> dict:
    snap = frames.setting("swing_radar")  # one row, reused for the vercel cache TTL
    return snap if snap is not None else {"at": None, "rows": []}
