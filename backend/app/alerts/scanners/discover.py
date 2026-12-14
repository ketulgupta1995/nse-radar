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


def _established(conn: sqlite3.Connection, as_of: str) -> set[int]:
    """Strategies that ran live before `as_of`: a live signal before it, or a match first seen before it.

    A strategy's first run marks every match as new (the 23 swing strategies on deploy day, or a
    strategy the owner just made); those matches are not news, so they never raise discovery alerts."""
    rows = conn.execute(
        "SELECT strategy_id FROM signals WHERE source IN ('screen','strategy') AND as_of < ? "
        "UNION SELECT strategy_id FROM strategy_results WHERE first_seen < ?",
        (as_of, as_of),
    )
    return {r[0] for r in rows}


def _alerted(conn: sqlite3.Connection) -> dict[str, str]:
    """{symbol: IST date of its newest discovery alert}."""
    rows = conn.execute(
        "SELECT symbol, MAX(substr(created_at, 1, 10)) FROM alerts WHERE kind='discover' GROUP BY symbol"
    )
    return {r[0]: r[1] for r in rows}


def candidates(conn: sqlite3.Connection) -> tuple[str | None, list[modes.Candidate], dict]:
    """(as_of, today's candidates, {symbol: summary data}).

    A stock is a candidate when an established enabled strategy newly flagged it in the run on the
    latest bar day. `first_seen` is the calendar day of the run that first found it, which is on or
    after the bar day (a weekend or next-morning catch-up run is later), hence `>=`. A stock already
    alerted on or after that day is skipped, so a morning run on yesterday's bar and the evening run
    on today's bar alert it once. The strategies listed are all enabled ones that flag it now.
    Only watchlisted or held stocks are kept (SPEC §22.6), and a flag counts as new only when it first
    appeared on a later day than the stock was listed; the rest show in the evening plan."""
    as_of = conn.execute(
        "SELECT MAX(r.as_of) FROM strategy_results r JOIN strategies s ON s.id=r.strategy_id "
        "WHERE s.enabled=1"
    ).fetchone()[0]
    if as_of is None:
        return None, [], {}
    listed = modes.listed_symbols(conn)
    established = _established(conn, as_of)
    flagged: dict[str, list[dict]] = {}
    new_since: dict[str, str] = {}  # symbol -> newest first_seen of its new flags
    for r in conn.execute(
        "SELECT r.symbol, r.first_seen, r.as_of, s.id, s.name, s.pinned FROM strategy_results r "
        "JOIN strategies s ON s.id=r.strategy_id WHERE s.enabled=1 AND r.as_of=? ORDER BY s.id",
        (as_of,),
    ):
        if r["symbol"] not in listed:
            continue
        flagged.setdefault(r["symbol"], []).append(dict(r))
        if r["first_seen"] >= as_of and r["first_seen"] > listed[r["symbol"]] and r["id"] in established:
            new_since[r["symbol"]] = max(new_since.get(r["symbol"], ""), r["first_seen"])
    alerted = _alerted(conn)
    symbols = sorted(s for s, since in new_since.items() if alerted.get(s, "") < since)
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
    if as_of is None:
        return []
    mode = modes.load_mode(conn)
    if mode in modes.CAPPED:  # the 5-a-day cap counts what earlier scans already sent for this day
        sent = conn.execute(
            "SELECT COUNT(*) FROM alerts WHERE kind='discover' AND dedupe_key LIKE ?",
            (f"discover:%:{as_of}",),
        ).fetchone()[0]
        picked = modes.select(mode, cands)[: max(0, modes.TOP_N - sent)]
    else:
        picked = modes.select(mode, cands)
    by_symbol = {c.symbol: c for c in cands}
    out = []
    for sym in picked:
        out.append(AlertDraft(
            "discover", _message(by_symbol[sym], summaries.get(sym)), f"discover:{sym}:{as_of}",
            sym, f"/?peek={sym}", "info",
        ))  # fmt: skip
    return out


register(AlertScanner("discover", "Strategy flagged a stock you follow", scan))
