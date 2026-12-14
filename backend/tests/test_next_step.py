# ruff: noqa: E501, F811
"""N056 (SPEC §22.5 with the ticket's planner notes): Home's one next step, first match wins."""

import json
from datetime import datetime

import pytest
from test_dashboard import DAYS, world  # noqa: F401  (fixture)

from app import db, timeutil
from app.analytics import frames, next_step
from app.config import TZ

MON = "2026-11-09"
BUILT_MON = {"day": MON, "at": "2026-11-09T18:52:00+05:30", "minutes": 19.5}
BUILT_FRI = {"day": "2026-11-06", "at": "2026-11-06T18:40:00+05:30", "minutes": 20}
BUILT_FRI_13 = {"day": "2026-11-13", "at": "2026-11-13T18:40:00+05:30", "minutes": 20}
PLAN = {"entry": 100.0, "stop": 95.0, "target": 110.0, "rr": 2.0}


def at(monkeypatch, stamp: str) -> None:
    now = datetime.fromisoformat(stamp).replace(tzinfo=TZ)
    monkeypatch.setattr(timeutil, "now", lambda: now)


def strategy_ids() -> list[int]:
    with db.tx() as c:
        return [r["id"] for r in c.execute("SELECT id FROM strategies ORDER BY id")]


def setup(
    ideas: dict[str, list[int]], built=BUILT_MON, plan_order: list[str] | None = None, hold=True
) -> None:
    """`ideas` = {symbol: [strategy ids that flag it]}. `hold=False` removes the world's open position."""
    with db.tx() as c:
        for sym, sids in ideas.items():
            strategies = [
                {"id": i, "name": f"S{i}", "style": "breakout", "live": {}, "plan": PLAN} for i in sids
            ]
            row = {"last_close": 100.0, "change_pct": 1.0, "strategies": strategies, "agree_count": len(sids),
                   "sector": None, "regime_fit": True, "next_results": None}  # fmt: skip
            c.execute("INSERT OR REPLACE INTO symbol_summary(symbol, as_of, data) VALUES (?,?,?)",
                      (sym, DAYS[-1], json.dumps(row)))  # fmt: skip
        snap = {"at": "t", "as_of": DAYS[-1], "regime": None, "plan": plan_order or list(ideas), "leaders": [],
                "laggards": [], "sectors": [], "changed_overnight": []}  # fmt: skip
        db.set_setting("home_snapshot", snap, c)
        if built:
            db.set_setting("evening_build", built, c)
        db.set_setting("capital_inr", 50000, c)
        db.set_setting("risk_per_trade_pct", 1, c)
        if not hold:
            c.execute("DELETE FROM positions")
    frames.invalidate()


def step(client) -> dict:
    return client.get("/api/home").json()["next_step"]


def position(symbol="AAA", stop=90.0, target=None, paper=0) -> None:
    with db.tx() as c:
        c.execute("INSERT INTO positions(symbol, qty, entry_date, entry_price, stop, target, paper, created_at) "
                  "VALUES (?,?,?,?,?,?,?,'x')", (symbol, 5, "2026-11-02", 100, stop, target, paper))  # fmt: skip
    frames.invalidate()


def test_place_order_shows_the_slip_numbers(world, client, monkeypatch):  # noqa: F811
    s1 = strategy_ids()[0]
    setup({"AAA": [s1]}, hold=False)
    at(monkeypatch, "2026-11-09T19:00")
    got = step(client)
    assert got["kind"] == "place_order" and got["symbol"] == "AAA"
    assert got["title"] == "Tonight's idea: paper-buy AAA"  # ladder stage 1: practice first
    assert got["body"] == "100 shares at ₹100 · stop ₹95 · ₹10,000 needed, at most ₹500 at risk."
    assert got["order"] == {"qty": 100, "limit": 100.0, "stop": 95.0, "target": 110.0, "money_needed": 10000.0,
                            "money_at_risk": 500.0, "capped": False, "strategy_id": s1}  # fmt: skip
    assert got["action"] == {
        "label": "Order slip",
        "to": "/trades/slip/AAA?entry=100.0&stop=95.0&target=110.0",
    }
    # the same numbers as Paper buy's own suggestion
    s = client.get("/api/positions/suggest?symbol=UP&entry=100&stop=95&paper=true").json()
    assert (s["qty"], s["money_needed"], s["money_at_risk"]) == (100, 10000, 500)


def test_most_strategies_agreeing_comes_first_then_plan_order(world, client, monkeypatch):  # noqa: F811
    ids = strategy_ids()
    assert len(ids) > 1
    setup({"AAA": ids[:1], "BBB": ids[:1], "CCC": ids[:2]}, hold=False)
    at(monkeypatch, "2026-11-09T19:00")
    assert step(client)["symbol"] == "CCC"


def test_exit_stop_beats_everything_even_before_tonights_build(world, client, monkeypatch):  # noqa: F811
    setup({"AAA": strategy_ids()[:1]}, built=BUILT_FRI)
    with db.tx() as c:
        c.execute("UPDATE positions SET stop=300")  # the close (~249) is below it
    frames.invalidate()
    at(monkeypatch, "2026-11-09T19:00")  # evening, no build yet
    got = step(client)
    assert got["kind"] == "exit" and got["symbol"] == "UP"
    assert got["body"] == "UP closed below its stop ₹300. Sell at tomorrow's open (AMO tonight)."
    assert got["action"] == {"label": "Open My trades", "to": "/trades"}


def test_exit_when_within_one_atr_of_target_or_past_it_and_paper_counts(world, client, monkeypatch):  # noqa: F811
    setup({"AAA": strategy_ids()[:1]})
    with db.tx() as c:
        c.execute("UPDATE positions SET target=250")  # close is ~249.5, ATR ~2: inside 1 ATR
    frames.invalidate()
    at(monkeypatch, "2026-11-09T19:00")
    got = step(client)
    assert got["kind"] == "exit" and "close to its target ₹250" in got["body"]
    with db.tx() as c:  # a practice trade near its target: nothing to do (it closes itself at the target)
        c.execute("UPDATE positions SET paper=1")
    assert step(client)["kind"] == "place_order"
    with db.tx() as c:
        c.execute("UPDATE positions SET target=240")
    frames.invalidate()
    assert "reached its target ₹240" in step(client)["body"]
    with db.tx() as c:
        c.execute("UPDATE positions SET target=300")  # far away: not an exit
    frames.invalidate()
    assert step(client)["kind"] == "place_order"


@pytest.mark.parametrize(
    ("stamp", "words"),
    [
        ("2026-11-09T08:59", "Sell at the next open (AMO now)."),
        ("2026-11-09T09:00", "Sell now (the market is open)."),
        ("2026-11-09T15:29", "Sell now (the market is open)."),
        ("2026-11-09T15:30", "Sell at tomorrow's open (AMO tonight)."),
        ("2026-11-14T12:00", "Sell at the next open (AMO now)."),  # Saturday
    ],
)
def test_exit_wording_follows_the_ist_clock(world, client, monkeypatch, stamp, words):  # noqa: F811
    setup({}, built=None)
    with db.tx() as c:
        c.execute("UPDATE positions SET stop=300")
    frames.invalidate()
    at(monkeypatch, stamp)
    assert step(client)["body"].endswith(words)


@pytest.mark.parametrize(
    ("stamp", "built", "kind", "title"),
    [
        ("2026-11-09T08:59", BUILT_FRI, "place_order", "Today's idea: paper-buy AAA"),
        ("2026-11-09T09:00", BUILT_FRI, "place_order", "Today's idea: paper-buy AAA"),
        ("2026-11-09T15:29", BUILT_FRI, "place_order", "Today's idea: paper-buy AAA"),
        ("2026-11-09T15:30", BUILT_FRI, "wait", "Tonight's ideas are not ready yet"),
        ("2026-11-09T15:30", BUILT_MON, "place_order", "Tonight's idea: paper-buy AAA"),
        ("2026-11-09T20:59", None, "wait", "Tonight's ideas are not ready yet"),
        # from 21:00 with no build (a holiday, NSE late): the last idea again, not called tonight's
        ("2026-11-09T21:00", BUILT_FRI, "place_order", "Latest idea: paper-buy AAA"),
        ("2026-11-09T23:30", BUILT_FRI, "place_order", "Latest idea: paper-buy AAA"),
        ("2026-11-14T12:00", BUILT_FRI_13, "place_order", "Today's idea: paper-buy AAA"),  # Saturday: Friday's build
        ("2026-11-15T22:00", BUILT_FRI_13, "place_order", "Today's idea: paper-buy AAA"),  # Sunday night
        ("2026-11-14T12:00", BUILT_FRI, "place_order", "Latest idea: paper-buy AAA"),  # a week old: not today's
        ("2026-11-10T10:00", BUILT_FRI, "place_order", "Latest idea: paper-buy AAA"),  # Monday's build missing
        ("2026-11-10T10:00", {**BUILT_FRI, "closed_day": MON}, "place_order", "Today's idea: paper-buy AAA"),  # holiday
    ],
)
def test_ist_boundaries_and_not_ready_before_tonights_build(
    world, client, monkeypatch, stamp, built, kind, title
):  # noqa: F811
    setup({"AAA": strategy_ids()[:1]}, built=built, hold=False)
    at(monkeypatch, stamp)
    got = step(client)
    assert (got["kind"], got["title"]) == (kind, title)
    if kind == "wait":
        assert "usually arrive around 18:00" in got["body"]
        assert ("6 Nov at 18:40" in got["body"]) == (built is BUILT_FRI)
        assert got["symbol"] is None and got["action"] is None
    if title.startswith("Latest"):
        assert got["note"].startswith("No new ideas have come in yet") and "Fri 6 Nov's prices" in got["note"]
    elif kind == "place_order":
        assert got["note"] is None


def test_not_ready_mentions_trades_but_a_hit_stop_still_comes_first(world, client, monkeypatch):  # noqa: F811
    setup({"AAA": strategy_ids()[:1]}, built=BUILT_FRI)  # the world's open position stays
    at(monkeypatch, "2026-11-09T19:00")
    got = step(client)
    assert (
        got["title"] == "Tonight's ideas are not ready yet"
        and "Meanwhile your 1 trade is inside" in got["body"]
    )


def test_a_bought_idea_real_or_paper_is_not_suggested_again(world, client, monkeypatch):  # noqa: F811
    ids = strategy_ids()[:1]
    setup({"UP": ids, "BBB": ids, "CCC": ids}, hold=True)  # UP is held (real position in the world)
    at(monkeypatch, "2026-11-09T19:00")
    assert step(client)["symbol"] == "BBB"
    position("BBB", paper=1)
    assert step(client)["symbol"] == "CCC"
    position("CCC", paper=0)
    got = step(client)  # everything is bought: nothing new to place
    assert got["kind"] == "hold" and got["body"] == "Your 3 trades are inside their plans."


def test_ideas_from_switched_off_strategies_do_not_count(world, client, monkeypatch):  # noqa: F811
    sid = strategy_ids()[0]
    setup({"AAA": [sid]}, hold=False)
    at(monkeypatch, "2026-11-09T19:00")
    assert step(client)["kind"] == "place_order"
    with db.tx() as c:
        c.execute("UPDATE strategies SET enabled=0 WHERE id=?", (sid,))
    frames.invalidate()
    d = client.get("/api/home").json()
    assert d["next_step"]["kind"] == "wait" and d["plan_cards"] == [] and d["plan_total"] == 0


def test_hold_with_one_and_two_trades_and_wait_without_ideas(world, client, monkeypatch):  # noqa: F811
    setup({})
    at(monkeypatch, "2026-11-09T19:00")
    got = step(client)
    assert (got["kind"], got["title"], got["body"]) == (
        "hold",
        "Nothing to do today",
        "Your 1 trade is inside its plan.",
    )
    position("ZZZ")
    assert step(client)["body"] == "Your 2 trades are inside their plans."
    setup({}, hold=False)
    got = step(client)
    assert got["kind"] == "wait" and got["title"] == "No ideas tonight"
    assert (
        got["body"]
        == "Doing nothing is a fine trade. The next ideas are due Tue 10 Nov evening, about 18:00."
    )
    at(monkeypatch, "2026-11-13T19:00")  # Friday evening, build done for Friday
    setup({}, built={**BUILT_MON, "day": "2026-11-13"}, hold=False)
    assert "due Mon 16 Nov evening" in step(client)["body"]
    at(monkeypatch, "2026-11-10T10:00")
    assert step(client)["title"] == "No ideas today" and "tonight, about 18:00" in step(client)["body"]


def test_home_shows_the_top_3_and_counts_them_all(world, client, monkeypatch):  # noqa: F811
    ids = strategy_ids()[:1]
    names = ["AAA", "BBB", "CCC", "DDD", "EEE"]
    setup(dict.fromkeys(names, ids), hold=False)
    at(monkeypatch, "2026-11-09T19:00")
    d = client.get("/api/home").json()
    assert [c["symbol"] for c in d["plan_cards"]] == ["AAA", "BBB", "CCC"] and d["plan_total"] == 5


def test_home_order_equals_the_slip_and_what_paper_buy_saves(world, client, monkeypatch):  # noqa: F811
    setup({"UP": strategy_ids()[:1]}, hold=False)
    db.set_setting("capital_inr", 50000)
    at(monkeypatch, "2026-11-09T19:00")
    order = step(client)["order"]
    q = f"symbol=UP&entry={order['limit']}&stop={order['stop']}"
    slip = client.get(f"/api/positions/suggest?{q}").json()
    assert (slip["qty"], slip["money_needed"], slip["money_at_risk"]) == (
        order["qty"], order["money_needed"], order["money_at_risk"])  # fmt: skip
    saved = client.post("/api/positions/quick", json={
        "symbol": "UP", "entry_price": order["limit"], "stop": order["stop"], "target": order["target"],
        "paper": True}).json()  # fmt: skip
    assert (saved["qty"], saved["entry_price"], saved["stop"], saved["target"]) == (
        order["qty"], order["limit"], order["stop"], order["target"])  # fmt: skip


def test_a_practice_trade_closes_itself_so_nothing_is_asked_of_the_owner(world, client, monkeypatch):  # noqa: F811
    setup({}, built=None)
    with db.tx() as c:
        c.execute("UPDATE positions SET stop=300, paper=1")
    frames.invalidate()
    at(monkeypatch, "2026-11-09T19:00")
    got = step(client)
    assert got["kind"] == "exit" and "AMO" not in got["body"]
    assert "closes it for you at the next open" in got["body"] and got["body"].endswith("Nothing to do.")


def test_no_sell_from_a_close_older_than_the_buy(world, client, monkeypatch):  # noqa: F811
    setup({})  # prices end Fri 6 Nov
    with db.tx() as c:
        c.execute("UPDATE positions SET stop=300, entry_date='2026-11-09'")  # bought Monday, after the close
    frames.invalidate()
    at(monkeypatch, "2026-11-09T12:00")
    assert step(client)["kind"] == "hold"


def test_a_stock_sold_since_the_build_is_not_suggested_again(world, client, monkeypatch):  # noqa: F811
    ids = strategy_ids()[:1]
    setup({"AAA": ids, "BBB": ids}, hold=False)
    with db.tx() as c:
        c.execute("INSERT INTO positions(symbol, qty, entry_date, entry_price, stop, status, exit_date, "
                  "exit_price, paper, created_at) VALUES ('AAA', 5, '2026-11-02', 100, 95, 'closed', ?, 94, 1, "
                  "'x')", (DAYS[-1],))  # fmt: skip
    frames.invalidate()
    at(monkeypatch, "2026-11-09T19:00")
    assert step(client)["symbol"] == "BBB"


def test_ideas_too_dear_for_the_capital_are_named_not_hidden(world, client, monkeypatch):  # noqa: F811
    setup({"AAA": strategy_ids()[:1]}, hold=False)
    db.set_setting("capital_inr", 400)  # 20% is 80: one share at 100 does not fit
    at(monkeypatch, "2026-11-09T19:00")
    got = step(client)
    assert got["kind"] == "wait" and got["title"] == "No idea fits your capital tonight"
    assert "1 idea was skipped (AAA): not even one share fits" in got["body"]


def test_held_stocks_are_marked_on_home_and_ideas(world, client, monkeypatch):  # noqa: F811
    setup(dict.fromkeys(["AAA", "BBB", "CCC"], strategy_ids()[:1]), hold=False)
    at(monkeypatch, "2026-11-09T19:00")
    position("AAA", paper=0)
    position("BBB", paper=1)
    cards = {c["symbol"]: c["held"] for c in client.get("/api/home").json()["plan_cards"]}
    assert cards == {"AAA": "real", "BBB": "paper", "CCC": None}
    rows = {r["symbol"]: r["held"] for r in client.get("/api/ideas").json()["rows"]}
    assert (rows["AAA"], rows["BBB"], rows["CCC"]) == ("real", "paper", None)
    position("BBB", paper=0)  # a real one next to the paper one: real wins
    assert {c["symbol"]: c["held"] for c in client.get("/api/home").json()["plan_cards"]}["BBB"] == "real"


def test_a_practice_stop_never_hides_a_real_one_and_practice_near_target_asks_nothing():
    now = datetime(2026, 11, 9, 19, 0)
    paper = {"symbol": "PAP", "stop": 100.0, "target": None, "last_close": 90.0, "paper": True, "entry_date": "2026-11-01"}
    real = {"symbol": "REAL", "stop": 100.0, "target": None, "last_close": 95.0, "paper": False, "entry_date": "2026-11-01"}
    got = next_step.exit_step(now, [paper, real], lambda s: None)
    assert got["symbol"] == "REAL" and "AMO" in got["body"]
    near = {"symbol": "PAP", "stop": 50.0, "target": 110.0, "last_close": 105.0, "paper": True, "entry_date": "2026-11-01"}
    assert next_step.exit_step(now, [near], lambda s: 10.0) is None  # within 1 ATR, but nothing to do for practice
    assert next_step.exit_step(now, [{**near, "paper": False}], lambda s: 10.0)["symbol"] == "PAP"
