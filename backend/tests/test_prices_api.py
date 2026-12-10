import numpy as np
import pandas as pd
import pytest

from app import db
from app.analytics import frames, sector_lines
from app.sources import registry
from app.sources.base import Action, Bar, BaseSource, CapabilitySpec
from app.sources.store import save_actions, save_bars


def seed(n=30):
    registry.clear()
    registry.register(type(
        "raw", (BaseSource,),
        {"name": "raw", "label": "raw", "description": "d", "homepage": "h",
         "capabilities": (CapabilitySpec("bars", "by_symbol", (), adjusted=True),)},
    )())  # fmt: skip
    db.set_setting("source_priority", {"bars": ["raw"]})
    frames.invalidate()
    days = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2026-09-01", periods=n)]
    with db.tx() as c:
        bars = [Bar("AAA", d, 100 + i, 101 + i, 99 + i, 100 + i, 1000) for i, d in enumerate(days)]
        save_bars("raw", bars, c)
        save_actions("raw", [Action("AAA", days[10], "Bonus 1:1", "bonus", 0.5),
                             Action("AAA", days[12], "Dividend", "other", None)], c)  # fmt: skip
    return days


def test_shapes(client):
    days = seed()
    r = client.get("/api/prices/aaa", params={"start": "2026-01-01", "indicators": "sma:5,rsi:14"}).json()
    assert r["symbol"] == "AAA" and r["source"] == "raw" and len(r["bars"]) == 30
    assert set(r["bars"][0]) == {"t", "o", "h", "l", "c", "v"}
    assert r["indicators"]["sma:5"][0]["t"] == days[4]  # NaN warm-up omitted
    assert r["indicators"]["sma:5"][-1]["v"] == 127.0
    assert r["indicators"]["rsi:14"][-1]["v"] > 99
    assert r["actions"] == [{"ex_date": days[10], "subject": "Bonus 1:1", "factor": 0.5, "source": "raw"}]


def test_indicator_parsing_positional(client):
    seed()
    r = client.get("/api/prices/AAA", params={"start": "2026-01-01", "indicators": "sma_slope:5:3"})
    assert r.status_code == 200 and len(r.json()["indicators"]["sma_slope:5:3"]) > 0


def test_start_slices_but_averages_are_warmed(client):
    days = seed()
    r = client.get("/api/prices/AAA", params={"start": days[20], "indicators": "sma:15"}).json()
    assert r["bars"][0]["t"] == days[20] and r["indicators"]["sma:15"][0]["t"] == days[20]


def test_bad_indicator_and_params(client):
    seed()
    for spec in ("nope:5", "sma:1", "sma:5:6", "sma:x"):
        r = client.get("/api/prices/AAA", params={"indicators": spec})
        assert r.status_code == 400, spec
    assert client.get("/api/prices/AAA", params={"start": "junk"}).status_code == 400


def test_unknown_symbol_empty(client):
    seed()
    r = client.get("/api/prices/ZZZ", params={"indicators": "sma:5"}).json()
    assert r["bars"] == [] and r["source"] == "" and r["indicators"]["sma:5"] == []


def seed_days(rows: list[tuple[str, float]]) -> None:
    """Bars on the given days; close = the number, so the expected values are easy to read."""
    registry.clear()
    registry.register(type(
        "raw", (BaseSource,),
        {"name": "raw", "label": "raw", "description": "d", "homepage": "h",
         "capabilities": (CapabilitySpec("bars", "by_symbol", (), adjusted=True),)},
    )())  # fmt: skip
    db.set_setting("source_priority", {"bars": ["raw"]})
    frames.invalidate()
    with db.tx() as c:
        bars = [Bar("AAA", d, 10 + x, 20 + x, 5 + x, x, 100) for d, x in rows]
        save_bars("raw", bars, c)


def test_weekly_bar_is_the_week_ohlcv(client):
    # Mon-Fri 2026-09-07..11: open of Monday, high max, low min, close of Friday, volume summed
    seed_days([("2026-09-07", 1), ("2026-09-08", 3), ("2026-09-09", 2), ("2026-09-10", 5), ("2026-09-11", 4)])
    r = client.get("/api/prices/AAA", params={"start": "2026-01-01", "interval": "w"}).json()
    assert r["bars"] == [{"t": "2026-09-07", "o": 11.0, "h": 25.0, "l": 6.0, "c": 4.0, "v": 500.0}]


def test_holiday_week_is_one_bar_dated_first_trading_day(client):
    # Wednesday 2026-09-09 is a holiday: four trading days still make one weekly bar
    seed_days([("2026-09-07", 1), ("2026-09-08", 2), ("2026-09-10", 3), ("2026-09-11", 4), ("2026-09-14", 9)])
    r = client.get("/api/prices/AAA", params={"start": "2026-01-01", "interval": "w"}).json()
    assert [b["t"] for b in r["bars"]] == ["2026-09-07", "2026-09-14"]
    assert r["bars"][0]["c"] == 4.0 and r["bars"][0]["v"] == 400.0


def test_monthly_bar_is_the_month(client):
    seed_days([("2026-03-02", 1), ("2026-03-16", 7), ("2026-03-31", 3), ("2026-04-01", 8)])
    r = client.get("/api/prices/AAA", params={"start": "2026-01-01", "interval": "m"}).json()
    assert r["bars"] == [
        {"t": "2026-03-02", "o": 11.0, "h": 27.0, "l": 6.0, "c": 3.0, "v": 300.0},
        {"t": "2026-04-01", "o": 18.0, "h": 28.0, "l": 13.0, "c": 8.0, "v": 100.0},
    ]


def test_max_start_returns_the_first_bar(client):
    seed_days([("2010-01-04", 1), ("2010-01-05", 2), ("2026-09-07", 3)])
    r = client.get("/api/prices/AAA", params={"start": "2010-01-01", "interval": "m"}).json()
    assert r["bars"][0]["t"] == "2010-01-04" and len(r["bars"]) == 2
    d = client.get("/api/prices/AAA", params={"start": "2010-01-01"}).json()
    assert d["bars"][0]["t"] == "2010-01-04" and len(d["bars"]) == 3


def test_unknown_interval_is_400(client):
    seed()
    assert client.get("/api/prices/AAA", params={"interval": "x"}).status_code == 400


def _relative_world(monkeypatch):
    days = pd.bdate_range("2026-01-05", periods=40)
    stock = pd.Series(100 * 1.02 ** np.arange(40), index=days)
    bench = pd.Series(100 * 1.01 ** np.arange(40), index=days)
    empty = pd.DataFrame({"close": pd.Series(dtype=float)})

    def load_frame(sym, start=None):
        return pd.DataFrame({"close": stock}) if sym == "AAA" else empty

    monkeypatch.setattr(frames, "load_frame", load_frame)
    monkeypatch.setattr(frames, "load_benchmark", lambda start=None: bench)
    monkeypatch.setattr(frames, "universe", lambda conn=None: ["AAA", "B1", "B2", "B3", "B4"])
    classes = {"AAA": {"sector": "Solo"}, "B1": {"sector": "Solo"}}
    monkeypatch.setattr(frames, "classification_map", lambda: classes)
    monkeypatch.setattr(frames, "industry_of", lambda s: None)


def test_relative_nifty500_rebased(client, monkeypatch):
    _relative_world(monkeypatch)
    r = client.get("/api/prices/aaa/relative", params={"vs": "nifty500", "start": "2026-01-05"}).json()
    assert r["vs"] == "nifty500" and r["label"] == "vs Nifty 500" and "reason" not in r
    assert r["points"][0]["v"] == 100
    assert r["points"][5]["v"] == pytest.approx(100 * (1.02 / 1.01) ** 5, rel=1e-4)


def test_relative_invalid_vs_and_interval(client, monkeypatch):
    _relative_world(monkeypatch)
    assert client.get("/api/prices/AAA/relative", params={"vs": "nifty50"}).status_code == 400
    bad = client.get("/api/prices/AAA/relative", params={"vs": "sector", "interval": "x"})
    assert bad.status_code == 400


def test_relative_sector_under_five_members(client, monkeypatch):
    _relative_world(monkeypatch)
    r = client.get("/api/prices/AAA/relative", params={"vs": "sector", "start": "2026-01-05"}).json()
    assert r["points"] == [] and r["reason"] == sector_lines.NOT_ENOUGH and r["label"] == "vs Solo"
