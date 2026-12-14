"""Paper trades close themselves (SPEC §22.8, N059 planner notes): the owner will not remember to log paper
sells, and ladder stage 1 never ends while they stay open.

A paper position is closed once a close is at or below its stop, at or above its target, or on or past its
time-stop date. The fill is the NEXT trading day's open (the first bar after the trigger bar), exactly the
"sell at the next open" the app tells a real trade to do. When that bar is not in yet the position waits.
Only open paper positions are touched: a real position is never closed by the app.
"""

from __future__ import annotations

import logging

import pandas as pd

from app import db
from app.analytics import adjust, frames

log = logging.getLogger(__name__)
_OPEN = "SELECT 1 FROM positions WHERE id=? AND status='open' AND paper=1"
REASONS = ("stop", "target", "time stop")  # the exit reasons the "I sold" checklist already uses


def _trigger(close: float, day: str, pos: dict) -> str | None:
    """Why a bar with this close ends the trade: the stop first, then the target, then the time limit."""
    if pos["stop"] is not None and close <= pos["stop"]:
        return "stop"
    if pos["target"] is not None and close >= pos["target"]:
        return "target"
    if pos["time_stop_date"] and day >= pos["time_stop_date"]:
        return "time stop"
    return None


def entry_scale(symbol: str, entry_date: str, conn) -> float:
    """How much splits and bonuses AFTER the buy have scaled the adjusted frame (0.5 after a 1:2 split: the
    product of their factors, as `adjust.apply_factors` uses them). Frames are adjusted with today's factors,
    so every bar is in today's price scale while the position's stop, target and entry price are in the buy
    day's scale; dividing the frame by this puts the bars back in the buy day's scale (the same idea as
    `skipped._scaled` and `model._scale`). The exit price is then in the buy day's scale too, so the
    trade's return and P&L stay right with the stored quantity."""
    scale = 1.0
    for ex_date, factor in adjust.adjustment_factors(symbol, conn):
        if ex_date > entry_date and factor:
            scale *= factor
    return scale


def decide(frame: pd.DataFrame, pos: dict) -> dict | None:
    """`{exit_date, exit_price, exit_reason}` when the position should be closed now, else None (nothing
    triggered, or triggered but the next day's bar is not in yet). Bars on the buy day itself are before the
    buy, so only later bars count. The frame must be in the buy day's price scale (`entry_scale`)."""
    if frame is None or frame.empty:
        return None
    days = [pd.Timestamp(ts).date().isoformat() for ts in frame.index]
    for i, day in enumerate(days):
        if day <= pos["entry_date"]:
            continue
        reason = _trigger(float(frame["close"].iloc[i]), day, pos)
        if reason is None:
            continue
        if i + 1 >= len(days):
            return None  # triggered on the newest bar: the fill bar is tomorrow's
        return {"exit_date": days[i + 1], "exit_price": round(float(frame["open"].iloc[i + 1]), 2),
                "exit_reason": reason}  # fmt: skip
    return None


def close_due() -> dict[str, int]:
    """Close every open paper position that is due; counts per exit reason (no symbols: the log is public)."""
    with db.tx() as c:
        if not db.has_column(c, "positions", "paper"):
            return {}
        rows = [dict(r) for r in c.execute(
            "SELECT id, symbol, entry_date, stop, target, time_stop_date FROM positions "
            "WHERE paper=1 AND status='open' ORDER BY id")]  # fmt: skip
    counts: dict[str, int] = {}
    for pos in rows:
        try:
            frame = frames.load_frame(pos["symbol"], pos["entry_date"])
            with db.read() as c:
                scale = entry_scale(pos["symbol"], pos["entry_date"], c)
            if scale != 1.0:  # a split or bonus since the buy: compare and fill in the buy day's prices
                frame = frame.assign(open=frame["open"] / scale, close=frame["close"] / scale)
        except Exception:  # noqa: BLE001 - one stock's bad data must not stop the others
            log.warning("paper close: no prices for position %s", pos["id"])
            continue
        done = decide(frame, pos)
        if done is None:
            continue
        with db.tx() as c:
            # Still open? Asked with a read, not `rowcount`: on the Actions replica a write's result is
            # unknown after COMMIT (dbdriver), and asking before it would send the transaction remote.
            still = c.execute(_OPEN, (pos["id"],)).fetchone()
            c.execute(  # `status='open' AND paper=1` again: a run in parallel, or a manual close, wins
                "UPDATE positions SET status='closed', exit_date=?, exit_price=?, exit_reason=? "
                "WHERE id=? AND status='open' AND paper=1",
                (done["exit_date"], done["exit_price"], done["exit_reason"], pos["id"]),
            )
        if still:
            counts[done["exit_reason"]] = counts.get(done["exit_reason"], 0) + 1
    return counts
