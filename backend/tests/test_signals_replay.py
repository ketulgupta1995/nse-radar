import json
from datetime import date

import pandas as pd
import pytest
from strategy_util import add_strategy

from app import db, timeutil
from app.analytics import frames
from app.signals import outcome, replay, track
from app.sources import registry
from app.sources.base import Bar, BaseSource, CapabilitySpec, IndexBar
from app.sources.store import save_bars, save_index

DAYS = [d.date().isoformat() for d in pd.bdate_range(end="2026-11-16", periods=300)]
LOGGED = ["2026-11-09", "2026-11-10", "2026-11-11"]
RULE = {"all": [{"left": {"ind": "close"}, "op": ">", "right": {"value": 150}}]}
ONE_DAY = [{"type": "time_stop", "params": {"days": 1}}]


def price(sym: str, day: str) -> float:
    """S00 jumps above 150 on 11-10 and stays; S01 jumps on 11-11; the rest stay flat."""
    jump = {"S00": "2026-11-10", "S01": "2026-11-11"}.get(sym)
    return 200.0 if jump and day >= jump else 100.0


@pytest.fixture
def world(client, monkeypatch):
    monkeypatch.setattr(timeutil, "today", lambda: date(2026, 11, 16))
    registry.clear()
    caps = (CapabilitySpec("bars", "by_symbol", (), adjusted=True), CapabilitySpec("index", "whole", ()))
    registry.register(type("px", (BaseSource,), {"name": "px", "label": "px", "description": "d",
                                                 "homepage": "h", "capabilities": caps})())  # fmt: skip
    with db.tx() as c:
        c.execute("DELETE FROM strategies")
        for sym in ("S00", "S01", "S02"):
            c.execute("INSERT INTO symbols(symbol, name, in_universe) VALUES (?,?,1)", (sym, sym))
            save_bars("px", [Bar(sym, d, p := price(sym, d), p + 1, p - 1, p, 1000.0) for d in DAYS], c)
        save_index("px", [IndexBar(frames.INDEX_NAME, d, 1000.0) for d in DAYS], c)
        for d in LOGGED:
            c.execute("INSERT INTO signal_days(as_of, logged, run_at) VALUES (?,0,'t')", (d,))
        sid = add_strategy(c, "Swing one", RULE, style="breakout", exits=ONE_DAY, origin="swing")
    frames.invalidate()
    yield sid
    registry.clear()
    frames.invalidate()


def replayed():
    with db.tx() as c:
        return [tuple(r) for r in c.execute(
            "SELECT symbol, as_of, source, app_version FROM signals ORDER BY as_of, symbol")]  # fmt: skip


def test_replay_inserts_new_matches_on_logged_days_and_is_idempotent(world):
    assert replay.replay() == {"strategies": 1, "inserted": 2}
    assert replayed() == [
        ("S00", "2026-11-10", "replay", "replay"),
        ("S01", "2026-11-11", "replay", "replay"),
    ]
    assert replay.replay() == {"strategies": 1, "inserted": 0}  # again: nothing new
    assert len(replayed()) == 2
    with db.tx() as c:
        row = dict(c.execute("SELECT * FROM signals WHERE symbol='S00'").fetchone())
    assert row["strategy_id"] == world and row["strategy_name"] == "Swing one" and row["rank"] is None
    assert json.loads(row["exit_config"])["exits"] == ONE_DAY and row["planned_entry"] == 200.0


def test_replay_stops_before_the_first_live_signal_of_the_strategy(world):
    with db.tx() as c:
        c.execute(
            "INSERT INTO signals(source, strategy_id, symbol, as_of, reasons, planned_entry, atr14, "
            "planned_stop, planned_target, exit_config, score_weights, app_version, bars_as_of, created_at) "
            "VALUES ('strategy',?,'S02','2026-11-11','[]',100,2,96,108,'{}','{}','x','2026-11-11','t')",
            (world,),
        )
    assert replay.replay()["inserted"] == 1  # S00 on 11-10 only; 11-11 is covered by the live run
    assert [r[:2] for r in replayed() if r[2] == "replay"] == [("S00", "2026-11-10")]


def test_replay_stops_for_every_swing_strategy_once_any_went_live(world):
    """A strategy with no live match yet must not get replay rows on days the live run covered."""
    with db.tx() as c:
        other = add_strategy(c, "Swing two", RULE, exits=ONE_DAY, origin="swing")
        c.execute(
            "INSERT INTO signals(source, strategy_id, symbol, as_of, reasons, planned_entry, atr14, "
            "planned_stop, planned_target, exit_config, score_weights, app_version, bars_as_of, created_at) "
            "VALUES ('strategy',?,'S02','2026-11-11','[]',100,2,96,108,'{}','{}','x','2026-11-11','t')",
            (other,),
        )
    replay.replay()
    rows = [r[:2] for r in replayed() if r[2] == "replay"]
    assert rows == [("S00", "2026-11-10"), ("S00", "2026-11-10")]  # one per strategy, nothing on 11-11


def test_replay_ignores_non_swing_but_keeps_switched_off_strategies(world):
    with db.tx() as c:
        add_strategy(c, "Old screen", RULE, origin="screen", exits=ONE_DAY)
        add_strategy(c, "Off", RULE, origin="swing", enabled=0, exits=ONE_DAY)
    assert replay.replay()["strategies"] == 2  # switched off still builds its record (§22)


def test_replayed_rows_are_counted_in_replayed_n_not_n(world):
    replay.replay()
    outcome.update_outcomes()
    with db.tx() as c:
        live = track.track_record(c, [world])[world]["live"]
    assert live["n"] == 0 and live["replayed_n"] == 2
