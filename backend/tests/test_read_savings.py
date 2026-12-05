"""Turso bills every row read: job counters, cached newest day / health counts, index-friendly filters."""

import pytest

from app import bardb, config, db
from app.analytics import frames
from app.jobs.context import JobContext
from app.sources.base import Bar
from app.sources.store import save_bars


@pytest.fixture(autouse=True)
def fresh_db():
    db.init_db()
    frames.invalidate()
    yield
    frames.invalidate()


def _run_id() -> int:
    with db.tx() as c:
        c.execute(
            "INSERT INTO job_runs(job, trigger, status, queued_at) VALUES ('noop','manual','running','x')"
        )
        return c.execute("SELECT MAX(id) FROM job_runs").fetchone()[0]


def _counters(rid: int) -> tuple:
    with db.read() as c:
        row = c.execute("SELECT ok, skipped, failed, done FROM job_runs WHERE id=?", (rid,)).fetchone()
    return tuple(row)


def test_item_counters_follow_status_changes_and_resumed_runs():
    rid = _run_id()
    ctx = JobContext(rid, {}, "noop")
    ctx.item("a", "ok")
    ctx.item("b", "failed", "boom")
    ctx.item("a", "skipped")  # same key again: moves from ok to skipped
    assert _counters(rid) == (0, 1, 1, 2)
    again = JobContext(rid, {}, "noop")  # a resumed run starts from the items already stored
    again.item("c", "ok")
    assert _counters(rid) == (1, 1, 1, 3)


def _bars(day: str) -> list[Bar]:
    return [Bar("AAA", day, 10, 11, 9, 10, 100.0), Bar("BBB", day, 20, 21, 19, 20, 100.0)]


def test_bars_saves_keep_the_newest_day_and_never_lower_it():
    with db.tx() as c:
        save_bars("raw", _bars("2026-11-10"), c)
        save_bars("raw", _bars("2026-11-12"), c)
        save_bars("raw", _bars("2026-11-11"), c)  # a backfill of an older day
        save_bars("adj", _bars("2026-11-09"), c)
    with db.read() as c:
        assert bardb.cached_last_days(c) == {"raw": 20261112, "adj": 20261109}


def test_housekeeping_stores_coverage_and_health_counts(monkeypatch):
    from app.api import data
    from app.jobs.defs import housekeeping

    with db.tx() as c:
        save_bars("raw", _bars("2026-11-10"), c)
        save_bars("raw", _bars("2026-11-12"), c)
    housekeeping._save_bar_counts()
    housekeeping._save_data_counts()
    with db.read() as c:
        assert bardb.cached_coverage(c) == {
            "raw": {"symbols": 2, "first_date": 20261110, "last_date": 20261112}
        }
    assert db.get_setting(data.COUNTS_KEY)["symbols"] >= 0


def test_vercel_reads_the_cached_values_not_the_bars(monkeypatch):
    from app.api import data, jobs

    with db.tx() as c:
        save_bars("raw", _bars("2026-11-12"), c)
    db.set_setting(bardb.COVERAGE_KEY, {
        "at": "x", "rows": {"raw": 2},
        "sources": {"raw": {"symbols": 2, "first_date": 20261112, "last_date": 20261112}},
    })  # fmt: skip
    counts = {
        "symbols": 7, "universe": 5, "unparsed_actions": 0, "fundamentals": {"merged": 0}, "quarters": {},
    }  # fmt: skip
    db.set_setting(data.COUNTS_KEY, counts)
    monkeypatch.setattr(config, "RUNTIME", "vercel")
    monkeypatch.setattr(bardb, "LAST_DAY_SQL", "SELECT no_such_column FROM bars")  # must not run
    monkeypatch.setattr(data, "_BARS_SQL", "SELECT no_such_column FROM bars")
    assert jobs._last_trading_date() == "2026-11-12"
    health = data._health()
    assert health["symbols"] == 7 and health["universe"] == 5
    assert health["bars"] == {"raw": {"symbols": 2, "last_date": "2026-11-12"}}


def test_since_visit_skips_the_visit_second_like_before():
    from app.api import dashboard

    with db.tx() as c:
        for i, at in enumerate(["2026-12-01T10:00:00+05:30", "2026-12-01T10:00:01+05:30"]):
            c.execute(
                "INSERT INTO alerts(kind, message, dedupe_key, created_at) VALUES ('k', 'm', ?, ?)",
                (f"d{i}", at),
            )
        out = dashboard._since(c, "2026-12-01T10:00:00.123+05:30", [])
    assert [a["created_at"] for a in out["alerts"]] == ["2026-12-01T10:00:01+05:30"]


def test_vercel_heals_missing_snapshots_once_and_stores_them(monkeypatch):
    """A DB whose housekeeping snapshot predates `sources` (and has no newest days or health counts):
    the first Vercel request computes and stores them; later ones read the stored rows only."""
    from app.api import data, jobs

    with db.tx() as c:
        save_bars("raw", _bars("2026-11-10"), c)
        save_bars("raw", _bars("2026-11-12"), c)
        c.execute("DELETE FROM settings WHERE key=?", (bardb.LAST_DAY_KEY,))
    db.set_setting(bardb.COVERAGE_KEY, {"at": "x", "rows": {"raw": 4}})  # the old shape
    monkeypatch.setattr(config, "RUNTIME", "vercel")
    assert jobs._last_trading_date() == "2026-11-12"
    with db.read() as c:
        assert bardb.cached_last_days(c) == {"raw": 20261112}
        cov = {"raw": {"symbols": 2, "first_date": 20261110, "last_date": 20261112}}
        assert bardb.cached_coverage(c) == cov
        assert not bardb.snapshot_stale(c)
    assert db.get_setting(bardb.COVERAGE_KEY)["rows"] == {"raw": 4}  # housekeeping's row count kept
    data._health()
    assert db.get_setting(data.COUNTS_KEY)["symbols"] >= 0
    frames.invalidate()
    for name in ("LAST_DAY_SQL", "COVERAGE_LIGHT_SQL"):
        monkeypatch.setattr(bardb, name, "SELECT no_such_column FROM bars")  # must not run again
    monkeypatch.setattr(data, "_BARS_SQL", "SELECT no_such_column FROM bars")
    monkeypatch.setattr(data, "slow_counts", lambda c: pytest.fail("counted again"))
    assert jobs._last_trading_date() == "2026-11-12"
    assert data._health()["bars"] == {"raw": {"symbols": 2, "last_date": "2026-11-12"}}
