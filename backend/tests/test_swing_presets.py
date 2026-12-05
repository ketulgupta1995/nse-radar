import numpy as np
import pandas as pd
import pytest

from app.analytics import rules
from app.backtest import swing_presets

PRESETS = swing_presets.load()


def test_there_are_23_valid_presets():
    assert len(PRESETS) == 23
    assert len({p["key"] for p in PRESETS}) == 23
    for p in PRESETS:
        rules.validate_rule(p["entry_rule"])
        assert p["exits"] and p["description"]


def test_route_returns_presets(client):
    r = client.get("/api/backtests/swing-presets")
    assert r.status_code == 200
    assert [p["key"] for p in r.json()] == [p["key"] for p in PRESETS]


def test_broken_preset_is_rejected():
    with pytest.raises(rules.RuleError):
        swing_presets._check({"key": "x", "name": "x", "description": "x",
                              "entry_rule": {"all": []}, "exits": []})
    with pytest.raises(ValueError):
        swing_presets._check({"key": "x", "name": "x", "description": "x",
                              "entry_rule": PRESETS[0]["entry_rule"], "exits": [{"type": "nope"}]})


def _frame(seed: int) -> pd.DataFrame:
    """Long noisy uptrend with pauses, dips, gaps and volume spikes, so every pattern shows up."""
    rng = np.random.default_rng(seed)
    n = 900
    idx = pd.bdate_range("2021-01-01", periods=n)
    close = 100 * np.exp(np.cumsum(rng.normal(0.0012, 0.018, n)))
    open_ = np.r_[close[0], close[:-1]] * (1 + rng.normal(0, 0.012, n))
    gap = rng.random(n) < 0.03  # gap-ups that close green
    open_ = np.where(gap, np.r_[close[0], close[:-1]] * 1.045, open_)
    close = np.where(gap, np.maximum(close, open_ * 1.01), close)
    high = np.maximum(open_, close) * (1 + np.abs(rng.normal(0, 0.008, n)))
    low = np.minimum(open_, close) * (1 - np.abs(rng.normal(0, 0.008, n)))
    vol = rng.lognormal(12, 0.4, n) * np.where((rng.random(n) < 0.05) | gap, 4, 1)
    return pd.DataFrame({"open": open_, "high": high, "low": low, "close": close, "volume": vol}, index=idx)


@pytest.fixture(scope="module")
def frames():
    return [_frame(s) for s in range(12)]


@pytest.fixture(scope="module")
def bench():
    f = _frame(99)
    return f["close"] * 0.999


@pytest.mark.parametrize("preset", PRESETS, ids=lambda p: p["key"])
def test_each_preset_signals_on_a_trending_frame(preset, frames, bench):
    total = sum(int(rules.evaluate(preset["entry_rule"], f, bench).sum()) for f in frames)
    assert total >= 1
