"""N032: the research note is built from stored data only, and says what it had no data for."""

import json
from datetime import date

import pytest

from app import db, timeutil
from app.analytics import frames, research_note
from app.sources import registry
from app.sources.base import Bar, BaseSource, CapabilitySpec, IndexBar
from app.sources.store import save_bars, save_index

SEC = "Oil Gas & Consumable Fuels"
BASIC = "Refineries & Marketing"
DAYS = [d.date().isoformat() for d in __import__("pandas").bdate_range(end="2026-11-06", periods=300)]


@pytest.fixture
def world(client, monkeypatch):
    monkeypatch.setattr(timeutil, "today", lambda: date(2026, 11, 9))
    caps = (CapabilitySpec("bars", "by_symbol", ()), CapabilitySpec("index", "whole", ()))
    registry.register(
        type(
            "px",
            (BaseSource,),
            {"name": "px", "label": "px", "description": "d", "homepage": "h", "capabilities": caps},
        )()
    )
    with db.tx() as c:
        for s in ("AAA", "BBB", "CCC", "DDD", "EEE", "NONE"):
            c.execute("INSERT INTO symbols(symbol, name, in_universe) VALUES (?,?,1)", (s, f"Name {s}"))
        save_bars(
            "px", [Bar("AAA", d, p := 100 + i * 0.5, p + 1, p - 1, p, 1000.0) for i, d in enumerate(DAYS)], c
        )
        save_index("px", [IndexBar(frames.INDEX_NAME, d, 1000.0 + i * 0.1) for i, d in enumerate(DAYS)], c)
        save_index("px", [IndexBar("BRENT", d, 70.0 + i * 0.1) for i, d in enumerate(DAYS)], c)
        save_index("px", [IndexBar("USDINR", d, 83.0) for d in DAYS], c)
        save_index("px", [IndexBar("INDIA VIX", d, 13.0) for d in DAYS], c)
        for i, s in enumerate(("AAA", "BBB", "CCC", "DDD", "EEE")):
            c.execute(
                "INSERT INTO classification(symbol, macro, sector, industry, basic_industry, pe, sector_pe, "
                "source, "
                "fetched_at) VALUES (?,?,?,?,?,?,12,'t','x')",
                (s, "Energy", SEC, SEC, BASIC, 8 + i * 4),
            )
            c.execute(
                "INSERT INTO fundamentals(symbol, updated_at, data, sources) VALUES (?,'x',?,'{}')",
                (s, json.dumps({"market_cap_cr": 5000 - i * 100, "roe_pct": 15.0, "debt_to_equity": 0.2})),
            )
        ends = [
            "2025-03-31",
            "2025-06-30",
            "2025-09-30",
            "2025-12-31",
            "2026-03-31",
            "2026-06-30",
            "2026-09-30",
        ]
        c.executemany(
            "INSERT INTO quarters(source, symbol, period_end, consolidated, revenue, net_profit) "
            "VALUES ('t','AAA',?,1,?,?)",
            [(e, 100.0 + i * 10, 10.0 + i * 2) for i, e in enumerate(ends)],
        )
    sec = {
        "name": SEC,
        "n": 5,
        "ret": {},
        "vs_market": {"d1": 1.0, "m1": 2.0, "m3": 6.0},
        "rank": {"m3": 2},
        "breadth": 60.0,
        "rank_history": [],
    }
    db.set_setting(
        "sector_snapshot",
        {
            "at": "x",
            "as_of": DAYS[-1],
            "market": {},
            "sectors": [sec, {**sec, "name": "Other"}],
            "themes": [],
            "members": {},
        },
    )
    frames.invalidate()
    yield
    registry._sources.pop("px", None)
    frames.invalidate()


def test_full_note(world, client):
    r = client.get("/api/research-note/aaa").json()
    assert r["business"]["basic_industry"] == BASIC and r["business"]["what"]
    assert len(r["results"]["rows"]) == 7 and r["results"]["profit_growth_pct"] > 20
    assert (
        r["valuation"]["pe"] == 8 and r["valuation"]["sector_pe"] == 12 and r["valuation"]["peer_count"] == 4
    )
    assert [p["symbol"] for p in r["peers"]] == ["BBB", "CCC", "DDD", "EEE"]
    assert r["sector"]["rank"] == 2 and r["sector"]["of"] == 2
    assert r["technical"]["above_200"] is True and r["technical"]["rs63"] is not None
    assert any(e["factor"] == "oil" and e["change_pct"] is not None for e in r["economy"])
    assert any(e["factor"] == "vix" for e in r["economy"])
    assert all(0 <= v <= 10 for v in r["scores"].values() if v is not None)
    assert 0 <= r["total"] <= 100 and r["grade"] in "ABCDE"
    assert "Made a profit in every one of the last 7 quarters." in r["swot"]["Strengths"]
    assert any(s.startswith("The biggest company among its peers") for s in r["swot"]["Strengths"])
    assert r["missing"] == []


def test_no_data_does_not_crash(world, client):
    r = client.get("/api/research-note/NONE").json()
    assert "Fundamentals (ratios and market value)" in r["missing"]
    assert "Quarterly results" in r["missing"] and "NSE classification" in r["missing"]
    assert r["peers"] == [] and r["swot"]["Strengths"] == []
    assert client.get("/api/research-note/ZZZ").status_code == 404


def test_nothing_at_all(client):
    with db.tx() as c:
        c.execute("INSERT INTO symbols(symbol, name, in_universe) VALUES ('EMPTY','E',1)")
    with db.read() as c:
        r = research_note.build("EMPTY", c)
    assert r["total"] is None and r["grade"] is None and len(r["missing"]) >= 6


def test_unknown_industry_falls_back(world):
    with db.tx() as c:
        c.execute("UPDATE classification SET basic_industry='Nonexistent' WHERE symbol='AAA'")
    with db.read() as c:
        r = research_note.build("AAA", c)
    assert r["business"]["explainer_found"] is False
    assert r["business"]["what"].startswith("Energy company")
