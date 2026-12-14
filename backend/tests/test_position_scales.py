# ruff: noqa: E501, F811
"""A split, bonus or demerger after the buy: positions are shown and compared in TODAY's prices (like the
broker and the chart), profit stays right, and a jump no split explains yet asks for a check, never "sell"."""

from datetime import datetime

from test_dashboard import DAYS, world  # noqa: F401  (fixture)
from test_next_step import at, setup, step, strategy_ids
from test_paper_close import BUY, add_bars, buy, row, unadjusted
from test_positions import exit_answers, seed

from app import db
from app.alerts.scanners import positions as scan
from app.alerts.scanners import trend_exit
from app.analytics import adjust, frames, position_scales
from app.config import TZ
from app.jobs.defs import evening_build
from app.jobs.defs import position_scales as scales_job

NOW = datetime(2026, 11, 9, 19, 0, tzinfo=TZ)
SPLIT = lambda sym, conn: [("2026-10-30", 0.5)]  # noqa: E731  a 1:2 split after the buy (28 Oct)
PRE = (99, 100, 97, 99)  # 29 Oct, before the split goes ex: 49.5 in today's prices


def kinds(fn) -> list[str]:
    return [d.kind for d in drafts(fn)]


def drafts(fn):
    conn = db.connect()
    try:
        return fn(conn, NOW)
    finally:
        conn.close()


def split_world(monkeypatch, factors=SPLIT, **kw) -> int:
    seed()
    unadjusted()
    pid = buy(False, **kw)
    monkeypatch.setattr(adjust, "adjustment_factors", factors)
    return pid


# ---- entry_scale ----------------------------------------------------------------------------------


def test_entry_scale_ex_date_on_the_buy_day_is_already_in_the_new_prices(client, monkeypatch):
    split_world(monkeypatch, lambda sym, conn: [(BUY, 0.5)])
    assert adjust.entry_scale("AAA", BUY, None) == 1.0


def test_entry_scale_leaves_out_demergers_for_a_self_adjusting_source(client, monkeypatch):
    def factors(sym, conn, include_events=True):
        return [("2026-10-30", 0.5)] + ([("2026-11-02", 0.8)] if include_events else [])

    seed()  # its bars source adjusts splits itself, never demergers: the frame carries only the split
    monkeypatch.setattr(adjust, "adjustment_factors", factors)
    assert adjust.entry_scale("AAA", BUY, None) == 0.5
    unadjusted()  # the app adjusts the bars itself, demergers included
    assert adjust.entry_scale("AAA", BUY, None) == 0.4


# ---- alert scanners -----------------------------------------------------------------------------


def test_a_split_after_the_buy_raises_no_false_alert(client, monkeypatch):
    split_world(monkeypatch, stop=95, target=110)
    add_bars([PRE, (49.5, 50, 48.5, 49.5)])
    with db.tx() as c:
        db.set_setting("trail_atr_multiple", 2, c)
    for fn in (scan.stop_hit, scan.stop_near, scan.target_hit, scan.price_jump, trend_exit.trail_hit):
        assert kinds(fn) == [], fn.__name__  # the trailing stop started from the buy price x scale


def test_a_real_stop_or_target_fires_and_reads_in_todays_prices(client, monkeypatch):
    split_world(monkeypatch, stop=95, target=110)  # 47.50 and 55 in today's prices
    add_bars([PRE, (49.5, 50, 48.5, 48.4)])  # within 2% of 47.50
    [d] = drafts(scan.stop_near)
    assert d.message == "AAA closed at ₹48.40, 1.9% above your stop ₹47.50" and kinds(scan.stop_hit) == []
    add_bars([PRE, (49.5, 50, 48.5, 48.4), (48, 48, 46, 46.5)])
    [d] = drafts(scan.stop_hit)
    assert d.message.endswith("low ₹46 (your stop was ₹47.50)")
    add_bars([PRE, (49.5, 56, 48.5, 55.5)])
    [d] = drafts(scan.target_hit)
    assert d.message.startswith("AAA hit your target ₹55 ")


def test_a_position_bought_after_the_split_is_unaffected(client, monkeypatch):
    split_world(monkeypatch, lambda sym, conn: [("2026-10-20", 0.5)], stop=95, target=110)
    add_bars([(95, 96, 93, 94)])  # a real stop hit, no scaling
    assert kinds(scan.stop_hit) == ["stop_hit"] and kinds(scan.price_jump) == []


def test_a_jump_no_split_explains_asks_for_a_check_instead_of_a_stop(client, monkeypatch):
    split_world(monkeypatch, lambda sym, conn: [], stop=95, target=110)  # the split is not loaded yet
    add_bars([(50, 51, 49, 50)])
    with db.tx() as c:
        db.set_setting("trail_atr_multiple", 2, c)
    for fn in (scan.stop_hit, scan.stop_near, trend_exit.trail_hit, trend_exit.trend_break):
        assert kinds(fn) == [], fn.__name__
    [d] = drafts(scan.price_jump)
    assert d.severity == "warn" and "Check the price and your number of shares" in d.message


# ---- Home's exit step and My trades -------------------------------------------------------------


def set_row(scale=None, jump=None, day=None) -> int:
    with db.tx() as c:
        pid = c.execute("SELECT id FROM positions WHERE symbol='UP'").fetchone()["id"]
        db.set_setting(position_scales.KEY, {
            "day": day, "scales": {str(pid): scale} if scale else {}, "jumps": {str(pid): jump} if jump else {},
        }, c)  # fmt: skip
    frames.invalidate()
    return pid


def stop_at(v: float) -> None:
    with db.tx() as c:
        c.execute("UPDATE positions SET stop=?", (v,))


def test_home_no_false_exit_after_a_split_and_a_true_exit_reads_in_todays_prices(world, client, monkeypatch):
    setup({"AAA": strategy_ids()[:1]})
    at(monkeypatch, "2026-11-09T19:00")
    stop_at(300)  # UP closes ~249.5
    assert step(client)["kind"] == "exit"  # no stored scale: scale 1
    set_row(0.5, day=DAYS[-1])  # the stop is 150 in today's prices
    assert step(client)["kind"] != "exit"
    stop_at(600)  # 300 in today's prices, as the broker shows it
    got = step(client)
    assert got["kind"] == "exit" and got["body"].startswith("UP closed below its stop ₹300.")


def test_home_asks_for_a_check_on_an_unexplained_jump_or_stale_scales(world, client, monkeypatch):
    setup({"AAA": strategy_ids()[:1]})
    at(monkeypatch, "2026-11-09T19:00")
    stop_at(300)
    set_row(jump="2026-11-06", day=DAYS[-1])
    got = step(client)
    assert got["title"] == "Check UP at your broker first" and "moved by more than a fifth" in got["body"]
    assert "Check your number of shares at your broker" in got["body"]
    set_row(day="2026-11-05")  # worked out before the newest prices: a split may be missing
    got = step(client)
    assert got["title"] == "Check UP at your broker first" and "has not finished checking" in got["body"]
    set_row(day=DAYS[-1])
    assert step(client)["title"] == "UP closed below its stop ₹300"


def test_home_target_and_its_atr_are_in_todays_prices(world, client, monkeypatch):
    setup({"AAA": strategy_ids()[:1]})
    at(monkeypatch, "2026-11-09T19:00")
    with db.tx() as c:
        c.execute("UPDATE positions SET target=250")  # close ~249.5, ATR ~2: inside 1 ATR when unscaled
    assert step(client)["kind"] == "exit"
    set_row(0.5)  # 125 in today's prices: reached
    assert step(client)["title"] == "UP reached its target ₹125"
    set_row(2.0)  # a reverse case: 500, far away
    assert step(client)["kind"] != "exit"


def test_my_trades_after_a_split_shows_todays_prices_and_the_same_profit(world, client):
    pid = set_row(0.5)
    p = next(x for x in client.get("/api/positions?status=open").json() if x["id"] == pid)
    last = p["last_close"]
    assert abs(last - 249.5) < 1.0  # the real price, as the broker shows it
    assert (p["price_scale"], p["entry_price"], p["bought_price"], p["stop"]) == (0.5, 50, 100, 45)
    assert p["pnl_inr"] == round((last / 0.5 - 100) * 10, 2)  # 10 shares at 100 = 20 at 50
    assert p["pnl_pct"] == round((last / 50 - 1) * 100, 2)
    assert p["to_stop_pct"] == round((last / 45 - 1) * 100, 2)
    assert p["r_multiple"] == round((last - 50) / 5, 2)
    assert "you paid ₹100 a share, which is ₹50 in today's prices" in p["price_note"]
    assert p["price_check"] is None


def test_missing_row_or_id_means_scale_one(world, client):
    p = client.get("/api/positions?status=open").json()[0]
    assert (p["price_scale"], p["entry_price"], p["price_note"]) == (1.0, 100, None)
    with db.tx() as c:
        db.set_setting(position_scales.KEY, {"scales": {"9999": 0.5}}, c)
    assert client.get("/api/positions?status=open").json()[0]["price_scale"] == 1.0
    got = position_scales.parse({"scales": {"x": 1, "3": "bad", "4": 0, "5": 0.25}, "jumps": {"y": "d", "6": 1}})
    assert got == {"day": None, "scales": {5: 0.25}, "jumps": {}}
    assert position_scales.parse("junk") == {"day": None, "scales": {}, "jumps": {}}


def test_paper_summary_open_profit_after_a_split(world, client):
    with db.tx() as c:
        c.execute("UPDATE positions SET paper=1")
    set_row(0.5)
    last = client.get("/api/positions?status=open").json()[0]["last_close"]
    got = client.get("/api/paper/summary").json()["you"]["open_pnl_inr"]
    assert abs(got - (last / 0.5 - 100) * 10) < 0.01


# ---- writes typed in today's prices ---------------------------------------------------------------


def test_edit_and_sell_in_todays_prices_are_stored_in_the_buy_days(client, monkeypatch):
    pid = split_world(monkeypatch, stop=95, target=110)
    add_bars([PRE, (49.5, 50, 48.5, 49.5)])
    scales_job.run(None)
    p = client.get("/api/positions?status=open").json()[0]
    assert (p["entry_price"], p["stop"], p["target"], p["last_close"]) == (50, 47.5, 55, 49.5)
    p = client.put(f"/api/positions/{pid}", json={"stop": 46, "target": 60}).json()
    assert (p["stop"], p["target"]) == (46, 60)
    assert (row(pid)["stop"], row(pid)["target"]) == (92, 120)
    r = client.post(f"/api/positions/{pid}/close", json={"exit_date": "2026-10-30", "answers": exit_answers(price=55)})
    assert r.status_code == 200 and row(pid)["exit_price"] == 110  # 10 shares at 100 -> +10%
    assert client.get("/api/journal/stats").json()["avg_win_pct"] == 10.0


# ---- the stock page -------------------------------------------------------------------------------


def test_stock_page_holding_after_a_split_and_on_a_jump(client, monkeypatch):
    split_world(monkeypatch, stop=95, target=110)
    add_bars([PRE, (49.5, 50, 48.5, 49.5)])
    frames.load_frame("AAA")  # the sources' state rows exist, as in production (the route reads in a transaction)
    d = client.get("/api/symbols/AAA/decision").json()
    pos = d["position"]
    assert d["verdict"]["key"] == "hold" and d["close"] == 49.5
    assert (pos["entry_price"], pos["bought_price"], pos["stop"], pos["target"]) == (50, 100, 47.5, 55)
    assert pos["pnl_inr"] == -10 and pos["pnl_pct"] == -1.0  # 10 x (99 - 100)
    monkeypatch.setattr(adjust, "adjustment_factors", lambda sym, conn: [])  # the split not loaded yet
    frames.invalidate()
    d = client.get("/api/symbols/AAA/decision").json()
    assert d["verdict"]["key"] == "price_check" and d["verdict"]["title"] == "Check at your broker"


# ---- the nightly step ----------------------------------------------------------------------------


def test_job_stores_scales_jumps_and_the_day_and_logs_counts_only(client, monkeypatch):
    seed()
    unadjusted()
    a, b = buy(False), buy(False, symbol="BBB")
    monkeypatch.setattr(adjust, "adjustment_factors", lambda sym, conn: [("2026-10-30", 0.5)] if sym == "AAA" else [("2026-10-01", 0.5)])
    out = scales_job.run(None)
    assert out == "1 open positions with a split or bonus since the buy; 0 with an unexplained price jump to check"
    stored = position_scales.load()
    assert stored["scales"] == {a: 0.5} and b not in stored["scales"] and stored["day"] == frames.last_trading_date()
    monkeypatch.setattr(adjust, "adjustment_factors", lambda sym, conn: [])
    add_bars([(50, 51, 49, 50)])
    assert scales_job.run(None).endswith("; 1 with an unexplained price jump to check")
    assert position_scales.load()["jumps"] == {a: "2026-10-29"}


def test_step_runs_right_after_the_factors_and_before_anything_that_reads_positions():
    s = evening_build.STEPS
    assert s.index("event_factors") + 1 == s.index("position_scales")
    assert s.index("position_scales") < s.index("summaries_build") < s.index("paper_close") < s.index("alerts_scan")
