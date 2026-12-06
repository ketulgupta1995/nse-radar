"""Watchlist events that never depend on the alert mode (SPEC §19.3): reached the buy level.

The other watchlist events keep their own modules: `positions` (near stop, stop and target hit,
time stop), `results_due` and `announcements`. None of them reads `alert_mode`.
The buy level uses the plan columns of `watchlist` (N044); `reached` is the same rule the stage uses.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from app.alerts.base import AlertDraft, AlertScanner, inr, register
from app.analytics import frames
from app.analytics.summaries import reached

__all__ = ["reached"]


def scan(conn: sqlite3.Connection, now: datetime) -> list[AlertDraft]:
    held = {r["symbol"] for r in conn.execute("SELECT symbol FROM positions WHERE status='open'")}
    out = []
    for w in conn.execute(
        "SELECT w.symbol, w.plan_entry, w.plan_stop, s.style FROM watchlist w "
        "LEFT JOIN strategies s ON s.id = w.strategy_id "
        "WHERE w.plan_entry IS NOT NULL AND w.plan_stop IS NOT NULL ORDER BY w.symbol"
    ):
        if w["symbol"] in held:
            continue
        frame = frames.load_frame(w["symbol"], (now - timedelta(days=20)).date().isoformat())
        if frame.empty:
            continue
        close = float(frame["close"].iloc[-1])
        if reached(close, w["plan_entry"], w["plan_stop"], w["style"]):
            out.append(AlertDraft(
                "buy_level",
                f"{w['symbol']} reached your buy level: closed at {inr(close)}, plan entry "
                f"{inr(float(w['plan_entry']))}.",
                f"buy_level:{w['symbol']}:{w['plan_entry']}", w["symbol"], f"/?peek={w['symbol']}", "info",
            ))  # fmt: skip
    return out


register(AlertScanner("buy_level", "Reached your buy level", scan))
