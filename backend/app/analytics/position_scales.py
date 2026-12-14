"""Open positions after a split, bonus or demerger since the buy.

Price frames are adjusted with today's factors, so every bar (and the latest close, which is the real price
the broker shows) is in today's scale, but a position's entry price, stop and target are stored in the buy
day's scale. `adjust.entry_scale` says how far apart the two are (0.5 after a 1:2 split), but it costs
several queries per symbol: too heavy per open position on a request. So the evening build stores ONE
settings row, `position_scales` (`position_scales` job, run right after the day's prices and factors):

    {"day": the latest price day it saw, "scales": {position id: scale}, "jumps": {position id: day}}

`scales` holds only scales other than 1. Routes read that row (Home reads it in its one settings query) and
show a position in TODAY's prices: entry, stop and target x scale, so they match the broker and the chart,
while profit is worked out with the stored quantity (the same rupees either way).

`jumps`: a one-day move of more than about a fifth since the buy that no split, bonus or demerger explains.
NSE price bands stop almost every stock at 20% a day, so such a move is nearly always a split or bonus the
app has not loaded yet (corporate actions are fetched weekly). Until it is loaded, the position's stop and
target say nothing, so Home and the alerts ask the owner to check at the broker instead of saying "sell".

Freshness: a row whose `day` is older than the latest prices (the build is still running, or this step
failed) may miss a split that went ex today; Home treats it like a jump (`stale`).
"""

from __future__ import annotations

import logging
import sqlite3

import pandas as pd

from app import db
from app.analytics import adjust, frames

log = logging.getLogger(__name__)
KEY = "position_scales"
JUMP_LOW = 0.79  # a 1:4 bonus is 0.8; a 20% lower circuit closes at 0.8 or above
JUMP_HIGH = 1 / JUMP_LOW


def jump_day(frame: pd.DataFrame, entry_date: str) -> str | None:
    """The first day after the buy whose open or close is more than ~21% from the day before's close: a
    split or bonus the frame is not adjusted for yet. None when there is none (or too few bars)."""
    if frame is None or len(frame) < 2:
        return None
    prev = frame["close"].shift(1)
    lo = pd.concat([frame["open"] / prev, frame["close"] / prev], axis=1).min(axis=1)
    hi = pd.concat([frame["open"] / prev, frame["close"] / prev], axis=1).max(axis=1)
    bad = ((lo < JUMP_LOW) | (hi > JUMP_HIGH)) & (frame.index > pd.Timestamp(entry_date))
    days = frame.index[bad.to_numpy()]
    return days[0].date().isoformat() if len(days) else None


def compute(conn: sqlite3.Connection) -> dict:
    """The row to store (see the module docstring)."""
    rows = conn.execute(
        "SELECT id, symbol, entry_date FROM positions WHERE status='open' ORDER BY id"
    ).fetchall()
    scales: dict[str, float] = {}
    jumps: dict[str, str] = {}
    for r in rows:
        try:
            scale = adjust.entry_scale(r["symbol"], r["entry_date"], conn)
            jump = jump_day(frames.load_frame(r["symbol"], r["entry_date"]), r["entry_date"])
        except Exception:  # noqa: BLE001 - one stock's bad data must not stop the others
            log.warning("position scales: no factors or prices for one open position")
            continue
        if abs(scale - 1.0) > 1e-9:
            scales[str(r["id"])] = scale
        if jump:
            jumps[str(r["id"])] = jump
    return {"day": frames.last_trading_date(conn), "scales": scales, "jumps": jumps}


def parse(value: object) -> dict:
    """The stored row as {"day", "scales": {id: scale}, "jumps": {id: day}}; malformed parts count as none."""
    out: dict = {"day": None, "scales": {}, "jumps": {}}
    if not isinstance(value, dict):
        return out
    if isinstance(value.get("day"), str):
        out["day"] = value["day"]
    scales, jumps = value.get("scales"), value.get("jumps")
    for k, v in scales.items() if isinstance(scales, dict) else []:
        try:
            if float(v) > 0:
                out["scales"][int(k)] = float(v)
        except (TypeError, ValueError):
            continue
    for k, v in jumps.items() if isinstance(jumps, dict) else []:
        if isinstance(v, str) and str(k).isdigit():
            out["jumps"][int(k)] = v
    return out


def load(conn: sqlite3.Connection | None = None) -> dict:
    """The stored row, parsed: one settings read. No scales and no jumps when the row is missing."""
    try:
        return parse(db.get_setting(KEY, conn))
    except KeyError:
        return parse(None)


def stale(stored: dict, prices_day: str | None) -> bool:
    """The row was worked out before the latest prices came in, so a split that went ex since may be
    missing from it. A missing row is not stale: there is nothing newer to compare with."""
    day = stored.get("day")
    return bool(day and prices_day and day < prices_day)

