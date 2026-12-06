"""Watchlist events that never depend on the alert mode (SPEC §19.3): reached the buy level.

The other watchlist events keep their own modules: `positions` (near stop, stop and target hit,
time stop), `results_due` and `announcements`. None of them reads `alert_mode`.
The buy level needs the plan columns N044 adds to `watchlist`; until then this scanner returns nothing.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from app.alerts.base import AlertDraft, AlertScanner, inr, register
from app.analytics import frames

READY_PCT = 1.0  # within 1% of the planned entry counts as reached (SPEC §19.6)
PULLBACK_STYLES = ("pullback", "dip")


def _has_plan_columns(conn: sqlite3.Connection) -> bool:
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(watchlist)")}
    return {"plan_entry", "plan_stop", "strategy_id"} <= cols


def reached(close: float, entry: float, stop: float, style: str | None) -> bool:
    """Close within 1% of the entry or past it in the strategy's direction, and still above the stop."""
    if close <= stop:
        return False
    if style in PULLBACK_STYLES:  # buying a dip: the price comes down to the entry
        return close <= entry * (1 + READY_PCT / 100)
    return close >= entry * (1 - READY_PCT / 100)  # breakouts and trends: the price rises to it


def scan(conn: sqlite3.Connection, now: datetime) -> list[AlertDraft]:
    if not _has_plan_columns(conn):
        return []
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
