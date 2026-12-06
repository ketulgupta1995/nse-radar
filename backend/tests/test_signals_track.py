import json

import pytest
from strategy_util import add_strategy

from app import db, timeutil
from app.signals import track

RUN_DAY = "2026-11-29T08:00:00+05:30"  # latest complete month = 2026-10; look-back window 2026-04..09
METRICS = {"is": {"cagr": 12.5, "excess": 3.0, "win_rate": 55.0, "trades": 40}, "all": None, "oos": None}


@pytest.fixture(autouse=True)
def _db():
    db.init_db()
    with db.tx() as c:
        c.execute("DELETE FROM strategies")


def add_bt(c, sid, window, trades=(), metrics=METRICS, name="x"):
    c.execute(
        "INSERT INTO backtests(name, config, status, kind, created_at, strategy_id, metrics, trades) "
        "VALUES (?,?,'done','explore',?,?,?,?)",
        (f"Weekly {window}: {name}", "{}", RUN_DAY, sid, json.dumps(metrics), json.dumps(list(trades))),
    )


def monthly(pnl, months=("2026-04", "2026-05", "2026-06", "2026-07", "2026-08", "2026-09"), per=2):
    return [{"exit_date": f"{m}-15", "pnl_pct": pnl} for m in months for _ in range(per)]


def add_signal(c, sid, source, symbol, status, ret, r):
    cur = c.execute(
        "INSERT INTO signals(source, strategy_id, symbol, as_of, reasons, planned_entry, atr14, "
        "planned_stop, planned_target, exit_config, score_weights, app_version, bars_as_of, created_at) "
        "VALUES (?,?,?,'2026-11-10','[]',100,2,96,108,'{}','{}','x','2026-11-10','t')",
        (source, sid, symbol),
    )
    c.execute(
        "INSERT INTO signal_outcomes(signal_id, status, return_pct, r_multiple, updated_at) "
        "VALUES (?,?,?,?,'t')",
        (cur.lastrowid, status, ret, r),
    )


def test_live_counts_replayed_rows_separately():
    with db.tx() as c:
        a = add_strategy(c, "A")
        b = add_strategy(c, "B")
        add_signal(c, a, "strategy", "S1", "closed", 5.0, 1.0)
        add_signal(c, a, "screen", "S2", "closed", -2.0, -1.0)  # logged before N036: still live
        add_signal(c, a, "strategy", "S3", "open", 9.0, 2.0)  # open: not counted
        add_signal(c, a, "replay", "S4", "closed", 4.0, 2.0)
        add_signal(c, a, "replay", "S5", "closed", 1.0, 1.0)
        rec = track.track_record(c, [a, b])
    assert rec[a]["live"] == {"n": 2, "wins": 1, "win_rate": 50.0, "avg_r": 0.0, "replayed_n": 2}
    assert rec[b]["live"] == {"n": 0, "wins": 0, "win_rate": None, "avg_r": None, "replayed_n": 0}
    assert rec[a]["bt12"] is None and rec[a]["bt4y"] is None
    assert rec[a]["wf"] == {"passes": False, "months": 0, "as_of": None}


def test_backtest_fields_come_from_the_newest_weekly_rows_and_use_three_queries():
    old = {"is": {"cagr": 1.0, "excess": 0.0, "win_rate": 40.0, "trades": 5}}
    with db.tx() as c:
        a = add_strategy(c, "A")
        add_bt(c, a, "12m", metrics=old)
        add_bt(c, a, "12m")
        add_bt(c, a, "4y", metrics={"all": {"cagr": 20.0, "excess": 8.0, "win_rate": 60.0, "trades": 90}})
        seen: list[str] = []
        c.set_trace_callback(seen.append)
        rec = track.track_record(c, [a])
        c.set_trace_callback(None)
    assert rec[a]["bt12"] == {"cagr": 12.5, "excess": 3.0, "win_rate": 55.0, "trades": 40}
    assert rec[a]["bt4y"] == {"cagr": 20.0, "excess": 8.0, "win_rate": 60.0, "trades": 90}
    assert len([s for s in seen if s.lstrip().upper().startswith("SELECT")]) <= 3


def test_walk_forward_passes_in_the_top_half_using_only_earlier_months():
    with db.tx() as c:
        ids = {n: add_strategy(c, n) for n in "ABCDE"}
        add_bt(c, ids["A"], "4y", monthly(5.0))
        add_bt(c, ids["B"], "4y", monthly(3.0))
        add_bt(c, ids["C"], "4y", monthly(-1.0))
        # D is bad before October and brilliant in October: October (the month judged) must not count
        add_bt(c, ids["D"], "4y", monthly(-4.0) + monthly(90.0, months=("2026-10",)))
        add_bt(c, ids["E"], "4y", monthly(50.0, months=("2026-04",), per=3))  # 3 trades: not ranked
        rec = track.track_record(c, list(ids.values()))
    passes = {n: rec[i]["wf"]["passes"] for n, i in ids.items()}
    assert passes == {"A": True, "B": True, "C": False, "D": False, "E": False}
    assert rec[ids["A"]]["wf"] == {"passes": True, "months": 6, "as_of": "2026-10"}


def test_walk_forward_needs_two_ranked_strategies():
    with db.tx() as c:
        a = add_strategy(c, "A")
        add_bt(c, a, "4y", monthly(5.0))
        assert track.track_record(c, [a])[a]["wf"]["passes"] is False


def test_save_and_load_records(monkeypatch):
    monkeypatch.setattr(timeutil, "now_iso", lambda: "2026-11-29T09:00:00")
    with db.tx() as c:
        a = add_strategy(c, "A")
    assert track.save_records() == 1
    with db.tx() as c:
        assert db.get_setting(track.RECORDS_KEY, c)["at"] == "2026-11-29T09:00:00"
        assert track.load_records(c)[str(a)]["live"]["n"] == 0
