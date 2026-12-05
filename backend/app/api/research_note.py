"""Research note (SPEC §18, N032): one stock's plain-language note, built from stored data."""

from fastapi import APIRouter, HTTPException

from app import db
from app.analytics import research_note

router = APIRouter()


@router.get("/research-note/{sym}")
def get_note(sym: str) -> dict:
    with db.read() as c:
        try:
            return research_note.build(sym, c)
        except KeyError:
            raise HTTPException(404, f"unknown symbol {sym.upper()}") from None
