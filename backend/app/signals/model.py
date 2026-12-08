"""The model portfolio (SPEC §19.7): a paper portfolio that follows the enabled strategies.

Rules: INR 10,00,000, at most 10 equal-size positions (equity / 10, whole shares), signals taken in
order of how many enabled strategies agree on the stock, then the best live win rate. A signal is a
buy rule that is true on bar t; the fill is bar t+1's open (the engine's rule). Each position is exited
by the exits of the strategy it came from, walked by the same code that judges every logged signal
(`signals.outcome`), with the engine's fill prices and §12.1 costs, so a model trade and the matching
signal outcome always agree. Exits depend only on the stock's own bars, so an enable/disable switch can
only change which NEW positions open, never one already held.

`advance` is pure (frames in, trades and equity out); the job in `jobs/defs/model_portfolio.py` loads
the data and writes the rows.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from types import SimpleNamespace

import numpy as np
import pandas as pd

from app.analytics import indicators
from app.backtest import engine
from app.backtest import exits as exits_mod
from app.backtest.costs import fill_price, trade_costs
from app.signals import outcome

CAPITAL = 1_000_000.0
MAX_POSITIONS = 10


@dataclass(frozen=True)
class Candidate:
    """A stock whose buy rule turned true on one bar, with the strategy whose exits it will follow."""

    symbol: str
    strategy_id: int
    agree: int  # enabled strategies whose rule is true for this stock on that bar
    win_rate: float  # that strategy's live win rate, -1 when unknown


def rank(cands: list[Candidate]) -> list[Candidate]:
    """Most strategies agreeing first, then the best live win rate, then symbol (stable)."""
    return sorted(cands, key=lambda c: (-c.agree, -c.win_rate, c.symbol))


def _date(ts: pd.Timestamp) -> str:
    return ts.strftime("%Y-%m-%d")


def plan(
    frame: pd.DataFrame, bench: pd.Series, entry_ts: pd.Timestamp, entry_fill: float, exits: list[dict]
) -> dict | None:
    """Walk one position from its entry bar. Returns {exit_bar, raw, reason, stop, target} (the first
    three None while it is still open), or None when the bar before entry is missing or has no ATR."""
    e = int(frame.index.searchsorted(entry_ts))
    if e < 1 or e >= len(frame) or frame.index[e] != entry_ts:
        return None
    atr = float(indicators.compute("atr", frame, bench, n=14).iloc[e - 1])
    if math.isnan(atr):
        return None
    defs = outcome._exit_defs({"exits": exits})
    pos = {"entry_fill": entry_fill, "atr14": atr}
    states = [dict(d.setup({**pos, "exit_idx": i}, p)) for i, (d, p) in enumerate(defs)]
    stop_i = next((i for i, (d, _) in enumerate(defs) if exits_mod.is_stop(d.type)), None)
    target_i = next((i for i, (d, _) in enumerate(defs) if d.type.startswith("target_")), None)
    hit = outcome._replay(frame, e, defs, states, outcome._rule_signals(frame, bench, defs))
    return {
        "exit_bar": hit[0] if hit else None,
        "raw": hit[1] if hit else None,
        "reason": hit[2] if hit else None,
        "stop": states[stop_i]["level"] if stop_i is not None else None,
        "target": states[target_i]["level"] if target_i is not None else None,
    }


def find_candidates(
    strategies: list[dict],
    frames: dict[str, pd.DataFrame],
    bench: pd.Series,
    fund: dict,
    idx: pd.DatetimeIndex,
    since: pd.Timestamp,
    win_rates: dict[int, float],
) -> dict[pd.Timestamp, list[Candidate]]:
    """{signal bar: candidates} for every bar from `since`: a stock whose buy rule is true on the bar and
    was not true on the bar before (the live "first seen" meaning), ranked later by `rank`. `strategies`
    are dicts with id and entry_rule (a rule dict); the same signal code as the backtester."""
    symbols = sorted(frames)
    entries = []
    for s in strategies:
        sig = engine._Signals(
            SimpleNamespace(entry_rule=s["entry_rule"], exits=[]), frames, bench, fund, None, symbols, idx
        )  # fmt: skip
        entries.append(np.asarray(sig.entry, dtype=bool))
    if not entries:
        return {}
    agree = np.sum(entries, axis=0)
    out: dict[pd.Timestamp, list[Candidate]] = {}
    for k in range(1, len(idx)):
        if idx[k] < since:
            continue
        found: dict[int, list[dict]] = {}
        for s, e in zip(strategies, entries, strict=True):
            for j in np.flatnonzero(e[k] & ~e[k - 1]):
                found.setdefault(int(j), []).append(s)
        cands = []
        for j, hits in found.items():
            best = min(hits, key=lambda s: (-win_rates.get(s["id"], -1.0), s["id"]))
            cands.append(Candidate(symbols[j], best["id"], int(agree[k, j]), win_rates.get(best["id"], -1.0)))
        if cands:
            out[idx[k]] = cands
    return out


def buy_cost(t: dict, model: dict) -> float:
    return trade_costs("buy", t["entry_price"] * t["qty"], model)


def sell_cost(t: dict, model: dict) -> float:
    return trade_costs("sell", t["exit_price"] * t["qty"], model)


def cash_of(trades: list[dict], model: dict, capital: float = CAPITAL) -> float:
    """Cash left: capital, minus every purchase and its costs, plus the proceeds of closed trades."""
    cash = capital
    for t in trades:
        cash -= t["entry_price"] * t["qty"] + buy_cost(t, model)
        if t["status"] == "closed":
            cash += t["exit_price"] * t["qty"] - sell_cost(t, model)
    return cash


def pnl(t: dict, model: dict) -> float:
    """Net profit of a closed trade after slippage and every §12.1 cost."""
    return (t["exit_price"] - t["entry_price"]) * t["qty"] - buy_cost(t, model) - sell_cost(t, model)


def net_return_pct(t: dict, model: dict) -> float:
    """A closed trade's net profit as a % of what it cost to buy, costs included."""
    spent = t["entry_price"] * t["qty"] + buy_cost(t, model)
    return round(pnl(t, model) / spent * 100, 2)


def _qty(size: float, cash: float, fill: float, model: dict) -> int:
    qty = int(min(size, cash) // fill)
    while qty > 0 and fill * qty + trade_costs("buy", fill * qty, model) > cash:
        qty -= 1
    return qty


def _bench_at(bench: pd.Series, ts: pd.Timestamp) -> float | None:
    v = bench.astype(float).asof(ts) if len(bench) else None
    return None if v is None or math.isnan(v) else float(v)


def _close_at(frame: pd.DataFrame, ts: pd.Timestamp) -> float | None:
    v = frame["close"].asof(ts) if len(frame) else None
    return None if v is None or math.isnan(v) else float(v)


def _scale(t: dict, frame: pd.DataFrame, model: dict) -> float:
    """Stored entry price / the entry fill the (re-adjusted) frame gives today: 1.0 unless a split or
    bonus since the purchase changed the adjustment factors."""
    ts = pd.Timestamp(t["entry_date"])
    if ts not in frame.index:
        return 1.0
    now_fill = fill_price("buy", float(frame.at[ts, "open"]), model)
    return t["entry_price"] / now_fill if now_fill > 0 else 1.0


def advance(
    *,
    master: pd.DatetimeIndex,
    prev_day: pd.Timestamp,
    candidates: dict[pd.Timestamp, list[Candidate]],
    exits: dict[int, list[dict]],
    trades: list[dict],
    frames: dict[str, pd.DataFrame],
    bench: pd.Series,
    model: dict,
    prev_equity: float,
    capital: float = CAPITAL,
    max_positions: int = MAX_POSITIONS,
) -> dict:
    """Move the portfolio from `prev_day` to the end of `master`.

    `trades` are all existing trades (open and closed, as dicts like the table rows). `candidates` are
    keyed by the signal bar; they are bought at the next master day's open. Returns
    {trades (every trade, new ones with id None), equity [(day, equity, nifty)], levels
    {(symbol, entry_date): {stop, target}} for the open ones}."""
    trades = [dict(t) for t in trades]
    plans: dict[int, dict] = {}  # index into trades -> plan

    def plan_of(i: int) -> dict | None:
        """The exit walk, in the stored entry's price scale. Frames are adjusted with today's factors,
        so after a split or bonus the frame's entry bar no longer matches the stored price: the walk runs
        on the frame's own entry fill and its prices are scaled back by `scale` (1.0 without a split)."""
        if i not in plans:
            t = trades[i]
            frame = frames.get(t["symbol"])
            p = None
            own = exits.get(t["strategy_id"])
            if frame is not None and len(frame) and own:
                ts = pd.Timestamp(t["entry_date"])
                scale = _scale(t, frame, model)
                p = plan(frame, bench, ts, t["entry_price"] / scale, own)
                if p is not None:
                    p["scale"] = scale
                    p["stop"] = p["stop"] * scale if p["stop"] is not None else None
                    p["target"] = p["target"] * scale if p["target"] is not None else None
            plans[i] = p  # type: ignore[assignment]
        return plans[i]

    equity: list[tuple[str, float, float | None]] = []
    days = [d for d in master if d > prev_day]
    last_equity = prev_equity
    for t_ts in days:
        # 1. buys at this day's open, for signals on the bar before
        k = master.get_loc(t_ts)
        signal_ts = master[k - 1] if k > 0 else None
        held_open = [t for t in trades if t["status"] == "open"]
        if signal_ts is not None and signal_ts >= prev_day and candidates.get(signal_ts):
            held = {t["symbol"] for t in held_open}
            free = max_positions - len(held_open)
            for c in rank(candidates[signal_ts]):
                if free <= 0:
                    break
                frame = frames.get(c.symbol)
                if c.symbol in held or frame is None or t_ts not in frame.index:
                    continue
                if signal_ts not in frame.index:
                    continue
                e = int(frame.index.searchsorted(t_ts))
                if e < 1 or frame.index[e - 1] != signal_ts:
                    continue
                fill = fill_price("buy", float(frame["open"].iloc[e]), model)
                cash = cash_of(trades, model, capital)
                qty = _qty(last_equity / max_positions, cash, fill, model)
                if qty < 1:
                    continue
                trade = {
                    "id": None, "strategy_id": c.strategy_id, "symbol": c.symbol,
                    "entry_date": _date(t_ts), "entry_price": fill, "qty": qty,
                    "exit_date": None, "exit_price": None, "exit_reason": None, "status": "open",
                }  # fmt: skip
                trades.append(trade)
                if plan_of(len(trades) - 1) is None:  # no ATR or a gap in the bars: not a usable plan
                    trades.pop()
                    plans.pop(len(trades), None)
                    continue
                held.add(c.symbol)
                free -= 1
        # 2. sells whose exit bar is this day (or earlier, if an earlier run lacked the bar)
        for i, tr in enumerate(trades):
            if tr["status"] != "open":
                continue
            frame = frames.get(tr["symbol"])
            if tr["strategy_id"] not in exits:  # its strategy was deleted: sell at this day's open
                if frame is not None and t_ts in frame.index:
                    sc = _scale(tr, frame, model)
                    tr["exit_date"] = _date(t_ts)
                    tr["exit_price"] = fill_price("sell", float(frame.at[t_ts, "open"]), model) * sc
                    tr["exit_reason"] = "strategy deleted"
                    tr["status"] = "closed"
                continue
            p = plan_of(i)
            if p is None or p["exit_bar"] is None or frame is None:
                continue
            exit_ts = frame.index[p["exit_bar"]]
            if exit_ts <= t_ts:
                tr["exit_date"] = _date(exit_ts)
                tr["exit_price"] = fill_price("sell", float(p["raw"]), model) * p["scale"]
                tr["exit_reason"] = p["reason"]
                tr["status"] = "closed"
        # 3. mark to market
        value = cash_of(trades, model, capital)
        for tr in trades:
            if tr["status"] == "open":
                close = _close_at(frames[tr["symbol"]], t_ts) if tr["symbol"] in frames else None
                sc = _scale(tr, frames[tr["symbol"]], model) if close is not None else 1.0
                value += tr["qty"] * (close * sc if close is not None else tr["entry_price"])
        last_equity = value
        equity.append((_date(t_ts), value, _bench_at(bench, t_ts)))

    levels = {}
    for i, tr in enumerate(trades):
        if tr["status"] == "open" and (p := plan_of(i)):
            lv = {"stop": p["stop"], "target": p["target"], "scale": p["scale"]}
            levels[(tr["symbol"], tr["entry_date"])] = lv
    return {"trades": trades, "equity": equity, "levels": levels}
