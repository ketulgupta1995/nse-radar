"""Sector map: which NSE sectors beat the market, rank history, themes and members (SPEC §18, N030)."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

import pandas as pd

from app import timeutil
from app.analytics import frames

log = logging.getLogger(__name__)

HISTORY_DAYS = 460  # about 300 trading bars
STALE_DAYS = 7
MIN_GROUP = 3  # stocks a sector needs
MIN_THEME = 5  # stocks a basic industry needs to count as a theme
MAX_THEMES = 8
HORIZONS = {"d1": 1, "w1": 5, "m1": 21, "m3": 63}  # key -> trading days
RANK_WEEKS = 10
RANK_DAYS = 21
BREADTH_DAYS = 50
TRADED_DAYS = 20  # bars averaged for the value traded (the size of a box on the heat map)
CRORE = 1e7


def _num(v: Any, digits: int = 2) -> float | None:
    return None if v is None or pd.isna(v) else round(float(v), digits)


def _closes(symbols: list[str], ctx) -> tuple[pd.DataFrame, dict[str, float]]:
    """(adjusted closes as dates x symbols, forward-filled with stale symbols dropped;
    average daily value traded in rupees crore over the last TRADED_DAYS bars per symbol)."""
    start = (timeutil.today() - timedelta(days=HISTORY_DAYS)).isoformat()
    cols: dict[str, pd.Series] = {}
    traded: dict[str, float] = {}
    for sym in symbols:
        if ctx is not None:
            ctx.check_stop()
        frame = frames.load_frame(sym, start)
        if len(frame) > 0:
            cols[sym] = frame["close"].astype(float)
            value = (frame["close"] * frame["volume"]).iloc[-TRADED_DAYS:].mean() / CRORE
            if not pd.isna(value):
                traded[sym] = float(value)
    if not cols:
        return pd.DataFrame(), traded
    df = pd.concat(cols, axis=1).sort_index()
    newest = df.index[-1]
    last_seen = df.apply(lambda s: s.last_valid_index())
    keep = [c for c in df.columns if (newest - last_seen[c]).days <= STALE_DAYS]
    return df[keep].ffill(), traded


def _returns(df: pd.DataFrame, n: int, end: int = -1) -> pd.Series:
    """Percent change over n bars, ending at row `end` (negative index)."""
    if len(df) + end - n < 0:
        return pd.Series(float("nan"), index=df.columns)
    return (df.iloc[end] / df.iloc[end - n] - 1) * 100


def _group_of(sym: str, classes: dict[str, dict]) -> tuple[str | None, str | None]:
    """(sector, basic industry): NSE classification, else the old `symbols.industry`."""
    c = classes.get(sym) or {}
    sector = (c.get("sector") or "").strip() or frames.industry_of(sym)
    return sector, (c.get("basic_industry") or "").strip() or None


def _rank(values: pd.Series) -> dict[str, int]:
    order = values.dropna().sort_values(ascending=False, kind="stable")
    return {k: i + 1 for i, k in enumerate(order.index)}


def _rank_history(df: pd.DataFrame, sector_of: pd.Series, names: list[str]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {k: [] for k in names}
    for w in range(RANK_WEEKS, -1, -1):
        end = -1 - w * 5
        if len(df) + end - RANK_DAYS < 0:
            continue
        med = _returns(df, RANK_DAYS, end).groupby(sector_of).median()
        ranks = _rank(med.reindex(names))
        date = df.index[end].date().isoformat()
        for k, r in ranks.items():
            out[k].append({"date": date, "rank": r})
    return out


def _members(syms: list[str], rets: dict[str, pd.Series], rs63: pd.Series, above: pd.Series,
             names: dict, classes: dict, traded: dict[str, float]) -> list[dict]:  # fmt: skip
    rows = [
        {
            "symbol": s, "name": names.get(s) or s,
            **{f"ret{n}": _num(rets[k][s]) for k, n in (("d1", 1), ("w1", 5), ("m1", 21), ("m3", 63))},
            "rs63": _num(rs63[s], 1), "above50": bool(above[s]),
            "pe": _num((classes.get(s) or {}).get("pe")),
            "traded": _num(traded.get(s), 3),
        }
        for s in syms
    ]  # fmt: skip
    return sorted(rows, key=lambda r: (r["rs63"] is None, -(r["rs63"] or 0.0), r["symbol"]))


def _themes(basic_of: pd.Series, sector_of: pd.Series, ret1: pd.Series, market1: float) -> list[dict]:
    out = []
    for name, group in ret1.dropna().groupby(basic_of):
        if len(group) < MIN_THEME:
            continue
        mid = float(group.median())
        if mid > market1:
            sector = sector_of[group.index].mode()
            out.append({"name": name, "sector": sector.iloc[0] if len(sector) else None, "n": len(group),
                        "beat": int((group > market1).sum()), "pct": round(mid, 2)})  # fmt: skip
    return sorted(out, key=lambda t: (-t["pct"], t["name"]))[:MAX_THEMES]


def snapshot(symbols: list[str], ctx=None) -> dict:
    """Sector medians vs the market, ranks, breadth, history, themes, members. Not inside a write tx."""
    df, traded = _closes(symbols, ctx)
    now = timeutil.now_iso()
    if df.empty:
        return {"at": now, "as_of": None, "market": None, "sectors": [], "themes": [], "members": {}}
    classes, names = frames.classification_map(), frames.symbol_names()
    pairs = {s: _group_of(s, classes) for s in df.columns}
    sector_of = pd.Series({s: p[0] for s, p in pairs.items()}, dtype=object)
    basic_of = pd.Series({s: p[1] for s, p in pairs.items()}, dtype=object)
    counts = sector_of.value_counts()
    sector_names = sorted(k for k, n in counts.items() if n >= MIN_GROUP)

    rets = {k: _returns(df, n) for k, n in HORIZONS.items()}
    market = {k: float(r.median()) for k, r in rets.items()}
    above = df.iloc[-1] > df.iloc[-BREADTH_DAYS:].mean()
    if len(df) < BREADTH_DAYS:
        above[:] = False
    rs63 = rets["m3"] - market["m3"]
    med = {k: r.groupby(sector_of).median() for k, r in rets.items()}
    ranks = {k: _rank(med[k].reindex(sector_names) - market[k]) for k in HORIZONS}
    history = _rank_history(df, sector_of, sector_names)

    sectors, members = [], {}
    for name in sector_names:
        syms = sorted(sector_of.index[sector_of == name])
        sectors.append({
            "name": name, "n": len(syms),
            "ret": {k: _num(med[k][name]) for k in HORIZONS},
            "vs_market": {k: _num(med[k][name] - market[k]) for k in HORIZONS},
            "rank": {k: ranks[k].get(name) for k in HORIZONS},
            "breadth": _num(above[syms].mean() * 100, 1),
            "traded": _num(sum(traded.get(s, 0.0) for s in syms), 3),
            "rank_history": history[name],
        })  # fmt: skip
        members[name] = _members(syms, rets, rs63, above, names, classes, traded)
    return {
        "at": now, "as_of": df.index[-1].date().isoformat(),
        "market": {"n": len(df.columns), "ret": {k: _num(v) for k, v in market.items()}},
        "sectors": sectors,
        "themes": _themes(basic_of, sector_of, rets["d1"], market["d1"]),
        "members": members,
    }  # fmt: skip
