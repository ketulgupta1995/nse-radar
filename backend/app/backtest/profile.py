"""Where a backtest's trades worked: buckets by the stock and market state at entry (SPEC §18, N027).

The state is read from the last bar before the entry date (the signal day), so nothing is peeked.
"""

import logging
import math

import numpy as np
import pandas as pd

from app.analytics import indicators

log = logging.getLogger(__name__)

TOP_INDUSTRIES = 10
BANDS = [
    ("under 100", 0.0, 100.0),
    ("100 to 500", 100.0, 500.0),
    ("500 to 2000", 500.0, 2000.0),
    ("over 2000", 2000.0, math.inf),
]
UNKNOWN = "unknown"


def _stats(trades: list[dict]) -> dict:
    n = len(trades)
    wins = sum(1 for t in trades if t["pnl"] > 0)
    return {
        "n": n,
        "win_rate": round(wins / n * 100, 1),
        "avg_pct": round(sum(t["pnl_pct"] for t in trades) / n, 2),
        "total_pnl": round(sum(t["pnl"] for t in trades), 2),
    }


def _group(trades: list[dict], labels: list[str], order: list[str]) -> dict:
    """{label: stats} in `order`, then any other label (such as "unknown"); empty buckets are left out."""
    by: dict[str, list[dict]] = {}
    for t, lab in zip(trades, labels, strict=True):
        by.setdefault(lab, []).append(t)
    keys = [k for k in order if k in by] + [k for k in by if k not in order]
    return {k: _stats(by[k]) for k in keys}


def _terciles(values: np.ndarray) -> list[str]:
    ok = values[~np.isnan(values)]
    if len(ok) < 3:
        return [UNKNOWN if math.isnan(v) else "mid" for v in values]
    lo, hi = np.percentile(ok, [100 / 3, 200 / 3])
    return [UNKNOWN if math.isnan(v) else "low" if v <= lo else "high" if v > hi else "mid" for v in values]


def _band(price: float) -> str:
    if math.isnan(price):
        return UNKNOWN
    return next(name for name, lo, hi in BANDS if lo <= price < hi)


def _market_state(bench: pd.Series | None, dates: list[pd.Timestamp]) -> list[str]:
    """"above" / "below": was the index over its 200-day average on the bar before each date."""
    if bench is None or len(bench) < 200:
        return [UNKNOWN] * len(dates)
    b = bench.astype(float)
    up = (b > b.rolling(200).mean()).where(b.rolling(200).mean().notna())
    out = []
    for d in dates:
        i = int(b.index.searchsorted(d, side="left")) - 1
        v = up.iloc[i] if i >= 0 else np.nan
        out.append(UNKNOWN if pd.isna(v) else "above" if bool(v) else "below")
    return out


def _entry_states(trades: list[dict], frames: dict, bench) -> dict[str, np.ndarray]:
    """Per trade: close, close vs 200-day average (%), ATR %, 63-day relative strength; NaN if unknown."""
    n = len(trades)
    out = {k: np.full(n, np.nan) for k in ("close", "vs_sma", "atr_pct", "rs")}
    by_sym: dict[str, list[int]] = {}
    for i, t in enumerate(trades):
        by_sym.setdefault(t["symbol"], []).append(i)
    for sym, rows in by_sym.items():
        f = frames.get(sym)
        if f is None or not len(f):
            continue
        close = f["close"].astype(float)
        series = {
            "close": close,
            "vs_sma": (close / close.rolling(200).mean() - 1) * 100,
            "atr_pct": indicators.compute("atr_pct", f, bench, n=14),
            "rs": indicators.compute("rel_strength", f, bench, n=63),
        }
        for i in rows:
            pos = int(f.index.searchsorted(pd.Timestamp(trades[i]["entry_date"]), side="left")) - 1
            if pos < 0:
                continue
            for k, s in series.items():
                out[k][i] = s.iloc[pos]
    return out


def profile(trades: list[dict], frames: dict, bench, industries: dict[str, str | None]) -> dict:
    """{group: {bucket: {"n","win_rate","avg_pct","total_pnl"}}} for the trades; {} when there are none."""
    if not trades:
        return {}
    st = _entry_states(trades, frames, bench)
    trend = [UNKNOWN if math.isnan(v) else "above" if v > 0 else "below" for v in st["vs_sma"]]
    dates = [pd.Timestamp(t["entry_date"]) for t in trades]
    inds = [industries.get(t["symbol"]) or UNKNOWN for t in trades]
    counts: dict[str, int] = {}
    for x in inds:
        if x != UNKNOWN:
            counts[x] = counts.get(x, 0) + 1
    top = sorted(counts, key=lambda k: (-counts[k], k))[:TOP_INDUSTRIES]
    keep = [i for i, x in enumerate(inds) if x in top]
    return {
        "trend": _group(trades, trend, ["above", "below"]),
        "volatility": _group(trades, _terciles(st["atr_pct"]), ["low", "mid", "high"]),
        "strength": _group(trades, _terciles(st["rs"]), ["low", "mid", "high"]),
        "market": _group(trades, _market_state(bench, dates), ["above", "below"]),
        "price": _group(trades, [_band(p) for p in st["close"]], [b[0] for b in BANDS]),
        "industry": _group([trades[i] for i in keep], [inds[i] for i in keep], top),
    }
