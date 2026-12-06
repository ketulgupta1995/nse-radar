import json

import numpy as np
import pandas as pd
import pytest

from app import db
from app.analytics import rules
from app.backtest import exits as exits_mod

PRESETS = json.loads((db.PRESETS_DIR / "swing_strategies.json").read_text(encoding="utf-8"))
STYLES = {"quality", "trend", "breakout", "pullback", "dip", "pattern", "custom"}


def test_there_are_23_valid_presets():
    assert len(PRESETS) == 23
    assert len({p["key"] for p in PRESETS}) == 23 == len({p["name"] for p in PRESETS})
    for p in PRESETS:
        assert set(p) == {"key", "name", "description", "style", "entry_rule", "exits"}
        assert p["style"] in STYLES
        rules.validate_rule(p["entry_rule"])
        assert p["exits"] and p["description"]
        for e in p["exits"]:
            exits_mod.resolve_params(exits_mod.EXITS[e["type"]], e.get("params", {}))


def test_screen_presets_and_exit_sets_are_valid():
    screens = json.loads((db.PRESETS_DIR / "strategies.json").read_text(encoding="utf-8"))
    assert len(screens) == 11 and all(p["style"] in STYLES for p in screens)
    sets = json.loads((db.PRESETS_DIR / "exit_sets.json").read_text(encoding="utf-8"))
    assert set(sets) == {"swing", "trend", "position", "short_dip"}
    for p in [*screens, *({"exits": v} for v in sets.values())]:
        for e in p["exits"]:
            exits_mod.resolve_params(exits_mod.EXITS[e["type"]], e.get("params", {}))


def test_swing_presets_are_strategies(client):
    r = client.get("/api/strategies")
    swing = [s for s in r.json() if s["origin"] == "swing"]
    assert [s["key"] for s in swing] == [p["key"] for p in PRESETS]
    assert all(s["is_preset"] and s["enabled"] for s in swing)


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
