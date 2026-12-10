"""Comparison lines (SPEC §23.6, N065): equal-weight sector lines, the stock left out of its own line,
W/M points, incremental storage, and the route reading only the stock's own frame."""

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from app import db
from app.analytics import frames, sector_lines

DAYS = pd.bdate_range("2026-01-05", periods=60)
SECTORS = {
    "Alpha": {"A1": 0.01, "A2": 0.02, "A3": 0.03, "A4": 0.04, "A5": 0.05},  # mean 0.03
    "Beta": {"B1": 0.002, "B2": 0.002, "B3": 0.002, "B4": 0.002, "B5": 0.002},
    "Gamma": {"G1": -0.001, "G2": -0.001, "G3": -0.001, "G4": -0.001, "G5": -0.001},
    "Delta": {"D1": 0.5, "D2": 0.5, "D3": 0.5, "D4": 0.5},  # only 4 members: skipped
}
RATES = {s: r for group in SECTORS.values() for s, r in group.items()}
SECTOR_OF = {s: sec for sec, group in SECTORS.items() for s in group}


@pytest.fixture
def world(monkeypatch):
    db.init_db()
    closes: dict[str, pd.Series] = {}
    calls: list[str] = []

    def load_frame(sym, start=None):
        calls.append(sym)
        if sym not in closes:
            return pd.DataFrame({"close": pd.Series(dtype=float)})
        return pd.DataFrame({"close": closes[sym]})

    def set_closes(days: int) -> None:
        closes.clear()
        for s, r in RATES.items():
            closes[s] = pd.Series(100 * (1 + r) ** np.arange(days), index=DAYS[:days])

    monkeypatch.setattr(frames, "load_frame", load_frame)
    monkeypatch.setattr(frames, "universe", lambda conn=None: list(RATES))
    classes = {s: {"sector": sec, "basic_industry": None} for s, sec in SECTOR_OF.items()}
    monkeypatch.setattr(frames, "classification_map", lambda: classes)
    monkeypatch.setattr(frames, "industry_of", lambda s: None)
    set_closes(60)
    return SimpleNamespace(closes=closes, calls=calls, set_closes=set_closes)


def _rows(sector: str | None = None) -> list[tuple]:
    with db.tx() as c:
        if sector:
            return c.execute("SELECT sector, day, ret, n FROM sector_lines WHERE sector=? ORDER BY day",
                             (sector,)).fetchall()  # fmt: skip
        return c.execute("SELECT sector, day, ret, n FROM sector_lines ORDER BY sector, day").fetchall()


def test_equal_weight_line_per_sector_and_small_sectors_skipped(world):
    assert sector_lines.update(list(RATES)) == 59 * 3  # 59 return days, 3 sectors with >= 5 members
    alpha = {r[1]: r for r in _rows("Alpha")}
    day = 20260107  # third trading day: every member has a return
    assert alpha[day][2] == pytest.approx(0.03) and alpha[day][3] == 5
    assert _rows("Beta")[1][2] == pytest.approx(0.002)
    assert _rows("Gamma")[1][2] == pytest.approx(-0.001)
    assert _rows("Delta") == []  # fewer than 5 members


def test_second_run_only_adds_new_days(world):
    world.set_closes(40)
    assert sector_lines.update(list(RATES)) == 39 * 3
    world.set_closes(60)
    assert sector_lines.update(list(RATES)) == 20 * 3  # only the days after the last stored day
    assert len(_rows()) == 59 * 3


def test_stock_is_left_out_of_its_own_line(world):
    sector_lines.update(list(RATES))
    line = sector_lines.relative("A1", world.closes["A1"], "sector", "2026-01-05", "d")
    assert line["label"] == "vs Alpha" and "reason" not in line
    # ex-A1 mean = (5 x 0.03 - 0.01) / 4 = 0.035: the stock grows 1% a day, its peers 3.5%
    for k in (1, 2, 10):
        assert line["points"][k]["v"] == pytest.approx(100 * (1.01 / 1.035) ** k, rel=1e-4)
    assert line["points"][0]["v"] == 100


def test_weekly_and_monthly_points(world):
    sector_lines.update(list(RATES))
    kept = DAYS[1:]  # the first day has no return, so no point
    daily = sector_lines.relative("A1", world.closes["A1"], "sector", "2026-01-05", "d")["points"]
    weekly = sector_lines.relative("A1", world.closes["A1"], "sector", "2026-01-05", "w")["points"]
    monthly = sector_lines.relative("A1", world.closes["A1"], "sector", "2026-01-05", "m")["points"]
    assert len(daily) == len(kept)
    assert len(weekly) == len({t.to_period("W-SUN") for t in kept})
    assert len(monthly) == len({t.to_period("M") for t in kept})
    assert weekly[0]["t"] == "2026-01-06" and weekly[0]["v"] == 100
    assert monthly[-1]["v"] < 100  # the stock trails its peers


def test_small_sector_gives_reason(world):
    sector_lines.update(list(RATES))
    line = sector_lines.relative("D1", world.closes["D1"], "sector", "2026-01-05", "d")
    assert line == {"vs": "sector", "label": "vs Delta", "points": [], "reason": sector_lines.NOT_ENOUGH}


def test_route_loads_only_the_stock_frame(world, client):
    sector_lines.update(list(RATES))
    world.calls.clear()
    r = client.get("/api/prices/a1/relative", params={"vs": "sector", "start": "2026-01-05"}).json()
    assert world.calls == ["A1"]
    assert r["label"] == "vs Alpha" and len(r["points"]) == 59


def test_incremental_run_loads_a_short_window_and_new_sector_backfills(world, monkeypatch):
    starts: dict[str, str | None] = {}
    inner = frames.load_frame

    def spy(sym, start=None):
        starts[sym] = start
        return inner(sym, start)

    monkeypatch.setattr(frames, "load_frame", spy)
    sector_lines.update(list(RATES))
    assert starts["A1"] == sector_lines.START
    with db.tx() as c:
        c.execute("DELETE FROM sector_lines WHERE sector='Beta'")
    starts.clear()
    assert sector_lines.update(list(RATES)) == 59  # Beta back-filled, the others had nothing new
    assert starts["B1"] == sector_lines.START and starts["A1"] > "2026-01-05"


def test_route_before_migration_gives_reason(world, client):
    with db.tx() as c:
        c.execute("DROP TABLE sector_lines")
    r = client.get("/api/prices/a1/relative", params={"vs": "sector", "start": "2026-01-05"})
    assert r.status_code == 200 and r.json()["reason"] == sector_lines.NO_HISTORY
