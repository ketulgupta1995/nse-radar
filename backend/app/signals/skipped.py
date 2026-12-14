"""Ideas you skipped (SPEC §20.1): what happened to the stocks the owner starred but did not buy.

`grade` is pure: one frame and one `star_log` row in, the outcome columns out. `update_all` is the
nightly job's body; `summary` turns rows into the counts the UI and the weekly review show.
"""

from __future__ import annotations

import functools
import logging
import sqlite3
from collections.abc import Callable
from datetime import date, timedelta

import pandas as pd

from app import db, timeutil
from app.analytics import frames
from app.analytics.summaries import PULLBACK_STYLES

log = logging.getLogger(__name__)

ENTRY_DAYS = 10  # bars the buy price has to be reached in
HOLD_DAYS = 60  # bars a filled idea is followed before it counts as timed out
BOUGHT_DAYS = 30  # a position opened this many days after the star means the idea was taken
LOOKBACK_DAYS = 10  # frame history before ref_date (to find the reference close)
REGRADE = ("pending", "waiting", "open", "no_data")
FINISHED = ("target", "stop", "timed_out")
NOT_SKIPPED = ("bought", "no_plan", "no_data", "pending")
OUTCOMES = ("pending", "waiting", "not_reached", "open", "target", "stop", "timed_out", "bought",
            "no_plan", "no_data")  # fmt: skip
_CLEAR = {"entry_date": None, "entry_fill": None, "exit_date": None, "exit_price": None, "return_pct": None}


def _day(ts: pd.Timestamp) -> str:
    return ts.strftime("%Y-%m-%d")


def _pct(sell: float, buy: float) -> float:
    return round((sell / buy - 1) * 100, 2)


def _scaled(frame: pd.DataFrame, ref_date: str, ref_close: float | None) -> tuple[pd.DataFrame, float]:
    """Bars after ref_date in the plan's price scale, and the reference close in that scale.

    Frames are adjusted with today's factors, so after a split the bar on ref_date no longer shows the
    close the plan was made against; `ref_close / frame close` scales the frame back."""
    upto = frame[frame.index <= pd.Timestamp(ref_date)]
    frame_ref = float(upto["close"].iloc[-1]) if len(upto) else None
    scale = ref_close / frame_ref if ref_close and frame_ref else 1.0
    after = frame[frame.index > pd.Timestamp(ref_date)][["open", "high", "low", "close"]] * scale
    base = ref_close if ref_close else (frame_ref if frame_ref is not None else float(after["open"].iloc[0]))
    return after, base


def _fill(bars: pd.DataFrame, entry: float, buy_strength: bool) -> tuple[int, float] | None:
    for i in range(min(ENTRY_DAYS, len(bars))):
        o, h, low = (float(bars[k].iloc[i]) for k in ("open", "high", "low"))
        if buy_strength and h >= entry:
            return i, max(o, entry)
        if not buy_strength and low <= entry:
            return i, min(o, entry)
    return None


def _exit(bars: pd.DataFrame, start: int, stop: float, target: float) -> tuple[str, int, float]:
    """(outcome, bar index, price) from the entry bar on; stop is checked before target."""
    for j in range(start, len(bars)):
        o, h, low, c = (float(bars[k].iloc[j]) for k in ("open", "high", "low", "close"))
        first = j == start
        if low <= stop:
            return "stop", j, stop if first else min(o, stop)
        if h >= target:
            return "target", j, target if first else max(o, target)
        if j - start + 1 >= HOLD_DAYS:
            return "timed_out", j, c
    last = len(bars) - 1
    return "open", last, float(bars["close"].iloc[last])


def _buys_strength(style: str | None, entry: float, base: float) -> bool:
    """The strategy's direction, as the Ready stage reads it; a plan without a strategy buys strength when
    its entry is at or above the reference close, and a dip otherwise."""
    if style is None:
        return entry >= base
    return style not in PULLBACK_STYLES


def grade(frame: pd.DataFrame, row: dict) -> dict:
    """The outcome columns for one star_log row (SPEC §20.1 grading, steps 1-3; 'bought' is the caller's)."""
    entry, stop, target = row.get("plan_entry"), row.get("plan_stop"), row.get("plan_target")
    if entry is None or stop is None or target is None:
        return {"outcome": "no_plan", "last_bar": None, **_CLEAR}
    if not len(frame):
        return {"outcome": "no_data", "last_bar": None, **_CLEAR}
    last_bar = _day(frame.index[-1])
    if frame.index[-1] <= pd.Timestamp(row["ref_date"]):
        return {"outcome": "pending", "last_bar": last_bar, **_CLEAR}
    bars, base = _scaled(frame, row["ref_date"], row.get("ref_close"))
    filled = _fill(bars, entry, buy_strength=_buys_strength(row.get("style"), entry, base))
    if filled is None:
        outcome = "waiting" if len(bars) < ENTRY_DAYS else "not_reached"
        return {"outcome": outcome, "last_bar": last_bar, **_CLEAR}
    i, fill = filled
    outcome, j, price = _exit(bars, i, stop, target)
    return {
        "outcome": outcome, "last_bar": last_bar,
        "entry_date": _day(bars.index[i]), "entry_fill": round(fill, 2),
        "exit_date": None if outcome == "open" else _day(bars.index[j]),
        "exit_price": round(price, 2), "return_pct": _pct(price, fill),
    }  # fmt: skip


def bought(conn, row: dict) -> bool:
    """A position in the stock opened within BOUGHT_DAYS of the star and not closed before ref_date."""
    until = (date.fromisoformat(row["starred_at"][:10]) + timedelta(days=BOUGHT_DAYS)).isoformat()
    found = conn.execute(
        "SELECT 1 FROM positions WHERE symbol=? AND entry_date <= ? "
        "AND (exit_date IS NULL OR exit_date >= ?) LIMIT 1",
        (row["symbol"], until, row["ref_date"]),
    ).fetchone()
    return found is not None


def update_all(ctx=None) -> dict[str, int]:
    """Grade every row that can still change; returns {outcome: count} of the rows graded."""
    with db.tx() as c:
        rows = [dict(r) for r in c.execute(
            "SELECT l.*, s.style FROM star_log l LEFT JOIN strategies s ON s.id=l.strategy_id "
            f"WHERE l.outcome IN ({','.join('?' * len(REGRADE))}) ORDER BY l.id",
            REGRADE,
        )]  # fmt: skip
    if ctx is not None:
        ctx.set_total(len(rows))
    counts: dict[str, int] = {}
    for row in rows:
        if ctx is not None:
            ctx.check_stop()
        with db.tx() as c:
            taken = bought(c, row)
        if taken:
            out = {"outcome": "bought", "last_bar": row["last_bar"], **_CLEAR}
        else:
            start = (date.fromisoformat(row["ref_date"]) - timedelta(days=LOOKBACK_DAYS)).isoformat()
            out = grade(frames.load_frame(row["symbol"], start), row)  # outside any write transaction
        with db.tx() as c:
            c.execute(
                "UPDATE star_log SET outcome=?, entry_date=?, entry_fill=?, exit_date=?, exit_price=?, "
                "return_pct=?, last_bar=?, updated_at=? WHERE id=?",
                (out["outcome"], out["entry_date"], out["entry_fill"], out["exit_date"], out["exit_price"],
                 out["return_pct"], out["last_bar"], timeutil.now_iso(), row["id"]),
            )  # fmt: skip
        counts[out["outcome"]] = counts.get(out["outcome"], 0) + 1
        if ctx is not None:
            ctx.item(f"star {row['id']}", "ok", out["outcome"])  # ids only: the log is public (§17.8)
    return counts


def summary(rows: list[dict]) -> dict:
    """SPEC §20.1 summary: counts per outcome, `skipped`, `finished` and their average return."""
    out: dict = {k: 0 for k in OUTCOMES if k not in ("pending", "no_data")}
    for r in rows:
        if r["outcome"] in out:
            out[r["outcome"]] += 1
    done = [r["return_pct"] for r in rows if r["outcome"] in FINISHED and r["return_pct"] is not None]
    out["skipped"] = sum(1 for r in rows if r["outcome"] not in NOT_SKIPPED)
    out["finished"] = len(done)
    out["avg_return_pct"] = round(sum(done) / len(done), 2) if done else None
    return out


def _until_migrated(fn: Callable[..., None]) -> Callable[..., None]:
    """Vercel can run new code before the drain applies migration 025 (SPEC §17.2): starring still works."""

    @functools.wraps(fn)
    def wrapper(*args, **kwargs) -> None:
        try:
            fn(*args, **kwargs)
        except (sqlite3.OperationalError, ValueError) as e:
            if "no such table" not in str(e).lower():
                raise
            log.warning("star_log is not there yet; star not logged")

    return wrapper


@_until_migrated
def log_star(conn, symbol: str) -> None:
    """Record a star (SPEC §20.1): a new row for this decision bar, or revive the same bar's row."""
    w = conn.execute(
        "SELECT strategy_id, plan_entry, plan_stop, plan_target FROM watchlist WHERE symbol=?", (symbol,)
    ).fetchone()
    if w is None:
        return
    ref_date = frames.last_trading_date(conn) or timeutil.today().isoformat()
    ref_close = frames.latest_closes([symbol], conn).get(symbol)
    now = timeutil.now_iso()
    conn.execute(
        "INSERT INTO star_log(symbol, strategy_id, starred_at, ref_date, ref_close, plan_entry, plan_stop, "
        "plan_target, updated_at) VALUES (?,?,?,?,?,?,?,?,?) "
        "ON CONFLICT(symbol, ref_date) DO UPDATE SET unstarred_at=NULL",
        (symbol, w["strategy_id"], now, ref_date, ref_close, w["plan_entry"], w["plan_stop"],
         w["plan_target"], now),
    )  # fmt: skip


@_until_migrated
def log_bought(
    conn, symbol: str, entry: float, stop: float | None, target: float | None, strategy_id: int | None
) -> None:
    """A paper buy (SPEC §22.7): the star_log says 'bought' straight away, as the nightly grading does
    for a real buy. A star still being graded within BOUGHT_DAYS is that same idea, so it is marked
    instead of adding a second row (the nightly job would mark it too, and the idea would count twice).
    Otherwise this decision bar gets a row, made if the stock was never starred."""
    now = timeutil.now_iso()
    since = (timeutil.today() - timedelta(days=BOUGHT_DAYS)).isoformat()
    marked = conn.execute(
        "UPDATE star_log SET outcome='bought', updated_at=?, entry_date=NULL, entry_fill=NULL, "
        "exit_date=NULL, exit_price=NULL, return_pct=NULL "
        f"WHERE symbol=? AND outcome IN ({','.join('?' * len(REGRADE))}) "
        "AND substr(starred_at, 1, 10) >= ?",
        (now, symbol, *REGRADE, since),
    ).rowcount  # fmt: skip
    if marked:
        return
    ref_date = frames.last_trading_date(conn) or timeutil.today().isoformat()
    ref_close = frames.latest_closes([symbol], conn).get(symbol)
    conn.execute(
        "INSERT INTO star_log(symbol, strategy_id, starred_at, ref_date, ref_close, plan_entry, plan_stop, "
        "plan_target, outcome, updated_at) VALUES (?,?,?,?,?,?,?,?, 'bought', ?) "
        "ON CONFLICT(symbol, ref_date) DO UPDATE SET outcome='bought', updated_at=excluded.updated_at",
        (symbol, strategy_id, now, ref_date, ref_close, round(entry, 2), stop, target, now),
    )  # fmt: skip


@_until_migrated
def refresh_plan(conn, symbol: str) -> None:
    """A plan edited while the star is still pending (no bar after it yet) replaces the frozen copy."""
    conn.execute(
        "UPDATE star_log SET (strategy_id, plan_entry, plan_stop, plan_target) = "
        "(SELECT strategy_id, plan_entry, plan_stop, plan_target FROM watchlist WHERE symbol=?) "
        "WHERE symbol=? AND outcome='pending' AND unstarred_at IS NULL",
        (symbol, symbol),
    )


@_until_migrated
def log_unstar(conn, symbol: str) -> None:
    """Unstarred: forget a star made on the newest bar (changed mind the same evening), else date it."""
    last = frames.last_trading_date(conn) or timeutil.today().isoformat()
    open_row = "symbol=? AND unstarred_at IS NULL"
    # a paper-bought row stays: unstarring a stock you hold is not changing your mind about the idea
    keep = "outcome != 'bought'"
    conn.execute(f"DELETE FROM star_log WHERE {open_row} AND ref_date >= ? AND {keep}", (symbol, last))
    conn.execute(f"UPDATE star_log SET unstarred_at=? WHERE {open_row}", (timeutil.now_iso(), symbol))


def load_rows(conn) -> list[dict]:
    """Every star_log row with its strategy name, newest first (empty before migration 025)."""
    if not db.fetchone_if_table(conn, "SELECT 1 FROM star_log LIMIT 1"):
        return []
    return [dict(r) for r in conn.execute(
        "SELECT l.id, l.symbol, s.name AS strategy_name, l.starred_at, l.ref_date, l.unstarred_at, "
        "l.plan_entry, l.plan_stop, l.plan_target, l.outcome, l.entry_date, l.entry_fill, l.exit_date, "
        "l.exit_price, l.return_pct, l.last_bar FROM star_log l LEFT JOIN strategies s ON s.id=l.strategy_id "
        "ORDER BY l.starred_at DESC, l.id DESC"
    )]  # fmt: skip
