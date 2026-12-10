"""Comparison lines (SPEC §23.6, N065).

- `update` (job `sector_snapshot`, run by evening_build): each NSE sector's equal-weight daily return and
  how many members had a return that day, from 2010, into `sector_lines`. Only days after the last stored
  day are written.
- `relative` (GET /prices/{sym}/relative): the stock's close divided by a comparison (Nifty 500, or its
  sector with the stock left out), rebased to 100 at the first point. It loads only the stock's own frame.
"""

from __future__ import annotations

import math
import sqlite3

import pandas as pd

from app import db
from app.analytics import frames, sectors

MIN_MEMBERS = 5  # a sector needs this many stocks to get a line
START = "2010-01-01"
LOOKBACK_DAYS = 30  # incremental runs reload this many calendar days before the last stored day
NOT_ENOUGH = "Not enough stocks in this sector"
NO_HISTORY = "Sector history is not built yet"
VS = ("nifty500", "sector")
UPSERT = (
    "INSERT INTO sector_lines(sector, day, ret, n) VALUES (?, ?, ?, ?) "
    "ON CONFLICT(sector, day) DO UPDATE SET ret=excluded.ret, n=excluded.n"
)


def _returns(close: pd.Series) -> pd.Series:
    """Day-on-day % change of closes (as a fraction), gaps and infinities dropped."""
    close = close.astype(float)
    ret = close / close.shift(1) - 1
    return ret.replace([math.inf, -math.inf], float("nan")).dropna()


def _day_keys(index: pd.DatetimeIndex) -> list[int]:
    return [int(t.strftime("%Y%m%d")) for t in index]


def sector_members(symbols: list[str]) -> dict[str, list[str]]:
    """sector -> member symbols, only for sectors with at least MIN_MEMBERS members."""
    classes = frames.classification_map()
    by_sector: dict[str, list[str]] = {}
    for s in symbols:
        sector = sectors.group_of(s, classes)[0]
        if sector:
            by_sector.setdefault(sector, []).append(s)
    return {k: v for k, v in by_sector.items() if len(v) >= MIN_MEMBERS}


def _aggregate(
    members: dict[str, list[str]], rets: dict[str, pd.Series], since: dict[str, int]
) -> list[tuple]:
    """(sector, day, mean ret of members with a return, count) after each sector's `since` day."""
    rows: list[tuple] = []
    for sector, syms in members.items():
        cols = {s: rets[s] for s in syms if s in rets}
        if not cols:
            continue
        table = pd.DataFrame(cols)
        keys = _day_keys(table.index)
        keep = [i for i, k in enumerate(keys) if k > since.get(sector, 0)]
        if not keep:
            continue
        table = table.iloc[keep]
        mean = table.mean(axis=1)
        count = table.count(axis=1)
        for k, m, c in zip([keys[i] for i in keep], mean, count, strict=True):
            if c > 0:
                rows.append((sector, k, float(m), int(c)))
    return rows


def _load_start(last: int | None) -> str:
    """First day to load: 2010 for a sector without rows, else a few weeks before its last stored day
    (enough for the next day's return; the evening run stays light after the first back-fill)."""
    if last is None:
        return START
    return (pd.Timestamp(str(last)) - pd.Timedelta(days=LOOKBACK_DAYS)).strftime("%Y-%m-%d")


def update(symbols: list[str], ctx=None) -> int:
    """Store sector lines for every day after each sector's last stored day (a new sector back-fills
    from 2010). Rows go in with one batched upsert."""
    with db.tx() as c:
        rows = c.execute("SELECT sector, MAX(day) FROM sector_lines GROUP BY sector").fetchall()
    stored = {r[0]: int(r[1]) for r in rows}
    members = sector_members(symbols)
    rets: dict[str, pd.Series] = {}
    for sector, syms in members.items():
        start = _load_start(stored.get(sector))
        for s in syms:
            if ctx is not None:
                ctx.check_stop()
            frame = frames.load_frame(s, start)
            if len(frame):
                rets[s] = _returns(frame["close"])
    rows = _aggregate(members, rets, stored)
    if rows:
        with db.tx() as c:
            c.executemany(UPSERT, rows)
    return len(rows)


def _last_per_period(s: pd.Series, interval: str) -> pd.Series:
    """Daily -> weekly (ISO weeks ending Sunday) or monthly: last value, dated by the period's first day."""
    if interval == "d" or s.empty:
        return s
    periods = s.index.to_period("W-SUN" if interval == "w" else "M")
    out = s.groupby(periods).last()
    out.index = pd.DatetimeIndex(s.index.to_series().groupby(periods).first().values)
    return out


def _sector_line(
    sym: str, sector: str, start: str, is_member: bool, own: pd.Series
) -> tuple[pd.Series | None, str | None]:
    """Sector index (starts at 1) with `sym` left out, or (None, reason)."""
    try:
        with db.tx() as c:
            rows = c.execute(
                "SELECT day, ret, n FROM sector_lines WHERE sector=? AND day>=? ORDER BY day",
                (sector, int(pd.Timestamp(start).strftime("%Y%m%d"))),
            ).fetchall()
    except (sqlite3.OperationalError, ValueError) as e:  # before the drain applies 028 (SPEC §17.2)
        if "no such table" not in str(e).lower():
            raise
        rows = []
    if not rows:
        return None, NO_HISTORY
    own_by_day = {k: float(v) for k, v in zip(_day_keys(own.index), own, strict=True)}
    steps = []
    for day, ret, n in rows:
        r = float(ret)
        mine = own_by_day.get(int(day))
        if is_member and mine is not None and not math.isnan(mine):
            # the stock had a return that day, so it is in the mean: take it out of the average
            r = (int(n) * r - mine) / (int(n) - 1) if int(n) > 1 else 0.0
        steps.append(1.0 + r)
    idx = pd.DatetimeIndex(pd.to_datetime([str(int(r[0])) for r in rows], format="%Y%m%d"))
    return pd.Series(steps, index=idx).cumprod(), None


def relative(sym: str, close: pd.Series, vs: str, start: str, interval: str) -> dict:
    """{vs, label, points[, reason]}: stock close ÷ comparison, rebased to 100 at the first point.

    `close` is the stock's own adjusted closes (the only price frame this reads)."""
    cut = pd.Timestamp(start)
    close = close.astype(float)
    reason = None
    if vs == "nifty500":
        bench = frames.load_benchmark(start)
        aligned = bench.reindex(bench.index.union(close.index)).ffill().reindex(close.index)
        label = "vs Nifty 500"
    else:
        classes = frames.classification_map()
        sector = sectors.group_of(sym, classes)[0]
        label = f"vs {sector}" if sector else "vs sector"
        universe = frames.universe()
        members = sector_members(universe).get(sector or "", [])
        if not sector or len(members) < MIN_MEMBERS:
            return {"vs": vs, "label": label, "points": [], "reason": NOT_ENOUGH}
        line, reason = _sector_line(sym, sector, start, sym in members, _returns(close))
        if line is None:
            return {"vs": vs, "label": label, "points": [], "reason": reason}
        aligned = line.reindex(line.index.union(close.index)).ffill().reindex(close.index)
    ratio = (close / aligned).dropna()
    ratio = _last_per_period(ratio[ratio.index >= cut], interval)
    if ratio.empty:
        return {"vs": vs, "label": label, "points": []}
    rebased = ratio / ratio.iloc[0] * 100
    points = [{"t": t.strftime("%Y-%m-%d"), "v": round(float(v), 4)} for t, v in rebased.items()]
    return {"vs": vs, "label": label, "points": points}
