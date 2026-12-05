"""Walk-forward rotation over a finished batch (SPEC §18, N028). One indexed query, no price frames."""

import json

from fastapi import APIRouter, HTTPException, Query

from app import db
from app.analytics import frames
from app.backtest import walkforward

router = APIRouter()


def _results(run_id: int) -> tuple[dict[str, list], bool]:
    """(name -> trades of the batch's finished explore runs, whether any run is still queued/running).
    One indexed query on `backtests_run`; trades are read only for finished runs."""
    with db.tx() as c:
        rows = c.execute(
            "SELECT id, name, status, CASE WHEN status='done' THEN trades END AS trades FROM backtests "
            "WHERE run_id=? AND kind='explore' ORDER BY id",
            (run_id,),
        ).fetchall()
    results: dict[str, list] = {}
    for r in rows:
        if r["trades"] is None:
            continue
        name = r["name"] or f"Backtest {r['id']}"
        while name in results:
            name += f" ({r['id']})"
        results[name] = json.loads(r["trades"])
    return results, any(r["status"] in ("queued", "running") for r in rows)


@router.get("/backtests/batch/{run_id}/walk-forward")
def walk_forward(
    run_id: int,
    look: int = Query(6, ge=1, le=36),
    top: int = Query(3, ge=1, le=25),
) -> dict:
    # Moving the look/top sliders re-ranks the same trades: read and parse them once per cache TTL,
    # but only once the batch has finished (a running batch is re-read so new results show up).
    results, _ = frames.memo(f"walk_forward:{run_id}", lambda: _results(run_id), keep=lambda v: not v[1])
    if len(results) < 2:
        raise HTTPException(404, "No finished batch of backtests found for this run.")
    return {"run_id": run_id, "look": look, "top": top, "configs": len(results),
            **walkforward.rotate(results, look=look, top=top)}  # fmt: skip
