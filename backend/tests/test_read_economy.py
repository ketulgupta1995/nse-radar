"""Reads stay small on Turso's free tier: windows applied in SQL, indexed lookups, vercel-mode memos."""

import json

import pytest

from app import config, db
from app.analytics import frames
from app.sources import registry, store
from app.sources.base import BaseSource, CapabilitySpec, IndexBar
from app.sources.store import save_index


def _src(name):
    specs = (CapabilitySpec("index", "whole", ()),)
    return type(
        name, (BaseSource,),
        {"name": name, "label": name, "description": "d", "homepage": "h", "capabilities": specs},
    )()  # fmt: skip


@pytest.fixture(autouse=True)
def _setup():
    db.init_db()
    registry.clear()
    registry.register(_src("raw"))
    registry.register(_src("adj"))
    db.set_setting("source_priority", {"index": ["raw", "adj"]})
    frames.invalidate()
    yield
    registry.clear()
    frames.invalidate()


def _plan(sql: str, args: tuple = ()) -> str:
    with db.tx() as c:
        return " | ".join(r[-1] for r in c.execute("EXPLAIN QUERY PLAN " + sql, args).fetchall())


def test_batch_and_peer_queries_use_indexes():
    assert "backtests_run" in _plan("SELECT id FROM backtests WHERE run_id=? AND kind='explore'", (1,))
    assert "backtests_parent" in _plan(
        "SELECT parent_id, MAX(id) FROM backtests WHERE kind='final' AND parent_id IN (?,?) "
        "GROUP BY parent_id",
        (1, 2),
    )
    peers = _plan("SELECT symbol FROM classification WHERE symbol<>? AND (basic_industry=? OR sector=?)",
                  ("A", "b", "s"))  # fmt: skip
    assert "classification_basic" in peers and "classification_sector" in peers


def test_load_index_window_is_relative_to_the_last_stored_day():
    days = [f"2026-0{m}-{d:02d}" for m in (7, 8, 9) for d in (1, 15)]
    with db.tx() as c:
        save_index("adj", [IndexBar("INDIA VIX", d, float(i)) for i, d in enumerate(days)], c)
        save_index("raw", [IndexBar("INDIA VIX", "2026-09-15", 99.0)], c)
    s = frames.load_index("INDIA VIX", 31)  # stale series: still the last 31 days of what is stored
    assert [d.date().isoformat() for d in s.index] == ["2026-08-15", "2026-09-01", "2026-09-15"]
    assert s.iloc[-1] == 99.0 and s.attrs["source"] == "raw"
    assert frames.load_index("NIFTY 50", 31).empty


def test_last_index_dates_one_query():
    with db.tx() as c:
        bars = [IndexBar("NIFTY 500", "2026-10-02", 1.0), IndexBar("INDIA VIX", "2026-10-01", 2.0)]
        save_index("adj", bars, c)
        assert store.last_index_dates("adj", c) == {"NIFTY 500": "2026-10-02", "INDIA VIX": "2026-10-01"}
        assert store.last_index_dates("raw", c) == {}


def test_memo_skips_values_that_are_still_changing(monkeypatch):
    monkeypatch.setattr(config, "RUNTIME", "vercel")
    calls = []

    def fn():
        calls.append(1)
        return len(calls)

    assert frames.memo("k1", fn, keep=lambda v: v >= 2) == 1  # not kept
    assert frames.memo("k1", fn, keep=lambda v: v >= 2) == 2  # kept
    assert frames.memo("k1", fn, keep=lambda v: v >= 2) == 2 and len(calls) == 2


def test_setting_is_memoised_in_vercel_mode(monkeypatch):
    monkeypatch.setattr(config, "RUNTIME", "vercel")
    assert frames.setting("sector_snapshot") is None
    db.set_setting("sector_snapshot", {"at": "x"})
    assert frames.setting("sector_snapshot") is None  # cached until the TTL / invalidate()
    frames.invalidate()
    assert frames.setting("sector_snapshot") == {"at": "x"}


def _insert(name, run_id, status="done"):
    trades = [{"exit_date": f"2025-{m:02d}-10", "pnl_pct": 1.0} for m in range(1, 9) for _ in range(5)]
    with db.tx() as c:
        c.execute(
            "INSERT INTO backtests(name, config, status, kind, run_id, trades, created_at) "
            "VALUES (?,?,?,'explore',?,?,'x')",
            (name, "{}", status, run_id, json.dumps(trades)),
        )


def test_walk_forward_caches_only_a_finished_batch(client, monkeypatch):
    monkeypatch.setattr(config, "RUNTIME", "vercel")
    _insert("a", 5)
    _insert("b", 5)
    _insert("c", 5, status="running")
    assert client.get("/api/backtests/batch/5/walk-forward?look=2").json()["configs"] == 2
    with db.tx() as c:
        c.execute("UPDATE backtests SET status='done' WHERE name='c'")
    assert client.get("/api/backtests/batch/5/walk-forward?look=2").json()["configs"] == 3  # re-read
    with db.tx() as c:
        c.execute("DELETE FROM backtests WHERE name='c'")
    assert client.get("/api/backtests/batch/5/walk-forward?look=3").json()["configs"] == 3  # cached


def test_explore_count_reads_only_explore_rows_through_the_index():
    plan = _plan("SELECT config FROM backtests WHERE kind='explore' AND id<=?", (5,))
    assert "backtests_kind" in plan


def test_backtest_poll_carries_its_run_and_the_list_is_capped(client):
    with db.tx() as c:
        run_id = c.execute(
            "INSERT INTO job_runs(job, trigger, status, queued_at) VALUES ('backtest','manual','running','x')"
        ).lastrowid
        for i in range(3):
            c.execute(
                "INSERT INTO backtests(name, config, status, kind, run_id, created_at) "
                "VALUES (?, '{}', ?, 'explore', ?, 'x')",
                (f"b{i}", "running" if i == 2 else "done", run_id),
            )
    live = client.get("/api/backtests/3").json()
    assert live["run"]["id"] == run_id and live["run"]["items_failed"] == []
    assert client.get("/api/backtests/1").json()["run"] is None  # finished: no run lookup
    assert [b["id"] for b in client.get("/api/backtests?limit=2").json()] == [3, 2]
    assert len(client.get("/api/backtests").json()) == 3


def test_run_poll_reads_only_failed_items():
    plan = _plan("SELECT key, detail FROM job_items WHERE run_id=? AND status='failed' ORDER BY key", (1,))
    assert "job_items_failed" in plan
