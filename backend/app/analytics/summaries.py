"""Precomputed stock summaries, market regime and the Home snapshot (SPEC §19.4, §19.5, N039).

`build()` is read-only (frames and queries); `save()` writes `symbol_summary` with one `executemany` and
the `home_snapshot` setting. The routes in `api/summaries.py` only read what these wrote (§17.5).
"""

from __future__ import annotations

import json
import math
from datetime import timedelta

import pandas as pd

from app import db, timeutil
from app.analytics import calendar, frames, indicators, sectors
from app.signals import log as signal_log
from app.signals import report_card, track

HOME_KEY = (
    "home_snapshot"  # internal setting: {at, regime, plan, leaders, laggards, sectors, changed_overnight}
)
HISTORY_DAYS = 200  # calendar days of bars per stock: ATR(14) plus 63 sessions with slack
WINDOWS = {"rs_5": 5, "rs_21": 21, "rs_63": 63}  # sessions, relative strength vs the Nifty 500
BOARD = 15  # leaders / laggards listed
PLAN_MAX = 10  # symbols in "Plan for tomorrow"
BROKER_DAYS = 180
BIG_MOVE_PCT = 3.0
TREND_MIN = 0.3  # trendiness (efficiency ratio) at or above this counts as trending
VIX_HIGH = 20.0
ER_DAYS = 20
SMA_DAYS = 200
SUITS = {
    "trending up": ["breakout", "trend"],
    "choppy": ["pullback", "dip", "quality"],
    "falling": ["quality"],
}


def _r(v, digits: int = 2) -> float | None:
    return None if v is None or pd.isna(v) else round(float(v), digits)


# ---- regime (§19.5) ----------------------------------------------------------------------------


def classify(nifty_vs_200dma_pct: float | None, trendiness: float | None, vix: float | None) -> dict:
    """{label, suits, high_fear} from the three readings. No Nifty reading gives label None."""
    high_fear = vix is not None and vix >= VIX_HIGH
    if nifty_vs_200dma_pct is None:
        return {"label": None, "suits": [], "high_fear": high_fear}
    if nifty_vs_200dma_pct < 0:
        label = "falling"
    elif trendiness is not None and trendiness >= TREND_MIN:
        label = "trending up"
    else:
        label = "choppy"
    return {"label": label, "suits": list(SUITS[label]), "high_fear": high_fear}


def efficiency_ratio(close: pd.Series, n: int = ER_DAYS) -> float | None:
    """Net move over n days divided by the total path travelled: 1 = straight line, 0 = going nowhere."""
    s = close.dropna()
    if len(s) <= n:
        return None
    path = float(s.diff().abs().iloc[-n:].sum())
    return abs(float(s.iloc[-1] - s.iloc[-1 - n])) / path if path else 0.0


def regime() -> dict:
    nifty = frames.load_index("NIFTY 50", 400)
    if len(nifty) < SMA_DAYS:  # NIFTY 50 missing or too short for a 200-day average: the Nifty 500
        nifty = frames.load_benchmark()  # says nearly the same
    vs200 = trend = None
    if len(nifty) >= SMA_DAYS:
        vs200 = (float(nifty.iloc[-1]) / float(nifty.iloc[-SMA_DAYS:].mean()) - 1) * 100
    if len(nifty) > ER_DAYS:
        trend = efficiency_ratio(nifty)
    vix_s = frames.load_index("INDIA VIX", 60).dropna()
    vix = float(vix_s.iloc[-1]) if len(vix_s) else None
    breadth = frames.load_breadth(SMA_DAYS).dropna()
    return {
        "nifty_vs_200dma_pct": _r(vs200), "trendiness": _r(trend), "vix": _r(vix),
        "breadth_pct": _r(breadth.iloc[-1], 1) if len(breadth) else None,
        **classify(vs200, trend, vix),
    }  # fmt: skip


# ---- macro strip (§19.8, N045) ------------------------------------------------------------------

MACRO_KEY = "markets_macro"  # internal setting: {at, as_of, tiles:[{key, label, last, change_1m_pct, spark}]}
MACRO_TILES = (("NIFTY 50", "NIFTY 50"), ("INDIA VIX", "India VIX"), ("BRENT", "Brent crude"),
               ("USDINR", "USD/INR"))  # fmt: skip
SPARK_POINTS = 30


def macro_tile(key: str, label: str, series: pd.Series | None) -> dict:
    """One tile; a missing or empty series gives `last: None` so the page can say "no data"."""
    s = series.dropna() if series is not None else pd.Series(dtype=float)
    if s.empty:
        return {"key": key, "label": label, "last": None, "change_1m_pct": None, "spark": [], "as_of": None}
    month = s[s.index <= s.index[-1] - pd.Timedelta(days=30)]
    base = float(month.iloc[-1]) if len(month) else None
    change = (float(s.iloc[-1]) / base - 1) * 100 if base else None
    spark = [_r(v, 2) for v in s.iloc[-SPARK_POINTS:]]
    return {"key": key, "label": label, "last": _r(s.iloc[-1], 2), "change_1m_pct": _r(change),
            "spark": spark, "as_of": s.index[-1].date().isoformat()}  # fmt: skip


def macro() -> dict:
    """The four macro tiles from the stored index series. Read-only; written by `save`."""
    tiles = [macro_tile(k, label, frames.load_index(k, 120)) for k, label in MACRO_TILES]
    dates = [t["as_of"] for t in tiles if t["as_of"]]
    return {"at": timeutil.now_iso(), "as_of": max(dates) if dates else None, "tiles": tiles}


def empty_macro() -> dict:
    return {"at": None, "as_of": None, "tiles": [macro_tile(k, label, None) for k, label in MACRO_TILES]}


# ---- inputs ------------------------------------------------------------------------------------


def _read(conn, symbols: list[str]) -> dict:
    """Everything the build needs from tables, in a handful of queries."""
    firing: dict[str, list[dict]] = {}
    for r in conn.execute(
        "SELECT r.symbol, s.id, s.name, s.style, s.exits FROM strategy_results r "
        "JOIN strategies s ON s.id=r.strategy_id WHERE s.enabled=1 ORDER BY s.id"
    ):
        firing.setdefault(r["symbol"], []).append(dict(r))
    since = (timeutil.today() - timedelta(days=BROKER_DAYS)).isoformat()
    broker: dict[str, list] = {}
    for r in conn.execute(
        "SELECT symbol, target, date FROM research_reports "
        "WHERE symbol IS NOT NULL AND target IS NOT NULL AND date >= ?",
        (since,),
    ):
        broker.setdefault(r["symbol"], []).append((float(r["target"]), r["date"]))
    previous = {
        r["symbol"]: json.loads(r["data"]) for r in conn.execute("SELECT symbol, data FROM symbol_summary")
    }
    on = [r["id"] for r in conn.execute("SELECT id FROM strategies WHERE enabled=1")]
    cards = report_card.build(conn, on)  # one card per strategy, shared by every stock it flags
    return {
        "firing": firing, "broker": broker, "previous": previous, "cards": cards,
        "results": calendar.next_results(conn, symbols),
        "records": track.load_records(conn),
        "fallback": (
            db.get_setting("atr_stop_multiple", conn),
            db.get_setting("signal_target_atr_multiple", conn),
        ),
        "watch": {r["symbol"] for r in conn.execute("SELECT symbol FROM watchlist")},
    }  # fmt: skip


def _plan(frame: pd.DataFrame, bench: pd.Series, exits: list[dict], fallback: tuple) -> dict | None:
    """Planned entry (last close), stop and target from the strategy's own ATR exits, else the globals."""
    atr = float(indicators.compute("atr", frame, bench, n=14).iloc[-1])
    if math.isnan(atr):
        return None
    close = float(frame["close"].iloc[-1])
    stop = close - signal_log._atr_k(exits, "stop_atr", fallback[0]) * atr
    target = close + signal_log._atr_k(exits, "target_atr", fallback[1]) * atr
    risk = close - stop
    return {"entry": _r(close), "stop": _r(stop), "target": _r(target),
            "rr": _r((target - close) / risk) if risk > 0 else None}  # fmt: skip


def _broker(items: list | None, close: float | None) -> dict | None:
    if not items:
        return None
    avg = sum(t for t, _ in items) / len(items)
    return {"n": len(items), "avg_target": _r(avg),
            "upside_pct": _r((avg / close - 1) * 100) if close else None,
            "latest_date": max(d for _, d in items)}  # fmt: skip


def _rs(frame: pd.DataFrame, bench: pd.Series) -> dict[str, float | None]:
    """Stock return minus Nifty 500 return (percentage points) over each window, on the stock's own dates."""
    close = frame["close"].astype(float)
    ref = bench.reindex(close.index, method="ffill")
    out: dict[str, float | None] = {}
    for key, n in WINDOWS.items():
        if len(close) <= n or pd.isna(ref.iloc[-1]) or pd.isna(ref.iloc[-1 - n]):
            out[key] = None
            continue
        out[key] = _r(((close.iloc[-1] / close.iloc[-1 - n]) - (ref.iloc[-1] / ref.iloc[-1 - n])) * 100)
    return out


def _sector_info(sector: str | None, snap: dict | None) -> dict | None:
    if not sector:
        return None
    by_name = {s["name"]: s for s in (snap or {}).get("sectors", [])}
    s = by_name.get(sector)
    if s is None:
        return {"name": sector, "rs_1m": None, "rank": None, "of": None}
    return {
        "name": sector,
        "rs_1m": s["vs_market"].get("m1"),
        "rank": s["rank"].get("m1"),
        "of": len(by_name),
    }


# ---- build -------------------------------------------------------------------------------------


def build(symbols: list[str], names: dict[str, str | None], ctx=None) -> dict:
    """{"as_of", "rows": {symbol: data}, "regime", "board": [...]} for `symbols`. Not inside a write tx."""
    with db.tx() as c:
        inp = _read(c, symbols)
    snap = frames.setting("sector_snapshot")
    classes = frames.classification_map()
    start = (timeutil.today() - timedelta(days=HISTORY_DAYS)).isoformat()
    bench = frames.load_benchmark(start)
    reg = regime()
    suits = set(reg["suits"])
    as_of = frames.last_trading_date() or timeutil.today().isoformat()

    rows: dict[str, dict] = {}
    board: list[dict] = []
    for sym in symbols:
        if ctx is not None:
            ctx.check_stop()
        frame = frames.load_frame(sym, start)
        close = change = None
        rs: dict[str, float | None] = dict.fromkeys(WINDOWS)
        if len(frame):
            close = float(frame["close"].iloc[-1])
            if len(frame) > 1 and frame["close"].iloc[-2]:
                change = _r((close / float(frame["close"].iloc[-2]) - 1) * 100)
            rs = _rs(frame, bench) if len(bench) else rs
        strategies = []
        for f in inp["firing"].get(sym, []):
            rec = (inp["records"].get(str(f["id"])) or {}).get("live") or {}
            plan = _plan(frame, bench, json.loads(f["exits"]), inp["fallback"]) if len(frame) else None
            strategies.append({"id": f["id"], "name": f["name"], "style": f["style"], "plan": plan,
                               "live": {"n": rec.get("n", 0), "win_rate": rec.get("win_rate")},
                               "card": inp["cards"].get(f["id"])})  # fmt: skip
        sector_name = sectors.group_of(sym, classes)[0]
        rows[sym] = {
            "last_close": _r(close), "change_pct": change,
            "strategies": strategies, "agree_count": len(strategies),
            "sector": _sector_info(sector_name, snap),
            "broker": _broker(inp["broker"].get(sym), close),
            "next_results": inp["results"].get(sym),
            "leaders_rank": None,
            "regime_fit": any(s["style"] in suits for s in strategies),
        }  # fmt: skip
        if rs["rs_21"] is not None:
            board.append({"symbol": sym, "name": names.get(sym) or sym, "sector": sector_name,
                          "change_pct": change, **rs})  # fmt: skip
    board.sort(key=lambda b: (-b["rs_21"], b["symbol"]))
    for i, b in enumerate(board, 1):
        rows[b["symbol"]]["leaders_rank"] = i
    return {"as_of": as_of, "rows": rows, "regime": reg, "board": board, "inputs": inp, "sectors": snap,
            "macro": macro()}  # fmt: skip


def _changed(rows: dict, previous: dict, followed: set[str]) -> list[dict]:
    """Followed stocks whose firing strategies changed since the last build, or that moved a lot."""
    out = []
    for sym in sorted(followed & rows.keys()):
        now = {s["id"] for s in rows[sym]["strategies"]}
        before = (
            {s["id"] for s in (previous.get(sym) or {}).get("strategies", [])} if sym in previous else None
        )
        move = rows[sym]["change_pct"]
        if before is not None and now - before:
            out.append({"symbol": sym, "reason": "new strategy match"})
        elif before is not None and before - now:
            out.append({"symbol": sym, "reason": "strategy no longer matches"})
        elif move is not None and abs(move) >= BIG_MOVE_PCT:
            out.append({"symbol": sym, "reason": f"moved {move:+.1f}%"})
    return out


def home_snapshot(result: dict, followed: set[str]) -> dict:
    rows, board, inp = result["rows"], result["board"], result["inputs"]
    flagged = [s for s, d in rows.items() if d["agree_count"] > 0]
    ranked = sorted(
        flagged,
        key=lambda s: (s not in inp["watch"], -rows[s]["agree_count"], not rows[s]["regime_fit"], s),
    )
    snap = result["sectors"] or {"sectors": []}
    sector_rows = sorted(
        ({"name": s["name"], "rank": s["rank"].get("m1"), "rs_1m": s["vs_market"].get("m1")}
         for s in snap["sectors"]),
        key=lambda s: (s["rank"] is None, s["rank"] or 0, s["name"]),
    )  # fmt: skip

    def leader(b: dict) -> dict:
        return {k: b[k] for k in ("symbol", "name", "sector", "rs_5", "rs_21", "rs_63", "change_pct")}

    return {
        "at": timeutil.now_iso(), "as_of": result["as_of"], "regime": result["regime"],
        "plan": ranked[:PLAN_MAX],
        "leaders": [leader(b) for b in board[:BOARD]],
        "laggards": [leader(b) for b in reversed(board[-BOARD:])] if len(board) > BOARD else
                    [leader(b) for b in reversed(board)],
        "sectors": sector_rows,
        "changed_overnight": _changed(rows, inp["previous"], followed),
    }  # fmt: skip


def save(result: dict, followed: set[str]) -> int:
    """Replace `symbol_summary` with `result` (one executemany) and write `home_snapshot`."""
    home = home_snapshot(result, followed)
    batch = [(sym, result["as_of"], json.dumps(data)) for sym, data in sorted(result["rows"].items())]
    with db.tx() as c:
        c.execute("DELETE FROM symbol_summary")
        c.executemany("INSERT INTO symbol_summary(symbol, as_of, data) VALUES (?,?,?)", batch)
        db.set_setting(HOME_KEY, home, c)
        if result.get("macro"):
            db.set_setting(MACRO_KEY, result["macro"], c)
        backfill_plans_once(c)
    frames.invalidate()  # the settings row is memoised
    return len(batch)


PLANS_BACKFILLED_KEY = "watchlist_plans_backfilled"  # internal setting (N044)


def backfill_plans_once(c) -> int:
    """Migration 021's backfill, once, after the first build: a database migrated before any
    `symbol_summary` row existed (the restored local DB, the cloud) had nothing to copy the plans from.
    Planless watchlist rows get their best firing strategy's plan (best live win rate, then lowest id)."""
    if c.execute("SELECT 1 FROM settings WHERE key=?", (PLANS_BACKFILLED_KEY,)).fetchone():
        return 0
    n = 0
    rows = c.execute(
        "SELECT w.symbol, m.data FROM watchlist w JOIN symbol_summary m ON m.symbol = w.symbol "
        "WHERE w.plan_entry IS NULL"
    ).fetchall()
    for r in rows:
        usable = [
            s for s in json.loads(r["data"]).get("strategies", [])
            if None not in [(s.get("plan") or {}).get(k) for k in ("entry", "stop", "target")]
        ]  # fmt: skip
        if not usable:
            continue
        best = min(usable, key=lambda s: (-((s.get("live") or {}).get("win_rate") or -1), s["id"]))
        p = best["plan"]
        c.execute(
            "UPDATE watchlist SET strategy_id=?, plan_entry=?, plan_stop=?, plan_target=? WHERE symbol=?",
            (best["id"], p["entry"], p["stop"], p["target"], r["symbol"]),
        )
        n += 1
    db.set_setting(PLANS_BACKFILLED_KEY, n, c)
    return n


# ---- stages (§19.6) ----------------------------------------------------------------------------

SOLD_DAYS = 30
STAGES = ("watching", "ready", "bought", "sold")
READY_PCT = 1.0  # within 1% of the planned entry counts as reached
PULLBACK_STYLES = ("pullback", "dip")


def reached(close: float, entry: float, stop: float, style: str | None) -> bool:
    """Close within 1% of the entry or past it in the strategy's direction, and still above the stop."""
    if close <= stop:
        return False
    if style in PULLBACK_STYLES:  # buying a dip: the price comes down to the entry
        return close <= entry * (1 + READY_PCT / 100)
    return close >= entry * (1 - READY_PCT / 100)  # breakouts and trends: the price rises to it


def stages(conn, symbols: list[str], closes: dict[str, float | None] | None = None) -> dict[str, str]:
    """{symbol: stage}, the one place the stage rule lives (used by the watchlist route, the summary route,
    Home and, through `reached`, the buy-level alert): bought (open position), sold (closed within 30
    days), ready (`reached` the plan entry) else watching. `closes` = latest closes, read in one batch
    when omitted."""
    if not symbols:
        return {}
    marks = ",".join("?" * len(symbols))
    held = {r["symbol"] for r in conn.execute(
        f"SELECT DISTINCT symbol FROM positions WHERE status='open' AND symbol IN ({marks})",
        symbols,
    )}  # fmt: skip
    since = (timeutil.today() - timedelta(days=SOLD_DAYS)).isoformat()
    sold = {r["symbol"] for r in conn.execute(
        f"SELECT DISTINCT symbol FROM positions WHERE status='closed' AND exit_date >= ? "
        f"AND symbol IN ({marks})", [since, *symbols])}  # fmt: skip
    plans = {r["symbol"]: r for r in conn.execute(
        f"SELECT w.symbol, w.plan_entry, w.plan_stop, s.style FROM watchlist w "
        f"LEFT JOIN strategies s ON s.id = w.strategy_id WHERE w.plan_entry IS NOT NULL "
        f"AND w.plan_stop IS NOT NULL AND w.symbol IN ({marks})", symbols)}  # fmt: skip
    open_plans = [s for s in plans if s not in held and s not in sold]
    if closes is None:
        closes = frames.latest_closes(open_plans, conn)
    out = {}
    for s in symbols:
        if s in held:
            out[s] = "bought"
        elif s in sold:
            out[s] = "sold"
        elif s in plans and closes.get(s) is not None and reached(
            closes[s], plans[s]["plan_entry"], plans[s]["plan_stop"], plans[s]["style"]
        ):
            out[s] = "ready"
        else:
            out[s] = "watching"
    return out


def plan_from_summary(data: dict, strategy_id: int) -> dict | None:
    """{entry, stop, target} of one firing strategy in a `symbol_summary` row, or None."""
    for st in data.get("strategies", []):
        plan = st.get("plan")
        levels = [plan.get(k) for k in ("entry", "stop", "target")] if plan else [None]
        if st["id"] == strategy_id and None not in levels:
            return dict(zip(("entry", "stop", "target"), levels, strict=True))
    return None
