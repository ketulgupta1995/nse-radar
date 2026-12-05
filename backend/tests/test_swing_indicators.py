import numpy as np
import pandas as pd
import pytest

from app.analytics import indicators as ind

NEW = [
    "supertrend_dir", "supertrend", "macd_hist", "bb_pctb", "bb_width_pct", "nr", "inside_bar",
    "down_streak", "bull_engulf", "hammer", "pocket_pivot", "gap_pct", "tightness_atr",
    "keltner_upper", "keltner_lower",
]


def mk(o, h, lo, c, v=None):
    n = max(len(x) for x in (o, h, lo, c, v) if hasattr(x, "__len__"))
    idx = pd.bdate_range("2026-01-01", periods=n)
    cols = {"open": o, "high": h, "low": lo, "close": c, "volume": 1000.0 if v is None else v}
    return pd.DataFrame({k: np.broadcast_to(np.asarray(x, float), n) for k, x in cols.items()}, index=idx)


def rnd(n=80, seed=3):
    r = np.random.default_rng(seed)
    c = 100 + np.cumsum(r.normal(0, 2, n))
    o = c + r.normal(0, 1, n)
    return mk(o, np.maximum(o, c) + r.uniform(0, 2, n), np.minimum(o, c) - r.uniform(0, 2, n), c,
              r.uniform(500, 1500, n))


def test_catalogue_lists_all_with_short_explain():
    cat = {d["name"]: d for d in ind.catalogue()}
    for name in NEW:
        assert name in cat
        assert len(cat[name]["explain"]) <= 140 and len(cat[name]["explain_default"]) <= 140
    assert cat["supertrend"]["pane"] == "price" and cat["nr"]["pane"] == "none"
    assert cat["bb_pctb"]["params"][1]["kind"] == "float"


def test_supertrend_up_and_down():
    up = mk(np.arange(100, 140), np.arange(101, 141), np.arange(99, 139), np.arange(100.5, 140.5))
    assert ind.compute("supertrend_dir", up).iloc[-1] == 1
    assert ind.compute("supertrend", up).iloc[-1] < up["close"].iloc[-1]
    dn = up.iloc[::-1].reset_index(drop=True).set_index(up.index)
    assert ind.compute("supertrend_dir", dn).iloc[-1] == -1
    assert ind.compute("supertrend", dn).iloc[-1] > dn["close"].iloc[-1]


def test_macd_hist_flat_and_rising():
    flat = mk(10, 10, 10, [10.0] * 40)
    assert ind.compute("macd_hist", flat).iloc[-1] == pytest.approx(0)
    c = [10.0] * 30 + [10.0 + i for i in range(1, 11)]
    f = mk(c, c, c, c)
    assert ind.compute("macd_hist", f).iloc[-1] > 0


def test_bollinger():
    c = [10.0, 12.0, 10.0, 10.0, 12.0]
    f = mk(c, c, c, c)
    mid, sd = np.mean(c), np.std(c)  # population std, 5 days
    lo, up = mid - 2 * sd, mid + 2 * sd
    assert ind.compute("bb_pctb", f, n=5, k=2).iloc[-1] == pytest.approx((12 - lo) / (up - lo))
    assert ind.compute("bb_width_pct", f, n=5, k=2).iloc[-1] == pytest.approx((up - lo) / mid * 100)
    assert np.isnan(ind.compute("bb_pctb", mk(5, 5, 5, [5.0] * 6), n=5).iloc[-1])


def test_nr():
    h = [12, 12, 12, 12, 10.5]
    lo = [8, 8, 8, 8, 10]
    f = mk(10, h, lo, 10)
    s = ind.compute("nr", f, n=5)
    assert s.iloc[-1] == 1 and s.iloc[3] != 1 or np.isnan(s.iloc[3])
    assert ind.compute("nr", mk(10, [12, 12, 10.5, 12], [8, 8, 10, 8], 10), n=4).iloc[-1] == 0


def test_inside_bar():
    f = mk(10, [12, 11, 12], [8, 9, 7], 10)
    s = ind.compute("inside_bar", f)
    assert list(s.iloc[1:]) == [1.0, 0.0]


def test_down_streak():
    f = mk(1, 1, 1, [5, 4, 3, 4, 3, 2, 1])
    assert list(ind.compute("down_streak", f)) == [0, 1, 2, 0, 1, 2, 3]


def test_bull_engulf():
    f = mk([10, 8.5, 8.5], [10.5, 10, 9], [8, 8, 8], [8.8, 10, 8.7])
    # bar1: red yesterday? bar0 open 10 close 8.8 red; bar1 green open 8.5<=8.8, close 10>=10 -> 1
    s = ind.compute("bull_engulf", f)
    assert s.iloc[1] == 1 and s.iloc[2] == 0


def test_hammer():
    f = mk([10, 10], [10.2, 10.1], [8, 9.9], [10.1, 10.05])
    # bar0: body .1, lower wick 2, upper wick .1 -> hammer; bar1: tiny range, no lower wick
    s = ind.compute("hammer", f)
    assert s.iloc[0] == 1 and s.iloc[1] == 0


def test_pocket_pivot():
    c = [10, 9, 10, 11, 12]
    v = [100, 300, 100, 250, 400]
    f = mk(c, c, c, c, v)
    s = ind.compute("pocket_pivot", f, n=3)
    # bar3: up, vol 250 < biggest down vol 300 -> 0; bar4: up, 400 > 300 -> 1
    assert s.iloc[3] == 0 and s.iloc[4] == 1


def test_gap_pct():
    f = mk([100, 105], 110, 90, [100, 104])
    assert ind.compute("gap_pct", f).iloc[1] == pytest.approx(5.0)


def test_tightness_atr():
    f = mk(10, [12] * 20, [8] * 20, 10)
    atr = ind.compute("atr", f, n=14).iloc[-1]
    assert ind.compute("tightness_atr", f, n=5).iloc[-1] == pytest.approx(4 / atr)


def test_keltner():
    f = mk(10, [12] * 30, [8] * 30, 10)
    ema = ind.compute("ema", f, n=5).iloc[-1]
    atr = ind.compute("atr", f, n=5).iloc[-1]
    assert ind.compute("keltner_upper", f, n=5, k=2).iloc[-1] == pytest.approx(ema + 2 * atr)
    assert ind.compute("keltner_lower", f, n=5, k=2).iloc[-1] == pytest.approx(ema - 2 * atr)


@pytest.mark.parametrize("name", NEW)
def test_no_look_ahead(name):
    f = rnd()
    t = 50
    full = ind.compute(name, f)
    cut = f.copy()
    cut.iloc[t + 1 :] = cut.iloc[t + 1 :] * 1.7 + 3
    changed = ind.compute(name, cut)
    assert full.iloc[: t + 1].equals(changed.iloc[: t + 1]) or np.allclose(
        full.iloc[: t + 1], changed.iloc[: t + 1], equal_nan=True)
    assert len(full) == len(f)
