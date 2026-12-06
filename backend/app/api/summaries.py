"""Precomputed stock summary and Home snapshot: one-row reads plus a few tiny live ones (SPEC §19.4)."""

import json

from fastapi import APIRouter, HTTPException

from app import db
from app.analytics import frames, summaries

router = APIRouter()


def _unseen(c, symbol: str | None = None) -> int:
    if symbol is None:
        return c.execute("SELECT COUNT(*) FROM alerts WHERE seen_at IS NULL").fetchone()[0]
    return c.execute("SELECT COUNT(*) FROM alerts WHERE seen_at IS NULL AND symbol=?", (symbol,)).fetchone()[
        0
    ]


@router.get("/symbols/{sym}/summary")
def summary(sym: str) -> dict:
    sym = sym.upper()
    with db.tx() as c:
        row = db.fetchone_if_table(c, "SELECT as_of, data FROM symbol_summary WHERE symbol=?", (sym,))
        known = row is not None or c.execute("SELECT 1 FROM symbols WHERE symbol=?", (sym,)).fetchone()
        if not known:
            raise HTTPException(404, f"Unknown symbol {sym}")
        watched = c.execute("SELECT 1 FROM watchlist WHERE symbol=?", (sym,)).fetchone() is not None
        pos = c.execute(
            "SELECT id, qty, entry_date, entry_price, stop, target FROM positions "
            "WHERE symbol=? AND status='open' ORDER BY id LIMIT 1", (sym,)
        ).fetchone()  # fmt: skip
        stage = summaries.stages(c, [sym]).get(sym) if watched else None
        unseen = _unseen(c, sym)
    return {
        wrow = c.execute(
            "SELECT plan_entry, plan_stop, plan_target, starred FROM watchlist WHERE symbol=?", (sym,)
        ).fetchone()  # fmt: skip
        "symbol": sym,
        "as_of": row["as_of"] if row else None,
        "data": json.loads(row["data"]) if row else None,
        "unseen_alerts": unseen,
        "watch": {
            "stage": stage,
            "plan": None if wrow["plan_entry"] is None else
            {"entry": wrow["plan_entry"], "stop": wrow["plan_stop"], "target": wrow["plan_target"]},
            "starred": bool(wrow["starred"]),
        } if watched else None,
        "position": dict(pos) if pos else None,
    }


@router.get("/home")
def home() -> dict:
    snap = frames.setting(summaries.HOME_KEY) or {
        "at": None, "as_of": None, "regime": None, "plan": [], "leaders": [], "laggards": [],
        "sectors": [], "changed_overnight": [],
    }  # fmt: skip
    with db.tx() as c:
        watch = [r["symbol"] for r in c.execute("SELECT symbol FROM watchlist")]
        stage = summaries.stages(c, watch)
        unseen = _unseen(c)
    counts = {k: 0 for k in summaries.STAGES}
    for s in stage.values():
        counts[s] += 1
    return {**snap, "watchlist_stages": counts, "unseen_alerts": unseen}
