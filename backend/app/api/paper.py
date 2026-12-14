"""Your paper record next to the model portfolio (SPEC §21): practice trades, no money at risk.

Both sides are measured the same way: closed trades only, net of the §12.1 cost model, over the same
dates (from your first paper trade on). Light (SPEC §17.5): own rows plus the open stocks' latest closes.
"""

from __future__ import annotations

from fastapi import APIRouter

from app import db
from app.analytics import frames, position_scales
from app.signals import model

router = APIRouter()
_MINE = "SELECT * FROM positions WHERE paper=1 ORDER BY entry_date, id"
_MODEL = "SELECT entry_price, qty, exit_price FROM model_trades WHERE status='closed' AND entry_date >= ?"


def _record(closed: list[dict], cost: dict) -> dict:
    returns = [model.net_return_pct(t, cost) for t in closed]
    wins = sum(1 for r in returns if r > 0)
    return {
        "closed": len(closed),
        "win_rate": round(wins / len(closed) * 100, 1) if closed else None,
        "avg_return_pct": round(sum(returns) / len(returns), 2) if returns else None,
    }


@router.get("/paper/summary")
def summary() -> dict:
    with db.read() as c:
        rows: list[dict] = []
        if db.has_column(c, "positions", "paper"):  # before migration 026: no paper trades yet
            rows = [dict(r) for r in c.execute(_MINE)]
        since = rows[0]["entry_date"] if rows else None
        theirs = [dict(r) for r in c.execute(_MODEL, (since,))] if since else []
        cost = db.get_setting("cost_model", c)
    closed = [r for r in rows if r["status"] == "closed"]
    held = [r for r in rows if r["status"] == "open"]
    last = frames.latest_closes({r["symbol"] for r in held}) if held else {}
    # the close is in today's prices, the stored buy price in the buy day's (a split since: `position_scales`)
    scales = position_scales.load()["scales"] if held else {}
    open_pnl = [
        (last[r["symbol"]] / scales.get(r["id"], 1.0) - r["entry_price"]) * r["qty"]
        for r in held if last.get(r["symbol"])
    ]
    you = _record(closed, cost) | {
        "open": len(held),
        "pnl_inr": round(sum(model.pnl(t, cost) for t in closed), 2),
        "open_pnl_inr": round(sum(open_pnl), 2) if open_pnl else None,
    }
    return {"since": since, "you": you, "model": _record(theirs, cost) if since else None}
