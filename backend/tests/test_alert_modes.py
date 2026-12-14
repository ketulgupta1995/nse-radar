"""Alert modes, per-stock discovery alerts, watchlist events and the 14-day comparison (SPEC §19.3)."""

import json

import pytest
from strategy_util import add_strategy
from test_alerts import NOW, add_position, read, world  # noqa: F401

from app import db
from app.alerts import compare, modes
from app.alerts.scanners import announcements, discover, positions, results_due, watchlist_events
from app.jobs.defs import alerts_scan

C = modes.Candidate


def cand(sym, n=1, bt=False, wf=False, top=False, sector=0.0, win=0.0):
    return C(sym, tuple(f"S{i}" for i in range(n)), bt, wf, top, sector, win)


CANDS = [
    cand("A", n=1, bt=True),
    cand("B", n=2),
    cand("C", n=1, top=True, sector=1.0),
    cand("D", n=1, wf=True, win=0.6),
    cand("E", n=3, wf=True, sector=0.5),
    *[cand(f"F{i}", n=1, wf=True, win=0.1 * i) for i in range(1, 6)],
]


def test_each_mode_selects():
    assert modes.select("backtest", CANDS) == ["A"]
    assert modes.select("agreement", CANDS) == ["E", "B", "C"]  # 2+ strategies, or 1 in a top-third sector
    assert modes.select("top5", CANDS)[:2] == ["E", "B"] and len(modes.select("top5", CANDS)) == 5
    assert set(modes.select("walkforward", CANDS)) == {"D", "E", *[f"F{i}" for i in range(1, 6)]}
    assert modes.select("watchlist", CANDS) == []
    combined = modes.select("combined", CANDS)  # D's gate, then at most 5 by score
    assert combined == ["E", "D", "F5", "F4", "F3"]
    with pytest.raises(ValueError):
        modes.select("nope", CANDS)


def test_pinned_strategies_pass_both_gates():
    row = {"id": 1, "name": "P", "pinned": 1}
    c = modes.build("X", [row], {}, None)
    assert c.backtest_ok and c.walkforward_ok
    bad = {"1": {"bt12": {"excess": -1}, "wf": {"passes": False}}}
    plain = modes.build("X", [{**row, "pinned": 0}], bad, None)
    assert not plain.backtest_ok and not plain.walkforward_ok
    rec = {"1": {"bt12": {"excess": 2}, "wf": {"passes": True}, "live": {"n": 5, "win_rate": 60}}}
    good = modes.build("X", [{**row, "pinned": 0}], rec, None)
    assert good.backtest_ok and good.walkforward_ok and good.win_rate == 0.6


def summary(sym, name="Retail", rank=1, of=9, entry=100.0, close=102.0):
    data = {"last_close": close, "sector": {"name": name, "rank": rank, "of": of},
            "strategies": [{"plan": {"entry": entry}}]}  # fmt: skip
    with db.tx() as c:
        c.execute(
            "INSERT OR REPLACE INTO symbol_summary VALUES (?,?,?)", (sym, "2026-11-06", json.dumps(data))
        )


def result(c, sid, sym, first_seen="2026-11-06"):
    c.execute("INSERT INTO strategy_results VALUES (?,?,?,?,?)", (sid, sym, "2026-11-06", "{}", first_seen))


def follow(c, *symbols):
    """Put stocks on the watchlist: discovery alerts are only for watchlisted or held stocks (§22.6)."""
    for sym in symbols:
        c.execute(
            "INSERT OR IGNORE INTO watchlist(symbol, added_at) VALUES (?, '2026-10-01T09:00')", (sym,)
        )


def set_mode(mode):
    with db.tx() as c:
        db.set_setting("alert_mode", mode, c)


def test_discover_one_alert_per_symbol_for_listed_stocks_only(world):  # noqa: F811
    with db.tx() as c:
        s1 = add_strategy(c, "Quality riders")
        s2 = add_strategy(c, "Breakout")
        for sid in (s1, s2):
            result(c, sid, "AAA")
            result(c, sid, "EEE", first_seen="2026-11-02")  # both ran before: their new matches are news
        result(c, s1, "BBB")
        result(c, s1, "CCC")
        c.execute("UPDATE strategies SET pinned=1")
        follow(c, "AAA", "BBB", "EEE")  # CCC is on nobody's list
    summary("AAA")
    set_mode("backtest")
    drafts = {d.symbol: d for d in read(discover.scan)}
    assert set(drafts) == {"AAA", "BBB"}  # CCC is neither watchlisted nor held
    a = drafts["AAA"]
    assert a.kind == "discover" and a.dedupe_key == "discover:AAA:2026-11-06" and a.link == "/?peek=AAA"
    assert a.message == "AAA: 2 strategies (Quality riders, Breakout) · Retail leading · 2% from entry"
    assert drafts["BBB"].message == "BBB: 1 strategy (Quality riders)"
    set_mode("watchlist")
    assert read(discover.scan) == []  # mode E sends no discovery alerts


def test_discover_alerts_for_starred_and_held_stocks_real_and_paper(world):  # noqa: F811
    with db.tx() as c:
        sid = add_strategy(c, "Mine")
        for sym in ("STAR", "REAL", "PAPR", "NONE", "SOLD"):
            result(c, sid, sym)
        result(c, sid, "OLD", first_seen="2026-11-02")
        c.execute("UPDATE strategies SET pinned=1")
        follow(c, "STAR")
        c.execute("UPDATE watchlist SET starred=1")
        add_position(c, "REAL")
        add_position(c, "PAPR")
        c.execute("UPDATE positions SET paper=1 WHERE symbol='PAPR'")
        add_position(c, "SOLD")
        c.execute("UPDATE positions SET status='closed' WHERE symbol='SOLD'")
    set_mode("walkforward")
    assert [d.symbol for d in read(discover.scan)] == ["PAPR", "REAL", "STAR"]


def test_discover_no_echo_for_a_stock_listed_after_it_was_flagged(world):  # noqa: F811
    """Starring an idea from the evening plan, or paper-buying it, must not send an alert about it."""
    with db.tx() as c:
        sid = add_strategy(c, "Mine")
        result(c, sid, "OLD", first_seen="2026-11-02")
        for sym in ("EARLY", "STAR", "PAPR"):
            result(c, sid, sym)  # flagged in the run of 2026-11-06
        c.execute("UPDATE strategies SET pinned=1")
        follow(c, "EARLY")  # listed 2026-10-01, before the flag
        c.execute(
            "INSERT INTO watchlist(symbol, added_at, starred) VALUES ('STAR', '2026-11-06T20:10:00+05:30', 1)"
        )
        add_position(c, "PAPR", created_at="2026-11-06T20:12:00+05:30")
        c.execute("UPDATE positions SET paper=1 WHERE symbol='PAPR'")
    set_mode("walkforward")
    assert [d.symbol for d in read(discover.scan)] == ["EARLY"]


def test_discover_ignores_switched_off_strategies(world):  # noqa: F811
    """§22: switched-off strategies keep running (to keep their live record) but never raise alerts."""
    with db.tx() as c:
        on = add_strategy(c, "On")
        off = add_strategy(c, "Off", enabled=0)
        for sid in (on, off):
            result(c, sid, "OLD", first_seen="2026-11-02")  # both ran before: new matches are news
        result(c, on, "AAA")
        result(c, off, "BBB")
        c.execute("UPDATE strategies SET pinned=1")
        follow(c, "AAA", "BBB")
    set_mode("walkforward")
    drafts = {d.symbol: d for d in read(discover.scan)}
    assert set(drafts) == {"AAA"}
    assert drafts["AAA"].message.startswith("AAA: 1 strategy (On)")


def test_discover_only_new_today_and_dedupe_across_scans(world):  # noqa: F811
    with db.tx() as c:
        sid = add_strategy(c, "Mine")
        result(c, sid, "AAA")
        result(c, sid, "BBB", first_seen="2026-11-02")  # old news
        c.execute("UPDATE strategies SET pinned=1")
        follow(c, "AAA", "BBB")
    set_mode("walkforward")
    assert [d.symbol for d in read(discover.scan)] == ["AAA"]
    job_ctx = type("Ctx", (), {"set_total": lambda s, n: None, "check_stop": lambda s: None,
                               "log": lambda s, *a: None, "item": lambda s, *a: None})()  # fmt: skip
    alerts_scan.run(job_ctx)
    alerts_scan.run(job_ctx)
    with db.tx() as c:
        rows = c.execute("SELECT dedupe_key FROM alerts WHERE kind='discover'").fetchall()
    assert [r[0] for r in rows] == ["discover:AAA:2026-11-06"]


def test_discover_skips_a_strategys_first_run(world):  # noqa: F811
    with db.tx() as c:
        sid = add_strategy(c, "Brand new")  # first run: every match is "new", none is news
        result(c, sid, "AAA")
        c.execute("UPDATE strategies SET pinned=1")
        follow(c, "AAA")
    set_mode("walkforward")
    assert read(discover.scan) == []
    with db.tx() as c:  # once it has a live signal before the bar day, its new matches alert
        c.execute(
            "INSERT INTO signals(source, strategy_id, symbol, as_of, reasons, planned_entry, atr14, "
            "planned_stop, planned_target, exit_config, score_weights, app_version, bars_as_of, created_at) "
            "VALUES ('strategy',?,'ZZZ','2026-11-05','[]',100,2,96,108,'{}','{}','x','2026-11-05','t')",
            (sid,),
        )
    assert [d.symbol for d in read(discover.scan)] == ["AAA"]


def test_discover_catch_up_run_after_the_bar_day_alerts_once(world):  # noqa: F811
    with db.tx() as c:
        sid = add_strategy(c, "Mine")
        result(c, sid, "BBB", first_seen="2026-11-02")
        result(c, sid, "AAA", first_seen="2026-11-07")  # found by a Saturday run on Friday's bar
        c.execute("UPDATE strategies SET pinned=1")
        follow(c, "AAA", "BBB")
    set_mode("walkforward")
    job_ctx = type("Ctx", (), {"set_total": lambda s, n: None, "check_stop": lambda s: None,
                               "log": lambda s, *a: None, "item": lambda s, *a: None})()  # fmt: skip
    alerts_scan.run(job_ctx)
    with db.tx() as c:  # the next run, on a newer bar, still flags it: no second alert
        c.execute("UPDATE strategy_results SET as_of='2026-11-09'")
    alerts_scan.run(job_ctx)
    with db.tx() as c:
        rows = c.execute("SELECT dedupe_key FROM alerts WHERE kind='discover'").fetchall()
    assert [r[0] for r in rows] == ["discover:AAA:2026-11-06"]


def test_top5_cap_counts_alerts_already_sent_that_day(world):  # noqa: F811
    with db.tx() as c:
        sid = add_strategy(c, "Mine")
        result(c, sid, "OLD", first_seen="2026-11-02")
        follow(c, "AAA", "BBB", "CCC")
        for i in range(4):
            db.insert_alert("discover", "x", dedupe_key=f"discover:P{i}:2026-11-06", symbol=f"P{i}", conn=c)
        for sym in ("AAA", "BBB", "CCC"):
            result(c, sid, sym)
    set_mode("top5")
    assert [d.symbol for d in read(discover.scan)] == ["AAA"]  # 4 sent earlier + 1 = 5


def test_watchlist_events_fire_in_watchlist_mode(world):  # noqa: F811
    set_mode("watchlist")
    with db.tx() as c:
        add_position(c, "BBB", stop=98.5, time_stop_date="2026-11-01")  # close 100 is 1.5% above stop
        c.execute("INSERT INTO watchlist(symbol, added_at) VALUES ('DDD','2026-10-01T09:00:00+05:30')")
        c.execute(
            "INSERT INTO events(source, symbol, date, purpose, fetched_at) "
            "VALUES ('x','DDD','2026-11-11','Financial Results','2026-11-06T09:00:00+05:30')"
        )
    assert [d.kind for d in read(positions.stop_near)] == ["stop_near"]
    assert [d.kind for d in read(positions.time_stop)] == ["time_stop"]
    assert [d.symbol for d in read(results_due.scan)] == ["DDD"]
    assert read(announcements.scan) == [] and read(discover.scan) == []


def test_buy_level_fires_for_a_reached_plan(world):  # noqa: F811
    assert read(watchlist_events.scan) == []  # nothing planned: quiet
    with db.tx() as c:
        sid = add_strategy(c, "Dip", style="dip")
        c.execute("INSERT INTO watchlist(symbol, added_at, strategy_id, plan_entry, plan_stop) "
                  "VALUES ('DDD','2026-10-01T09:00:00+05:30',?,99.5,90)", (sid,))  # close 100: within 1%
        c.execute("INSERT INTO watchlist(symbol, added_at, strategy_id, plan_entry, plan_stop) "
                  "VALUES ('EEE','2026-10-01T09:00:00+05:30',?,80,70)", (sid,))  # a dip buy far below
    assert [(d.kind, d.symbol) for d in read(watchlist_events.scan)] == [("buy_level", "DDD")]
    assert watchlist_events.reached(95, 100, 96, "breakout") is False  # at/under the stop
    assert watchlist_events.reached(101, 100, 96, "breakout")
    assert not watchlist_events.reached(97, 100, 96, "trend")


def test_comparison_from_fixture_signals(world):  # noqa: F811
    with db.tx() as c:
        s1 = add_strategy(c, "One")
        s2 = add_strategy(c, "Two")
        db.set_setting("strategy_records", {"at": "x", "records": {
            str(s1): {"bt12": {"excess": 5}, "wf": {"passes": True}},
            str(s2): {"bt12": {"excess": -5}, "wf": {"passes": False}}}}, c)  # fmt: skip

        def sig(sid, sym, day, status, ret, reason=None):
            cur = c.execute(
                "INSERT INTO signals(source, strategy_id, symbol, as_of, reasons, planned_entry, atr14, "
                "planned_stop, planned_target, exit_config, score_weights, app_version, bars_as_of, "
                "created_at) VALUES ('strategy',?,?,?,'[]',100,2,96,108,'{}','{}','x',?,'t')",
                (sid, sym, day, day),
            )
            c.execute("INSERT INTO signal_outcomes(signal_id, status, return_pct, exit_reason, updated_at) "
                      "VALUES (?,?,?,?,'t')", (cur.lastrowid, status, ret, reason))  # fmt: skip

        sig(s1, "AAA", "2026-11-04", "closed", 8.0, "target")
        sig(s2, "AAA", "2026-11-04", "closed", 4.0, "target")
        sig(s2, "BBB", "2026-11-05", "closed", -4.0, "stop")
        sig(s1, "CCC", "2026-11-05", "open", 2.0)
        sig(s1, "UNL", "2026-11-05", "closed", 30.0, "target")  # not watchlisted or held: not counted
        sig(s1, "DDD", "2026-09-01", "closed", 50.0, "target")  # outside the 14 days
        follow(c, "AAA", "BBB", "CCC", "DDD")
    out = compare.compute(db.connect())
    assert out["days"] == 14 and set(out["modes"]) == set(modes.MODES)
    m = out["modes"]
    assert m["watchlist"] == {"alerts": 0, "stocks": 0, "avg_return_pct": None, "hit_target_pct": None}
    assert m["backtest"] == {"alerts": 2, "stocks": 2, "avg_return_pct": 4.0, "hit_target_pct": 50.0}
    assert m["walkforward"] == m["combined"] == m["backtest"]
    assert m["agreement"] == {"alerts": 1, "stocks": 1, "avg_return_pct": 6.0, "hit_target_pct": 100.0}
    assert m["top5"] == {"alerts": 3, "stocks": 3, "avg_return_pct": 1.33, "hit_target_pct": 33.3}


def test_alerts_scan_stores_comparison_and_route_reads_it(world, client):  # noqa: F811
    job_ctx = type("Ctx", (), {"set_total": lambda s, n: None, "check_stop": lambda s: None,
                               "log": lambda s, *a: None, "item": lambda s, *a: None})()  # fmt: skip
    assert client.get("/api/alerts/modes").json() == {"mode": "combined", "compare": None}
    alerts_scan.run(job_ctx)
    body = client.get("/api/alerts/modes").json()
    assert set(body["compare"]["modes"]) == set(modes.MODES)
    assert client.put("/api/settings", json={"alert_mode": "top5"}).json()["alert_mode"] == "top5"
    assert client.put("/api/settings", json={"alert_mode": "loud"}).status_code == 400
    assert client.get("/api/alerts/modes").json()["mode"] == "top5"


def test_migration_030_marks_unseen_discovery_alerts_seen_and_nothing_else():
    import sqlite3

    sql = (db.MIGRATIONS_DIR / "030_quiet_screen_new.sql").read_text()
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        "CREATE TABLE alerts (id INTEGER PRIMARY KEY, kind TEXT, dedupe_key TEXT, seen_at TEXT)"
    )
    rows = [("discover", "a", None), ("screen_new", "b", None), ("stop_hit", "c", None),
            ("discover", "d", "2026-11-01T09:00:00+05:30")]  # fmt: skip
    conn.executemany("INSERT INTO alerts(kind, dedupe_key, seen_at) VALUES (?,?,?)", rows)
    for _ in range(2):  # idempotent
        conn.executescript(sql)
    got = {r[0]: r[1] for r in conn.execute("SELECT dedupe_key, seen_at FROM alerts")}
    assert got["a"] and got["b"] and got["a"].endswith("+05:30")
    assert got["c"] is None  # another kind stays unseen
    assert got["d"] == "2026-11-01T09:00:00+05:30"  # already seen: untouched


def test_home_alert_count_drops_after_the_migration(world, client):  # noqa: F811
    with db.tx() as c:
        db.insert_alert("discover", "x", dedupe_key="discover:AAA:2026-11-06", symbol="AAA", conn=c)
        db.insert_alert("stop_hit", "y", dedupe_key="stop_hit:1", symbol="BBB", conn=c)
    assert client.get("/api/alerts/count").json() == {"unseen": 2}
    with db.tx() as c:
        c.execute((db.MIGRATIONS_DIR / "030_quiet_screen_new.sql").read_text())
    assert client.get("/api/alerts/count").json() == {"unseen": 1}
