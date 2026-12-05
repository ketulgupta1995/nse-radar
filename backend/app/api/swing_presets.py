"""Swing strategy presets for the Backtests page (SPEC §18, N024). Reads a JSON file; no SQL."""

from fastapi import APIRouter

from app.backtest import swing_presets

router = APIRouter()


@router.get("/backtests/swing-presets")
def list_swing_presets() -> list[dict]:
    return swing_presets.load()
