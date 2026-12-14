"""Precomputed stock summary and Home snapshot: one-row reads plus a few tiny live ones (SPEC §19.4)."""

import json
from datetime import timedelta

from fastapi import APIRouter, HTTPException

from app import db, timeutil
from app.analytics import frames, next_step, position_scales, summaries
from app.api import dashboard, ladder
from app.api import positions as positions_api
from app.sources import store

router = APIRouter()


def _unseen(c, symbol: str | None = None) -> int:
    if symbol is None:
        return c.execute("SELECT COUNT(*) FROM alerts WHERE seen_at IS NULL").fetchone()[0]
    return c.execute("SELECT COUNT(*) FROM alerts WHERE seen_at IS NULL AND symbol=?", (symbol,)).fetchone()[
        0
    ]


@router.get("/symbols/{sym}/summary")
def summary(sym: str) -> dict:
    sym = sym.upper()
    with db.tx() as c:
        row = db.fetchone_if_table(c, "SELECT as_of, data FROM symbol_summary WHERE symbol=?", (sym,))
        known = row is not None or c.execute("SELECT 1 FROM symbols WHERE symbol=?", (sym,)).fetchone()
        if not known:
            raise HTTPException(404, f"Unknown symbol {sym}")
        watched = c.execute("SELECT 1 FROM watchlist WHERE symbol=?", (sym,)).fetchone() is not None
        pos = c.execute(
            "SELECT id, qty, entry_date, entry_price, stop, target FROM positions "
            "WHERE symbol=? AND status='open' ORDER BY id LIMIT 1", (sym,)
        ).fetchone()  # fmt: skip
        stage = summaries.stages(c, [sym]).get(sym) if watched else None
        wrow = c.execute(
            "SELECT plan_entry, plan_stop, plan_target, starred FROM watchlist WHERE symbol=?", (sym,)
        ).fetchone()  # fmt: skip
        unseen = _unseen(c, sym)
    return {
        "symbol": sym,
        "as_of": row["as_of"] if row else None,
        "data": json.loads(row["data"]) if row else None,
        "unseen_alerts": unseen,
        "watch": {
            "stage": stage,
            "plan": None if wrow["plan_entry"] is None else
            {"entry": wrow["plan_entry"], "stop": wrow["plan_stop"], "target": wrow["plan_target"]},
            "starred": bool(wrow["starred"]),
        } if watched else None,
        "position": dict(pos) if pos else None,
    }


CARDS_MAX = 3  # "Plan for tomorrow" / "Today's check" cards on Home (SPEC §22.5); the rest are in Ideas
CARDS_LOAD = 15  # cards read per request: Home shows CARDS_MAX, `plan_total` counts them all
ATR_DAYS = 60  # calendar days of bars for a held stock's ATR(14)


def _announced(c, symbols: list[str], since_day: str) -> set[str]:
    """Plan symbols with an alert-worthy announcement after `since_day`."""
    cats = [cat["category"] for cat in store._categories() if cat.get("alert")]
    if not symbols or not cats:
        return set()
    sm, cm = ",".join("?" * len(symbols)), ",".join("?" * len(cats))
    rows = c.execute(
        f"SELECT DISTINCT symbol FROM announcements WHERE ts > ? AND symbol IN ({sm}) AND category IN ({cm})",
        (since_day + "T23:59:59", *symbols, *cats),
    )  # fmt: skip
    return {r["symbol"] for r in rows}


def _card(sym: str, data: dict, name: str | None, starred: bool, on_list: bool, why: list[str]) -> dict:
    strat = next((s for s in data.get("strategies", []) if s.get("plan")), None)
    return {
        "symbol": sym, "name": name, "starred": starred, "on_watchlist": on_list,
        "agree_count": data.get("agree_count", 0), "last_close": data.get("last_close"),
        "change_pct": data.get("change_pct"), "sector": (data.get("sector") or {}).get("name"),
        "regime_fit": bool(data.get("regime_fit")), "plan": strat["plan"] if strat else None,
        "strategy": strat["name"] if strat else None, "strategy_id": strat.get("id") if strat else None,
        "card": strat.get("card") if strat else None, "changed": why,
    }  # fmt: skip


def plan_cards(c, snap: dict, watch_rows: list) -> list[dict]:
    """Cards for the Plan / Check list: starred watchlist stocks, then the snapshot's flagged stocks.
    A few primary-key reads of `symbol_summary` (light, §17.5); `changed` says what moved overnight.
    `watch_rows` are the caller's (symbol, starred) watchlist rows, so no second watchlist read."""
    starred = {r["symbol"] for r in watch_rows if r["starred"]}
    watch = {r["symbol"] for r in watch_rows}
    order = [*sorted(starred), *[s for s in snap.get("plan", []) if s not in starred]][:CARDS_LOAD]
    if not order:
        return []
    marks = ",".join("?" * len(order))
    rows = {
        r["symbol"]: r
        for r in c.execute(
            f"SELECT m.symbol, m.data, y.name FROM symbol_summary m LEFT JOIN symbols y ON y.symbol=m.symbol "
            f"WHERE m.symbol IN ({marks})",
            order,
        )  # fmt: skip
    }
    changed: dict[str, list[str]] = {}
    for ch in snap.get("changed_overnight", []):
        changed.setdefault(ch["symbol"], []).append(ch["reason"])
    today = timeutil.today().isoformat()
    for sym in _announced(c, order, snap.get("as_of") or timeutil.today().isoformat()):
        changed.setdefault(sym, []).append("new announcement")
    enabled = {r["id"] for r in c.execute("SELECT id FROM strategies WHERE enabled=1")}
    cards = []
    for sym in order:
        if sym not in rows:
            continue
        data = json.loads(rows[sym]["data"])
        # The summary was built with the strategies that were on then; only switched-on ones count (§22.0).
        data["strategies"] = [s for s in data.get("strategies", []) if s.get("id") in enabled]
        data["agree_count"] = len(data["strategies"])
        if not data["agree_count"] and sym not in starred:
            continue
        nr = data.get("next_results")
        why = list(changed.get(sym, []))
        if nr and nr["date"] <= today:
            why.append("results date reached")
        cards.append(_card(sym, data, rows[sym]["name"], sym in starred, sym in watch, why))
    return cards


def _atr_of(symbol: str) -> float | None:
    start = (timeutil.today() - timedelta(days=ATR_DAYS)).isoformat()
    return positions_api._atr14(frames.load_frame(symbol, start))


def _atr_in_buy_prices(open_positions: list[dict]):
    """`_atr_of`, divided by the position's price scale (the ATR comes from the adjusted frame; the target
    it is compared with is in the buy day's prices)."""
    scale_of = {p["symbol"]: p.get("price_scale", 1.0) for p in open_positions}

    def atr(symbol: str) -> float | None:
        v = _atr_of(symbol)
        return None if v is None else v / scale_of.get(symbol, 1.0)

    return atr


def _ideas(cards: list[dict], snap: dict, held: set[str]) -> list[dict]:
    """Flagged ideas not yet bought (real or paper) and not sold since the build: most strategies agreeing
    first, then plan order."""
    order = {s: i for i, s in enumerate(snap.get("plan", []))}
    found = [c for c in cards if c["agree_count"] > 0 and c["plan"] and c["symbol"] not in held]
    found.sort(key=lambda c: (-c["agree_count"], order.get(c["symbol"], len(order))))
    return [{"symbol": c["symbol"], "plan": c["plan"], "strategy_id": c["strategy_id"], "card": c["card"]}
            for c in found]


HOME_SETTINGS = ("capital_inr", "risk_per_trade_pct", "evening_build", "cost_model", position_scales.KEY)


def _home_settings(c) -> dict:
    """The few settings Home's next step needs, in one query (each read is a round trip on Vercel)."""
    marks = ",".join("?" * len(HOME_SETTINGS))
    rows = c.execute(f"SELECT key, value FROM settings WHERE key IN ({marks})", HOME_SETTINGS)
    return {r["key"]: json.loads(r["value"]) for r in rows}


def _sold_since(c, day: str | None) -> list[dict]:
    """Trades (real or paper) closed on or after `day`: just sold, so not tonight's buy. `auto` marks the
    paper trades the evening build closed itself (no exit checklist), which Home reports."""
    if not day:
        return []
    rows = c.execute(
        "SELECT symbol, exit_reason, exit_price, exit_checklist_id IS NULL AS auto, "
        + ("paper" if db.has_column(c, "positions", "paper") else "0 AS paper")
        + " FROM positions WHERE status='closed' AND exit_date >= ? ORDER BY exit_date, id", (day,))
    return [dict(r) for r in rows]


def _sizer(settings: dict, stage: int = 1):
    """The order slip's sizing: `positions.suggest()` sizes with `size_position` from these two settings
    and the ladder stage (20% cap; at stage 2 at most Rs 500 at risk), and the idea's own stop (always
    below its entry) is the stop the slip and Paper buy use, so the numbers match. At stage 1 the step is a
    paper buy, sized like one (`positions.sizing_stage`)."""
    capital, risk_pct = float(settings["capital_inr"]), float(settings["risk_per_trade_pct"])
    return lambda plan: positions_api.size_position(capital, risk_pct, plan["entry"], plan["stop"], stage)


@router.get("/home")
def home() -> dict:
    snap = frames.setting(summaries.HOME_KEY) or {
        "at": None, "as_of": None, "regime": None, "plan": [], "leaders": [], "laggards": [],
        "sectors": [], "changed_overnight": [],
    }  # fmt: skip
    with db.tx() as c:
        wrows = c.execute("SELECT symbol, starred FROM watchlist").fetchall()
        stage = summaries.stages(c, [r["symbol"] for r in wrows])
        unseen = _unseen(c)
        cards = plan_cards(c, snap, wrows)
        settings = _home_settings(c)
        sold = _sold_since(c, snap.get("as_of"))
        holding = positions_api.held_kinds(c)
        # one small query of your own trades (the model's only after 15 paper ones)
        lad = ladder.evaluate(c, cost=settings.get("cost_model"))
    counts = {k: 0 for k in summaries.STAGES}
    for s in stage.values():
        counts[s] += 1
    scales = position_scales.parse(settings.get(position_scales.KEY))
    open_positions = positions_api.list_with_scales("open", scales)
    extra = dashboard.extras(open_positions)
    held = {p["symbol"] for p in open_positions} | {r["symbol"] for r in sold}
    ideas = _ideas(cards, snap, held)
    step = next_step.decide(
        timeutil.now(), open_positions, ideas, settings.get("evening_build"), _sizer(settings, lad["stage"]),
        _atr_in_buy_prices(open_positions), extra["data"]["last_trading_date"],
        practice=lad["stage"] == 1)  # fmt: skip
    step["paper_closed"] = next_step.paper_closed_note([r for r in sold if r["paper"] and r["auto"]])
    shown = [{**card, "held": holding.get(card["symbol"])} for card in cards[:CARDS_MAX]]
    return {**snap, "watchlist_stages": counts, "unseen_alerts": unseen, "plan_cards": shown,
            "plan_total": len(cards), "next_step": step, "ladder": lad, **extra}  # fmt: skip
