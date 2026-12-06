"""Markets page data (SPEC §19.8, N045): the macro strip, one precomputed settings row."""

from fastapi import APIRouter

from app.analytics import frames, summaries

router = APIRouter()


@router.get("/markets/macro")
def macro() -> dict:
    """`{at, as_of, tiles:[{key, label, last, change_1m_pct, spark, as_of}]}`; empty tiles before a build."""
    return frames.setting(summaries.MACRO_KEY) or summaries.empty_macro()
