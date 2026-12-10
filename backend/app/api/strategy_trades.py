"""Past trades of a strategy on one stock, for the chart (SPEC §18, N026)."""

import json

from fastapi import APIRouter, HTTPException

from app import db
from app.analytics import frames
from app.backtest import single

router = APIRouter()


def _summary(trades: list[dict]) -> dict:
    n = len(trades)
    pcts = [t["pnl_pct"] for t in trades]
    return {
        "trades": n,
        "win_rate": round(sum(p > 0 for p in pcts) / n * 100, 1) if n else None,
        "avg_pct": round(sum(pcts) / n, 2) if n else None,
        "total_pct": round(sum(pcts), 2) if n else None,
    }


@router.get("/prices/{sym}/strategy-trades")
def strategy_trades(sym: str, preset: str) -> dict:
    sym = sym.upper()
    with db.read() as c:
        row = c.execute("SELECT entry_rule, exits FROM strategies WHERE key=?", (preset,)).fetchone()
    if row is None:
        raise HTTPException(404, f"Unknown strategy {preset}")
    found = {"entry_rule": json.loads(row["entry_rule"]), "exits": json.loads(row["exits"])}
    frame = frames.load_frame(sym)  # one frame (§17.5)
    if frame.empty:
        with db.tx() as c:
            if c.execute("SELECT 1 FROM symbols WHERE symbol=?", (sym,)).fetchone() is None:
                raise HTTPException(404, f"Unknown symbol {sym}")
        trades: list[dict] = []
        signal = None
    else:
        bench = frames.load_benchmark() if single.uses_bench(found["entry_rule"], found["exits"]) else None
        trades = single.trades_on(frame, found["entry_rule"], found["exits"], bench)
        signal = single.buy_signal(frame, found["entry_rule"], trades, bench)
    # signal: the entry rule fired at the last close, so the strategy would buy at the next open
    return {"preset": preset, "trades": trades, "signal": signal, "summary": _summary(trades)}
