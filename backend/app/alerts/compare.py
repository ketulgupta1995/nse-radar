"""What each alert mode would have sent over the last 14 days (SPEC §19.3, Q9g)."""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import timedelta

from app import db, timeutil
from app.alerts import modes
from app.signals import track

log = logging.getLogger(__name__)

DAYS = 14
# internal setting: {at, days, modes: {mode: {alerts, stocks, avg_return_pct, hit_target_pct}}}
KEY = "alert_mode_compare"


def _history(conn: sqlite3.Connection, since: str) -> dict[tuple[str, str], list[sqlite3.Row]]:
    """Signals of enabled strategies since `since`, with outcomes, grouped by (day, symbol)."""
    rows = conn.execute(
        "SELECT g.as_of, g.symbol, s.id, s.name, s.pinned, o.status, o.return_pct, o.exit_reason "
        "FROM signals g JOIN strategies s ON s.id=g.strategy_id "
        "LEFT JOIN signal_outcomes o ON o.signal_id=g.id "
        "WHERE g.source IN ('screen','strategy','replay') AND s.enabled=1 AND g.as_of >= ? "
        "ORDER BY g.as_of, g.symbol, s.id",
        (since,),
    ).fetchall()
    out: dict[tuple[str, str], list[sqlite3.Row]] = {}
    listed = modes.listed_symbols(conn)  # discovery alerts are only for watchlisted or held stocks (§22.6)
    for r in rows:
        if r["symbol"] not in listed or r["as_of"] <= listed[r["symbol"]]:  # flagged before it was listed
            continue
        out.setdefault((r["as_of"], r["symbol"]), []).append(r)
    return out


def _summaries(conn: sqlite3.Connection, symbols: set[str]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    names = sorted(symbols)
    for i in range(0, len(names), 200):
        chunk = names[i : i + 200]
        for r in conn.execute(
            f"SELECT symbol, data FROM symbol_summary WHERE symbol IN ({','.join('?' * len(chunk))})", chunk
        ):
            out[r["symbol"]] = json.loads(r["data"])
    return out


def _stats(picked: list[tuple[str, str]], groups: dict) -> dict:
    returns, resolved, hits = [], 0, 0
    for key in picked:
        done = [r for r in groups[key] if r["status"] in ("open", "closed") and r["return_pct"] is not None]
        if not done:
            continue
        resolved += 1
        returns.append(sum(r["return_pct"] for r in done) / len(done))
        hits += any(r["status"] == "closed" and r["exit_reason"] == "target" for r in done)
    return {
        "alerts": len(picked),
        "stocks": len({sym for _, sym in picked}),
        "avg_return_pct": round(sum(returns) / len(returns), 2) if returns else None,
        "hit_target_pct": round(hits / resolved * 100, 1) if resolved else None,
    }


def compute(conn: sqlite3.Connection) -> dict:
    """Replay the last `DAYS` days of signals under every mode. Candidates group a day's signals by stock."""
    today = timeutil.today()
    groups = _history(conn, (today - timedelta(days=DAYS)).isoformat())
    records = track.load_records(conn)
    summaries = _summaries(conn, {sym for _, sym in groups})
    by_day: dict[str, list[modes.Candidate]] = {}
    for (day, sym), rows in groups.items():
        flagging = [{"id": r["id"], "name": r["name"], "pinned": r["pinned"]} for r in rows]
        by_day.setdefault(day, []).append(modes.build(sym, flagging, records, summaries.get(sym)))
    result = {}
    for mode in modes.MODES:
        picked = [(day, sym) for day, cands in sorted(by_day.items()) for sym in modes.select(mode, cands)]
        result[mode] = _stats(picked, groups)
    return {"at": timeutil.now_iso(), "days": DAYS, "modes": result}


def save() -> None:
    """Compute and store `alert_mode_compare`; never raises into the alerts job."""
    try:
        conn = db.connect()
        try:
            data = compute(conn)
        finally:
            conn.close()
        with db.tx() as c:
            db.set_setting(KEY, data, c)
    except Exception:
        log.exception("alert mode comparison failed")


def load(conn: sqlite3.Connection) -> dict | None:
    try:
        return db.get_setting(KEY, conn)
    except KeyError:
        return None
