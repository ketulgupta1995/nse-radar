"""One discovery alert per stock per day, filtered by the alert mode (SPEC §19.3)."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime

from app.alerts import modes
from app.alerts.base import AlertDraft, AlertScanner, register
from app.signals import track

SHOWN = 3


def _entry_text(summary: dict | None) -> str | None:
    plan = next((s["plan"] for s in (summary or {}).get("strategies", []) if s.get("plan")), None)
    close = (summary or {}).get("last_close")
    if not plan or not close or not plan.get("entry"):
        return None
    pct = abs(close / plan["entry"] - 1) * 100
    return "at entry" if pct < 0.5 else f"{pct:.0f}% from entry"


def _message(c: modes.Candidate, summary: dict | None) -> str:
    names = ", ".join(c.strategies[:SHOWN])
    if len(c.strategies) > SHOWN:
        names += f" and {len(c.strategies) - SHOWN} more"
    noun = "strategy" if c.agree == 1 else "strategies"
    parts = [f"{c.symbol}: {c.agree} {noun} ({names})"]
    _, _, sector = modes.sector_scores(summary)
    if sector:
        parts.append(f"{sector} leading" if modes.sector_scores(summary)[0] else sector)
    entry = _entry_text(summary)
    if entry:
        parts.append(entry)
    return " · ".join(parts)


def candidates(conn: sqlite3.Connection) -> tuple[str | None, list[modes.Candidate], dict]:
    """(as_of, today's candidates, {symbol: summary data}).

    A stock is a candidate when an enabled strategy newly flagged it on the latest run day;
    the strategies listed are all enabled ones that flag it now. Watchlisted stocks are left out."""
    as_of = conn.execute(
        "SELECT MAX(r.as_of) FROM strategy_results r JOIN strategies s ON s.id=r.strategy_id "
        "WHERE s.enabled=1"
    ).fetchone()[0]
    if as_of is None:
        return None, [], {}
    watched = {r["symbol"] for r in conn.execute("SELECT symbol FROM watchlist")}
    flagged: dict[str, list[dict]] = {}
    new_today: set[str] = set()
    for r in conn.execute(
        "SELECT r.symbol, r.first_seen, r.as_of, s.id, s.name, s.pinned FROM strategy_results r "
        "JOIN strategies s ON s.id=r.strategy_id WHERE s.enabled=1 AND r.as_of=? ORDER BY s.id",
        (as_of,),
    ):
        if r["symbol"] in watched:
            continue
        flagged.setdefault(r["symbol"], []).append(dict(r))
        if r["first_seen"] == as_of:
            new_today.add(r["symbol"])
    symbols = sorted(new_today)
    summaries = _summaries(conn, symbols)
    records = track.load_records(conn)
    return as_of, [modes.build(s, flagged[s], records, summaries.get(s)) for s in symbols], summaries


def _summaries(conn: sqlite3.Connection, symbols: list[str]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for i in range(0, len(symbols), 200):
        chunk = symbols[i : i + 200]
        rows = conn.execute(
            f"SELECT symbol, data FROM symbol_summary WHERE symbol IN ({','.join('?' * len(chunk))})", chunk
        )
        out.update({r["symbol"]: json.loads(r["data"]) for r in rows})
    return out


def scan(conn: sqlite3.Connection, now: datetime) -> list[AlertDraft]:
    as_of, cands, summaries = candidates(conn)
    by_symbol = {c.symbol: c for c in cands}
    out = []
    for sym in modes.select(modes.load_mode(conn), cands):
        out.append(AlertDraft(
            "discover", _message(by_symbol[sym], summaries.get(sym)), f"discover:{sym}:{as_of}",
            sym, f"/?peek={sym}", "info",
        ))  # fmt: skip
    return out


register(AlertScanner("discover", "New stock ideas", scan))
