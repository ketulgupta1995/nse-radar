"""Ideas you skipped (SPEC §20.1): the graded star log, read in one query."""

from fastapi import APIRouter

from app import db
from app.signals import skipped

router = APIRouter()

ROWS = 200


@router.get("/trades/skipped")
def list_skipped() -> dict:
    with db.tx() as c:
        found = skipped.load_rows(c)
    return {"summary": skipped.summary(found), "rows": found[:ROWS]}
