"""The decision for one stock (SPEC §23.2, N062): verdict, plan, holding and past ideas.

Pure logic over the signal log, open positions, settings and the stock's own bars. The plan always
comes from the logged idea in `signals`, never from `symbol_summary`. The route only calls `build_decision`.
"""

from __future__ import annotations

import json
import math
import sqlite3
from typing import Any

import numpy as np
import pandas as pd

from app import db
from app.analytics import adjust, frames, indicators, position_scales
from app.backtest import exits as exits_mod
from app.signals import outcome

LIVE_SOURCE = "strategy"  # live ideas: logged by the strategies (never replay, screen or shortlist)
STOP_REASONS = ("stop", "trailing stop")  # exit reasons that mean the stop was hit
RECENT_CLOSED_DAYS = 5  # a closed idea stays current for this many trading days (so "Plan broken" shows)
TITLES = {
    "broken": "Plan broken", "too_old": "Too old", "extended": "Extended, skip", "wait": "Wait for a dip",
    "buy_zone": "In buy zone", "stop_hit": "Stop hit", "target_hit": "Target reached",
    "exit_signal": "Exit signal", "hold": "Hold", "none": "No idea today",
    "price_check": "Check at your broker",
}  # fmt: skip
NO_IDEA = "No switched-on strategy flags this stock."


def _round(v: Any, n: int = 2) -> float | None:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    return round(float(v), n)


def _label(day: str) -> str:
    return pd.Timestamp(day).strftime("%-d %b")


def _bars_after(frame: pd.DataFrame, day: str) -> int:
    """Trading days after `day` (the stock's own bars are the trading calendar)."""
    return int((frame.index > pd.Timestamp(day)).sum())


def _records(conn: sqlite3.Connection, ids: list[int]) -> dict[int, dict]:
    """§23.2 `live` for each strategy: closed live ideas only (`source='strategy'`)."""
    out = {i: {"closed": 0, "up_pct": None, "avg_excess_pct": None, "since": None} for i in ids}
    if not ids:
        return out
    marks = ",".join("?" * len(ids))
    rows = conn.execute(
        "SELECT g.strategy_id AS sid, COUNT(*) AS closed, "
        "SUM(CASE WHEN o.return_pct > 0 THEN 1 ELSE 0 END) AS ups, AVG(o.excess_pct) AS avg_excess, "
        "MIN(g.as_of) AS since FROM signals g JOIN signal_outcomes o ON o.signal_id = g.id "
        f"WHERE o.status = 'closed' AND g.source = ? AND g.strategy_id IN ({marks}) GROUP BY g.strategy_id",
        [LIVE_SOURCE, *ids],
    ).fetchall()
    for r in rows:
        out[r["sid"]] = {
            "closed": r["closed"],
            "up_pct": _round(100 * r["ups"] / r["closed"], 1),
            "avg_excess_pct": _round(r["avg_excess"]),
            "since": r["since"],
        }
    return out


def _rank(sid: int, rec: dict) -> tuple:
    """Best live record first; no record last; ties: more closed ideas, then lower strategy id."""
    avg = rec["avg_excess_pct"]
    return (avg is None, -(avg or 0.0), -rec["closed"], sid)


def _max_hold(exit_config: Any, default_days: int) -> int:
    cfg = exit_config if isinstance(exit_config, dict) else json.loads(exit_config or "{}")
    for e in cfg.get("exits", []):
        if e.get("type") == "time_stop":
            return int(exits_mod.resolve_params(exits_mod.EXITS["time_stop"], e.get("params") or {})["days"])
    return default_days


def _plan(row: dict, default_days: int) -> dict:
    entry, stop, target = row["planned_entry"], row["planned_stop"], row["planned_target"]
    cfg = json.loads(row["exit_config"])
    risk = entry - stop
    return {
        "signal_id": row["id"],
        "flagged": row["as_of"],
        "entry": _round(entry),
        "stop": _round(stop),
        "target": _round(target),
        "atr": _round(row["atr14"]),
        # loss if stopped out on the model's notional (exit_config), the same basis as the outcome
        "risk_inr": None if risk <= 0 else round(risk * cfg.get("notional_inr", 100000) / entry),
        "risk_pct": _round(risk / entry * 100),
        "rr": _round((target - entry) / risk) if risk > 0 else None,
        "max_hold_days": _max_hold(cfg, default_days),
    }


def _idea_verdict(
    row: dict, close: float, days: int, max_hold: int, zone: float, ext: float, name: str
) -> tuple[str, str]:
    """§23.2 idea verdicts, first match wins. x = (close - entry) / ATR."""
    entry, stop, target, atr = row["planned_entry"], row["planned_stop"], row["planned_target"], row["atr14"]
    x = (close - entry) / atr
    lead = f"{name} flagged this on {_label(row['as_of'])}."
    now = f"Today's close is {abs(x):.1f} ATR {'above' if x >= 0 else 'below'} its entry."
    closed = row["ostatus"] == "closed"
    if closed and row["exit_reason"] in STOP_REASONS:
        return "broken", f"{lead} The stop at {stop:.2f} was hit on {_label(row['exit_date'])}."
    if close < stop:
        return "broken", f"{lead} Today's close {close:.2f} is below the stop {stop:.2f}."
    if (closed and row["exit_reason"] == "time stop") or days > max_hold:
        return "too_old", f"{lead} That was {days} trading days ago; the plan allows {max_hold}."
    if x > ext:
        return "extended", f"{lead} {now} That is past the {ext:g} ATR limit."
    if close > entry + (target - entry) / 2:
        return "extended", f"{lead} Today's close {close:.2f} is past halfway to the target {target:.2f}."
    if x > zone:
        return "wait", f"{lead} {now} Wait for a dip back within {zone:g} ATR."
    return "buy_zone", f"{lead} {now} Inside the buy zone."


def _rule_fired(exits: list[dict], frame: pd.DataFrame) -> bool:
    """Does a `rule_exit` of this strategy fire at the last close? Same check as the backtest's exits."""
    defs = outcome._exit_defs({"exits": exits})
    if not any(d.type == "rule_exit" for d, _ in defs):
        return False
    sigs = outcome._rule_signals(frame, frames.load_benchmark(), defs)
    bar = outcome._bar(frame, len(frame) - 1)
    last = {i: bool(s[-1]) for i, s in sigs.items()}  # keyed by exit index, as in outcome._replay
    return any(defs[i][0].check({}, bar, {"days_held": 0, "signals": last, "idx": i})[0] for i in sigs)


def _holding(
    conn: sqlite3.Connection,
    pos: dict,
    frame: pd.DataFrame,
    close: float,
    atr: float | None,
    default_days: int,
) -> tuple[dict, str, str]:
    """(position, verdict key, reason). Stop and target fall back to the strategy's latest idea here.

    Shown in TODAY's prices, like the chart it is drawn on and the broker: after a split, bonus or demerger
    since the buy the stored entry, stop and target (buy day's prices) are multiplied by `entry_scale`;
    `bought_price` keeps what was paid. A strategy idea's stop is already in its own (recent) prices.
    A jump no split explains yet (`position_scales.jump_day`) gives `price_check` instead of a stop."""
    scale = adjust.entry_scale(pos["symbol"], pos["entry_date"], conn)  # one stock: cheap enough here
    sid = pos["source_strategy_id"]
    latest = None
    exits: list[dict] = []
    if sid is not None:
        latest = conn.execute(
            "SELECT planned_stop, planned_target, exit_config FROM signals "
            "WHERE source = ? AND strategy_id = ? AND symbol = ? ORDER BY as_of DESC, id DESC LIMIT 1",
            (LIVE_SOURCE, sid, pos["symbol"]),
        ).fetchone()
        srow = conn.execute("SELECT exits FROM strategies WHERE id = ?", (sid,)).fetchone()
        exits = json.loads(srow["exits"]) if srow else []
    stop = pos["stop"] * scale if pos["stop"] is not None else (latest["planned_stop"] if latest else None)
    target = (
        pos["target"] * scale if pos["target"] is not None else (latest["planned_target"] if latest else None)
    )
    if pos["time_stop_date"]:
        max_hold = int(
            np.busday_count(np.datetime64(pos["entry_date"]), np.datetime64(pos["time_stop_date"]))
        )
    else:
        max_hold = _max_hold(latest["exit_config"], default_days) if latest else default_days
    entry = pos["entry_price"] * scale
    pnl_pct = (close / entry - 1) * 100
    jump = position_scales.jump_day(frame, pos["entry_date"])
    out = {
        "id": pos["id"],
        "qty": pos["qty"],
        "entry_date": pos["entry_date"],
        "entry_price": _round(entry),
        "bought_price": _round(pos["entry_price"]),
        "price_scale": scale,
        "price_check": jump,
        "stop": _round(stop),
        "target": _round(target),
        "pnl_inr": round((close / scale - pos["entry_price"]) * pos["qty"]),
        "pnl_pct": _round(pnl_pct),
        "to_stop_atr": None if stop is None or not atr else _round((close - stop) / atr),
        "to_target_atr": None if target is None or not atr else _round((target - close) / atr),
        "days_held": _bars_after(frame, pos["entry_date"]),
        "max_hold_days": max_hold,
    }
    crossed = (stop is not None and close <= stop) or (target is not None and close >= target)
    if jump and crossed:
        return out, "price_check", (
            f"The price moved by more than a fifth in one day on {_label(jump)}. That is usually a split or "
            "bonus the app has not loaded yet, not a real move. Check your number of shares at your broker: "
            "if it changed, nothing is wrong. If it did not, the move is real and your stop and target apply."
        )
    if stop is not None and close <= stop:
        return out, "stop_hit", f"Today's close {close:.2f} is at or below the stop {stop:.2f}."
    if target is not None and close >= target:
        return out, "target_hit", f"Today's close {close:.2f} reached the target {target:.2f}."
    if exits and _rule_fired(exits, frame):
        return out, "exit_signal", "The strategy's exit rule fired at today's close."
    return out, "hold", f"Price is {pnl_pct:+.1f}% since you bought."


def _is_current(row: dict, cutoff: str | None) -> bool:
    if row["ostatus"] in (None, "pending", "open"):
        return True
    return row["ostatus"] == "closed" and cutoff is not None and (row["exit_date"] or "") >= cutoff


def _past(ideas: list[dict], names: dict[int, str]) -> dict:
    rows = [
        {
            "signal_id": r["id"],
            "strategy_id": r["strategy_id"],
            "strategy_name": names.get(r["strategy_id"], r["strategy_name"]),
            "as_of": r["as_of"],
            "entry_date": r["entry_date"],
            "exit_date": r["exit_date"],
            "status": r["ostatus"] or "pending",
            "exit_reason": r["exit_reason"],
            "days_held": r["days_held"],
            "excess_pct": _round(r["excess_pct"]),
        }
        for r in ideas
    ]
    closed = [r for r in rows if r["status"] == "closed"]
    excess = [r["excess_pct"] for r in closed if r["excess_pct"] is not None]
    summary = {
        "n": len(rows),
        "closed": len(closed),
        "beat": sum(1 for v in excess if v > 0),
        "avg_excess_pct": _round(sum(excess) / len(excess)) if excess else None,
    }
    return {"summary": summary, "rows": rows}


def build_decision(conn: sqlite3.Connection, sym: str, strategy_id: int | None = None) -> dict | None:
    """The §23.2 decision for `sym`; None when the symbol is unknown."""
    frame = frames.load_frame(sym)
    known = len(frame) > 0 or conn.execute("SELECT 1 FROM symbols WHERE symbol = ?", (sym,)).fetchone()
    if not known:
        return None
    zone = float(db.get_setting("verdict_zone_atr", conn))
    ext = float(db.get_setting("verdict_extended_atr", conn))
    default_days = int(db.get_setting("default_time_stop_weeks", conn)) * 5
    names = {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM strategies")}
    enabled = {r["id"] for r in conn.execute("SELECT id FROM strategies WHERE enabled = 1")}

    priced = len(frame) > 0
    close = float(frame["close"].iloc[-1]) if priced else None
    atr = _atr(frame) if priced else None
    as_of = frame.index[-1].strftime("%Y-%m-%d") if priced else None
    cutoff = frame.index[max(0, len(frame) - RECENT_CLOSED_DAYS)].strftime("%Y-%m-%d") if priced else None

    ideas = [
        dict(r)
        for r in conn.execute(
            "SELECT g.*, o.status AS ostatus, o.entry_date, o.exit_date, o.exit_reason, o.days_held, "
            "o.excess_pct FROM signals g LEFT JOIN signal_outcomes o ON o.signal_id = g.id "
            "WHERE g.source = ? AND g.symbol = ? ORDER BY g.as_of DESC, g.id DESC",
            (LIVE_SOURCE, sym),
        ).fetchall()
    ]
    ideas = [r for r in ideas if r["strategy_id"] in enabled]
    current: dict[int, dict] = {}  # newest current idea per strategy
    for r in ideas:
        if _is_current(r, cutoff) and r["strategy_id"] not in current:
            current[r["strategy_id"]] = r

    pos = conn.execute(
        "SELECT * FROM positions WHERE symbol = ? AND status = 'open' ORDER BY id LIMIT 1", (sym,)
    ).fetchone()
    pos = dict(pos) if pos else None
    pos_sid = pos["source_strategy_id"] if pos else None
    records = _records(conn, sorted(set(current) | ({pos_sid} if pos_sid is not None else set())))
    ranked = sorted(current, key=lambda s: _rank(s, records[s]))
    lead = strategy_id if strategy_id in current else (ranked[0] if ranked else None)
    also = [
        {"id": s, "name": names.get(s), "live": records[s], "signal_id": current[s]["id"]}
        for s in ranked
        if s != lead
    ]
    past = _past(ideas, names)

    mode, verdict, strategy, plan, position = "none", _none(), None, None, None
    if priced:
        if lead is not None:
            row = current[lead]
            plan = _plan(row, default_days)
            strategy = {"id": lead, "name": names.get(lead), "live": records[lead]}
            key, reason = _idea_verdict(
                row,
                close,
                _bars_after(frame, plan["flagged"]),
                plan["max_hold_days"],
                zone,
                ext,
                names.get(lead) or "Strategy",
            )
            mode, verdict = "idea", {"key": key, "title": TITLES[key], "reason": reason}
        if pos is not None:
            position, key, reason = _holding(conn, pos, frame, close, atr, default_days)
            mode, verdict = "holding", {"key": key, "title": TITLES[key], "reason": reason}
            if strategy is None and pos_sid is not None:
                strategy = {"id": pos_sid, "name": names.get(pos_sid), "live": records[pos_sid]}
    return {
        "symbol": sym,
        "as_of": as_of,
        "close": _round(close),
        "atr14": _round(atr),
        "mode": mode,
        "verdict": verdict,
        "strategy": strategy,
        "plan": plan,
        "also": also,
        "position": position,
        "past": past,
    }


def _none() -> dict:
    return {"key": "none", "title": TITLES["none"], "reason": NO_IDEA}


def _atr(frame: pd.DataFrame) -> float | None:
    v = float(indicators.compute("atr", frame, None, n=14).iloc[-1])
    return None if math.isnan(v) or v <= 0 else v
