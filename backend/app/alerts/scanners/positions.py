"""Alerts about open positions: stop near, stop hit, target hit, time stop (SPEC §13.2), and a price
jump no split explains yet (checked before any stop or target)."""

from __future__ import annotations

import sqlite3
from datetime import datetime

import pandas as pd

from app.alerts.base import AlertDraft, AlertScanner, day_name, held, inr, register
from app.analytics import adjust, frames, position_scales

NEAR_PCT = 2.0


def _open_positions(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM positions WHERE status='open' ORDER BY id").fetchall()


def _levels(conn: sqlite3.Connection, pos: sqlite3.Row) -> tuple[pd.DataFrame, float | None, float | None]:
    """(bars, stop, target) in TODAY's prices, as the broker and My trades show them: frames are adjusted
    with today's factors while the stored stop and target are in the buy day's prices, so after a split,
    bonus or demerger since the buy they are multiplied by `entry_scale`. Empty bars (so no stop or target
    alert) when the frame jumps on a day no split explains yet: `jump` raises its own alert instead."""
    frame = frames.load_frame(pos["symbol"], pos["entry_date"])
    if position_scales.jump_day(frame, pos["entry_date"]):
        return frame.iloc[0:0], None, None
    scale = adjust.entry_scale(pos["symbol"], pos["entry_date"], conn)
    stop = None if pos["stop"] is None else float(pos["stop"]) * scale
    target = None if pos["target"] is None else float(pos["target"]) * scale
    return frame, stop, target


def _since_entry(frame: pd.DataFrame, pos: sqlite3.Row) -> pd.DataFrame:
    """Bars after the entry day (the entry day's own low may predate the fill)."""
    return frame[frame.index > pd.Timestamp(pos["entry_date"])]


def stop_near(conn: sqlite3.Connection, now: datetime) -> list[AlertDraft]:
    out = []
    for p in _open_positions(conn):
        if p["stop"] is None:
            continue
        frame, stop, _ = _levels(conn, p)
        if frame.empty or stop is None:
            continue
        close = float(frame["close"].iloc[-1])
        above = (close / stop - 1) * 100
        if 0 < above <= NEAR_PCT:
            day = frame.index[-1].date().isoformat()
            out.append(AlertDraft(
                "stop_near",
                f"{held(p)} closed at {inr(close)}, {above:.1f}% above your stop {inr(stop)}",
                f"stop_near:{p['id']}:{day}", p["symbol"], "/trades", "warn",
            ))  # fmt: skip
    return out


def stop_hit(conn: sqlite3.Connection, now: datetime) -> list[AlertDraft]:
    out = []
    for p in _open_positions(conn):
        if p["stop"] is None:
            continue
        frame, stop, _ = _levels(conn, p)
        if stop is None:
            continue
        bars = _since_entry(frame, p)
        hit = bars[bars["low"] <= stop]
        if hit.empty:
            continue
        day = hit.index[0].date().isoformat()
        out.append(AlertDraft(
            "stop_hit",
            f"{held(p)}: stop hit on {day_name(day)}, low {inr(float(hit['low'].iloc[0]))} "
            f"(your stop was {inr(stop)})",
            f"stop_hit:{p['id']}", p["symbol"], "/trades", "critical",
        ))  # fmt: skip
    return out


def target_hit(conn: sqlite3.Connection, now: datetime) -> list[AlertDraft]:
    out = []
    for p in _open_positions(conn):
        if p["target"] is None:
            continue
        frame, _, target = _levels(conn, p)
        if target is None:
            continue
        bars = _since_entry(frame, p)
        hit = bars[bars["high"] >= target]
        if hit.empty:
            continue
        day = hit.index[0].date().isoformat()
        out.append(AlertDraft(
            "target_hit",
            f"{held(p)} hit your target {inr(target)} on {day_name(day)} "
            f"(high {inr(float(hit['high'].iloc[0]))})",
            f"target_hit:{p['id']}", p["symbol"], "/trades", "info",
        ))  # fmt: skip
    return out


def price_jump(conn: sqlite3.Connection, now: datetime) -> list[AlertDraft]:
    """A one-day move no split, bonus or demerger explains yet (`position_scales.jump_day`): the stop and
    target alerts are paused for the position, and this asks the owner to check at the broker."""
    out = []
    for p in _open_positions(conn):
        day = position_scales.jump_day(frames.load_frame(p["symbol"], p["entry_date"]), p["entry_date"])
        if day is None:
            continue
        out.append(AlertDraft(
            "price_jump",
            f"{held(p)}: the price moved by more than a fifth on {day_name(day)}. That is usually a split "
            "or bonus the app has not loaded yet, not a real move. Check the price and your number of "
            "shares at your broker: if the shares changed, nothing is wrong. If they did not, the move is "
            "real and your stop and target still apply. Stop and target alerts for it wait until the app "
            "has caught up.",
            f"price_jump:{p['id']}:{day}", p["symbol"], "/trades", "warn",
        ))  # fmt: skip
    return out


def time_stop(conn: sqlite3.Connection, now: datetime) -> list[AlertDraft]:
    today = now.date().isoformat()
    return [
        AlertDraft(
            "time_stop",
            f"{held(p)}: your time stop ({day_name(p['time_stop_date'])}) has passed and the "
            "position is still open. Decide whether to hold or exit.",
            f"time_stop:{p['id']}", p["symbol"], "/trades", "warn",
        )
        for p in _open_positions(conn)
        if p["time_stop_date"] and today >= p["time_stop_date"]
    ]


register(AlertScanner("stop_near", "Price close to your stop", stop_near))
register(AlertScanner("stop_hit", "Stop price reached", stop_hit))
register(AlertScanner("target_hit", "Target price reached", target_hit))
register(AlertScanner("time_stop", "Time stop reached", time_stop))
register(AlertScanner("price_jump", "Sudden price jump to check", price_jump))
