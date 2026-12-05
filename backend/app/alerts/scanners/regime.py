"""Market trend changes: the index crossing its 200-day average, breadth crossing 50% (SPEC §13.2)."""

from __future__ import annotations

import sqlite3
from datetime import datetime

import pandas as pd

from app.alerts.base import AlertDraft, AlertScanner, day_name, register
from app.analytics import frames

REGIME_LOOKBACK = 10
SMA_DAYS = 200
BREADTH_LEVEL = 50.0
VIX_HIGH = 20.0
VIX_LOW = 15.0


def _latest_cross(line: pd.Series, level: float) -> tuple[pd.Timestamp, bool] | None:
    """Latest crossing of `level` within the last REGIME_LOOKBACK bars: (bar date, went_up)."""
    vals = line.dropna()
    n = len(vals)
    for i in range(n - 1, max(n - 1 - REGIME_LOOKBACK, 0), -1):
        prev, cur = float(vals.iloc[i - 1]), float(vals.iloc[i])
        if prev >= level > cur:
            return vals.index[i], False
        if prev < level <= cur:
            return vals.index[i], True
    return None


def _index_alert() -> AlertDraft | None:
    bench = frames.load_benchmark()
    if len(bench) <= SMA_DAYS:
        return None
    hit = _latest_cross((bench / bench.rolling(SMA_DAYS).mean() - 1) * 100, 0.0)
    if hit is None:
        return None
    iso = hit[0].date().isoformat()
    day = day_name(iso)
    if hit[1]:
        msg, sev = f"The Nifty 500 closed back above its 200-day average on {day}.", "info"
    else:
        msg = (f"The Nifty 500 closed below its 200-day average on {day}. "
               "In tests, new trend entries did poorly in periods like this.")  # fmt: skip
        sev = "warn"
    return AlertDraft("market_regime", msg, f"regime:index:{iso}", None, "/", sev)


def _breadth_alert() -> AlertDraft | None:
    breadth = frames.load_breadth(SMA_DAYS)
    if not breadth.notna().any():
        return None
    hit = _latest_cross(breadth, BREADTH_LEVEL)
    if hit is None:
        return None
    iso = hit[0].date().isoformat()
    x, day = f"{float(breadth.loc[hit[0]]):.0f}", day_name(iso)
    if hit[1]:
        msg, sev = f"{x}% of stocks are back above their 200-day average (as of {day}).", "info"
    else:
        msg = (f"Only {x}% of stocks are above their 200-day average (as of {day}). "
               "Most stocks are falling even if the index looks fine.")  # fmt: skip
        sev = "warn"
    return AlertDraft("market_regime", msg, f"regime:breadth:{iso}", None, "/", sev)


def _vix_alert() -> AlertDraft | None:
    """India VIX crossing above 20 or below 15 within REGIME_LOOKBACK bars; keyed by the cross date, so
    one cross gives one alert. No VIX data, no alert."""
    vix = frames.load_index("INDIA VIX", 60).dropna()
    up = _latest_cross(vix, VIX_HIGH)
    down = _latest_cross(vix, VIX_LOW)
    up = up if up is not None and up[1] else None  # rose through 20
    down = down if down is not None and not down[1] else None  # fell through 15
    if up is None and down is None:
        return None
    if down is None or (up is not None and up[0] >= down[0]):
        iso = up[0].date().isoformat()
        msg = f"Market fear is rising: India VIX crossed {VIX_HIGH:.0f} on {day_name(iso)}."
        return AlertDraft("market_regime", msg, f"regime:vix:up:{iso}", None, "/", "warn")
    iso = down[0].date().isoformat()
    msg = f"Market has calmed: India VIX fell below {VIX_LOW:.0f} on {day_name(iso)}."
    return AlertDraft("market_regime", msg, f"regime:vix:down:{iso}", None, "/", "info")


def scan(conn: sqlite3.Connection, now: datetime) -> list[AlertDraft]:
    return [d for d in (_index_alert(), _breadth_alert(), _vix_alert()) if d is not None]


register(AlertScanner("market_regime", "Market trend changed", scan))
