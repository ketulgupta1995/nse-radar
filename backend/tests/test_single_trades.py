import pandas as pd
import pytest

from app import db, timeutil
from app.analytics import frames
from app.backtest import single
from app.sources.base import Bar
from app.sources.store import save_bars

FREE = {"brokerage_pct": 0, "brokerage_cap_inr": 0, "stt_pct": 0, "exchange_pct": 0, "sebi_pct": 0,
        "stamp_buy_pct": 0, "gst_pct": 0, "dp_charge_inr": 0, "slippage_pct": 0}  # fmt: skip
SIGNAL = {"all": [{"left": {"ind": "close"}, "op": ">", "right": {"value": 100}}]}  # only bar 20 closes above
ALWAYS = {"all": [{"left": {"ind": "close"}, "op": ">", "right": {"value": 0}}]}
STOP5 = {"type": "stop_pct", "params": {"pct": 5}}
TARGET10 = {"type": "target_pct", "params": {"pct": 10}}
FLAT = (100, 101, 99, 99.5)  # o, h, l, c: a quiet bar that never fires SIGNAL


def frame(after: list[tuple], pre: int = 20) -> pd.DataFrame:
    """`pre` quiet bars, the signal bar (closes at 105), the entry bar (opens at 100), then `after`."""
    rows = [(100, 101, 99, 100)] * pre + [(100, 106, 99, 105), FLAT, *after]
    idx = pd.bdate_range("2026-01-01", periods=len(rows))
    return pd.DataFrame(rows, index=idx, columns=["open", "high", "low", "close"]).assign(volume=1000.0)


def run(after, exits, rule=SIGNAL, model=FREE):
    return single.trades_on(frame(after), rule, exits, cost_model=model)


def test_stop_hit_fills_at_the_stop():
    t = run([(99, 100, 94, 96)], [STOP5, TARGET10])[0]
    assert (t["reason"], t["exit"], t["entry"]) == ("stop", 95.0, 100.0)
    assert t["pnl_pct"] == pytest.approx(-5.0)
    assert (t["stop"], t["target"]) == (95.0, 110.0)
    assert t["entry_date"] == "2026-01-30" and t["exit_date"] == "2026-02-02" and t["days"] == 1


def test_target_hit_fills_at_the_target():
    t = run([(101, 111, 100, 108)], [STOP5, TARGET10])[0]
    assert (t["reason"], t["exit"]) == ("target", 110.0)
    assert t["pnl_pct"] == pytest.approx(10.0)


def test_stop_beats_target_on_the_same_bar():
    t = run([(100, 112, 94, 100)], [TARGET10, STOP5])[0]
    assert t["reason"] == "stop"


def test_gap_through_the_stop_fills_at_the_open():
    t = run([(90, 92, 89, 91)], [STOP5, TARGET10])[0]
    assert (t["reason"], t["exit"]) == ("stop", 90.0)
    assert t["pnl_pct"] == pytest.approx(-10.0)


def test_time_stop_sells_at_the_next_open():
    quiet = [FLAT] * 3  # entry bar is day 0; day 3's close schedules the sale
    t = run([*quiet, (102, 103, 101, 102)], [{"type": "time_stop", "params": {"days": 3}}, STOP5])[0]
    assert t["reason"] == "time stop"
    assert t["exit"] == 102.0 and t["days"] == 4
    assert t["stop"] == 95.0 and t["target"] is None


def test_unfinished_trade_is_shown_at_the_last_close():
    t = run([FLAT], [STOP5, TARGET10])[0]
    assert (t["reason"], t["exit"]) == ("still open", 99.5)


def test_costs_reduce_the_result(client):
    free = run([(101, 111, 100, 108)], [STOP5, TARGET10])[0]
    real = single.trades_on(
        frame([(101, 111, 100, 108)]), SIGNAL, [STOP5, TARGET10], cost_model=db.get_setting("cost_model")
    )[0]
    assert real["pnl_pct"] < free["pnl_pct"] - 0.1
    assert real["entry"] > 100  # slippage on the buy


def test_one_position_at_a_time():
    rows = [(100, 101, 99, 100 + (i % 3)) for i in range(60)]
    f = pd.DataFrame(
        rows, index=pd.bdate_range("2026-01-01", periods=60), columns=["open", "high", "low", "close"]
    )
    f["volume"] = 1000.0
    trades = single.trades_on(f, ALWAYS, [{"type": "time_stop", "params": {"days": 5}}], cost_model=FREE)
    assert len(trades) >= 5
    for a, b in zip(trades, trades[1:], strict=False):
        assert b["entry_date"] >= a["exit_date"]
    assert all(t["days"] == 6 for t in trades[:-1])


def test_rule_exit_waits_for_the_close_signal():
    rule_exit = {"type": "rule_exit", "params": {"rule": {"all": [
        {"left": {"ind": "close"}, "op": "<", "right": {"value": 99}}]}}}  # fmt: skip
    t = run([FLAT, (100, 100, 97, 98), (96, 97, 95, 96)], [rule_exit])[0]
    assert (t["reason"], t["exit"]) == ("exit rule", 96.0)


def test_too_short_a_frame_has_no_trades():
    assert single.trades_on(frame([], pre=0).iloc[:1], SIGNAL, [STOP5], cost_model=FREE) == []


def test_open_trade_is_flagged():
    t = run([FLAT, FLAT], [STOP5, TARGET10])[-1]
    assert t["open"] is True and t["reason"] == "still open"
    done = run([(99, 100, 94, 96)], [STOP5, TARGET10])[0]
    assert done["open"] is False


def test_buy_signal_on_the_last_close_when_flat():
    rows = [(100, 101, 99, 100)] * 20 + [(100, 106, 99, 105)]  # the rule fires on the very last bar
    idx = pd.bdate_range("2026-01-01", periods=len(rows))
    f = pd.DataFrame(rows, index=idx, columns=["open", "high", "low", "close"])
    trades = single.trades_on(f, SIGNAL, [STOP5], cost_model=FREE)
    assert trades == []
    assert single.buy_signal(f, SIGNAL, trades) == {"date": "2026-01-29", "close": 105.0}
    assert single.buy_signal(f.iloc[:-1], SIGNAL, []) is None  # no signal on a quiet close


def test_no_buy_signal_while_holding():
    f = frame([FLAT])
    trades = single.trades_on(f, ALWAYS, [STOP5], cost_model=FREE)
    assert trades[-1]["open"]
    assert single.buy_signal(f, ALWAYS, trades) is None


def test_bench_is_only_needed_for_index_rules():
    rs = {"all": [{"left": {"ind": "rel_strength", "params": {"n": 63}}, "op": ">", "right": {"value": 0}}]}
    assert single.uses_bench(rs, [STOP5])
    assert not single.uses_bench(SIGNAL, [STOP5])
    assert single.uses_bench(SIGNAL, [{"type": "rule_exit", "params": {"rule": rs}}])


# ---- the route -----------------------------------------------------------------------------

DAYS = [d.date().isoformat() for d in pd.bdate_range(end="2026-11-06", periods=300)]


@pytest.fixture
def stock(client, monkeypatch):
    monkeypatch.setattr(timeutil, "today", lambda: pd.Timestamp("2026-11-09").date())
    with db.tx() as c:
        c.execute("INSERT INTO symbols(symbol, name, in_universe) VALUES ('AAA','A',1)")
        c.execute("INSERT INTO symbols(symbol, name, in_universe) VALUES ('EMPTY','E',1)")
        save_bars("px", [Bar("AAA", d, p := 100 + i * 0.5 + (i % 7), p + 2, p - 2, p, 1000.0)
                         for i, d in enumerate(DAYS)], c)  # fmt: skip
    frames.invalidate()


def test_route_returns_trades_and_summary(stock, client):
    r = client.get("/api/prices/aaa/strategy-trades?preset=breakout20")
    assert r.status_code == 200
    body = r.json()
    assert body["preset"] == "breakout20"
    s = body["summary"]
    assert s["trades"] == len(body["trades"])
    for t in body["trades"]:
        assert set(t) == {
            "entry_date",
            "entry",
            "exit_date",
            "exit",
            "reason",
            "stop",
            "target",
            "pnl_pct",
            "days",
            "open",
        }
    assert "signal" in body
    if s["trades"]:
        assert s["total_pct"] == pytest.approx(sum(t["pnl_pct"] for t in body["trades"]), abs=0.05)


def test_route_unknown_preset_or_symbol_is_404(stock, client):
    assert client.get("/api/prices/AAA/strategy-trades?preset=nope").status_code == 404
    assert client.get("/api/prices/ZZZ/strategy-trades?preset=breakout20").status_code == 404
    r = client.get("/api/prices/EMPTY/strategy-trades?preset=breakout20")
    assert r.status_code == 200 and r.json()["summary"]["trades"] == 0
