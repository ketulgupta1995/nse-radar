"""Home's one next step (SPEC §22.5, N056; the ticket's planner notes override the spec's rule list).

First match wins: `exit`, `place_order`, then `hold` or `wait`. Pure functions: the route in
`api/summaries.py` gathers the positions and ideas and hands them in, with the IST clock from `timeutil`.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from urllib.parse import quote, urlencode

MARKET_OPEN = (9, 0)  # IST, same hours as the order slip (frontend lib/orderSlip.ts)
MARKET_CLOSE = (15, 30)
BUILD_FROM = (17, 30)  # the evening build starts here (SPEC §22.9)
NEAR_TARGET_ATRS = 1.0


def _minutes(now: datetime) -> int:
    return now.hour * 60 + now.minute


def is_weekday(now: datetime) -> bool:
    return now.weekday() < 5


def after_close(now: datetime) -> bool:
    """A weekday from 15:30 IST: the evening, when tonight's ideas are due."""
    return is_weekday(now) and _minutes(now) >= MARKET_CLOSE[0] * 60 + MARKET_CLOSE[1]


def market_open(now: datetime) -> bool:
    lo, hi = MARKET_OPEN[0] * 60 + MARKET_OPEN[1], MARKET_CLOSE[0] * 60 + MARKET_CLOSE[1]
    return is_weekday(now) and lo <= _minutes(now) < hi


def _group(n: int) -> str:
    s = str(n)
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return ",".join([*parts, tail])


def inr(v: float) -> str:
    """₹2,850 or ₹2,850.50, with Indian digit grouping (as `<Num kind="inr">` shows it)."""
    whole = round(v, 2)
    text = _group(int(abs(whole)))
    cents = round(abs(whole) % 1 * 100)
    return f"{'-' if whole < 0 else ''}₹{text}{f'.{cents:02d}' if cents else ''}"


def _step(
    kind: str, title: str, body: str, action: dict | None = None, symbol: str | None = None, **extra
) -> dict:
    return {"kind": kind, "title": title, "body": body, "action": action, "symbol": symbol, **extra}


def _sell_when(now: datetime) -> str:
    if market_open(now):
        return "Sell now (the market is open)."
    if after_close(now):
        return "Sell at tomorrow's open (AMO tonight)."
    return "Sell at the next open (AMO now)."


def exit_step(now: datetime, positions: list[dict], atr_of: Callable[[str], float | None]) -> dict | None:
    """A position that closed at or below its stop wins; else one within 1 ATR of its target."""
    held = [p for p in positions if p.get("last_close") is not None]
    for p in held:
        if p.get("stop") and p["last_close"] <= p["stop"]:
            sym = p["symbol"]
            paper = " (practice trade)" if p.get("paper") else ""
            return _step("exit", f"{sym} closed below its stop {inr(p['stop'])}",
                         f"{sym} closed below its stop {inr(p['stop'])}{paper}. {_sell_when(now)}",
                         {"label": "Open My trades", "to": "/trades"}, sym)  # fmt: skip
    for p in held:
        target, last = p.get("target"), p["last_close"]
        if not target:
            continue
        atr = atr_of(p["symbol"]) if last >= target * 0.8 else None
        if last >= target or (atr is not None and target - last <= NEAR_TARGET_ATRS * atr):
            sym = p["symbol"]
            word = "reached" if last >= target else "is close to"
            paper = " (practice trade)" if p.get("paper") else ""
            return _step("exit", f"{sym} {word} its target {inr(target)}",
                         f"{sym} {word} its target {inr(target)}{paper}. Consider taking the profit. "
                         f"{_sell_when(now)}",
                         {"label": "Open My trades", "to": "/trades"}, sym)  # fmt: skip
    return None


def slip_path(symbol: str, plan: dict) -> str:
    q = urlencode({"entry": plan["entry"], "stop": plan["stop"], "target": plan["target"]})
    return f"/trades/slip/{quote(symbol)}?{q}"


def order_step(now: datetime, idea: dict, sized: dict) -> dict | None:
    """The top idea with the order slip's numbers; None when the money does not stretch to one share."""
    if sized["qty"] < 1:
        return None
    sym, plan = idea["symbol"], idea["plan"]
    shares = f"{sized['qty']} {'share' if sized['qty'] == 1 else 'shares'}"
    lead = "Tonight's idea" if after_close(now) else "Today's idea"
    body = (
        f"{shares} at {inr(plan['entry'])} · stop {inr(plan['stop'])} · "
        f"{inr(sized['money_needed'])} needed, at most {inr(sized['money_at_risk'])} at risk."
    )
    order = {"qty": sized["qty"], "limit": plan["entry"], "stop": plan["stop"], "target": plan["target"],
             "money_needed": sized["money_needed"], "money_at_risk": sized["money_at_risk"],
             "capped": sized.get("capped", False), "strategy_id": idea.get("strategy_id")}  # fmt: skip
    return _step("place_order", f"{lead}: buy {sym}", body,
                 {"label": "Order slip", "to": slip_path(sym, plan)}, sym, order=order)  # fmt: skip


def next_build_due(now: datetime) -> str:
    """When the next evening build is due: tonight before it on a weekday, else the next weekday."""
    if is_weekday(now) and _minutes(now) < BUILD_FROM[0] * 60 + BUILD_FROM[1] + 30:
        return "tonight, about 18:00"
    day = now + timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return f"{day.strftime('%a')} {day.day} {day.strftime('%b')} evening, about 18:00"


def ideas_ready(now: datetime, built: dict | None) -> bool:
    """False on a weekday evening until tonight's build has finished (not yesterday's idea as tonight's)."""
    if not after_close(now):
        return True
    return bool(built and built.get("day") == now.date().isoformat())


def not_ready_step(now: datetime, built: dict | None, n_open: int) -> dict:
    if built and built.get("at"):
        stamp = datetime.fromisoformat(built["at"])
        last = f"The last build finished {stamp.day} {stamp.strftime('%b')} at {stamp.strftime('%H:%M')}."
    else:
        last = "No build has finished yet."
    body = f"They are built about 20 minutes after NSE publishes the day's prices. {last}"
    if n_open:
        body += f" Meanwhile your {n_open} {'trade is' if n_open == 1 else 'trades are'} inside their plans."
    return _step("wait", "Tonight's ideas are not ready yet", body, None)


def hold_step(n_open: int) -> dict:
    body = (
        "Your 1 trade is inside its plan." if n_open == 1 else f"Your {n_open} trades are inside their plans."
    )
    return _step("hold", "Nothing to do today", body, {"label": "Open My trades", "to": "/trades"})


def wait_step(now: datetime) -> dict:
    when = "tonight" if after_close(now) else "today"
    body = f"Doing nothing is a fine trade. The next ideas are due {next_build_due(now)}."
    return _step("wait", f"No ideas {when}", body, None)


def decide(
    now: datetime,
    positions: list[dict],
    ideas: list[dict],
    built: dict | None,
    size: Callable[[dict], dict],
    atr_of: Callable[[str], float | None],
) -> dict:
    """`positions`: open ones (real and paper) with symbol, stop, target, last_close, paper.
    `ideas`: flagged ideas from switched-on strategies, best first, each {symbol, plan, strategy_id}."""
    step = exit_step(now, positions, atr_of)
    if step:
        return step
    ready = ideas_ready(now, built)
    held = {p["symbol"] for p in positions}
    if ready:
        for idea in ideas:
            if idea["symbol"] in held or not idea.get("plan"):
                continue
            step = order_step(now, idea, size(idea["plan"]))
            if step:
                return step
    else:
        return not_ready_step(now, built, len(positions))
    return hold_step(len(positions)) if positions else wait_step(now)
