# ruff: noqa: E501, F811
"""A split, bonus or demerger after the buy: stops, targets and profit are compared in the buy day's prices."""

from datetime import datetime

from test_dashboard import world  # noqa: F401  (fixture)
from test_next_step import at, setup, step, strategy_ids
from test_paper_close import BUY, add_bars, buy
from test_positions import seed

from app import db
from app.alerts.scanners import positions as scan
from app.analytics import adjust, frames, position_scales
from app.config import TZ
from app.jobs.defs import evening_build
from app.jobs.defs import position_scales as scales_job

NOW = datetime(2026, 11, 9, 19, 0, tzinfo=TZ)
SPLIT = lambda sym, conn: [("2026-10-30", 0.5)]  # noqa: E731  a 1:2 split after the buy (28 Oct)


def kinds(fn) -> list[str]:
    conn = db.connect()
    try:
        return [d.kind for d in fn(conn, NOW)]
    finally:
        conn.close()


# ---- alert scanners -----------------------------------------------------------------------------


def test_a_split_after_the_buy_raises_no_false_alert(client, monkeypatch):
    seed()
    buy(False, stop=95, target=110)
    monkeypatch.setattr(adjust, "adjustment_factors", SPLIT)
    add_bars([(49.5, 50, 48.5, 49.5), (49.5, 50, 48.5, 49.5)])  # 99 in the buy day's prices
    assert kinds(scan.stop_hit) == [] and kinds(scan.stop_near) == [] and kinds(scan.target_hit) == []


def test_a_real_stop_or_target_still_fires_in_buy_day_prices(client, monkeypatch):
    seed()
    buy(False, stop=95, target=110)
    monkeypatch.setattr(adjust, "adjustment_factors", SPLIT)
    add_bars([(49.5, 50, 48.5, 48.4)])  # 96.8 in the buy day's prices: within 2% of the stop
    assert kinds(scan.stop_near) == ["stop_near"] and kinds(scan.stop_hit) == []
    add_bars([(49.5, 50, 48.5, 48.4), (48, 48, 46, 46.5)])  # low 46 = 92 <= 95
    assert kinds(scan.stop_hit) == ["stop_hit"]
    add_bars([(49.5, 56, 48.5, 55.5)])  # high 56 = 112 >= 110
    assert kinds(scan.target_hit) == ["target_hit"]


def test_a_position_bought_after_the_split_is_unaffected(client, monkeypatch):
    seed()
    buy(False, stop=95, target=110)
    monkeypatch.setattr(adjust, "adjustment_factors", lambda sym, conn: [("2026-10-20", 0.5)])
    add_bars([(95, 96, 93, 94)])  # a real stop hit, no scaling
    assert kinds(scan.stop_hit) == ["stop_hit"]


# ---- Home's exit step and My trades -------------------------------------------------------------


def set_scales(value) -> int:
    with db.tx() as c:
        pid = c.execute("SELECT id FROM positions WHERE symbol='UP'").fetchone()["id"]
        if value is not None:
            db.set_setting(position_scales.KEY, {str(pid): value}, c)
    frames.invalidate()
    return pid


def test_home_no_false_exit_after_a_split_and_a_true_exit_still_shows(world, client, monkeypatch):
    setup({"AAA": strategy_ids()[:1]})
    at(monkeypatch, "2026-11-09T19:00")
    with db.tx() as c:
        c.execute("UPDATE positions SET stop=300")  # UP closes ~249 in today's prices
    assert step(client)["kind"] == "exit"  # no stored scale: scale 1
    set_scales(0.5)  # 249 / 0.5 = 498 in the buy day's prices: above the stop
    assert step(client)["kind"] != "exit"
    with db.tx() as c:
        c.execute("UPDATE positions SET stop=600")
    got = step(client)
    assert got["kind"] == "exit" and got["body"].startswith("UP closed below its stop ₹600.")


def test_home_target_atr_is_in_buy_prices(world, client, monkeypatch):
    setup({"AAA": strategy_ids()[:1]})
    at(monkeypatch, "2026-11-09T19:00")
    with db.tx() as c:
        c.execute("UPDATE positions SET target=250")  # close ~249.5, ATR ~2: inside 1 ATR when unscaled
    assert step(client)["kind"] == "exit"
    set_scales(0.5)  # 499 in buy prices: past the target
    assert "reached its target" in step(client)["title"]
    set_scales(2.0)  # a reverse case: 124.75 in buy prices, far from 250
    assert step(client)["kind"] != "exit"


def test_my_trades_pnl_after_a_split(world, client):
    pid = set_scales(0.5)
    p = next(x for x in client.get("/api/positions?status=open").json() if x["id"] == pid)
    last = p["last_close"]
    assert p["price_scale"] == 0.5
    assert abs(last - 2 * 249.5) < 1.0  # today's ~249.5 close, in the buy day's prices
    assert p["pnl_inr"] == round((last - 100) * 10, 2)
    assert p["to_stop_pct"] == round((last / 90 - 1) * 100, 2)


def test_missing_row_or_id_means_scale_one(world, client):
    p = client.get("/api/positions?status=open").json()[0]
    assert p["price_scale"] == 1.0 and abs(p["last_close"] - 249.5) < 1.0
    set_scales(None)
    with db.tx() as c:
        db.set_setting(position_scales.KEY, {"9999": 0.5}, c)
    assert client.get("/api/positions?status=open").json()[0]["price_scale"] == 1.0
    assert position_scales.parse({"x": 1, "3": "bad", "4": 0, "5": 0.25}) == {5: 0.25}


# ---- the nightly step ----------------------------------------------------------------------------


def test_job_stores_only_scales_other_than_one(client, monkeypatch):
    seed()
    a, b = buy(False), buy(False, symbol="BBB")
    monkeypatch.setattr(adjust, "adjustment_factors", lambda sym, conn: [("2026-10-30", 0.5)] if sym == "AAA" else [("2026-10-01", 0.5)])
    out = scales_job.run(None)
    assert out == "1 open positions with a split or bonus since the buy"  # a count, no symbols
    assert db.get_setting(position_scales.KEY) == {str(a): 0.5}
    assert b not in position_scales.load()
    assert BUY  # the buy day is 28 Oct: the BBB split (1 Oct) is before it


def test_step_runs_before_paper_close_and_alerts():
    s = evening_build.STEPS
    assert s.index("position_scales") < s.index("paper_close") < s.index("alerts_scan")
