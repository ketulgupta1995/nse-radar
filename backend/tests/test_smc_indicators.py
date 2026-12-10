"""SMC rule indicators: point-in-time structure, order blocks, gaps and sweeps (no look-ahead)."""

import numpy as np
import pandas as pd
import pytest

from app.analytics import indicators as ind
from app.analytics import smc

NAMES = ["smc_trend", "smc_bull_choch_days", "smc_bull_break_days", "smc_bull_ob", "smc_bull_fvg",
         "smc_sweep_low"]  # fmt: skip


def frame(rows: list[tuple[float, float, float, float]]) -> pd.DataFrame:
    idx = pd.bdate_range("2025-01-01", periods=len(rows))
    f = pd.DataFrame(rows, index=idx, columns=["open", "high", "low", "close"])
    f["volume"] = 1000.0
    return f


def zigzag(points: list[float], step: int = 5) -> pd.DataFrame:
    closes = np.concatenate(
        [np.linspace(a, b, step, endpoint=False) for a, b in zip(points, points[1:], strict=False)]
        + [[points[-1]]]
    )
    return frame([(float(p), float(p) + 0.5, float(p) - 0.5, float(p)) for p in closes])


def rnd(n=400, seed=3):
    r = np.random.default_rng(seed)
    c = 100 + np.cumsum(r.normal(0, 2, n))
    o = c + r.normal(0, 1, n)
    return frame(list(zip(o, np.maximum(o, c) + r.uniform(0, 2, n), np.minimum(o, c) - r.uniform(0, 2, n), c,
                          strict=True)))  # fmt: skip


def test_catalogue():
    cat = {d["name"]: d for d in ind.catalogue()}
    for name in NAMES:
        assert name in cat and len(cat[name]["explain"]) <= 140
        assert cat[name]["params"][0]["name"] == "swing" and cat[name]["params"][0]["default"] == 3


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
@pytest.mark.parametrize("name", NAMES)
def test_no_look_ahead(name, seed):
    f = rnd(seed=seed)
    full = ind.compute(name, f)
    assert len(full) == len(f)
    for t in (60, 150, 300):
        cut = f.copy()
        cut.iloc[t + 1 :] = cut.iloc[t + 1 :] * 1.7 + 3  # rewrite the future
        changed = ind.compute(name, cut)
        assert np.allclose(full.iloc[: t + 1], changed.iloc[: t + 1], equal_nan=True), (name, seed, t)


def test_flags_fire_on_random_paths():
    f = rnd(n=1500, seed=7)
    got = {n: ind.compute(n, f) for n in NAMES}
    for n in ("smc_bull_ob", "smc_bull_fvg", "smc_sweep_low"):
        assert set(got[n].dropna().unique()) <= {0.0, 1.0} and got[n].sum() > 0, n
    assert set(got["smc_trend"].dropna().unique()) <= {-1.0, 0.0, 1.0}
    assert got["smc_bull_choch_days"].dropna().min() == 0


def test_uptrend_structure_and_break_days():
    f = zigzag([10, 14, 12, 17, 15, 20, 18, 23, 21, 26])
    trend = ind.compute("smc_trend", f)
    days = ind.compute("smc_bull_break_days", f)
    assert trend.iloc[-1] == 1 and trend.iloc[:6].isna().all()
    assert days.iloc[-1] < 10
    ev = smc._events(f, smc._swings(f, 3), 3)  # the chart's own breaks: the series' last one matches
    last_up = max(e["i"] for e in ev if e["dir"] == "up")
    assert days.iloc[-1] == len(f) - 1 - last_up


def test_choch_after_a_downtrend():
    f = zigzag([30, 26, 28, 23, 25, 20, 22, 27, 25, 31])
    choch = ind.compute("smc_bull_choch_days", f)
    trend = ind.compute("smc_trend", f)
    assert trend.dropna().min() == -1 and trend.iloc[-1] == 1
    first = int(np.argmax(choch.notna().to_numpy()))
    assert choch.iloc[first] == 0 and choch.iloc[: first].isna().all()


def flat(n: int, p: float = 100.0):
    return [(p, p + 1, p - 1, p)] * n


def test_fvg_touch_until_filled():
    gap = flat(10) + [(100, 108, 100, 107), (107, 110, 103, 109)] + [(109, 111, 107, 110)] * 3
    fvg = lambda rows: ind.compute("smc_bull_fvg", frame(rows)).iloc[-1]  # noqa: E731
    assert fvg(gap) == 0  # gap 101-103 open, price above it
    assert fvg(gap + [(110, 110, 102, 104)]) == 1  # dips into it (low 102), not through 101
    assert fvg(gap + [(110, 110, 100.5, 104)]) == 0  # fills it today
    assert fvg(gap + [(110, 110, 100.5, 104), (104, 105, 102, 104)]) == 0  # filled: gone


def test_order_block_touch_and_break():
    # range with a swing high at 105, a red candle (102-98), then a close above 105 = upward break
    base = [(100, 101, 99, 100)] * 4 + [(100, 103, 99.5, 102), (102, 105, 101, 104), (104, 104.5, 101, 102),
            (102, 103, 99, 100), (100, 101, 98.5, 99), (99, 100, 98, 99.5), (99.5, 101, 99, 100.5),
            (100.5, 102, 100, 101.5), (101.5, 103, 101, 102.5), (102, 102, 98, 98.5),
            (98.5, 104, 98.4, 103.8), (103.8, 107, 103.5, 106.5), (106.5, 109, 106, 108.5),
            (108.5, 110, 107.5, 109.5)]  # fmt: skip
    ob = lambda rows: ind.compute("smc_bull_ob", frame(rows))  # noqa: E731
    up = ind.compute("smc_bull_break_days", frame(base))
    k = int(np.flatnonzero(up.to_numpy() == 0)[0])
    assert k == 15  # 106.5 closes above the 105 swing high
    assert ob(base).iloc[-1] == 0  # price far above the block (98-102)
    assert ob(base + [(109, 109, 101.5, 103)]).iloc[-1] == 1  # back into the block, holds
    assert ob(base + [(109, 109, 96, 97)]).iloc[-1] == 0  # closes below it: broken
    assert ob(base + [(109, 109, 96, 97), (97, 101, 96.5, 100)]).iloc[-1] == 0  # stays gone


def test_sweep_of_a_swing_low():
    rows = [(100, 101, 99, 100)] * 4 + [(100, 100.5, 97, 98), (98, 98.5, 95, 96), (96, 99, 95.5, 98.5),
            (98.5, 101, 98, 100.5), (100.5, 102, 100, 101.5), (101.5, 102, 100.5, 101)]  # fmt: skip
    sweep = lambda r: ind.compute("smc_sweep_low", frame(r)).iloc[-1]  # noqa: E731
    assert sweep(rows) == 0
    assert sweep(rows + [(100, 100, 94.5, 97)]) == 1  # under the 95 low, closes back above
    assert sweep(rows + [(100, 100, 94, 94.5)]) == 0  # closes below: a break, not a sweep
    assert sweep(rows + [(100, 100, 94.5, 97), (97, 98, 94.5, 96)]) == 0  # that low is used up


def test_series_is_cached_per_frame_data():
    f = rnd(seed=9)
    a = smc.series(f)["trend"]
    g = f.copy()
    g.iloc[-50:] = g.iloc[-50:] * 0.5
    fresh = smc._compute(g, 3)["trend"]
    assert np.allclose(smc.series(g)["trend"].to_numpy(), fresh, equal_nan=True)  # never f's arrays
    assert smc.series(f)["trend"].equals(a)
