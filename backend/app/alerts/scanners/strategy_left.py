"""Held stocks that dropped out of the strategy they were bought from (SPEC §13.2)."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from app.alerts.base import AlertDraft, AlertScanner, register


def scan(conn: sqlite3.Connection, now: datetime) -> list[AlertDraft]:
    rows = conn.execute(
        "SELECT p.id, p.symbol, p.entry_date, s.id AS strategy_id, s.name FROM positions p "
        "JOIN strategies s ON s.id = p.source_strategy_id WHERE p.status='open' ORDER BY p.id"
    ).fetchall()
    out = []
    for r in rows:
        last = conn.execute(
            "SELECT MAX(as_of) FROM strategy_results WHERE strategy_id=?", (r["strategy_id"],)
        ).fetchone()[0]
        if last is None or last <= r["entry_date"]:
            continue
        found = conn.execute(
            "SELECT 1 FROM strategy_results WHERE strategy_id=? AND symbol=?",
            (r["strategy_id"], r["symbol"]),
        ).fetchone()
        if found:
            continue
        out.append(AlertDraft(
            "screen_left",
            f"{r['symbol']} no longer matches '{r['name']}', the strategy you bought it from. "
            "Check whether your reason for holding still stands.",
            f"screen_left:{r['id']}:{r['strategy_id']}", r["symbol"], f"/stock/{r['symbol']}", "info",
        ))  # fmt: skip
    return out


register(AlertScanner("screen_left", "Held stock left its strategy", scan))
