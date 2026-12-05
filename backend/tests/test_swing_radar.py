import numpy as np
import pandas as pd
import pytest
from test_signals_outcome import world  # noqa: F401

from app import db, timeutil
from app.analytics import frames, swing_radar
from app.backtest import swing_presets
from app.jobs import registry, runner
from app.jobs.defs import swing_radar as swing_job  # noqa: F401
from app.sources.base import Bar
from app.sources.store import save_bars

N = 300
DAYS = [d.date().isoformat() for d in pd.bdate_range(end="2026-11-06", periods=N)]
BREAKOUT = {
    "key": "brk", "name": "Test breakout", "description": "d",
    "entry_rule": {"all": [
        {"left": {"ind": "close"}, "op": ">", "right": {"ind": "highest", "params": {"n": 20}}}]},
    "exits": [{"type": "stop_atr", "params": {"k": 2}}, {"type": "target_atr", "params": {"k": 4}},
              {"type": "time_stop", "params": {"days": 20}}],
}  # fmt: skip


def _bars(sym: str, closes: np.ndarray, spread: float = 1.0) -> list[Bar]:
    return [Bar(sym, d, c, c + spread, c - spread, c, 1000.0) for d, c in zip(DAYS, closes, strict=True)]


def _put(world_bars: dict[str, list[Bar]]) -> None:  # noqa: F811
    with db.tx() as c:
        for s in world_bars:
            c.execute(
                "INSERT OR IGNORE INTO symbols(symbol, name, in_universe) VALUES (?,?,1)", (s, f"Name {s}")
            )
        for bars in world_bars.values():
            save_bars("px", bars, c)
    frames.invalidate()


@pytest.fixture
def radar_world(world, monkeypatch):  # noqa: F811
    up = 100 + np.arange(N) * 0.2
    trig = up.copy()
    trig[-1] += 8  # jumps above the 20-day high
    # steady climb then a tight last 10 days under the highs: forming, no breakout
    form = up.copy()
    form[-10:] = form[-11] + np.array([0.1, -0.1] * 5)
    flat = np.full(N, 100.0)
    _put({"TRG": _bars("TRG", trig), "FRM": _bars("FRM", form, 0.3), "FLT": _bars("FLT", flat)})
    monkeypatch.setattr(swing_presets, "load", lambda: [BREAKOUT])
    monkeypatch.setattr(timeutil, "today", lambda: pd.Timestamp("2026-11-09").date())
    yield


def test_scan_finds_one_triggered_and_one_forming(radar_world):
    out = swing_radar.scan(["TRG", "FRM", "FLT"])
    assert out["as_of"] == "2026-11-06"
    rows = {r["symbol"]: r for r in out["rows"]}
    assert set(rows) == {"TRG", "FRM"}
    assert [r["symbol"] for r in out["rows"]][0] == "TRG"  # triggered first
    t = rows["TRG"]
    assert t["state"] == "triggered" and t["strategies"] == ["brk"]
    assert t["trigger"] is None and t["dist_pct"] is None
    assert t["stop"] < t["close"] < t["target"]
    risk = t["close"] - t["stop"]
    assert t["target"] - t["close"] == pytest.approx(2 * risk, abs=0.05)  # 4 ATR target, 2 ATR stop
    assert t["risk_pct"] == pytest.approx(risk / t["close"] * 100, abs=0.01)
    f = rows["FRM"]
    assert f["state"] == "forming" and f["strategies"] == []
    assert f["trigger"] > f["close"] and f["stop"] < f["close"]
    assert f["target"] == pytest.approx(f["trigger"] + 3 * (f["trigger"] - f["stop"]), abs=0.02)
    assert f["dist_pct"] == pytest.approx((f["trigger"] / f["close"] - 1) * 100, abs=0.01)


def test_job_stores_setting(radar_world):
    sched = registry.get("swing_radar").default_schedule
    assert sched == {"kind": "daily", "at_time": "21:45", "weekdays_only": 1}
    runner.enqueue("swing_radar")
    runner.run_one()
    with db.tx() as c:
        run = c.execute("SELECT status, message FROM job_runs").fetchone()
    assert run["status"] == "done" and run["message"] == "1 triggered, 1 forming"
    saved = db.get_setting("swing_radar")
    assert {r["symbol"] for r in saved["rows"]} == {"TRG", "FRM"}


def test_route_empty_then_saved(client):
    assert client.get("/api/swing/radar").json() == {"at": None, "rows": []}
    db.set_setting("swing_radar", {"at": "x", "as_of": "2026-11-06", "rows": []})
    assert client.get("/api/swing/radar").json()["as_of"] == "2026-11-06"
