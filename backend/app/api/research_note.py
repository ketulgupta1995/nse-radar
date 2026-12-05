"""Research note (SPEC §18, N032): one stock's plain-language note, built from stored data."""

from fastapi import APIRouter, HTTPException

from app import db
from app.analytics import frames, research_note

router = APIRouter()


@router.get("/research-note/{sym}")
def get_note(sym: str) -> dict:
    def build() -> dict:
        with db.read() as c:
            return research_note.build(sym, c)

    try:  # built from daily data: reused for the vercel cache TTL (a KeyError is never cached)
        return frames.memo(f"research_note:{sym.upper()}", build)
    except KeyError:
        raise HTTPException(404, f"unknown symbol {sym.upper()}") from None
