"""Precomputed stock summary and Home snapshot: one-row reads plus a few tiny live ones (SPEC §19.4)."""

import json

from fastapi import APIRouter, HTTPException

from app import db, timeutil
from app.analytics import frames, summaries
from app.api import dashboard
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


CARDS_MAX = 15  # "Plan for tomorrow" / "Today's check" cards: starred stocks first, then the snapshot's plan


def _starred(c) -> set[str]:
    """Starred watchlist symbols; none until the `starred` column exists (N044)."""
    cols = {r["name"] for r in c.execute("PRAGMA table_info(watchlist)")}
    if "starred" not in cols:
        return set()
    return {r["symbol"] for r in c.execute("SELECT symbol FROM watchlist WHERE starred=1")}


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
        "strategy": strat["name"] if strat else None, "changed": why,
    }  # fmt: skip


def plan_cards(c, snap: dict) -> list[dict]:
    """Cards for the Plan / Check list: starred watchlist stocks, then the snapshot's flagged stocks.
    A few primary-key reads of `symbol_summary` (light, §17.5); `changed` says what moved overnight."""
    starred = _starred(c)
    watch = {r["symbol"] for r in c.execute("SELECT symbol FROM watchlist")}
    order = [*sorted(starred), *[s for s in snap.get("plan", []) if s not in starred]][:CARDS_MAX]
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
    cards = []
    for sym in order:
        if sym not in rows:
            continue
        data = json.loads(rows[sym]["data"])
        nr = data.get("next_results")
        why = list(changed.get(sym, []))
        if nr and nr["date"] <= today:
            why.append("results date reached")
        cards.append(_card(sym, data, rows[sym]["name"], sym in starred, sym in watch, why))
    return cards


@router.get("/home")
def home() -> dict:
    snap = frames.setting(summaries.HOME_KEY) or {
        "at": None, "as_of": None, "regime": None, "plan": [], "leaders": [], "laggards": [],
        "sectors": [], "changed_overnight": [],
    }  # fmt: skip
    with db.tx() as c:
        watch = [r["symbol"] for r in c.execute("SELECT symbol FROM watchlist")]
        stage = summaries.stages(c, watch)
        unseen = _unseen(c)
        cards = plan_cards(c, snap)
    counts = {k: 0 for k in summaries.STAGES}
    for s in stage.values():
        counts[s] += 1
    return {**snap, "watchlist_stages": counts, "unseen_alerts": unseen, "plan_cards": cards,
            **dashboard.extras()}  # fmt: skip
