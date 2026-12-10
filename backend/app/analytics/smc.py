"""Smart-money read of a daily chart (SPEC §18): swings, BOS / CHoCH, order blocks, fair-value gaps, sweeps.

Pure pandas/numpy, no DB. Ported from market-lab's sx/structure.py and sx/smc.py (daily parts only).
A swing at bar i needs `swing` bars on each side, so it is only known `swing` bars later; structure
breaks and sweeps are only looked for after that confirmation.
"""

from __future__ import annotations

import hashlib

import numpy as np
import pandas as pd

MAX_ZONES = 6
IMPULSE_BARS = 15  # how far back from a break to look for its order-block candle


def _empty() -> dict:
    return {"swings": [], "events": [], "order_blocks": [], "fvgs": [], "sweeps": [], "trend": "range"}


def _day(t: pd.Timestamp) -> str:
    return t.strftime("%Y-%m-%d")


def _swings(d: pd.DataFrame, n: int) -> list[dict]:
    """Fractal pivots, labelled HH/LH (highs) and HL/LL (lows) against the previous one of the same kind."""
    h, lo = d["high"].to_numpy(), d["low"].to_numpy()
    out: list[dict] = []
    last: dict[str, float | None] = {"high": None, "low": None}
    for i in range(n, len(d) - n):
        for kind, arr, is_pivot in (
            ("high", h, h[i] == h[i - n : i + n + 1].max()),
            ("low", lo, lo[i] == lo[i - n : i + n + 1].min()),
        ):
            if not is_pivot:
                continue
            p = float(arr[i])
            prev = last[kind]
            if prev is None:
                label = None
            elif kind == "high":
                label = "HH" if p > prev else "LH"
            else:
                label = "HL" if p > prev else "LL"
            last[kind] = p
            out.append({"i": i, "t": d.index[i], "price": p, "kind": kind, "label": label})
    return out


def _events(d: pd.DataFrame, sw: list[dict], n: int) -> list[dict]:
    """A close beyond the last confirmed swing is a break: a CHoCH against the running trend, else a BOS."""
    close = d["close"].to_numpy()
    events: list[dict] = []
    trend = 0
    hi = lo = None
    used_hi = used_lo = None
    by_conf: dict[int, list[dict]] = {}
    for s in sw:
        by_conf.setdefault(s["i"] + n, []).append(s)
    for i in range(len(d)):
        for s in by_conf.get(i, []):
            if s["kind"] == "high":
                hi = s
            else:
                lo = s
        c = close[i]
        if hi is not None and c > hi["price"] and used_hi != hi["i"]:
            events.append(
                {
                    "i": i,
                    "t": d.index[i],
                    "kind": "CHoCH" if trend < 0 else "BOS",
                    "dir": "up",
                    "level": hi["price"],
                }
            )
            trend, used_hi = 1, hi["i"]
        elif lo is not None and c < lo["price"] and used_lo != lo["i"]:
            events.append(
                {
                    "i": i,
                    "t": d.index[i],
                    "kind": "CHoCH" if trend > 0 else "BOS",
                    "dir": "down",
                    "level": lo["price"],
                }
            )
            trend, used_lo = -1, lo["i"]
    return events


def _order_blocks(d: pd.DataFrame, events: list[dict]) -> list[dict]:
    """For each break: the last opposite-colour candle before it. Dropped once a close goes through it."""
    o, h, lo, c = (d[k].to_numpy() for k in ("open", "high", "low", "close"))
    out = []
    for e in events:
        k, bull = e["i"], e["dir"] == "up"
        j = next(
            (m for m in range(k - 1, max(k - IMPULSE_BARS, 0), -1) if (c[m] < o[m] if bull else c[m] > o[m])),
            None,
        )
        if j is None:
            continue
        top, bottom = float(h[j]), float(lo[j])
        after = slice(k + 1, len(d))
        broken = bool((c[after] < bottom).any()) if bull else bool((c[after] > top).any())
        if not broken:
            out.append(
                {"t_start": _day(d.index[j]), "top": top, "bottom": bottom, "dir": "bull" if bull else "bear"}
            )
    return out


def _fvgs(d: pd.DataFrame) -> list[dict]:
    """Three-candle gaps, kept while price has not traded all the way back through them."""
    h, lo = d["high"].to_numpy(), d["low"].to_numpy()
    out = []
    for i in range(2, len(d)):
        if lo[i] > h[i - 2]:
            bottom, top, bull = float(h[i - 2]), float(lo[i]), True
        elif h[i] < lo[i - 2]:
            bottom, top, bull = float(h[i]), float(lo[i - 2]), False
        else:
            continue
        after = slice(i + 1, len(d))
        filled = bool((lo[after] <= bottom).any()) if bull else bool((h[after] >= top).any())
        if not filled:
            out.append(
                {
                    "t_start": _day(d.index[i - 1]),
                    "top": top,
                    "bottom": bottom,
                    "dir": "bull" if bull else "bear",
                }
            )
    return out


def _sweeps(d: pd.DataFrame, sw: list[dict], n: int) -> list[dict]:
    """First bar after confirmation that pokes past a swing but closes back inside: stops taken, no break."""
    h, lo, c = d["high"].to_numpy(), d["low"].to_numpy(), d["close"].to_numpy()
    out = []
    for s in sw:
        start = s["i"] + n + 1
        if start >= len(d):
            continue
        if s["kind"] == "high":
            hit = np.nonzero(h[start:] > s["price"])[0]
            if len(hit) and c[start + hit[0]] < s["price"]:
                out.append({"t": _day(d.index[start + hit[0]]), "level": s["price"], "side": "high"})
        else:
            hit = np.nonzero(lo[start:] < s["price"])[0]
            if len(hit) and c[start + hit[0]] > s["price"]:
                out.append({"t": _day(d.index[start + hit[0]]), "level": s["price"], "side": "low"})
    return sorted(out, key=lambda x: x["t"])


def _nearest(zones: list[dict], last: float) -> list[dict]:
    near = sorted(zones, key=lambda z: abs((z["top"] + z["bottom"]) / 2 - last))[:MAX_ZONES]
    return sorted(near, key=lambda z: z["t_start"])


def read(frame: pd.DataFrame, swing: int = 3, lookback: int = 250) -> dict:
    """Smart-money read of a daily OHLC frame (DatetimeIndex, OHLC); last `lookback` bars only."""
    d = frame[["open", "high", "low", "close"]].dropna().iloc[-lookback:]
    if len(d) < 2 * swing + 5:
        return _empty()
    sw = _swings(d, swing)
    ev = _events(d, sw, swing)
    last = float(d["close"].iloc[-1])
    trend = "range" if not ev else ("up" if ev[-1]["dir"] == "up" else "down")
    return {
        "swings": [
            {"t": _day(s["t"]), "price": s["price"], "kind": s["kind"], "label": s["label"]} for s in sw
        ],
        "events": [{"t": _day(e["t"]), "kind": e["kind"], "dir": e["dir"], "level": e["level"]} for e in ev],
        "order_blocks": _nearest(_order_blocks(d, ev), last),
        "fvgs": _nearest(_fvgs(d), last),
        "sweeps": _sweeps(d, sw, swing),
        "trend": trend,
    }


# --- Point-in-time series for strategy rules (each day sees only bars up to that day) ---------------

ZONE_MAX_AGE = 250  # bars an order block, gap or swing low stays usable (the chart's look-back)
_CACHE: dict[tuple, dict[str, np.ndarray]] = {}
_CACHE_MAX = 64


def _days_since(marks: np.ndarray) -> np.ndarray:
    """Bars since the latest True at or before each bar; NaN before the first."""
    out = np.full(len(marks), np.nan)
    last = -1
    for i, m in enumerate(marks):
        if m:
            last = i
        if last >= 0:
            out[i] = i - last
    return out


def _ob_touch(d: pd.DataFrame, events: list[dict]) -> np.ndarray:
    """1 when the day dips into a live bullish order block and closes at or above its bottom.

    A block is the last red candle within IMPULSE_BARS before an upward break at bar k. It is usable
    from bar k+1 (the break is known at k's close) until the first close below its bottom."""
    o, h, lo, c = (d[k].to_numpy() for k in ("open", "high", "low", "close"))
    starts: dict[int, list[tuple[float, float]]] = {}
    for e in events:
        if e["dir"] != "up":
            continue
        k = e["i"]
        j = next((m for m in range(k - 1, max(k - IMPULSE_BARS, 0), -1) if c[m] < o[m]), None)
        if j is not None:
            starts.setdefault(k + 1, []).append((float(lo[j]), float(h[j])))
    out = np.zeros(len(d))
    live: list[tuple[int, float, float]] = []  # (first usable bar, bottom, top)
    for i in range(len(d)):
        live += [(i, b, t) for b, t in starts.get(i, [])]
        keep = []
        for born, bottom, top in live:
            if i - born > ZONE_MAX_AGE:
                continue
            if c[i] < bottom:  # broken today: not a touch, and gone from now on
                continue
            if lo[i] <= top:
                out[i] = 1.0
            keep.append((born, bottom, top))
        live = keep
    return out


def _fvg_touch(d: pd.DataFrame) -> np.ndarray:
    """1 when the day dips into an unfilled bullish fair-value gap without filling it.

    A gap forms at bar g when low[g] > high[g-2]; it is usable from g+1 until a low reaches its bottom."""
    h, lo = d["high"].to_numpy(), d["low"].to_numpy()
    out = np.zeros(len(d))
    live: list[tuple[int, float, float]] = []
    for i in range(len(d)):
        keep = []
        for born, bottom, top in live:
            if i - born > ZONE_MAX_AGE or lo[i] <= bottom:  # too old, or filled today
                continue
            if lo[i] <= top:
                out[i] = 1.0
            keep.append((born, bottom, top))
        live = keep
        if i >= 2 and lo[i] > h[i - 2]:
            live.append((i + 1, float(h[i - 2]), float(lo[i])))
    return out


def _sweep_low(d: pd.DataFrame, sw: list[dict], n: int) -> np.ndarray:
    """1 on the first day after a swing low is confirmed that trades below it but closes back above."""
    lo, c = d["low"].to_numpy(), d["close"].to_numpy()
    by_conf: dict[int, list[float]] = {}
    for s in sw:
        if s["kind"] == "low":
            by_conf.setdefault(s["i"] + n + 1, []).append(s["price"])
    out = np.zeros(len(d))
    live: list[tuple[int, float]] = []
    for i in range(len(d)):
        live += [(i, p) for p in by_conf.get(i, [])]
        keep = []
        for born, price in live:
            if i - born > ZONE_MAX_AGE:
                continue
            if lo[i] < price:  # poked: a sweep if it closed back above; either way it is used up
                if c[i] > price:
                    out[i] = 1.0
                continue
            keep.append((born, price))
        live = keep
    return out


def series(frame: pd.DataFrame, swing: int = 3) -> dict[str, pd.Series]:
    """The SMC rule indicators for a whole OHLC frame, aligned to its index, without look-ahead.

    trend: +1 after an upward break, -1 after a downward one, 0 before any; bull_choch_days and
    bull_break_days: bars since the latest upward CHoCH / any upward break; ob, fvg, sweep: 0/1 flags.
    Swings are confirmed `swing` bars after the pivot, so nothing uses a later bar."""
    idx = frame.index
    ohlc = np.ascontiguousarray(frame[["open", "high", "low", "close"]].to_numpy(dtype=float))
    digest = hashlib.blake2b(ohlc.tobytes(), digest_size=16).digest()  # the data itself: ids get reused
    key = (len(idx), idx[0] if len(idx) else None, idx[-1] if len(idx) else None, digest, swing)
    hit = _CACHE.get(key)
    if hit is None:
        hit = _compute(frame, swing)
        if len(_CACHE) >= _CACHE_MAX:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[key] = hit
    return {k: pd.Series(v, index=idx) for k, v in hit.items()}


def _compute(frame: pd.DataFrame, swing: int) -> dict[str, np.ndarray]:
    n_all = len(frame)
    ok = frame[["open", "high", "low", "close"]].notna().all(axis=1).to_numpy()
    d = frame[["open", "high", "low", "close"]][ok]
    names = ("trend", "bull_choch_days", "bull_break_days", "ob", "fvg", "sweep")
    full = {k: np.full(n_all, np.nan) for k in names}
    if len(d) < 2 * swing + 2:
        return full
    sw = _swings(d, swing)
    ev = _events(d, sw, swing)
    trend = np.zeros(len(d))
    up_any = np.zeros(len(d), dtype=bool)
    up_choch = np.zeros(len(d), dtype=bool)
    for e in ev:
        trend[e["i"]:] = 1.0 if e["dir"] == "up" else -1.0
        if e["dir"] == "up":
            up_any[e["i"]] = True
            up_choch[e["i"]] |= e["kind"] == "CHoCH"
    got = {
        "trend": trend, "bull_choch_days": _days_since(up_choch), "bull_break_days": _days_since(up_any),
        "ob": _ob_touch(d, ev), "fvg": _fvg_touch(d), "sweep": _sweep_low(d, sw, swing),
    }  # fmt: skip
    warm = 2 * swing  # no swing can be confirmed before this bar
    for k, v in got.items():
        v = v.astype(float)
        v[:warm] = np.nan
        full[k][ok] = v
    return full
