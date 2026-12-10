"""Append-only log of new strategy and shortlist ideas (SPEC §16.2, §19.1)."""

from __future__ import annotations

import hashlib
import json
import logging
import math
import subprocess
from datetime import timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from app import db, timeutil
from app.analytics import frames, indicators, score

log = logging.getLogger(__name__)

TOP_N = 10
HISTORY_DAYS = 730
NOTIONAL_INR = 100000
LAST_TOP10_KEY = "signal_last_top10"  # internal setting, not in DEFAULT_SETTINGS
REPO_ROOT = Path(__file__).resolve().parents[3]

INSERT = (
    "INSERT OR IGNORE INTO signals(source, strategy_id, strategy_name, symbol, as_of, rank, score, "
    "components, reasons, planned_entry, atr14, planned_stop, planned_target, exit_config, rule_hash, "
    "score_weights, app_version, bars_as_of, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
)


def _key(row: tuple) -> tuple:
    """The signals UNIQUE key (source, strategy_id, symbol, as_of) of an INSERT row."""
    return (row[0], row[1], row[3], row[4])


def _logged_keys(c, as_ofs: set[str]) -> set[tuple]:
    if not as_ofs:
        return set()
    marks = ",".join("?" * len(as_ofs))
    rows = c.execute(
        f"SELECT source, strategy_id, symbol, as_of FROM signals WHERE as_of IN ({marks})", sorted(as_ofs)
    )
    return {tuple(r) for r in rows}


def _count_new(batch: list[tuple], seen: set[tuple]) -> int:
    """How many rows of `batch` INSERT OR IGNORE will add (`seen` gains them, so a repeat counts once)."""
    n = 0
    for row in batch:
        if _key(row) not in seen:
            seen.add(_key(row))
            n += 1
    return n


def exit_config(conn=None, exits: list[dict] | None = None) -> dict:
    """The frozen exit rules a logged signal is judged by: the strategy's own exits (§19.1 "Plans"), or,
    for the shortlist, the global ATR stop/target and time stop settings."""
    if exits:
        return {"exits": exits, "notional_inr": NOTIONAL_INR}
    return {
        "exits": [
            {"type": "stop_atr", "params": {"k": db.get_setting("atr_stop_multiple", conn)}},
            {"type": "target_atr", "params": {"k": db.get_setting("signal_target_atr_multiple", conn)}},
            {"type": "time_stop", "params": {"days": db.get_setting("default_time_stop_weeks", conn) * 5}},
        ],
        "notional_inr": NOTIONAL_INR,
    }


def _atr_k(exits: list[dict], kind: str, fallback: float) -> float:
    """The `k` of the strategy's first ATR exit of this kind, else the global setting."""
    for e in exits:
        if e.get("type") == kind and "k" in (e.get("params") or {}):
            return float(e["params"]["k"])
    return fallback


def _app_version() -> str:
    try:
        r = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], cwd=REPO_ROOT, capture_output=True, timeout=5
        )
        out = r.stdout.decode().strip()
        return out if r.returncode == 0 and out else "unknown"
    except Exception:
        return "unknown"


def _last_top10() -> list[str] | None:
    try:
        return list(db.get_setting(LAST_TOP10_KEY))
    except KeyError:
        return None


def _read_inputs(today: str) -> tuple[list[dict], dict[str, str], dict, dict]:
    with db.tx() as c:
        strategy_rows = [
            dict(r)
            for r in c.execute(  # switched-off strategies too, so their live record keeps growing (§22)
                "SELECT r.strategy_id, s.name, s.entry_rule, s.exits, r.symbol, r.as_of "
                "FROM strategy_results r JOIN strategies s ON s.id=r.strategy_id "
                "WHERE r.first_seen=? ORDER BY r.strategy_id, r.symbol",
                (today,),
            )
        ]
        newest = {
            r["symbol"]: r["as_of"]
            for r in c.execute("SELECT symbol, MAX(as_of) AS as_of FROM strategy_results GROUP BY symbol")
        }
        cfg = exit_config(c)
        weights = db.get_setting("score_weights", c)
    return strategy_rows, newest, cfg, weights


def _price_levels(frame: pd.DataFrame, bench: pd.Series, as_of: str) -> tuple[float, float] | None:
    """(close, ATR14) on `as_of`, or None when the frame has no such bar or ATR is NaN."""
    ts = pd.Timestamp(as_of)
    if len(frame) == 0 or ts not in frame.index:
        return None
    atr = float(indicators.compute("atr", frame, bench, n=14).loc[ts])
    if math.isnan(atr):
        return None
    return float(frame["close"].loc[ts]), atr


def _row(
    source: str, strategy_id: int, strategy_name: str | None, symbol: str, as_of: str, rank: int | None,
    ranked: dict | None, levels: tuple[float, float], cfg: dict, fallback: tuple[float, float],
    common: dict[str, Any], rule_hash: str | None,
) -> tuple:  # fmt: skip
    close, atr = levels
    k_stop = _atr_k(cfg["exits"], "stop_atr", fallback[0])
    k_target = _atr_k(cfg["exits"], "target_atr", fallback[1])
    return (
        source, strategy_id, strategy_name, symbol, as_of, rank,
        ranked["score"] if ranked else None,
        json.dumps(ranked["components"]) if ranked else None,
        json.dumps(ranked["reasons"] if ranked else []),
        close, atr, close - k_stop * atr, close + k_target * atr,
        json.dumps(cfg), rule_hash, common["weights"], common["version"], common["bars_as_of"],
        common["created_at"],
    )  # fmt: skip


def log_signals(shortlist: list[dict] | None = None) -> dict:
    """Log today's new strategy matches and new top-10 shortlist entries. Returns the counts."""
    today = timeutil.today().isoformat()
    if shortlist is None:
        shortlist = score.score_candidates()
    strategy_rows, newest, cfg, weights = _read_inputs(today)
    fallback = (cfg["exits"][0]["params"]["k"], cfg["exits"][1]["params"]["k"])  # global ATR multiples
    ranked = {r["symbol"]: r for r in shortlist}
    top10 = [r["symbol"] for r in shortlist[:TOP_N]]
    previous = _last_top10()
    new_top = [] if previous is None else [s for s in top10 if s not in previous]

    # everything that touches price frames happens before the write transaction
    bench = frames.load_benchmark()
    start = (timeutil.today() - timedelta(days=HISTORY_DAYS)).isoformat()
    wanted: dict[str, set[str]] = {}
    for r in strategy_rows:
        wanted.setdefault(r["symbol"], set()).add(r["as_of"])
    for sym in new_top:
        if sym in newest:
            wanted.setdefault(sym, set()).add(newest[sym])
    levels: dict[tuple[str, str], tuple[float, float] | None] = {}
    for sym, dates in sorted(wanted.items()):
        frame = frames.load_frame(sym, start)
        for as_of in dates:
            levels[(sym, as_of)] = _price_levels(frame, bench, as_of)
    bars_as_of = frames.last_trading_date() or today
    common = {
        "weights": json.dumps(weights), "version": _app_version(), "bars_as_of": bars_as_of,
        "created_at": timeutil.now_iso(),
    }  # fmt: skip

    strategy_batch: list[tuple] = []
    for r in strategy_rows:
        lv = levels.get((r["symbol"], r["as_of"]))
        if lv is None:
            log.warning("signal skipped for %s on %s: no bar or no ATR", r["symbol"], r["as_of"])
            continue
        rule_hash = hashlib.sha1(score.canonical(json.loads(r["entry_rule"])).encode()).hexdigest()
        own = exit_config(exits=json.loads(r["exits"]))  # the strategy's own sell plan (§19.1)
        strategy_batch.append(_row("strategy", r["strategy_id"], r["name"], r["symbol"], r["as_of"],
                                   None, ranked.get(r["symbol"]), lv, own, fallback, common,
                                   rule_hash))  # fmt: skip
    short_batch: list[tuple] = []
    for sym in new_top:
        lv = levels.get((sym, newest[sym])) if sym in newest else None
        if lv is None:
            log.warning("signal skipped for %s: no bar or no ATR", sym)
            continue
        short_batch.append(_row("shortlist", 0, None, sym, newest[sym], top10.index(sym) + 1,
                                ranked[sym], lv, cfg, fallback, common, None))  # fmt: skip

    with db.tx() as c:
        # New rows are counted from a read made before any write, not from each INSERT's rowcount: needing
        # a rowcount sends a replica's transaction to Turso statement by statement (dbdriver), billed per row.
        seen = _logged_keys(c, {r[4] for r in strategy_batch + short_batch})
        counts = {"strategy": _count_new(strategy_batch, seen), "shortlist": _count_new(short_batch, seen)}
        if strategy_batch or short_batch:
            c.executemany(INSERT, strategy_batch + short_batch)
        db.set_setting(LAST_TOP10_KEY, top10, c)
        c.execute(
            "INSERT INTO signal_days(as_of, logged, run_at) VALUES (?,?,?) "
            "ON CONFLICT(as_of) DO UPDATE SET logged=signal_days.logged+excluded.logged, "
            "run_at=excluded.run_at",
            (bars_as_of, counts["strategy"] + counts["shortlist"], common["created_at"]),
        )
    return {"as_of": bars_as_of, **counts}
