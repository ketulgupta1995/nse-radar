# ruff: noqa: E501, F811
"""N059 (SPEC §22.8 with the ticket's planner notes): the trust ladder, its boundaries, sizing by stage."""

from datetime import date, timedelta

import pytest
from test_dashboard import world  # noqa: F401  (fixture)
from test_next_step import at, setup, step, strategy_ids

from app import db
from app.analytics import frames
from app.api import ladder

TODAY = date(2026, 12, 14)
ZERO = dict.fromkeys(("brokerage_pct", "brokerage_cap_inr", "stt_pct", "exchange_pct", "sebi_pct",
                      "stamp_buy_pct", "gst_pct", "dp_charge_inr", "slippage_pct"), 0)  # net return = plain return


def day(n: int, today: date = TODAY) -> str:
    """The date `n` days before `today`."""
    return (today - timedelta(days=n)).isoformat()


def trade(c, paper: bool, ret: float | None, entry: int, exit_: int = 1, strategy: int | None = 1,
          today: date = TODAY) -> None:
    """A trade bought `entry` days ago at 100 (10 shares), closed `exit_` days ago at `ret` % (open if None)."""
    closed = ret is not None
    c.execute(
        "INSERT INTO positions(symbol, qty, entry_date, entry_price, status, exit_date, exit_price, "
        "source_strategy_id, paper, created_at) VALUES ('AAA', 10, ?, 100, ?, ?, ?, ?, ?, 'x')",
        (day(entry, today), "closed" if closed else "open", day(exit_, today) if closed else None,
         100 * (1 + ret / 100) if closed else None, strategy, int(paper)),
    )  # fmt: skip


def model(c, ret: float, n: int = 1, since: int = 200, today: date = TODAY, exit_: int = 1) -> None:
    for _ in range(n):
        c.execute(
            "INSERT INTO model_trades(strategy_id, symbol, entry_date, entry_price, qty, exit_date, exit_price, "
            "status) VALUES (1, 'BBB', ?, 100, 10, ?, ?, 'closed')",
            (day(since, today), day(exit_, today), 100 * (1 + ret / 100)),
        )  # fmt: skip


@pytest.fixture(autouse=True)
def _zero_costs(client):
    db.set_setting("cost_model", ZERO)


def paper_book(c, *, first: int = 50, closed: int = 15, ret: float = 5.0, model_ret: float = 5.0,
               today: date = TODAY, done: int = 2) -> None:
    """`closed` paper trades, the first bought `first` days ago, closed `done` days ago, plus model trades
    over the same dates closed the day after."""
    for i in range(closed):
        trade(c, True, ret, entry=first if i == 0 else max(30, done + 1), exit_=done, today=today)
    model(c, model_ret, 3, since=first, today=today, exit_=done - 1)


def passed_paper(c, **kw) -> None:
    """A paper record that passed stage 1 about 200 days ago, before any of the real trades below."""
    paper_book(c, first=300, done=200, **kw)


def real_book(c, *, first: int = 100, closed: int = 15, ret: float = 5.0) -> None:
    for i in range(closed):
        trade(c, False, ret, entry=first if i == 0 else 30, exit_=2, strategy=None)


def stage() -> dict:
    with db.tx() as c:
        return ladder.evaluate(c, TODAY)


# ---- stage 1 -> 2 ------------------------------------------------------------------------------------


def test_a_new_owner_is_at_stage_1_and_told_how_to_start(client, monkeypatch):
    monkeypatch.setattr(ladder.timeutil, "today", lambda: TODAY)
    r = stage()
    assert r["stage"] == 1 and r["progress"]["paper"]["since"] is None and r["drop"] is None
    assert "Paper-buy an idea" in r["next"]["needs"][0]
    assert r["summary"] == ("Stage 1 of 3 · Practice: 0 of 15 paper trades closed, 0 of 6 weeks. "
                            "Next: real trades with at most ₹500 at risk.")  # fmt: skip
    assert client.get("/api/ladder").json() == r


@pytest.mark.parametrize(("first", "stage_now"), [(41, 1), (42, 2)])
def test_six_weeks_boundary(client, first, stage_now):
    with db.tx() as c:
        paper_book(c, first=first)
    assert stage()["stage"] == stage_now


@pytest.mark.parametrize(("closed", "stage_now"), [(14, 1), (15, 2)])
def test_fifteen_closed_boundary(client, closed, stage_now):
    with db.tx() as c:
        paper_book(c, closed=closed)
    r = stage()
    assert r["stage"] == stage_now
    if stage_now == 1:
        assert any("1 more paper trade closed (14 of 15)" in n for n in r["next"]["needs"])


@pytest.mark.parametrize(("ret", "stage_now"), [(3.0, 2), (2.99, 1), (9.0, 2)])
def test_within_two_points_of_the_model_boundary(client, ret, stage_now):
    with db.tx() as c:
        paper_book(c, ret=ret, model_ret=5.0)  # 2 points behind is fine, 2.01 is not, being ahead never hurts
    r = stage()
    assert r["stage"] == stage_now
    if stage_now == 1:
        assert "against the model's +5.0% over the same dates" in r["next"]["needs"][0]


def test_only_paper_trades_bought_from_an_idea_count(client):
    with db.tx() as c:
        for i in range(15):
            trade(c, True, 5.0, entry=50 if i == 0 else 30, exit_=2, strategy=None)  # not "exactly as planned"
        model(c, 5.0, 3, since=50)
    r = stage()
    assert r["stage"] == 1 and r["progress"]["paper"]["closed"] == 0


def test_the_model_side_covers_only_the_same_dates(client):
    with db.tx() as c:
        paper_book(c, ret=5.0, model_ret=5.0)
        model(c, -20.0, 5, since=400)  # before the first paper trade: left out
    assert stage()["stage"] == 2


# ---- stage 2 -> 3 and back ---------------------------------------------------------------------------


@pytest.mark.parametrize(("first", "stage_now"), [(90, 2), (91, 3)])
def test_three_months_boundary(client, first, stage_now):
    with db.tx() as c:
        passed_paper(c)
        real_book(c, first=first)
    assert stage()["stage"] == stage_now


@pytest.mark.parametrize(("closed", "stage_now"), [(14, 2), (15, 3)])
def test_fifteen_real_trades_boundary(client, closed, stage_now):
    with db.tx() as c:
        passed_paper(c)
        real_book(c, closed=closed)
    assert stage()["stage"] == stage_now


@pytest.mark.parametrize(("ret", "stage_now"), [(3.0, 3), (2.99, 2), (8.0, 3)])
def test_real_within_two_points_of_paper_boundary(client, ret, stage_now):
    with db.tx() as c:
        passed_paper(c, ret=5.0, model_ret=5.0)
        real_book(c, ret=ret)
    assert stage()["stage"] == stage_now


def test_stage_2_needs_are_plain_sentences(client):
    with db.tx() as c:
        passed_paper(c)
        real_book(c, first=40, closed=4)
    r = stage()
    assert r["stage"] == 2 and r["risk_cap_inr"] == 500
    assert r["next"]["needs"] == [
        "Keep going: 1 of 3 months since your first real trade.",
        "Get 11 more real trades closed (4 of 15).",
    ]  # fmt: skip
    assert r["summary"].startswith("Stage 2 of 3 · Small real trades: 4 of 15 real trades closed, 1 of 3 months.")


def test_drops_back_to_stage_2_with_the_reason(client):
    with db.tx() as c:
        passed_paper(c, ret=5.0, model_ret=7.0)  # paper 2 points under the model: just passes
        model(c, 7.0, 3, since=100)  # the model over the real trades' dates
        real_book(c, ret=3.0)  # real 2 under paper but 4 under the model: past the 3-point limit
    r = stage()
    assert r["stage"] == 2
    assert r["drop"]["to_stage"] == 2 and r["drop"]["from_stage"] == 3
    assert r["drop"]["reason"] == ("Your last 15 real trades average +3.0% against the model's +7.0% over the "
                                   "same dates, more than 3 points behind.")  # fmt: skip
    assert r["next"]["needs"] == [r["drop"]["reason"] + " Get back within 3 points to return to stage 3."]
    # stateless, so it never claims "back at": the owner may never have been at stage 3
    assert r["summary"].startswith("Stage 2 of 3") and "Normal sizing is on hold: your last 15" in r["summary"]
    assert r["risk_cap_inr"] == 500


@pytest.mark.parametrize(("model_ret", "stage_now"), [(6.0, 3), (6.01, 2)])
def test_stage_3_stays_at_exactly_three_points_behind_the_model(client, model_ret, stage_now):
    with db.tx() as c:
        passed_paper(c, ret=5.0, model_ret=model_ret)
        model(c, model_ret, 3, since=100)
        real_book(c, ret=3.0)
    r = stage()
    # the paper record is 1 point (or 1.01) behind the model; the real one is 3 (or 3.01) behind it
    assert r["stage"] == stage_now
    if stage_now == 3:
        assert r["drop"] is None and r["next"]["needs"] == [] and r["risk_cap_inr"] is None
        assert r["summary"] == ("Stage 3 of 3 · Normal: risk per trade follows your Settings. It stays this way "
                                "while your last 20 real trades stay within 3 points of the model.")  # fmt: skip


def test_only_the_last_20_real_trades_are_held_against_the_model(client):
    with db.tx() as c:
        passed_paper(c, ret=5.0, model_ret=6.0)
        for i in range(10):  # old poor trades, then 20 good ones: the all-trades average still passes stage 2
            trade(c, False, 2.0, entry=120, exit_=90 - i, strategy=None)
        for _ in range(20):
            trade(c, False, 4.0, entry=60, exit_=1, strategy=None)
    h = stage()["progress"]["holding"]
    assert h["n"] == 20 and h["avg_return_pct"] == 4.0


# ---- paper and real never mixed ---------------------------------------------------------------------


def test_real_trades_never_count_as_paper_progress_and_the_reverse(client):
    with db.tx() as c:
        real_book(c, first=100, closed=20)  # lots of real trades, no paper ones
    r = stage()
    assert r["stage"] == 1 and r["progress"]["paper"]["closed"] == 0
    assert r["progress"]["real"]["closed"] == 0 and r["progress"]["real"]["not_counted"] == 20
    with db.tx() as c:
        c.execute("DELETE FROM positions")
        paper_book(c)
    r = stage()
    assert r["progress"]["real"]["closed"] == 0 and r["progress"]["paper"]["closed"] == 15


def test_open_paper_trades_start_the_clock_but_do_not_count_as_closed(client):
    with db.tx() as c:
        trade(c, True, None, entry=44)
    p = stage()["progress"]["paper"]
    assert (p["since"], p["weeks"], p["closed"], p["open"]) == (day(44), 6, 0, 1)


# ---- Home, slip, quick buy: one stage, one sizing ---------------------------------------------------


WORLD_TODAY = date(2026, 11, 9)  # the shared Home world's clock


def test_home_carries_the_ladder(world, client, monkeypatch):
    setup({}, hold=False)
    at(monkeypatch, "2026-11-09T19:00")
    d = client.get("/api/home").json()
    assert d["ladder"]["stage"] == 1 and d["ladder"]["summary"].startswith("Stage 1 of 3")


def test_stage_2_cap_reaches_home_the_slip_and_paper_buy_and_they_agree(world, client, monkeypatch):
    setup({"UP": strategy_ids()[:1]}, hold=False)
    db.set_setting("capital_inr", 500000)  # 1% = ₹5,000 risk a trade, far above the ₹500 cap
    db.set_setting("cost_model", ZERO)
    at(monkeypatch, "2026-11-09T19:00")
    normal = step(client)["order"]
    assert normal["money_at_risk"] > 500  # stage 1: your own setting
    with db.tx() as c:
        paper_book(c, today=WORLD_TODAY)  # stage 2 as of the world's clock
    frames.invalidate()
    got = client.get("/api/home").json()
    assert got["ladder"]["stage"] == 2
    order = got["next_step"]["order"]
    assert 0 < order["money_at_risk"] <= 500 and order["qty"] < normal["qty"]
    q = f"symbol=UP&entry={order['limit']}&stop={order['stop']}"
    slip = client.get(f"/api/positions/suggest?{q}").json()
    assert slip["stage"] == 2
    assert (slip["qty"], slip["money_needed"], slip["money_at_risk"]) == (
        order["qty"], order["money_needed"], order["money_at_risk"])  # fmt: skip
    saved = client.post("/api/positions/quick", json={
        "symbol": "UP", "entry_price": order["limit"], "stop": order["stop"], "target": order["target"],
        "paper": True}).json()  # fmt: skip
    assert saved["qty"] == order["qty"]  # paper buys are sized like the stage being practised for


def test_stage_1_sizes_with_your_own_setting(world, client):
    db.set_setting("capital_inr", 500000)
    one = client.get("/api/positions/suggest?symbol=UP&entry=100&stop=95&paper=true").json()
    assert one["stage"] == 1 and one["money_at_risk"] == 5000


# ---- review fixes: stage 2 is earned once; real trades count from then; honest months -------------------


def test_real_trades_from_before_stage_2_do_not_count(client):
    with db.tx() as c:
        real_book(c, first=100, closed=15)  # logged long before the paper record passed (yesterday)
        paper_book(c)
    r = stage()
    assert r["stage"] == 2 and r["progress"]["paper"]["passed_on"] == day(1)
    assert r["progress"]["real"]["closed"] == 0 and r["progress"]["real"]["not_counted"] == 15
    assert r["next"]["needs"][0].startswith("Place your first real trade")


def test_stage_2_is_kept_when_the_paper_record_later_slips(client):
    with db.tx() as c:
        passed_paper(c)  # passed ~200 days ago at +5% against the model's +5%
        for _ in range(15):  # then practice goes badly: the all-time paper average is now far behind
            trade(c, True, -20.0, entry=60, exit_=10)
    r = stage()
    assert r["progress"]["paper"]["gap_points"] > 2 and r["stage"] == 2


def test_stage_1_waits_for_the_model_and_passes_on_the_first_day_the_rules_held(client):
    with db.tx() as c:
        paper_book(c, first=80, done=40, ret=1.0, model_ret=10.0)  # 9 points behind when they closed ...
        model(c, -10.0, 3, since=80, exit_=20)  # ... until the model's later trades bring it to 0 vs +1
    r = stage()
    assert r["stage"] == 2 and r["progress"]["paper"]["passed_on"] == day(20)


def test_months_never_show_3_of_3_before_the_91_days(client):
    with db.tx() as c:
        passed_paper(c)
        real_book(c, first=90)
    r = stage()
    assert r["stage"] == 2 and r["progress"]["real"]["months"] == 2
    assert r["next"]["needs"] == ["Keep going: 2 of 3 months since your first real trade."]


def test_a_real_buy_before_stage_2_risks_no_more_than_stage_2_would(world, client):
    db.set_setting("capital_inr", 500000)  # 1% = Rs 5,000
    real = client.get("/api/positions/suggest?symbol=UP&entry=100&stop=95").json()
    paper = client.get("/api/positions/suggest?symbol=UP&entry=100&stop=95&paper=true").json()
    assert real["stage"] == 1 and real["money_at_risk"] == 500
    assert paper["money_at_risk"] == 5000  # practice sizes with your own setting


def test_stage_1_next_step_is_a_paper_buy(world, client, monkeypatch):
    setup({"UP": strategy_ids()[:1]}, hold=False)
    at(monkeypatch, "2026-11-09T19:00")
    got = step(client)
    assert got["kind"] == "place_order" and got["practice"] is True
    assert got["title"] == "Tonight's idea: paper-buy UP"
