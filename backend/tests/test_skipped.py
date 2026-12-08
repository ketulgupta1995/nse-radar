"""Ideas you skipped (N049, SPEC §20.1): star log, grading, bought override, API."""

import importlib.util
import sqlite3
from pathlib import Path

import pandas as pd
import pytest
from test_positions import seed

from app import db
from app.analytics import frames
from app.jobs.defs import skipped_track
from app.signals import skipped
from app.sources.base import Bar
from app.sources.store import save_bars

REF = "2026-11-02"


def frame(rows: list[tuple[float, float, float, float]], ref_close: float = 100.0) -> pd.DataFrame:
    """A frame with the ref bar (close `ref_close`) then one bar per (open, high, low, close)."""
    days = pd.bdate_range(REF, periods=len(rows) + 1)
    data = [(ref_close, ref_close, ref_close, ref_close), *rows]
    return pd.DataFrame(data, index=days, columns=["open", "high", "low", "close"])


def row(entry=101.0, stop=95.0, target=110.0, ref_close=100.0) -> dict:
    return {
        "ref_date": REF,
        "ref_close": ref_close,
        "plan_entry": entry,
        "plan_stop": stop,
        "plan_target": target,
    }


FLAT = (100.0, 100.5, 99.5, 100.0)


def test_breakout_entry_then_target():
    g = skipped.grade(frame([FLAT, (100, 102, 99.5, 101.5), (102, 111, 101, 109)]), row())
    assert g["outcome"] == "target" and g["entry_fill"] == 101 and g["exit_price"] == 110
    assert g["return_pct"] == pytest.approx(8.91) and g["entry_date"] == "2026-11-04"
    assert g["exit_date"] == "2026-11-05"


def test_gap_fills_use_the_open():
    g = skipped.grade(frame([(103, 104, 102, 103), (112, 113, 111, 112)]), row())
    assert g["entry_fill"] == 103 and g["exit_price"] == 112 and g["outcome"] == "target"
    g = skipped.grade(frame([(103, 104, 102, 103), (90, 91, 89, 90)]), row())
    assert g["outcome"] == "stop" and g["exit_price"] == 90  # gapped through the stop


def test_dip_entry_and_stop_checked_before_target():
    plan = row(entry=97, stop=93, target=105)  # below the reference close: a dip buy
    g = skipped.grade(frame([(99, 99.5, 96, 97)]), plan)
    assert g["outcome"] == "open" and g["entry_fill"] == 97 and g["exit_date"] is None
    g = skipped.grade(frame([(99, 99.5, 96, 97), (97, 106, 92, 100)]), plan)
    assert g["outcome"] == "stop" and g["exit_price"] == 93  # both touched in one bar: the stop wins


def test_waiting_not_reached_pending_and_no_plan():
    assert skipped.grade(frame([FLAT] * 3), row())["outcome"] == "waiting"
    assert skipped.grade(frame([FLAT] * skipped.ENTRY_DAYS), row())["outcome"] == "not_reached"
    assert skipped.grade(frame([]), row())["outcome"] == "pending"
    assert skipped.grade(frame([FLAT]), row(entry=None))["outcome"] == "no_plan"
    empty = pd.DataFrame(columns=["open", "high", "low", "close"], index=pd.DatetimeIndex([]))
    assert skipped.grade(empty, row())["outcome"] == "no_data"


def test_times_out_after_the_holding_period():
    g = skipped.grade(frame([(100, 101.5, 99, 101)] + [(101, 102, 100, 101.2)] * skipped.HOLD_DAYS), row())
    assert g["outcome"] == "timed_out" and g["exit_price"] == pytest.approx(101.2)


def test_a_later_split_keeps_the_plan_scale():
    """After a 1:2 split the frame shows half prices; ref_close (100) scales them back."""
    g = skipped.grade(frame([(50, 51, 49.8, 50.8), (51, 55.5, 50.5, 55)], ref_close=50), row())
    assert g["outcome"] == "target" and g["entry_fill"] == 101 and g["exit_price"] == 110


def test_summary_counts():
    rows = [{"outcome": o, "return_pct": r} for o, r in
            [("target", 9.0), ("stop", -6.0), ("not_reached", None), ("open", 1.0), ("bought", None),
             ("pending", None), ("no_plan", None)]]  # fmt: skip
    s = skipped.summary(rows)
    assert s["skipped"] == 4 and s["target"] == 1 and s["stop"] == 1 and s["bought"] == 1
    assert s["finished"] == 2 and s["avg_return_pct"] == 1.5


def add_bars(rows: list[tuple[float, float, float, float]]) -> None:
    days = pd.bdate_range("2026-10-29", periods=len(rows))  # the seed's 20 bars end on 2026-10-28
    with db.tx() as c:
        save_bars(
            "raw", [Bar("AAA", d.strftime("%Y-%m-%d"), *r, 1000) for d, r in zip(days, rows, strict=True)], c
        )
    frames.invalidate()


def logged() -> list[dict]:
    with db.tx() as c:
        return [dict(r) for r in c.execute("SELECT * FROM star_log ORDER BY id")]


class Ctx:
    def set_total(self, n):
        pass

    def check_stop(self):
        pass

    def item(self, *a):
        pass


def watch(client, plan=(101, 95, 110)) -> None:
    client.post("/api/watchlist", json={"symbol": "AAA"})
    client.patch(
        "/api/watchlist/AAA", json={"plan": dict(zip(("entry", "stop", "target"), plan, strict=True))}
    )


def test_star_logs_frozen_plan_and_same_evening_unstar_forgets_it(client):
    seed()
    watch(client)
    client.patch("/api/watchlist/AAA", json={"starred": True})
    (r,) = logged()
    assert (r["ref_date"], r["ref_close"], r["plan_entry"], r["outcome"]) == (
        "2026-10-28",
        100,
        101,
        "pending",
    )
    client.patch("/api/watchlist/AAA", json={"plan": {"entry": 102, "stop": 95, "target": 110}})
    assert logged()[0]["plan_entry"] == 102  # still pending: the edit replaces the frozen copy
    client.patch("/api/watchlist/AAA", json={"starred": False})
    assert logged() == []


def test_job_grades_and_a_later_unstar_keeps_the_row(client):
    seed()
    watch(client)
    client.patch("/api/watchlist/AAA", json={"starred": True})
    add_bars([(100, 102, 99.5, 101.5), (102, 111, 101, 109)])
    assert skipped_track.run(Ctx()) == "1 target"  # type: ignore[arg-type]
    client.patch("/api/watchlist/AAA", json={"starred": False})
    (r,) = logged()
    assert r["outcome"] == "target" and r["unstarred_at"] is not None
    body = client.get("/api/trades/skipped").json()
    assert body["summary"]["skipped"] == 1 and body["summary"]["target"] == 1
    assert body["rows"][0]["symbol"] == "AAA" and body["rows"][0]["return_pct"] == pytest.approx(8.91)
    assert skipped_track.run(Ctx()) == "nothing to grade"  # type: ignore[arg-type]


def test_a_bought_star_is_not_a_skipped_idea(client):
    seed()
    watch(client)
    client.patch("/api/watchlist/AAA", json={"starred": True})
    client.post("/api/positions/quick", json={"symbol": "AAA", "qty": 5})
    add_bars([(100, 102, 99.5, 101.5)])
    skipped.update_all()
    assert logged()[0]["outcome"] == "bought"
    assert client.get("/api/trades/skipped").json()["summary"]["skipped"] == 0


def test_removing_a_starred_stock_dates_the_unstar(client):
    seed()
    watch(client)
    client.patch("/api/watchlist/AAA", json={"starred": True})
    add_bars([FLAT])  # a bar after the star exists now, so the row is kept
    client.delete("/api/watchlist/AAA")
    assert logged()[0]["unstarred_at"] is not None


def test_migration_025_logs_current_stars():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        "CREATE TABLE watchlist (symbol TEXT PRIMARY KEY, added_at TEXT, note TEXT, strategy_id INTEGER, "
        "plan_entry REAL, plan_stop REAL, plan_target REAL, starred INTEGER NOT NULL DEFAULT 0)"
    )
    conn.execute(
        "INSERT INTO watchlist VALUES ('AAA','x',NULL,3,100,90,120,1), ('BBB','x',NULL,NULL,NULL,NULL,NULL,0)"
    )
    path = Path(db.__file__).parent / "migrations" / "025_star_log.py"
    spec = importlib.util.spec_from_file_location("m025", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    mod.migrate(conn)
    mod.migrate(conn)  # rerun-safe
    rows = conn.execute("SELECT symbol, strategy_id, plan_entry, ref_close, outcome FROM star_log").fetchall()
    assert [tuple(r) for r in rows] == [("AAA", 3, 100.0, None, "pending")]


def test_direction_follows_the_strategy_style():
    """A breakout already past its buy price fills at the next open; so does a dip plan already below it."""
    past = row(entry=98, stop=92, target=110) | {"style": "breakout"}
    g = skipped.grade(frame([(100.5, 101, 99.5, 100)]), past)
    assert g["outcome"] == "open" and g["entry_fill"] == 100.5  # not "waiting" for a dip to 98
    dip = row(entry=102, stop=95, target=110) | {"style": "pullback"}
    g = skipped.grade(frame([(100.5, 101, 99.5, 100)]), dip)
    assert g["entry_fill"] == 100.5  # already below its dip level: bought at the open
    assert (
        skipped.grade(frame([FLAT]), row(entry=98, stop=92, target=110))["outcome"] == "waiting"
    )  # no strategy
