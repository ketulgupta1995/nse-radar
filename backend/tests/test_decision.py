"""N062: the decision for one stock (SPEC §23.2). Synthetic bars; no network."""

import json

import pandas as pd
import pytest
from strategy_util import add_strategy

from app import db, timeutil
from app.analytics import decision, frames, indicators

DATES = pd.bdate_range("2026-10-01", periods=60)
LAST = DATES[-1]
TIME10 = [{"type": "time_stop", "params": {"days": 10}}]
RULE_EXIT = [{"type": "rule_exit", "params": {"rule": {"all": [
    {"left": {"ind": "close"}, "op": "<", "right": {"value": 99}}]}}}]  # fmt: skip


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    db.init_db()
    with db.tx() as c:
        c.execute("DELETE FROM strategies")
        c.execute("DELETE FROM signals")
        c.execute("DELETE FROM positions")
        c.execute("INSERT OR IGNORE INTO symbols(symbol, in_universe) VALUES ('AAA', 1)")
    monkeypatch.setattr(timeutil, "now", lambda: pd.Timestamp("2026-12-11 10:00", tz="Asia/Kolkata"))
    monkeypatch.setattr(frames, "load_benchmark", lambda *a, **k: pd.Series(1000.0, index=DATES))


def bars(last_close: float, symbol: str = "AAA") -> pd.DataFrame:
    close = pd.Series(100.0, index=DATES)
    close.iloc[-1] = last_close
    df = pd.DataFrame({"open": close, "high": close.clip(lower=100) + 1, "low": close.clip(upper=100) - 1,
                       "close": close}, index=DATES)  # fmt: skip
    return df


@pytest.fixture
def px(monkeypatch):
    """Set the last close of AAA (and let other symbols have no bars)."""

    def set_close(last_close: float | None):
        frame = (
            bars(last_close)
            if last_close is not None
            else pd.DataFrame(columns=["open", "high", "low", "close"])
        )
        monkeypatch.setattr(
            frames, "load_frame", lambda sym, start=None: frame if sym == "AAA" else frame.iloc[:0]
        )

    set_close(100.0)
    return set_close


def idea(c, sid, *, flag=LAST, entry=100.0, stop=96.0, target=108.0, atr=2.0, source="strategy",
         status="open", exit_date=None, exit_reason=None, excess=None, ret=None, exits=None,
         symbol="AAA", r=None):  # fmt: skip
    cfg = {"exits": exits if exits is not None else TIME10, "notional_inr": 100000}
    cur = c.execute(
        "INSERT INTO signals(source, strategy_id, strategy_name, symbol, as_of, reasons, planned_entry, "
        "atr14, "
        "planned_stop, planned_target, exit_config, score_weights, app_version, bars_as_of, created_at) "
        "VALUES (?,?,'n',?,?,'[]',?,?,?,?,?,'{}','x',?,'t')",
        (source, sid, symbol, flag.strftime("%Y-%m-%d"), entry, atr, stop, target, json.dumps(cfg),
         LAST.strftime("%Y-%m-%d")),
    )  # fmt: skip
    c.execute(
        "INSERT INTO signal_outcomes(signal_id, status, entry_date, exit_date, exit_reason, excess_pct, "
        "return_pct, r_multiple, days_held, updated_at) VALUES (?,?,?,?,?,?,?,?,?,'t')",
        (cur.lastrowid, status, flag.strftime("%Y-%m-%d"), exit_date, exit_reason, excess, ret, r,
         None if exit_date is None else 3),
    )  # fmt: skip
    return cur.lastrowid


def get(sym="AAA", strategy_id=None):
    with db.tx() as c:
        return decision.build_decision(c, sym, strategy_id)


def strat(c, name, enabled=1, exits=None):
    return add_strategy(c, name, exits=exits or TIME10, enabled=enabled)


def days_ago(n: int):
    return DATES[-(n + 1)]


# ---- verdicts -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "close, key",
    [
        (100.5, "buy_zone"),
        (101.0, "buy_zone"),  # exactly 0.5 ATR above entry: not "wait"
        (101.2, "wait"),
        (103.0, "wait"),  # exactly 1.5 ATR: not "extended"
        (103.2, "extended"),
        (95.5, "broken"),  # below the stop
    ],
)
def test_idea_verdict_boundaries(px, close, key):
    with db.tx() as c:
        sid = strat(c, "Quality")
        idea(c, sid)
    px(close)
    out = get()
    assert out["mode"] == "idea" and out["verdict"]["key"] == key


def test_halfway_to_target_is_extended(px):
    with db.tx() as c:
        idea(c, strat(c, "Quality"), target=104.0, stop=90.0, atr=10.0)
    px(102.5)  # x = 0.25 ATR, but past half of the 4-point run to target
    assert get()["verdict"]["key"] == "extended"


def test_closed_by_stop_within_five_days_is_broken(px):
    with db.tx() as c:
        idea(
            c,
            strat(c, "Quality"),
            status="closed",
            exit_reason="stop",
            exit_date=days_ago(2).strftime("%Y-%m-%d"),
        )
    px(100.0)
    out = get()
    assert out["verdict"]["key"] == "broken" and out["mode"] == "idea"


def test_closed_by_stop_long_ago_is_not_current(px):
    with db.tx() as c:
        idea(
            c,
            strat(c, "Quality"),
            status="closed",
            exit_reason="stop",
            exit_date=days_ago(9).strftime("%Y-%m-%d"),
        )
    px(100.0)
    assert get()["mode"] == "none"


def test_past_max_hold_is_too_old(px):
    with db.tx() as c:
        idea(c, strat(c, "Quality"), flag=days_ago(9), exits=[{"type": "time_stop", "params": {"days": 5}}])
    px(100.0)
    assert get()["verdict"]["key"] == "too_old"


def test_closed_by_time_within_five_days_is_too_old(px):
    with db.tx() as c:
        idea(c, strat(c, "Quality"), status="closed", exit_reason="time stop",
             exit_date=days_ago(1).strftime("%Y-%m-%d"))  # fmt: skip
    px(100.0)
    assert get()["verdict"]["key"] == "too_old"


def test_flagged_today_is_buy_zone(px):
    with db.tx() as c:
        idea(c, strat(c, "Quality"), flag=LAST)
    px(100.0)
    out = get()
    assert out["verdict"]["key"] == "buy_zone"
    assert out["plan"]["flagged"] == LAST.strftime("%Y-%m-%d")
    assert out["plan"]["max_hold_days"] == 10 and out["plan"]["rr"] == 2.0


def test_reason_names_the_strategy_and_numbers(px):
    with db.tx() as c:
        idea(c, strat(c, "Steady leaders"), flag=days_ago(4))
    px(101.0)
    reason = get()["verdict"]["reason"]
    assert reason.startswith("Steady leaders flagged this on ")
    assert "0.5 ATR above its entry" in reason


# ---- none -----------------------------------------------------------------------------------


def test_none_when_only_a_switched_off_strategy(px):
    with db.tx() as c:
        idea(c, strat(c, "Off", enabled=0))
    px(100.0)
    out = get()
    assert out["mode"] == "none" and out["verdict"]["key"] == "none"
    assert out["plan"] is None and out["strategy"] is None and out["also"] == []


@pytest.mark.parametrize("source", ["replay", "screen", "shortlist"])
def test_none_when_only_a_replay_screen_or_shortlist_signal(px, source):
    with db.tx() as c:
        sid = 0 if source == "shortlist" else strat(c, "Quality")
        idea(c, sid, source=source)
    px(100.0)
    assert get()["mode"] == "none"


def test_none_for_unpriced_symbol(px):
    with db.tx() as c:
        idea(c, strat(c, "Quality"))
    px(None)
    assert get()["mode"] == "none"


def test_unknown_symbol_is_none(px):
    px(100.0)
    assert get("ZZZZ") is None


# ---- leading strategy -----------------------------------------------------------------------


def _record(c, sid, excess, sym="BBB"):
    idea(c, sid, status="closed", exit_reason="target", exit_date="2026-06-01", excess=excess, ret=1.0,
         r=1.0, flag=DATES[0], symbol=sym)  # fmt: skip


def test_leader_is_the_best_live_record(px):
    with db.tx() as c:
        a = strat(c, "Alpha")
        b = strat(c, "Beta")
        _record(c, a, 1.0)
        _record(c, b, 3.0)
        idea(c, a, flag=days_ago(1))
        idea(c, b, flag=days_ago(2))
    px(100.0)
    out = get()
    assert out["strategy"]["name"] == "Beta"
    assert [x["name"] for x in out["also"]] == ["Alpha"]
    assert out["strategy"]["live"]["avg_excess_pct"] == 3.0


def test_tie_with_no_record_goes_to_lower_id(px):
    with db.tx() as c:
        a = strat(c, "Alpha")
        b = strat(c, "Beta")
        idea(c, b, flag=days_ago(1))
        idea(c, a, flag=days_ago(1))
    px(100.0)
    assert get()["strategy"]["name"] == "Alpha"


def test_tie_on_record_goes_to_more_closed_ideas(px):
    with db.tx() as c:
        a = strat(c, "Alpha")
        b = strat(c, "Beta")
        _record(c, a, 2.0)
        _record(c, b, 2.0)
        _record(c, b, 2.0, sym="CCC")
        idea(c, a, flag=days_ago(1))
        idea(c, b, flag=days_ago(1))
    px(100.0)
    assert get()["strategy"]["name"] == "Beta"


def test_strategy_override_picks_the_other_idea(px):
    with db.tx() as c:
        a = strat(c, "Alpha")
        b = strat(c, "Beta")
        _record(c, b, 3.0)
        idea(c, a, flag=days_ago(1))
        idea(c, b, flag=days_ago(2))
    px(100.0)
    out = get(strategy_id=1)
    assert out["strategy"]["id"] == 1 and out["strategy"]["name"] == "Alpha"
    assert [x["name"] for x in out["also"]] == ["Beta"]


# ---- holding --------------------------------------------------------------------------------


def open_position(c, **kw):
    row = {"symbol": "AAA", "qty": 10, "entry_date": days_ago(9).strftime("%Y-%m-%d"), "entry_price": 100.0,
           "stop": 96.0, "target": 108.0, "time_stop_date": None, "source_strategy_id": None,
           "paper": 0, "status": "open"}  # fmt: skip
    row.update(kw)
    c.execute(
        "INSERT INTO positions(symbol, qty, entry_date, entry_price, stop, target, time_stop_date, "
        "source_strategy_id, status, paper, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,'t')",
        (row["symbol"], row["qty"], row["entry_date"], row["entry_price"], row["stop"], row["target"],
         row["time_stop_date"], row["source_strategy_id"], row["status"], row["paper"]),
    )  # fmt: skip


def test_holding_stop_hit(px):
    with db.tx() as c:
        open_position(c)
    px(95.0)
    out = get()
    assert out["mode"] == "holding" and out["verdict"]["key"] == "stop_hit"
    assert out["position"]["pnl_inr"] == -50 and out["position"]["days_held"] == 9


def test_holding_target_hit(px):
    with db.tx() as c:
        open_position(c)
    px(108.5)
    assert get()["verdict"]["key"] == "target_hit"


def test_holding_exit_signal_from_the_strategys_rule(px):
    with db.tx() as c:
        sid = strat(c, "Quality", exits=RULE_EXIT + TIME10)
        open_position(c, source_strategy_id=sid)
    px(98.0)  # close < 99 fires the rule; still above the stop
    assert get()["verdict"]["key"] == "exit_signal"


def test_holding_hold_and_paper_positions_count(px):
    with db.tx() as c:
        open_position(c, paper=1)
    px(101.0)
    out = get()
    assert out["mode"] == "holding" and out["verdict"]["key"] == "hold"
    atr = float(indicators.compute("atr", bars(101.0), None, n=14).iloc[-1])  # holding ATR is today's frame
    assert out["position"]["to_stop_atr"] == pytest.approx(round((101 - 96) / atr, 2))
    assert out["position"]["to_target_atr"] == pytest.approx(round((108 - 101) / atr, 2))


def test_holding_takes_stop_and_target_from_the_strategy_idea(px):
    with db.tx() as c:
        sid = strat(c, "Quality")
        idea(c, sid, flag=days_ago(3), stop=95.0, target=110.0)
        open_position(c, stop=None, target=None, source_strategy_id=sid)
    px(101.0)
    out = get()
    assert out["position"]["stop"] == 95.0 and out["position"]["target"] == 110.0
    assert out["plan"] is not None and out["strategy"]["name"] == "Quality"


def test_holding_max_hold_from_time_stop_date(px):
    with db.tx() as c:
        open_position(c, time_stop_date="2026-12-14")  # 3 weekdays after 2026-12-11? entry is 9 bars back
    px(101.0)
    assert get()["position"]["max_hold_days"] > 0


def test_holding_without_idea_has_no_plan(px):
    with db.tx() as c:
        open_position(c)
    px(101.0)
    out = get()
    assert out["plan"] is None and out["strategy"] is None and out["mode"] == "holding"


# ---- past ideas -----------------------------------------------------------------------------


def test_past_excludes_replay_screen_shortlist_and_switched_off(px):
    with db.tx() as c:
        on = strat(c, "On")
        off = strat(c, "Off", enabled=0)
        idea(c, on, status="closed", exit_reason="target", exit_date="2026-06-01", excess=2.0, ret=3.0,
             flag=days_ago(30))  # fmt: skip
        idea(c, on, source="replay", status="closed", exit_reason="stop", exit_date="2026-06-01",
             excess=9.0, flag=days_ago(31))  # fmt: skip
        idea(c, on, source="screen", status="closed", exit_reason="stop", exit_date="2026-06-01",
             excess=9.0, flag=days_ago(32))  # fmt: skip
        idea(c, off, status="closed", exit_reason="stop", exit_date="2026-06-01", excess=9.0,
             flag=days_ago(33))  # fmt: skip
        idea(c, 0, source="shortlist", status="closed", exit_reason="stop", exit_date="2026-06-01",
             excess=9.0, flag=days_ago(34))  # fmt: skip
    px(100.0)
    rows = get()["past"]["rows"]
    assert len(rows) == 1 and rows[0]["strategy_name"] == "On"


def test_past_summary_counts(px):
    with db.tx() as c:
        s = strat(c, "On")
        idea(
            c, s, status="closed", exit_reason="target", exit_date="2026-06-01", excess=2.0, flag=days_ago(40)
        )
        idea(c, s, status="closed", exit_reason="stop", exit_date="2026-06-02", excess=-1.0,
             flag=days_ago(41))  # fmt: skip
        idea(c, s, status="open", flag=days_ago(1))
    px(100.0)
    summary = get()["past"]["summary"]
    assert summary == {"n": 3, "closed": 2, "beat": 1, "avg_excess_pct": 0.5}


def test_past_rows_have_the_contract_fields(px):
    with db.tx() as c:
        idea(c, strat(c, "On"), status="closed", exit_reason="target", exit_date="2026-06-01", excess=2.0,
             flag=days_ago(40))  # fmt: skip
    px(100.0)
    row = get()["past"]["rows"][0]
    assert set(row) == {"signal_id", "strategy_id", "strategy_name", "as_of", "entry_date", "exit_date",
                        "status", "exit_reason", "days_held", "excess_pct"}  # fmt: skip
    assert row["status"] == "closed" and row["excess_pct"] == 2.0


# ---- route ----------------------------------------------------------------------------------


def test_route_unknown_symbol_is_404(client, px):
    px(100.0)
    assert client.get("/api/symbols/ZZZZ/decision").status_code == 404


def test_route_returns_the_decision(client, px):
    with db.tx() as c:
        idea(c, strat(c, "Quality"))
    px(100.0)
    r = client.get("/api/symbols/aaa/decision?strategy=1")
    assert r.status_code == 200 and r.json()["symbol"] == "AAA" and r.json()["verdict"]["key"] == "buy_zone"
