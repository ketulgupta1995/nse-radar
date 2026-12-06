"""Swing radar: which stocks triggered a swing preset at today's close, and which are forming (SPEC §18)."""

from __future__ import annotations

import json
import logging
from datetime import timedelta
from typing import Any

import pandas as pd

from app import db, timeutil
from app.analytics import frames, indicators, rules

log = logging.getLogger(__name__)

HISTORY_DAYS = 730
STALE_DAYS = 7
MIN_BARS = 253  # 52-week high plus today
NEAR_HIGH = 0.92
TIGHT_ATR = 3.6
FALLBACK_R = 2.0  # target, in units of risk, when a preset has no ATR target


def _load_strategies() -> list[dict]:
    """The enabled swing strategies (SPEC §19.1, origin 'swing') as {key, name, entry_rule, exits}."""
    with db.read() as c:
        rows = c.execute(
            "SELECT key, name, entry_rule, exits FROM strategies "
            "WHERE origin='swing' AND enabled=1 ORDER BY id"
        ).fetchall()
    return [
        {"key": r["key"], "name": r["name"], "entry_rule": json.loads(r["entry_rule"]),
         "exits": json.loads(r["exits"])}
        for r in rows
    ]  # fmt: skip


def _num(v: Any) -> float | None:
    return None if v is None or pd.isna(v) else float(v)


def _levels(preset: dict, close: float, atr: float) -> tuple[float, float]:
    """(stop, target) from the preset's ATR exits, off today's close."""
    ex = {e["type"]: e.get("params", {}) for e in preset["exits"]}
    stop = close - float(ex.get("stop_atr", {}).get("k", 2)) * atr
    if "target_atr" in ex:
        return stop, close + float(ex["target_atr"].get("k", 4)) * atr
    return stop, close + FALLBACK_R * (close - stop)


def _row(sym: str, name: str | None, state: str, frame: pd.DataFrame, rs63, industry) -> dict:
    return {
        "symbol": sym, "name": name or sym, "state": state, "strategies": [],
        "close": round(float(frame["close"].iloc[-1]), 2), "trigger": None, "stop": None,
        "target": None, "risk_pct": None, "dist_pct": None,
        "rs63": None if rs63 is None else round(rs63, 1), "industry": industry,
    }  # fmt: skip


def _triggered(frame: pd.DataFrame, bench, presets: list[dict]) -> list[dict]:
    memo: dict = {}  # same frame for every preset: shared conditions are computed once
    return [
        p for p in presets if bool(rules.evaluate(p["entry_rule"], frame, bench, memo=memo).iloc[-1])
    ]


def _forming(frame: pd.DataFrame, atr: float) -> dict | None:
    """market-lab's setup_state: uptrend, within 8% of the 52-week high, 10-day range under 3.6 ATR."""
    if len(frame) < MIN_BARS or not atr > 0:
        return None
    close = frame["close"]
    c = float(close.iloc[-1])
    sma50, sma200 = close.rolling(50).mean().iloc[-1], close.rolling(200).mean().iloc[-1]
    ema20 = close.ewm(span=20, adjust=False).mean().iloc[-1]
    hh252 = float(frame["high"].iloc[-252:].max())
    hh10, ll10 = float(frame["high"].iloc[-10:].max()), float(frame["low"].iloc[-10:].min())
    up = c > sma200 and sma50 > sma200 and ema20 > sma50
    if not (up and c >= NEAR_HIGH * hh252 and hh10 - ll10 < TIGHT_ATR * atr):
        return None
    trigger, stop = hh10 + 0.05, ll10 - 0.3 * atr
    risk = trigger - stop
    return {"trigger": trigger, "stop": stop, "target": trigger + 3 * risk}


def _scan_one(sym: str, name, frame, bench, presets, industry) -> dict | None:
    atr = _num(indicators.compute("atr", frame, bench, n=14).iloc[-1]) or 0.0
    rs = _num(indicators.compute("rel_strength", frame, bench, n=63).iloc[-1])
    close = float(frame["close"].iloc[-1])
    fired = _triggered(frame, bench, presets)
    if fired and atr > 0:
        stop, target = _levels(fired[0], close, atr)
        row = _row(sym, name, "triggered", frame, rs, industry)
        row.update(
            strategies=[p["key"] for p in fired], stop=round(stop, 2), target=round(target, 2),
            risk_pct=round((close - stop) / close * 100, 2),
        )  # fmt: skip
        return row
    f = _forming(frame, atr)
    if f is None:
        return None
    row = _row(sym, name, "forming", frame, rs, industry)
    row.update(
        trigger=round(f["trigger"], 2), stop=round(f["stop"], 2), target=round(f["target"], 2),
        risk_pct=round((f["trigger"] - f["stop"]) / f["trigger"] * 100, 2),
        dist_pct=round((f["trigger"] / close - 1) * 100, 2),
    )  # fmt: skip
    return row


def _order(r: dict) -> tuple:
    rs = r["rs63"]
    return (r["state"] != "triggered", rs is None, -(rs or 0.0), r["symbol"])


def scan(symbols: list[str], ctx=None) -> dict:
    """Check each symbol's last bar against every swing strategy. Never call inside a write transaction."""
    presets = _load_strategies()
    start = (timeutil.today() - timedelta(days=HISTORY_DAYS)).isoformat()
    bench = frames.load_benchmark()
    names = frames.symbol_names()
    loaded = []
    for sym in symbols:
        if ctx is not None:
            ctx.check_stop()
        frame = frames.load_frame(sym, start)
        if len(frame) > 0:
            loaded.append((sym, frame))
    newest = max((f.index[-1] for _, f in loaded), default=None)
    rows: list[dict] = []
    for sym, frame in loaded:
        if ctx is not None:
            ctx.check_stop()
        if (newest - frame.index[-1]).days > STALE_DAYS:
            continue
        try:
            row = _scan_one(sym, names.get(sym), frame, bench, presets, frames.industry_of(sym))
        except Exception:  # one bad symbol never stops the scan
            log.exception("swing radar: %s failed", sym)
            continue
        if row:
            rows.append(row)
    as_of = None if newest is None else newest.date().isoformat()
    return {"at": timeutil.now_iso(), "as_of": as_of, "rows": sorted(rows, key=_order)}


