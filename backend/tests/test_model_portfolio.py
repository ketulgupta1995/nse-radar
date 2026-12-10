"""Model portfolio (SPEC §19.7, N046): sizing, slots, ranking, exits per strategy, costs, incremental runs."""

from datetime import date

import pandas as pd
import pytest
from strategy_util import add_strategy

from app import db, timeutil
from app.analytics import frames
from app.jobs.defs import model_portfolio
from app.signals import model, outcome
from app.sources import registry
from app.sources.base import Bar, BaseSource, CapabilitySpec, IndexBar
from app.sources.store import save_bars, save_index

ALL = [d.date().isoformat() for d in pd.bdate_range(end="2026-11-16", periods=300)]
EARLY = [d for d in ALL if d <= "2026-11-05"]
LATE = [d for d in ALL if d > "2026-11-05"]
JUMP = "2026-11-02"
LATE_JUMP = "2026-11-10"
RULE_A = {"all": [{"left": {"ind": "close"}, "op": ">", "right": {"value": 150}}]}
RULE_B = {"all": [{"left": {"ind": "close"}, "op": ">", "right": {"value": 250}}]}
EXITS_A = [{"type": "stop_atr", "params": {"k": 2}}, {"type": "time_stop", "params": {"days": 3}}]
EXITS_B = [{"type": "time_stop", "params": {"days": 5}}]
TEAL = [f"T{i:02d}" for i in range(14)]  # T00-T13 jump on JUMP; T10-T13 to 300 (both rules agree)
LATERS = ["V00", "V01"]  # jump on LATE_JUMP


def level(sym: str, day: str) -> float:
    if sym in TEAL:
        return (300.0 if int(sym[1:]) >= 10 else 200.0) if day >= JUMP else 100.0
    return 200.0 if day >= LATE_JUMP else 100.0


def bars(days: list[str]) -> list[Bar]:
    return [Bar(s, d, p := level(s, d), p + 2, p - 2, p, 1000.0) for s in (*TEAL, *LATERS) for d in days]


class Ctx:
    def set_total(self, n):
        pass

    def check_stop(self):
        pass

    def item(self, *a):
        pass


@pytest.fixture
def world(client, monkeypatch):
    monkeypatch.setattr(timeutil, "today", lambda: date(2026, 11, 16))
    registry.clear()
    caps = (CapabilitySpec("bars", "by_symbol", (), adjusted=True), CapabilitySpec("index", "whole", ()))
    registry.register(type("px", (BaseSource,), {"name": "px", "label": "px", "description": "d",
                                                 "homepage": "h", "capabilities": caps})())  # fmt: skip
    with db.tx() as c:
        c.execute("DELETE FROM strategies")
        for sym in (*TEAL, *LATERS):
            c.execute("INSERT INTO symbols(symbol, name, in_universe) VALUES (?,?,1)", (sym, f"{sym} Ltd"))
        a = add_strategy(c, "Alpha", RULE_A, style="breakout", exits=EXITS_A)
        b = add_strategy(c, "Beta", RULE_B, style="trend", exits=EXITS_B)
        # Beta has the better live record, so the stocks both rules flag follow Beta's exits
        db.set_setting("strategy_records", {"records": {
            str(a): {"live": {"win_rate": 40.0}}, str(b): {"live": {"win_rate": 70.0}}}}, c)  # fmt: skip
    yield {"a": a, "b": b}
    registry.clear()
    frames.invalidate()


def load(days: list[str], upto_index: bool = True) -> None:
    with db.tx() as c:
        save_bars("px", bars(days), c)
        save_index("px", [IndexBar(frames.INDEX_NAME, d, 1000.0 + i) for i, d in enumerate(days)], c)
    frames.invalidate()


def run() -> str | None:
    frames.invalidate()
    return model_portfolio.run(Ctx())  # type: ignore[arg-type]


def trades() -> list[dict]:
    with db.tx() as c:
        return [dict(r) for r in c.execute("SELECT * FROM model_trades ORDER BY id")]


def test_first_run_equal_size_max_ten_ranked_by_agreement(world):
    load(ALL)
    run()
    t = [x for x in trades() if x["symbol"].startswith("T")]
    assert len(t) == 10  # 14 signals, 10 slots
    held = {x["symbol"] for x in t}
    # T10-T13 are flagged by both strategies, so they come first; ties then go to the lower symbol
    assert {"T10", "T11", "T12", "T13"} <= held
    assert held - {"T10", "T11", "T12", "T13"} == {f"T0{i}" for i in range(6)}
    assert all(x["entry_date"] == "2026-11-03" for x in t)  # the bar after the signal bar
    for x in t:  # about equity / 10, whole shares, filled at open + 0.1% slippage
        assert 98_000 < x["qty"] * x["entry_price"] <= 100_000
        assert x["entry_price"] == pytest.approx(level(x["symbol"], JUMP) * 1.001)


def test_each_position_follows_its_strategys_exits_and_pays_costs(world):
    load(ALL)
    run()
    by = {x["symbol"]: x for x in trades()}
    # Alpha: time stop after 3 days -> sold at the 4th day's open; Beta (T10+): after 5 days
    assert by["T00"]["exit_date"] == "2026-11-09" and by["T00"]["exit_reason"] == "time stop"
    assert by["T10"]["exit_date"] == "2026-11-11" and by["T10"]["strategy_id"] == world["b"]
    assert by["T00"]["strategy_id"] == world["a"]
    cost = db.get_setting("cost_model")
    t = by["T00"]
    assert t["exit_price"] == pytest.approx(200 * 0.999) and t["status"] == "closed"
    gross = (t["exit_price"] - t["entry_price"]) * t["qty"]
    assert model.pnl(t, cost) < gross  # brokerage, STT and the rest come off


def test_model_trade_agrees_with_the_signal_outcome(world):
    load(ALL)
    run()
    t = {x["symbol"]: x for x in trades()}["T00"]
    frame = frames.load_frame("T00")
    sig = {"as_of": JUMP, "exit_config": {"exits": EXITS_A, "notional_inr": 100000}}
    out = outcome.compute_outcome(
        sig, frame, frames.load_benchmark(), db.get_setting("cost_model"), "2026-11-16"
    )
    assert out["entry_date"] == t["entry_date"] and out["exit_date"] == t["exit_date"]
    assert out["exit_reason"] == t["exit_reason"]
    assert out["entry_fill"] == pytest.approx(t["entry_price"])


def test_incremental_run_continues_from_the_last_day(world):
    load(EARLY)
    run()
    first = trades()
    assert len(first) == 10 and all(x["status"] == "open" for x in first)
    with db.tx() as c:
        days_1 = [r[0] for r in c.execute("SELECT day FROM model_equity ORDER BY day")]
        started = db.get_setting("model_portfolio", c)["started"]
    assert days_1[-1] == "2026-11-05" and days_1[0] >= "2025-11-14"
    load(LATE)
    run()
    again = trades()
    assert [x["id"] for x in again[:10]] == [x["id"] for x in first]  # no replay, same rows
    assert all(x["status"] == "closed" for x in again[:10])
    assert [x["symbol"] for x in again[10:]] == ["V00", "V01"]  # the later jump, bought once
    with db.tx() as c:
        days_2 = [r[0] for r in c.execute("SELECT day FROM model_equity ORDER BY day")]
        assert db.get_setting("model_portfolio", c)["started"] == started
    assert days_2[: len(days_1)] == days_1 and days_2[-1] == "2026-11-16"
    assert len(days_2) == len(set(days_2)) == len(days_1) + len(LATE)
    run()  # nothing new: nothing changes
    assert len(trades()) == 12


@pytest.mark.parametrize("alpha_on", [True, False])
def test_disabling_a_strategy_stops_new_entries_only(world, alpha_on):
    load(EARLY)
    run()
    if not alpha_on:
        with db.tx() as c:
            c.execute("UPDATE strategies SET enabled=0 WHERE id=?", (world["a"],))
    load(LATE)
    run()
    t = trades()
    old = [x for x in t if x["symbol"].startswith("T")]
    new = [x for x in t if x["symbol"].startswith("V")]
    assert len(old) == 10 and all(x["status"] == "closed" for x in old)  # exits still run when off
    assert len(new) == (2 if alpha_on else 0)


def test_a_split_after_the_purchase_keeps_the_trade_in_its_own_price_scale(world):
    """Frames are re-adjusted after a split, so the stored entry is 2x the frame's entry bar after 1:2;
    the exit walk, the sell price and the daily value must follow the frame, scaled back."""
    load(ALL)
    frames.invalidate()
    f = {"T00": frames.load_frame("T00")}
    cost = db.get_setting("cost_model")
    entry = "2026-11-03"
    held = {"id": 1, "strategy_id": world["a"], "symbol": "T00", "entry_date": entry, "qty": 100,
            "entry_price": 2 * 200 * 1.001, "exit_date": None, "exit_price": None, "exit_reason": None,
            "status": "open"}  # fmt: skip
    out = model.advance(
        master=f["T00"].index, prev_day=pd.Timestamp(entry), candidates={}, exits={world["a"]: EXITS_A},
        trades=[held], frames=f, bench=frames.load_benchmark(), model=cost, prev_equity=model.CAPITAL,
    )  # fmt: skip
    t = out["trades"][0]
    assert t["exit_reason"] == "time stop" and t["exit_date"] == "2026-11-09"  # not a false stop
    assert t["exit_price"] == pytest.approx(2 * 200 * 0.999)
    day1 = dict((d, v) for d, v, _ in out["equity"])["2026-11-04"]
    assert day1 == pytest.approx(model.cash_of([held], cost) + 100 * 2 * 200)


def test_a_deleted_strategys_position_is_sold_at_the_next_open(world):
    load(EARLY)
    run()
    with db.tx() as c:
        c.execute("DELETE FROM strategies WHERE id=?", (world["a"],))
    load(LATE)
    run()
    gone = [x for x in trades() if x["strategy_id"] == world["a"]]
    assert gone and all(x["status"] == "closed" for x in gone)
    assert {x["exit_reason"] for x in gone} == {"strategy deleted"}
    assert {x["exit_date"] for x in gone} == {LATE[0]}


def test_api_summary_and_paged_trades(world, client):
    load(ALL)
    run()
    s = client.get("/api/model/summary").json()
    assert s["capital"] == 1_000_000 and s["as_of"] == "2026-11-16" and len(s["open"]) == 2
    assert s["equity"][0]["equity"] == 1_000_000 and s["equity"][0]["nifty"] == 1_000_000
    assert s["stats"]["trades"] == 10 and s["stats"]["open_n"] == 2  # V00, V01 entered 11-11, still held
    assert s["stats"]["win_rate"] == 0.0 and s["stats"]["return_pct"] < 0  # flat prices: costs only
    assert s["stats"]["max_drawdown_pct"] <= 0
    assert s["stats"]["vs_nifty_pct"] == pytest.approx(
        s["stats"]["return_pct"] - s["stats"]["nifty_return_pct"], abs=0.01
    )
    page = client.get("/api/model/trades?limit=4").json()
    assert len(page["rows"]) == 4 and page["next_cursor"]
    r = page["rows"][0]
    assert (
        r["strategy_name"] in {"Alpha", "Beta"} and r["name"].endswith("Ltd") and r["replayed"] is True
    )  # the first run was today: every earlier entry is replayed
    seen = [x["id"] for x in page["rows"]]
    while page["next_cursor"]:
        page = client.get(f"/api/model/trades?limit=4&cursor={page['next_cursor']}").json()
        seen += [x["id"] for x in page["rows"]]
    assert len(seen) == len(set(seen)) == 10
    assert client.get("/api/model/trades?cursor=junk").status_code == 400


def test_api_open_positions_have_levels_and_replayed_flag(world, client):
    load(EARLY)
    run()
    with db.tx() as c:  # pretend the deploy day was after the entries
        st = db.get_setting("model_portfolio", c)
        db.set_setting("model_portfolio", {**st, "started": "2026-11-05"}, c)
    s = client.get("/api/model/summary").json()
    assert len(s["open"]) == 10
    o = {x["symbol"]: x for x in s["open"]}["T00"]
    assert o["replayed"] is True and o["current_price"] == 200.0
    assert o["stop"] < o["entry_price"] and o["return_pct"] is not None


def test_empty_portfolio(client):
    s = client.get("/api/model/summary").json()
    assert s["equity"] == [] and s["open"] == [] and s["stats"]["trades"] == 0 and s["as_of"] is None
    assert client.get("/api/model/trades").json() == {"rows": [], "next_cursor": None}


def test_migration_022_on_a_v21_db():
    db.init_db()
    conn = db.connect()
    conn.execute("DROP TABLE model_trades")
    conn.execute("DROP TABLE model_equity")
    conn.execute("PRAGMA user_version=21")
    conn.close()
    db.init_db()
    with db.tx() as c:
        c.execute("SELECT id, strategy_id, symbol, entry_date, entry_price, qty, exit_date, exit_price, "
                  "exit_reason, status FROM model_trades")  # fmt: skip
        c.execute("SELECT day, equity, nifty FROM model_equity")
        assert c.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION >= 22


def test_reset_clears_the_portfolio_and_replays_with_the_strategies_on_now(world, client):
    load(ALL)
    run()
    assert {x["strategy_id"] for x in trades()} == {world["a"], world["b"]}
    with db.tx() as c:
        c.execute("UPDATE strategies SET enabled=0 WHERE id=?", (world["a"],))
    out = client.post("/api/model/reset").json()
    with db.tx() as c:
        assert c.execute("SELECT COUNT(*) FROM model_equity").fetchone()[0] == 0
        assert c.execute("SELECT 1 FROM settings WHERE key='model_portfolio'").fetchone() is None
        job = c.execute("SELECT job, status FROM job_runs WHERE id=?", (out["run_id"],)).fetchone()
    assert trades() == [] and job["job"] == "model_portfolio" and job["status"] == "queued"
    run()  # what the queued run does
    assert trades() and {x["strategy_id"] for x in trades()} == {world["b"]}


def test_reset_is_refused_while_the_portfolio_is_being_written(world, client):
    load(ALL)
    run()
    before = len(trades())
    with db.tx() as c:
        c.execute(
            "INSERT INTO job_runs(job, params, trigger, status, queued_at) "
            "VALUES ('evening_build', '{}', 'schedule', 'running', '2026-11-16T18:00:00')"
        )
    r = client.post("/api/model/reset")
    assert r.status_code == 409 and len(trades()) == before
