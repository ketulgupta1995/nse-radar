# ruff: noqa: F811
"""N055 (SPEC §22.4 with the ticket's planner notes): the report card per strategy."""

import json

import pytest
from strategy_util import add_strategy
from test_dashboard import world  # noqa: F401  (fixture)
from test_next_step import at, setup, strategy_ids
from test_signals_track import add_signal

from app import db
from app.analytics import frames
from app.backtest import metrics
from app.signals import report_card


def equity(first="2022-12-01", last="2026-11-27", v1=240_000.0, b1=180_000.0):
    return [
        {"t": first, "v": 100_000.0, "bench": 100_000.0},
        {"t": "2024-06-03", "v": 90_000.0, "bench": 95_000.0},
        {"t": last, "v": v1, "bench": b1},
    ]


def add_weekly(c, sid, window="4y", eq=None):
    eq = eq or equity()
    m = metrics.compute_metrics(eq, [], eq[0]["t"], eq[-1]["t"])
    m["trades"], m["win_rate"], m["profit_factor"] = 80, 55.0, 1.4
    c.execute(
        "INSERT INTO backtests(name, config, status, kind, created_at, strategy_id, metrics, equity) "
        "VALUES (?, '{}', 'done', 'explore', 'x', ?, ?, ?)",
        (f"Weekly {window}: x", sid, json.dumps({"all": m}), json.dumps(eq)),
    )
    return m


@pytest.fixture(autouse=True)
def _db():
    db.init_db()
    with db.tx() as c:
        c.execute("DELETE FROM strategies")
        c.execute("DELETE FROM backtests")


def card_of(sid):
    with db.tx() as c:
        return report_card.build(c, [sid])[sid]


def test_growth_matches_the_backtests_own_cagr():
    with db.tx() as c:
        sid = add_strategy(c, "A")
        m = add_weekly(c, sid)
    t = card_of(sid)["test"]
    assert t["kind"] == "weekly" and (t["from"], t["to"]) == ("2022-12-01", "2026-11-27")
    assert (t["start_inr"], t["end_inr"], t["market_end_inr"]) == (100_000, 240_000, 180_000)
    years = (metrics.pd.Timestamp(t["to"]) - metrics.pd.Timestamp(t["from"])).days / 365.25
    assert (t["end_inr"] / t["start_inr"]) ** (1 / years) * 100 - 100 == pytest.approx(m["cagr"], abs=0.01)
    assert (t["trades"], t["win_rate"], t["profit_factor"]) == (80, 55.0, 1.4)
    assert t["max_drawdown"] == m["max_drawdown"] < 0
    assert card_of(sid)["verdict"] is None


def test_not_tested_yet_without_a_weekly_backtest_and_12m_is_the_fallback():
    with db.tx() as c:
        a, b = add_strategy(c, "A"), add_strategy(c, "B")
        add_weekly(c, b, "12m", equity("2025-12-01", "2026-11-27", 120_000, 110_000))
    assert card_of(a)["test"] is None
    assert card_of(b)["test"]["from"] == "2025-12-01"


def test_live_counts_logged_signals_only_and_never_replays():
    with db.tx() as c:
        a = add_strategy(c, "A")
        add_signal(c, a, "replay", "R1", "closed", 5.0, 1.0)  # replays never count as live
        assert report_card.build(c, [a])[a]["live"] == {"since": None, "closed": 0, "up": 0,
                                                        "avg_excess_pct": None, "enough": False}  # fmt: skip
        add_signal(c, a, "strategy", "S1", "closed", 5.0, 1.0)
        add_signal(c, a, "screen", "S2", "closed", -2.0, -1.0)
        add_signal(c, a, "strategy", "S3", "open", 9.0, 2.0)
        c.execute("UPDATE signal_outcomes SET excess_pct = CASE return_pct WHEN 5.0 THEN 4.0 ELSE -1.0 END")
        live = report_card.build(c, [a])[a]["live"]
    assert live == {"since": "2026-11-10", "closed": 2, "up": 1, "avg_excess_pct": 1.5, "enough": False}


def test_enough_from_30_closed():
    with db.tx() as c:
        a = add_strategy(c, "A")
        for i in range(29):
            add_signal(c, a, "strategy", f"S{i}", "closed", 1.0, 1.0)
        assert report_card.build(c, [a])[a]["live"]["enough"] is False
        add_signal(c, a, "strategy", "S30", "closed", 1.0, 1.0)
        assert report_card.build(c, [a])[a]["live"]["enough"] is True


def test_saved_cards_are_read_by_the_list_and_missing_ones_built(client):
    with db.tx() as c:
        a, b = add_strategy(c, "A"), add_strategy(c, "B")
        add_weekly(c, a)
        report_card.save(c, [a])  # b is newer than the stored cards
        add_weekly(c, b, "12m", equity("2025-12-01", "2026-11-27", 120_000, 110_000))
        add_weekly(c, a, "4y", equity(v1=300_000.0))  # a newer backtest, not stored yet
    got = {r["id"]: r["card"] for r in client.get("/api/strategies").json()}
    assert got[a]["test"]["end_inr"] == 240_000  # the stored card, not rebuilt per request
    assert got[b]["test"]["end_inr"] == 120_000
    assert client.get(f"/api/strategies/{a}").json()["card"]["test"]["end_inr"] == 300_000  # fresh


def test_strategy_routes_carry_the_card(client):
    with db.tx() as c:
        sid = add_strategy(c, "A")
        add_weekly(c, sid)
    one = client.get(f"/api/strategies/{sid}").json()
    assert one["card"]["test"]["end_inr"] == 240_000
    assert {r["id"]: r for r in client.get("/api/strategies").json()}[sid]["card"] == one["card"]
    assert client.get("/api/strategies/9999").status_code == 404


def test_home_plan_card_and_next_step_carry_the_card(world, client, monkeypatch):
    sid = strategy_ids()[0]
    setup({"AAA": [sid]}, hold=False)
    card = {
        "verdict": None,
        "test": None,
        "live": {"since": "2026-11-03", "closed": 0, "up": 0, "avg_excess_pct": None, "enough": False},
    }
    with db.tx() as c:
        row = json.loads(c.execute("SELECT data FROM symbol_summary WHERE symbol='AAA'").fetchone()["data"])
        row["strategies"][0]["card"] = card
        c.execute("UPDATE symbol_summary SET data=? WHERE symbol='AAA'", (json.dumps(row),))
    frames.invalidate()
    at(monkeypatch, "2026-11-09T19:00")
    home = client.get("/api/home").json()
    assert home["next_step"]["kind"] == "place_order" and home["next_step"]["card"] == card
    assert home["plan_cards"][0]["card"] == card
    with db.tx() as c:  # switched off: the strategy is not shown at all
        c.execute("UPDATE strategies SET enabled=0")
    assert client.get("/api/home").json()["plan_cards"] == []
