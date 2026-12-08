"""Ideas you skipped (SPEC §20.1): the graded star log, read in one query."""

from fastapi import APIRouter

from app import db
from app.signals import skipped

router = APIRouter()

ROWS = 200


def rows(conn) -> list[dict]:
    """Every star_log row with its strategy name, newest first (empty before migration 025)."""
    if not db.fetchone_if_table(conn, "SELECT 1 FROM star_log LIMIT 1"):
        return []
    return [dict(r) for r in conn.execute(
        "SELECT l.id, l.symbol, s.name AS strategy_name, l.starred_at, l.ref_date, l.unstarred_at, "
        "l.plan_entry, l.plan_stop, l.plan_target, l.outcome, l.entry_date, l.entry_fill, l.exit_date, "
        "l.exit_price, l.return_pct, l.last_bar FROM star_log l LEFT JOIN strategies s ON s.id=l.strategy_id "
        "ORDER BY l.starred_at DESC, l.id DESC"
    )]  # fmt: skip


@router.get("/trades/skipped")
def list_skipped() -> dict:
    with db.tx() as c:
        found = rows(c)
    return {"summary": skipped.summary(found), "rows": found[:ROWS]}
