"""Walk-forward rotation over a finished batch (SPEC §18, N028). One query, no frames."""

import json

from fastapi import APIRouter, HTTPException, Query

from app import db
from app.backtest import walkforward

router = APIRouter()


@router.get("/backtests/batch/{run_id}/walk-forward")
def walk_forward(
    run_id: int,
    look: int = Query(6, ge=1, le=36),
    top: int = Query(3, ge=1, le=25),
) -> dict:
    with db.tx() as c:
        rows = c.execute(
            "SELECT id, name, trades FROM backtests WHERE run_id=? AND kind='explore' "
            "AND status='done' AND trades IS NOT NULL ORDER BY id",
            (run_id,),
        ).fetchall()
    if len(rows) < 2:
        raise HTTPException(404, "No finished batch of backtests found for this run.")
    results: dict[str, list] = {}
    for r in rows:
        name = r["name"] or f"Backtest {r['id']}"
        while name in results:
            name += f" ({r['id']})"
        results[name] = json.loads(r["trades"])
    return {"run_id": run_id, "look": look, "top": top, "configs": len(results),
            **walkforward.rotate(results, look=look, top=top)}  # fmt: skip
