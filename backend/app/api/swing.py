"""Swing radar (SPEC §18, N025). One settings row, written by the `swing_radar` job."""

from fastapi import APIRouter

from app import db

router = APIRouter()


@router.get("/swing/radar")
def radar() -> dict:
    try:
        return db.get_setting("swing_radar")
    except KeyError:
        return {"at": None, "rows": []}
