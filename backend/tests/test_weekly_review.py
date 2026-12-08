"""Weekly review (N050, SPEC §20.2): verdicts, what alerts led to, the job's setting and alert, the API."""

from datetime import date

import pytest
from strategy_util import add_strategy

from app import db, timeutil
from app.jobs.defs import weekly_review
from app.signals import review

TODAY = date(2026, 12, 13)  # a Sunday


def test_verdict_rules():
    assert review.verdict(True, {"n": 50, "win_rate": 10, "avg_r": -1}, None)[0] == "keep"  # pinned
    assert review.verdict(False, {"n": 19, "win_rate": 10, "avg_r": -1}, None)[0] == "early"
    assert review.verdict(False, None, None) == ("early", "Only 0 closed ideas so far; judged after 20.")
    assert review.verdict(False, {"n": 30, "win_rate": 35, "avg_r": 0.2}, None)[0] == "turn_off"
    assert review.verdict(False, {"n": 30, "win_rate": 55, "avg_r": -0.1}, None)[0] == "turn_off"
    v, why = review.verdict(False, {"n": 30, "win_rate": 45, "avg_r": 0.3}, 65)
    assert v == "turn_off" and "65% in its 12-month backtest" in why
    assert review.verdict(False, {"n": 30, "win_rate": 55, "avg_r": 0.3}, 65)[0] == "keep"


def signal(c, sid, symbol, as_of, status=None, reason=None, ret=None, exit_date=None, source="strategy"):
    cur = c.execute(
        "INSERT INTO signals(source, strategy_id, symbol, as_of, reasons, planned_entry, atr14, "
        "planned_stop, planned_target, exit_config, score_weights, app_version, bars_as_of, created_at) "
        "VALUES (?,?,?,?,'[]',100,2,96,108,'{}','{}','x',?,'t')",
        (source, sid, symbol, as_of, as_of),
    )
    if status:
        c.execute(
            "INSERT INTO signal_outcomes(signal_id, status, exit_reason, return_pct, exit_date, updated_at) "
            "VALUES (?,?,?,?,?,'t')",
            (cur.lastrowid, status, reason, ret, exit_date),
        )


def alert(c, sym, as_of, created):
    db.insert_alert("discover", f"{sym}: new", dedupe_key=f"discover:{sym}:{as_of}", symbol=sym, conn=c)
    c.execute("UPDATE alerts SET created_at=? WHERE dedupe_key=?", (created, f"discover:{sym}:{as_of}"))


@pytest.fixture
def world(client, monkeypatch):
    monkeypatch.setattr(timeutil, "today", lambda: TODAY)
    with db.tx() as c:
        c.execute("DELETE FROM strategies")
        good = add_strategy(c, "Good")
        bad = add_strategy(c, "Bad")
        new = add_strategy(c, "New")
        add_strategy(c, "Off", enabled=0)
        db.set_setting("strategy_records", {"records": {
            str(good): {"live": {"n": 40, "win_rate": 60.0, "avg_r": 0.5}, "bt12": {"win_rate": 62.0}},
            str(bad): {"live": {"n": 25, "win_rate": 30.0, "avg_r": -0.2}, "bt12": None},
            str(new): {"live": {"n": 3, "win_rate": 66.0, "avg_r": 1.0}},
        }}, c)  # fmt: skip
        signal(c, good, "AAA", "2026-12-08", "closed", "target", 8.0, "2026-12-11")
        signal(c, bad, "AAA", "2026-12-08", "closed", "stop", -4.0, "2026-12-09")  # AAA follows Good (better)
        signal(c, bad, "BBB", "2026-12-01", "closed", "stop", -5.0, "2026-12-03")
        signal(c, good, "CCC", "2026-12-10", "open", None, 1.0)
        signal(c, bad, "DDD", "2026-11-01", "closed", "target", 9.0, "2026-11-05")
        alert(c, "AAA", "2026-12-08", "2026-12-08T19:00:00")
        alert(c, "BBB", "2026-12-01", "2026-12-01T19:00:00")
        alert(c, "CCC", "2026-12-10", "2026-12-10T19:00:00")
        alert(c, "DDD", "2026-11-01", "2026-11-01T19:00:00")  # older than 28 days: left out
        c.execute(
            "INSERT INTO positions(symbol, qty, entry_date, entry_price, status, exit_date, exit_price, "
            "created_at) VALUES ('EEE', 5, '2026-12-01', 100, 'closed', '2026-12-09', 110, 't')"
        )
        c.execute(
            "INSERT INTO positions(symbol, qty, entry_date, entry_price, status, created_at, paper) "
            "VALUES ('FFF', 5, '2026-12-08', 100, 'open', 't', 1)"
        )  # paper: counted apart
    return {"good": good, "bad": bad, "new": new}


def test_build(world):
    with db.tx() as c:
        r = review.build(c, TODAY, "now")
    assert (r["from"], r["to"]) == ("2026-12-07", "2026-12-13")
    assert [(s["name"], s["verdict"]) for s in r["strategies"]] == [("Bad", "turn_off"), ("New", "early"),
                                                                   ("Good", "keep")]  # fmt: skip
    good = r["strategies"][2]
    assert good["week"] == {"signals": 2, "closed": 1, "wins": 1, "avg_return_pct": 8.0}
    assert good["bt12_win_rate"] == 62.0 and good["live"]["n"] == 40
    a = r["alerts"]
    assert (a["sent"], a["this_week"], a["closed"], a["target"], a["stop"], a["open"]) == (3, 2, 2, 1, 1, 1)
    assert a["avg_return_pct"] == 1.5
    assert r["trades"] == {"bought": 0, "sold": 1, "wins": 1}
    assert r["paper_trades"] == {"bought": 1, "sold": 0, "wins": 0}
    assert r["skipped"]["skipped"] == 0
    want = "Weekly review: 1 strategy to turn off · last 4 weeks' alerts: 1 hit target, 1 hit stop"
    assert review.message(r) == want


def test_job_stores_the_review_and_alerts_once(world, client):
    assert weekly_review.run(None) == "review of 3 strategies, 1 to turn off"  # type: ignore[arg-type]
    weekly_review.run(None)  # type: ignore[arg-type]
    with db.tx() as c:
        alerts = c.execute("SELECT message, link FROM alerts WHERE kind='weekly_review'").fetchall()
    assert len(alerts) == 1 and alerts[0]["link"] == "/review" and "turn off" in alerts[0]["message"]
    client.patch(f"/api/strategies/{world['bad']}", json={"enabled": False})
    body = client.get("/api/review").json()
    assert body["to"] == "2026-12-13"
    assert {s["name"]: s["enabled"] for s in body["strategies"]} == {"Bad": False, "New": True, "Good": True}


def test_no_review_yet(client):
    assert client.get("/api/review").json() is None
