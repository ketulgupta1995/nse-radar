"""One-stock trade walk for the stock chart (SPEC §18, N026).

Same rules as the engine: the signal is read at the close of day t, the buy fills at the open of
t+1 (with slippage), intraday exits are checked on each later bar (stops before targets, a gap
through a level fills at the open), close exits fill at the next open, one position at a time.
"""

import math

import numpy as np
import pandas as pd

from app import db
from app.analytics import indicators, rules
from app.backtest import exits as exits_mod
from app.backtest.costs import fill_price, trade_costs

NOTIONAL_INR = 100_000.0  # trade size used only to turn rupee charges into a percentage


def _inds(node: object) -> set[str]:
    """Every indicator name used anywhere in a rule (a nested dict)."""
    found: set[str] = set()
    if isinstance(node, dict):
        if isinstance(node.get("ind"), str):
            found.add(node["ind"])
        for v in node.values():
            found |= _inds(v)
    elif isinstance(node, list):
        for v in node:
            found |= _inds(v)
    return found


def uses_bench(entry_rule: dict, exits: list[dict]) -> bool:
    """True if any rule needs the market index (relative strength, index trend)."""
    rule_list = [entry_rule, *[e["params"]["rule"] for e in exits if "rule" in e.get("params", {})]]
    return bool(_inds(rule_list) & {"rel_strength", "index_vs_sma"})


def _level(state: dict) -> float | None:
    v = state.get("level")
    return None if v is None or not math.isfinite(v) else round(float(v), 4)


def _bool_array(rule: dict, frame: pd.DataFrame, bench) -> np.ndarray:
    return rules.evaluate(rule, frame, bench).to_numpy(dtype=bool)


def trades_on(
    frame: pd.DataFrame, entry_rule: dict, exits: list[dict], bench=None, cost_model: dict | None = None
) -> list[dict]:
    """Every trade `entry_rule` + `exits` would have taken on this stock, oldest first."""
    n = len(frame)
    if n < 2:
        return []
    model = cost_model if cost_model is not None else db.get_setting("cost_model")
    defs, params = [], []
    for e in exits:
        d = exits_mod.EXITS[e["type"]]
        defs.append(d)
        params.append(exits_mod.resolve_params(d, e.get("params", {})))
    order = sorted(
        (i for i, d in enumerate(defs) if d.when == "intraday"),
        key=lambda i: not exits_mod.is_stop(defs[i].type),
    )
    close_exits = [i for i, d in enumerate(defs) if d.when == "close"]
    first_stop = next((i for i, d in enumerate(defs) if exits_mod.is_stop(d.type)), None)
    first_target = next((i for i, d in enumerate(defs) if d.type.startswith("target_")), None)

    entry = _bool_array(entry_rule, frame, bench)
    exit_sig = {i: _bool_array(p["rule"], frame, bench) for i, p in enumerate(params) if "rule" in p}
    atr = indicators.compute("atr", frame, bench, n=14).to_numpy(dtype=float)
    o, h, lo, c = (frame[k].to_numpy(dtype=float) for k in ("open", "high", "low", "close"))
    dates = [d.strftime("%Y-%m-%d") for d in frame.index]

    trades: list[dict] = []
    pos: dict | None = None
    pending_sell: str | None = None
    pending_buy: float | None = None  # the ATR at the signal day

    def close_trade(t: int, price: float, reason: str, slip: bool = True) -> None:
        nonlocal pos, pending_sell
        assert pos is not None
        px = fill_price("sell", price, model) if slip else price
        value = px * pos["qty"]
        proceeds = value - trade_costs("sell", value, model)
        invested = pos["entry"] * pos["qty"] + pos["buy_cost"]
        trades.append(
            {
                "entry_date": pos["date"],
                "entry": round(pos["entry"], 4),
                "exit_date": dates[t],
                "exit": round(px, 4),
                "reason": reason,
                "stop": pos["stop"],
                "target": pos["target"],
                "pnl_pct": round((proceeds - invested) / invested * 100, 3),
                "days": t - pos["t"],
                "open": reason == "still open",
            }
        )
        pos, pending_sell = None, None

    for t in range(n):
        bar = {"open": o[t], "high": h[t], "low": lo[t], "close": c[t]}
        if pos is not None and pending_sell is not None:  # 1. scheduled sale fills at today's open
            close_trade(t, o[t], pending_sell)
        if pos is not None:  # 2. intraday exits (stops first)
            for i in order:
                ctx = {"days_held": t - pos["t"], "signals": {}, "idx": i}
                hit, price, reason = defs[i].check(pos["states"][i], bar, ctx)
                if hit:
                    close_trade(t, o[t] if price is None else price, reason)
                    break
        if pos is None and pending_buy is not None:  # 3. entry fills at today's open
            ep = fill_price("buy", o[t], model)
            pos0 = {"entry_fill": ep, "atr14": pending_buy}
            states = [dict(defs[i].setup({**pos0, "exit_idx": i}, params[i])) for i in range(len(defs))]
            qty = NOTIONAL_INR / ep
            pos = {
                "t": t, "date": dates[t], "entry": ep, "qty": qty, "states": states,
                "buy_cost": trade_costs("buy", ep * qty, model),
                "stop": None if first_stop is None else _level(states[first_stop]),
                "target": None if first_target is None else _level(states[first_target]),
            }  # fmt: skip
        pending_buy = None
        if pos is not None and pending_sell is None:  # 5. close exits schedule a sale at the next open
            sig = {i: bool(a[t]) for i, a in exit_sig.items()}
            for i in close_exits:
                ctx = {"days_held": t - pos["t"], "signals": sig, "idx": i}
                hit, _, reason = defs[i].check(pos["states"][i], bar, ctx)
                if hit:
                    pending_sell = reason
                    break
        ok_atr = math.isfinite(atr[t])  # ATR-based stops need a warmed-up ATR
        if t < n - 1 and entry[t] and ok_atr and (pos is None or pending_sell is not None):  # 6. new signal
            pending_buy = float(atr[t])
    if pos is not None:  # still open at the end: shown at the last close
        close_trade(n - 1, c[n - 1], "still open", slip=False)
    return trades


def buy_signal(frame: pd.DataFrame, entry_rule: dict, trades: list[dict], bench=None) -> dict | None:
    """The entry rule fired at the last close while not in a trade: the strategy would buy at the next open.

    Returns the signal day and its close, or None (no signal, ATR not warmed up, or already holding)."""
    if frame.empty or (trades and trades[-1]["open"]):
        return None
    entry = _bool_array(entry_rule, frame, bench)
    atr = indicators.compute("atr", frame, bench, n=14).to_numpy(dtype=float)
    if not (entry[-1] and math.isfinite(atr[-1])):
        return None
    return {"date": frame.index[-1].strftime("%Y-%m-%d"), "close": round(float(frame["close"].iloc[-1]), 4)}
