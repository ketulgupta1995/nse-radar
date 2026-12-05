import numpy as np
import pandas as pd

from app.backtest.profile import profile


def frame(price: float, n: int = 300, drift: float = 0.0) -> pd.DataFrame:
    idx = pd.bdate_range("2023-01-02", periods=n)
    c = price * (1 + drift) ** np.arange(n)
    return pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 1.0}, index=idx)


def trade(sym, entry_date, pnl):
    return {"symbol": sym, "entry_date": entry_date, "exit_date": "2024-02-01", "pnl": pnl,
            "pnl_pct": pnl / 10}  # fmt: skip


def test_buckets_add_up_and_stats_are_right():
    frames = {"UP": frame(50, drift=0.002), "DOWN": frame(800, drift=-0.002), "MID": frame(300)}
    bench = frame(1000, drift=0.001)["close"]
    d = frames["UP"].index[250].strftime("%Y-%m-%d")
    trades = [trade("UP", d, 100), trade("UP", d, -50), trade("DOWN", d, 30), trade("MID", d, 10)]
    p = profile(trades, frames, bench, {"UP": "Banks", "DOWN": "Banks", "MID": "Auto"})
    for g in ("trend", "volatility", "strength", "market", "price"):
        assert sum(b["n"] for b in p[g].values()) == 4
    assert p["trend"]["above"]["n"] == 2 and p["trend"]["below"]["n"] == 2
    assert p["market"]["above"]["n"] == 4
    assert p["price"]["under 100"] == {"n": 2, "win_rate": 50.0, "avg_pct": 2.5, "total_pnl": 50.0}
    assert list(p["industry"]) == ["Banks", "Auto"]


def test_unknown_state_is_its_own_bucket_and_empty_is_empty():
    f = {"A": frame(100, n=50)}  # too short for a 200-day average
    p = profile([trade("A", "2023-03-01", 5)], f, None, {})
    assert p["trend"] == {"unknown": {"n": 1, "win_rate": 100.0, "avg_pct": 0.5, "total_pnl": 5.0}}
    assert p["industry"] == {}
    assert profile([], f, None, {}) == {}
