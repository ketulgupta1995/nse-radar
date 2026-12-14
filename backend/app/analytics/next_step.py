"""Home's one next step (SPEC §22.5, N056; the ticket's planner notes override the spec's rule list).

First match wins: `exit`, `place_order`, then `hold` or `wait`. Pure functions: the route in
`api/summaries.py` gathers the positions and ideas and hands them in, with the IST clock from `timeutil`.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timedelta
from urllib.parse import quote, urlencode

MARKET_OPEN = (9, 0)  # IST, same hours as the order slip (frontend lib/orderSlip.ts)
MARKET_CLOSE = (15, 30)
BUILD_FROM = (17, 30)  # the evening build starts here (SPEC §22.9)
GIVE_UP = (21, 0)  # no build by now: a market holiday or NSE is late, so show the last ideas again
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


def _sell_how(now: datetime, p: dict) -> str:
    """A real trade is sold at the broker. A practice trade closes itself in the evening build, at the next
    open (SPEC §22.8): nothing to sell and nothing to log."""
    if p.get("paper"):
        return ("It is a practice trade: the app closes it for you at the next open, in the evening update "
                "that has that day's prices. Nothing to do.")
    return _sell_when(now)


def _check_step(now: datetime, p: dict, what: str, level: float, stale: bool) -> dict:
    """Instead of "sell": the price crossed the stop or target, but a split or bonus the app has not loaded
    yet may be the reason (`position_scales`). The owner checks the share count at the broker first."""
    sym = p["symbol"]
    if p.get("price_check") and not stale:
        why = (f"{sym}'s price moved by more than a fifth in one day ({_day_text(p['price_check'])} close), "
               f"so it shows past its {what} {inr(level)}. That is usually a split or bonus the app has not "
               "loaded yet, not a real move.")  # fmt: skip
    else:
        why = (f"{sym} shows past its {what} {inr(level)}, but tonight's update has not finished checking "
               "for splits and bonuses yet.")  # fmt: skip
    if p.get("paper"):
        then = "It is a practice trade: the app waits until it has caught up. Nothing to do."
    else:
        then = ("Check your number of shares at your broker: if it changed, nothing is wrong and you do not "
                f"need to sell. If it did not, the {what} is real. {_sell_when(now)}")  # fmt: skip
    return _step("exit", f"Check {sym} at your broker first", f"{why} {then}",
                 {"label": "Open My trades", "to": "/trades"}, sym, check=True)  # fmt: skip


def exit_step(
    now: datetime,
    positions: list[dict],
    atr_of: Callable[[str], float | None],
    prices_day: str | None = None,
    scales_stale: bool = False,
) -> dict | None:
    """A position that closed at or below its stop wins; else one within 1 ATR of its target.
    `prices_day` is the latest trading day with prices: a close from before the buy says nothing about it.
    Positions are in today's prices (`positions._decorate`). A position with `price_check` (a jump no split
    explains yet), or any position while `scales_stale` (the nightly scales are older than the prices), gets
    a "check at your broker" step instead of "sell": a false sell is the worst thing this card can say."""
    held = [
        p for p in positions
        if p.get("last_close") is not None and (not prices_day or p.get("entry_date", "") <= prices_day)
    ]  # fmt: skip
    # real money first: a practice trade (which closes itself) must never hide a real stop or target
    held.sort(key=lambda p: bool(p.get("paper")))
    for p in held:
        if p.get("stop") and p["last_close"] <= p["stop"]:
            if p.get("price_check") or scales_stale:
                return _check_step(now, p, "stop", p["stop"], scales_stale)
            sym = p["symbol"]
            paper = " (practice trade)" if p.get("paper") else ""
            return _step("exit", f"{sym} closed below its stop {inr(p['stop'])}",
                         f"{sym} closed below its stop {inr(p['stop'])}{paper}. {_sell_how(now, p)}",
                         {"label": "Open My trades", "to": "/trades"}, sym)  # fmt: skip
    for p in held:
        target, last = p.get("target"), p["last_close"]
        if not target:
            continue
        doubt = bool(p.get("price_check")) or scales_stale
        if doubt and last >= target:
            return _check_step(now, p, "target", target, scales_stale)
        atr = atr_of(p["symbol"]) if last >= target * 0.8 and not doubt else None
        near = atr is not None and target - last <= NEAR_TARGET_ATRS * atr and not p.get("paper")
        if last >= target or near:  # near is a real trade's call; a practice one closes only at the target
            sym = p["symbol"]
            word = "reached" if last >= target else "is close to"
            paper = " (practice trade)" if p.get("paper") else ""
            return _step("exit", f"{sym} {word} its target {inr(target)}",
                         f"{sym} {word} its target {inr(target)}{paper}. Consider taking the profit. "
                         f"{_sell_how(now, p)}",
                         {"label": "Open My trades", "to": "/trades"}, sym)  # fmt: skip
    return None


_CLOSED_WORDS = {"stop": "hit its stop", "target": "reached its target", "time stop": "ran out of time"}


def paper_closed_note(closed: list[dict]) -> str | None:
    """What the app closed for the owner, e.g. "Closed for you at the open: TCS (practice trade) hit its
    stop, sold at ₹2,810." Each row has symbol, exit_reason and exit_price."""
    parts = [
        f"{r['symbol']} (practice trade) {_CLOSED_WORDS.get(r['exit_reason'], 'was closed')}, "
        f"sold at {inr(r['exit_price'])}"
        for r in closed
    ]
    return f"Closed for you at the open: {'; '.join(parts)}." if parts else None


def slip_path(symbol: str, plan: dict) -> str:
    q = urlencode({"entry": plan["entry"], "stop": plan["stop"], "target": plan["target"]})
    return f"/trades/slip/{quote(symbol)}?{q}"


def order_step(
    now: datetime, idea: dict, sized: dict, built: dict | None = None, fresh: bool = True,
    practice: bool = False,
) -> dict | None:
    """The top idea with the order slip's numbers; None when the money does not stretch to one share.
    Not `fresh`: the newest build is older than the one due (holiday, NSE late, a failed build), so the
    idea is called the latest one and says which day's prices it came from. `practice`: trust-ladder
    stage 1 (SPEC §22.8), so the step is a paper buy, not a real order."""
    if sized["qty"] < 1:
        return None
    sym, plan = idea["symbol"], idea["plan"]
    shares = f"{sized['qty']} {'share' if sized['qty'] == 1 else 'shares'}"
    lead = ("Tonight's idea" if after_close(now) else "Today's idea") if fresh else "Latest idea"
    note = None
    if not fresh:
        when = _day_text((built or {}).get("day"))
        note = (f"No new ideas have come in yet (a market holiday, NSE is late or the build failed), "
                f"so this one is from {when} prices. Check the price before you place it.")  # fmt: skip
    body = (
        f"{shares} at {inr(plan['entry'])} · stop {inr(plan['stop'])} · "
        f"{inr(sized['money_needed'])} needed, at most {inr(sized['money_at_risk'])} at risk."
    )
    order = {"qty": sized["qty"], "limit": plan["entry"], "stop": plan["stop"], "target": plan["target"],
             "money_needed": sized["money_needed"], "money_at_risk": sized["money_at_risk"],
             "capped": sized.get("capped", False), "strategy_id": idea.get("strategy_id")}  # fmt: skip
    action = {"label": "Order slip", "to": slip_path(sym, plan)}
    verb = "paper-buy" if practice else "buy"
    return _step("place_order", f"{lead}: {verb} {sym}", f"{body} {note}" if note else body,
                 action, sym, order=order, note=note, card=idea.get("card"), practice=practice)  # fmt: skip


def next_build_due(now: datetime) -> str:
    """When the next evening build is due: tonight before it on a weekday, else the next weekday."""
    if is_weekday(now) and _minutes(now) < BUILD_FROM[0] * 60 + BUILD_FROM[1] + 30:
        return "tonight, about 18:00"
    day = now + timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return f"{day.strftime('%a')} {day.day} {day.strftime('%b')} evening, about 18:00"


def _day_text(day: str | None) -> str:
    if not day:
        return "earlier"
    d = date.fromisoformat(day)
    return f"{d.strftime('%a')} {d.day} {d.strftime('%b')}'s"


def due_day(now: datetime) -> date:
    """The trading day whose ideas Home should show: today from 15:30 on a weekday, else the last weekday
    before today. Holidays are not known ahead (see `ideas_state`)."""
    if after_close(now):
        return now.date()
    d = now.date() - timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def ideas_state(now: datetime, built: dict | None) -> str:
    """`fresh`: the build for the due day is in (or that day was a recorded holiday). `waiting`: a weekday
    evening before GIVE_UP with tonight's build not in yet, so yesterday's idea is not shown as tonight's.
    `late`: otherwise (a holiday evening, NSE very late, a failed build): show the latest ideas, labelled."""
    built = built or {}
    latest = max(built.get("day") or "", built.get("closed_day") or "")
    if latest >= due_day(now).isoformat():
        return "fresh"
    if after_close(now) and _minutes(now) < GIVE_UP[0] * 60 + GIVE_UP[1]:
        return "waiting"
    return "late"


def ideas_ready(now: datetime, built: dict | None) -> bool:
    return ideas_state(now, built) != "waiting"


def not_ready_step(now: datetime, built: dict | None, n_open: int) -> dict:
    if built and built.get("at"):
        stamp = datetime.fromisoformat(built["at"])
        last = f"The last ideas were built {stamp.day} {stamp.strftime('%b')} at {stamp.strftime('%H:%M')}."
    else:
        last = "No ideas have been built yet."
    body = (
        "They usually arrive around 18:00, about 20 minutes after NSE publishes the day's prices "
        f"(none come on a market holiday). {last}"
    )
    if n_open:
        one = "your 1 trade is inside its plan"
        trades = one if n_open == 1 else f"your {n_open} trades are inside their plans"
        body += f" Meanwhile {trades}."
    return _step("wait", "Tonight's ideas are not ready yet", body, None)


def _too_dear_text(too_dear: list[str]) -> str:
    """Ideas skipped because no whole number of shares fits the capital and risk limits."""
    if not too_dear:
        return ""
    n = len(too_dear)
    which = ", ".join(too_dear[:3]) + (" and more" if n > 3 else "")
    return (f" {n} {'idea was' if n == 1 else 'ideas were'} skipped ({which}): not even one share fits "
            "your capital (one trade uses at most 20% of it) and the most you risk per trade.")  # fmt: skip


def hold_step(n_open: int, too_dear: list[str] | None = None) -> dict:
    body = (
        "Your 1 trade is inside its plan." if n_open == 1 else f"Your {n_open} trades are inside their plans."
    )
    body += _too_dear_text(too_dear or [])
    return _step("hold", "Nothing to do today", body, {"label": "Open My trades", "to": "/trades"})


def wait_step(now: datetime, too_dear: list[str] | None = None) -> dict:
    when = "tonight" if after_close(now) else "today"
    body = f"Doing nothing is a fine trade. The next ideas are due {next_build_due(now)}."
    if too_dear:
        return _step("wait", f"No idea fits your capital {when}", body + _too_dear_text(too_dear), None)
    return _step("wait", f"No ideas {when}", body, None)


def decide(
    now: datetime,
    positions: list[dict],
    ideas: list[dict],
    built: dict | None,
    size: Callable[[dict], dict],
    atr_of: Callable[[str], float | None],
    prices_day: str | None = None,
    practice: bool = False,
    scales_stale: bool = False,
) -> dict:
    """`positions`: open ones (real and paper) with symbol, stop, target, last_close, paper, entry_date
    (and `price_check`), in today's prices. `scales_stale`: see `exit_step`.
    `ideas`: flagged ideas from switched-on strategies, best first, each {symbol, plan, strategy_id}.
    `built`: the evening build setting ({day, at, closed_day?}); `prices_day`: the latest day with prices."""
    step = exit_step(now, positions, atr_of, prices_day, scales_stale)
    if step:
        return step
    state = ideas_state(now, built)
    if state == "waiting":
        return not_ready_step(now, built, len(positions))
    held = {p["symbol"] for p in positions}
    too_dear: list[str] = []
    for idea in ideas:
        if idea["symbol"] in held or not idea.get("plan"):
            continue
        sized = size(idea["plan"])
        step = order_step(now, idea, sized, built, fresh=state == "fresh", practice=practice)
        if step:
            return step
        too_dear.append(idea["symbol"])
    return hold_step(len(positions), too_dear) if positions else wait_step(now, too_dear)
