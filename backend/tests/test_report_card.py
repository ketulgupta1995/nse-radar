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


def add_weekly(c, sid, window="4y", eq=None, *, config=None, split="all"):
    """`split="is"` stores metrics the way the weekly job does: the whole window in `is`, `all` null."""
    eq = eq or equity()
    m = metrics.compute_metrics(eq, [], eq[0]["t"], eq[-1]["t"])
    m["trades"], m["win_rate"], m["profit_factor"] = 80, 55.0, 1.4
    stored = {"all": m} if split == "all" else {"is": m, "all": None, "oos": None}
    c.execute(
        "INSERT INTO backtests(name, config, status, kind, created_at, strategy_id, metrics, equity) "
        "VALUES (?, ?, 'done', 'explore', 'x', ?, ?, ?)",
        (f"Weekly {window}: x", json.dumps(config or {}), sid, json.dumps(stored), json.dumps(eq)),
    )
    return m


def add_logged(c, sid, symbol, as_of, rule, status="closed", ret=1.0, excess=1.0, source="strategy"):
    """A logged signal under `rule` (its `rule_hash`, as signals/log.py writes it) with an outcome."""
    cur = c.execute(
        "INSERT INTO signals(source, strategy_id, symbol, as_of, reasons, planned_entry, atr14, "
        "planned_stop, planned_target, exit_config, rule_hash, score_weights, app_version, bars_as_of, "
        "created_at) VALUES (?,?,?,?,'[]',100,2,96,108,'{}',?,'{}','x',?,'t')",
        (source, sid, symbol, as_of, report_card.rule_hash(rule), as_of),
    )
    c.execute(
        "INSERT INTO signal_outcomes(signal_id, status, return_pct, excess_pct, updated_at) "
        "VALUES (?,?,?,?,'t')",
        (cur.lastrowid, status, ret, excess),
    )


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
                                                        "avg_excess_pct": None, "enough": False,
                                                        "new_rules": False}  # fmt: skip
        add_signal(c, a, "strategy", "S1", "closed", 5.0, 1.0)
        add_signal(c, a, "screen", "S2", "closed", -2.0, -1.0)
        add_signal(c, a, "strategy", "S3", "open", 9.0, 2.0)
        c.execute("UPDATE signal_outcomes SET excess_pct = CASE return_pct WHEN 5.0 THEN 4.0 ELSE -1.0 END")
        live = report_card.build(c, [a])[a]["live"]
    assert live == {"since": "2026-11-10", "closed": 2, "up": 1, "avg_excess_pct": 1.5, "enough": False,
                    "new_rules": False}  # fmt: skip


def test_enough_from_30_closed():
    with db.tx() as c:
        a = add_strategy(c, "A")
        for i in range(29):
            add_signal(c, a, "strategy", f"S{i}", "closed", 1.0, 1.0)
        assert report_card.build(c, [a])[a]["live"]["enough"] is False
        add_signal(c, a, "strategy", "S30", "closed", 1.0, 1.0)
        assert report_card.build(c, [a])[a]["live"]["enough"] is True


def all_ids(c):
    return [r["id"] for r in c.execute("SELECT id FROM strategies")]


def test_saved_cards_are_read_by_the_list_and_missing_ones_built(client):
    with db.tx() as c:
        a, b = add_strategy(c, "A"), add_strategy(c, "B")
        add_weekly(c, a)
        report_card.save(c, [i for i in all_ids(c) if i != b])  # b is newer than the stored cards
        add_weekly(c, b, "12m", equity("2025-12-01", "2026-11-27", 120_000, 110_000))
        add_weekly(c, a, "4y", equity(v1=300_000.0))  # a newer backtest, not stored yet
    got = {r["id"]: r["card"] for r in client.get("/api/strategies").json()}
    assert got[a]["test"]["end_inr"] == 240_000  # the stored card, not rebuilt per request
    assert got[b]["test"]["end_inr"] == 120_000
    assert client.get(f"/api/strategies/{a}").json()["card"]["test"]["end_inr"] == 300_000  # fresh


def test_the_list_never_builds_every_card_on_a_request(client):
    """Before the first `save_records` no card is stored: the list shows none rather than building all."""
    with db.tx() as c:
        ids = [add_strategy(c, n) for n in "ABCD"]
        add_weekly(c, ids[0])
        c.execute("DELETE FROM settings WHERE key=?", (report_card.CARDS_KEY,))
    got = {r["id"]: r["card"] for r in client.get("/api/strategies").json()}
    assert all(got[i] is None for i in ids)


def test_strategy_routes_carry_the_card(client):
    with db.tx() as c:
        sid = add_strategy(c, "A")
        add_weekly(c, sid)
        report_card.save(c, all_ids(c))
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


OLD = {"all": [{"left": {"ind": "close"}, "op": ">", "right": {"value": 1}}]}
NEW = {"all": [{"left": {"ind": "close"}, "op": ">", "right": {"value": 2}}]}


def test_weekly_job_metrics_shape_still_gives_drawdown_and_trades():
    """The weekly job keeps its whole window in `is` (`all` is null): the card must still read them."""
    with db.tx() as c:
        sid = add_strategy(c, "A")
        m = add_weekly(c, sid, split="is")
    t = card_of(sid)["test"]
    assert t["max_drawdown"] == m["max_drawdown"] < 0
    assert (t["trades"], t["win_rate"], t["profit_factor"]) == (80, 55.0, 1.4)


def test_growth_is_normalised_to_one_lakh_whatever_the_curve_starts_at():
    eq = [{"t": "2022-12-06", "v": 1_000_000.0, "bench": 1_000_000.0, "ew": 1_000_000.0},
          {"t": "2026-12-04", "v": 1_452_440.21, "bench": 1_511_428.58, "ew": 1_819_969.5}]  # fmt: skip
    with db.tx() as c:
        sid = add_strategy(c, "A")
        add_weekly(c, sid, eq=eq, config={"universe": "current"})
    t = card_of(sid)["test"]
    # the market is the same stocks over the same dates (§22.1), not the cap-weighted index
    assert (t["end_inr"], t["market_end_inr"], t["market"]) == (145_244, 181_997, "same_stocks")
    assert t["universe"] == "current"  # today's 500 stocks: the card warns
    assert card_of(sid)["test"]["kind"] == "weekly"


def test_market_falls_back_to_the_index_and_is_null_without_either():
    with db.tx() as c:
        a, b = add_strategy(c, "A"), add_strategy(c, "B")
        add_weekly(c, a)  # bench only
        add_weekly(c, b, eq=[{"t": "2022-12-01", "v": 100.0}, {"t": "2026-11-27", "v": 150.0}])
    assert (card_of(a)["test"]["market_end_inr"], card_of(a)["test"]["market"]) == (180_000, "index")
    t = card_of(b)["test"]
    assert (t["end_inr"], t["market_end_inr"], t["market"]) == (150_000, None, None)


def test_new_rules_restart_the_live_line_and_hide_the_old_backtest():
    with db.tx() as c:
        sid = add_strategy(c, "A", rule=OLD)
        add_weekly(c, sid, config={"entry_rule": OLD, "universe": "liquid500"})
        add_logged(c, sid, "S1", "2026-11-09", OLD, ret=5.0, excess=4.0)
        add_logged(c, sid, "S2", "2026-11-10", OLD, ret=-1.0, excess=-2.0)
        before = report_card.build(c, [sid])[sid]
        assert before["test"]["universe"] == "liquid500"
        assert before["live"] == {"since": "2026-11-09", "closed": 2, "up": 1, "avg_excess_pct": 1.0,
                                  "enough": False, "new_rules": False}  # fmt: skip
        c.execute("UPDATE strategies SET entry_rule=? WHERE id=?", (json.dumps(NEW), sid))
        after = report_card.build(c, [sid])[sid]
        assert after["test"] is None  # the backtest was of the old rule
        assert after["live"] == {"since": None, "closed": 0, "up": 0, "avg_excess_pct": None,
                                 "enough": False, "new_rules": True}  # fmt: skip
        add_logged(c, sid, "S3", "2026-12-01", NEW, ret=2.0, excess=3.0)
        add_logged(c, sid, "S4", "2026-12-02", NEW, status="open", ret=0.0, excess=None)
        add_logged(c, sid, "S5", "2026-12-03", NEW, status="no_data", ret=None, excess=None)
        live = report_card.build(c, [sid])[sid]["live"]
    assert live == {"since": "2026-12-01", "closed": 1, "up": 1, "avg_excess_pct": 3.0, "enough": False,
                    "new_rules": True}  # fmt: skip


def test_live_is_per_strategy_and_skips_shortlist_rows():
    with db.tx() as c:
        a, b = add_strategy(c, "A", rule=OLD), add_strategy(c, "B", rule=OLD)
        add_logged(c, a, "S1", "2026-11-09", OLD, ret=5.0, excess=4.0)
        add_logged(c, b, "S2", "2026-11-12", OLD, ret=-1.0, excess=-2.0)
        add_logged(c, 0, "S3", "2026-11-01", OLD, source="shortlist")
        cards = report_card.build(c, [a, b])
    assert (cards[a]["live"]["since"], cards[a]["live"]["avg_excess_pct"]) == ("2026-11-09", 4.0)
    assert (cards[b]["live"]["since"], cards[b]["live"]["up"]) == ("2026-11-12", 0)
