"""The evening build (SPEC §22.9): wait for NSE's files, then run every evening step once, in order."""

from datetime import date, datetime

import pytest

from app import config, db, timeutil
from app.jobs import registry as jobs_registry
from app.jobs import runner
from app.jobs.defs import evening_build as eb
from app.sources import jobs as sj
from app.sources import registry
from app.sources.base import Bar, BaseSource, CapabilitySpec, IndexBar, JobVariant, NotFound

MON = date(2026, 11, 9)
STATE: dict = {"bars_up_to": "", "index_up_to": "", "calls": [], "steps": [], "fail": set()}


class FakeBhav(BaseSource):
    name, label, description, homepage = "fakebhav", "Fake bhav", "by-date prices", "h"
    capabilities = (
        CapabilitySpec(
            "bars",
            "by_date",
            (JobVariant(suffix="daily", params={"recent_days": 3, "not_before": "17:30"}, refresh=True),),
            history_start="2026-11-01",
        ),
    )

    def bars_for_date(self, d):
        STATE["calls"].append(("bars", d.isoformat()))
        if d.isoformat() > STATE["bars_up_to"]:
            raise NotFound("no file")
        return [Bar("AAA", d.isoformat(), 1, 2, 1, 2)]


class FakeIndex(BaseSource):
    name, label, description, homepage = "fakeidx", "Fake index", "index closes", "h"
    capabilities = (CapabilitySpec("index", "whole", (JobVariant(refresh=True, min_age_hours=0),)),)

    def index_bars(self, index_name, start):
        STATE["calls"].append(("index", index_name))
        if index_name != eb.INDEX_NAME:
            raise NotFound("only the benchmark")
        days = ["2026-11-05", "2026-11-06", "2026-11-09", "2026-11-10"]
        return [IndexBar(index_name, d, 1000.0) for d in days if d <= STATE["index_up_to"]]


def _step(name):
    def fn(ctx):
        STATE["steps"].append(name)
        if name in STATE["fail"]:
            raise RuntimeError("boom")
        return "ok"

    return fn


@pytest.fixture(autouse=True)
def _world():
    db.init_db()
    registry.clear()
    saved = dict(jobs_registry._JOBS)
    jobs_registry._JOBS.clear()
    STATE.update(bars_up_to="", index_up_to="", calls=[], steps=[], fail=set())
    for cls in (FakeBhav, FakeIndex):
        registry.register(cls())
    sj.register_source_jobs()
    for name in eb.STEPS:
        jobs_registry.register(jobs_registry.JobDef(name, name, "stub", _step(name), {"kind": "manual"}))
    jobs_registry.register(jobs_registry.JobDef("evening_build", "e", "", eb.run, {"kind": "manual"}))
    with db.tx() as c:
        c.execute("DELETE FROM settings WHERE key=?", (eb.SETTING,))
    yield
    registry.clear()
    jobs_registry._JOBS.clear()
    jobs_registry._JOBS.update(saved)


def at(monkeypatch, day: date, hh: int, mm: int = 0):
    when = datetime(day.year, day.month, day.day, hh, mm, tzinfo=config.TZ)
    monkeypatch.setattr(timeutil, "now", lambda: when)


def build(**params) -> str:
    rid = runner.enqueue("evening_build", params=params)
    assert runner.run_one() == rid
    with db.tx() as c:
        return c.execute("SELECT status, message FROM job_runs WHERE id=?", (rid,)).fetchone()["message"]


@pytest.mark.parametrize(
    ("when", "want"),
    [
        (datetime(2026, 11, 9, 17, 29), "2026-11-06"),  # Monday before the cutoff: last Friday
        (datetime(2026, 11, 9, 17, 30), "2026-11-09"),
        (datetime(2026, 11, 10, 8, 0), "2026-11-09"),  # next morning: yesterday
        (datetime(2026, 11, 14, 19, 0), "2026-11-13"),  # Saturday: Friday
        (datetime(2026, 11, 15, 19, 0), "2026-11-13"),  # Sunday: Friday
    ],
)
def test_target_day(when, want):
    assert eb.target_day(when.replace(tzinfo=config.TZ)).isoformat() == want


def test_waits_for_nse_without_fetching_the_index_or_marking_a_holiday(monkeypatch):
    at(monkeypatch, MON, 18, 0)
    STATE["bars_up_to"], STATE["index_up_to"] = "2026-11-06", "2026-11-06"
    msg = build()
    assert msg.startswith("Waiting for NSE: prices up to 2026-11-06 (need 2026-11-09)")
    assert ("index", eb.INDEX_NAME) not in STATE["calls"] and STATE["steps"] == []
    with db.tx() as c:
        row = c.execute("SELECT 1 FROM source_fetch WHERE source='fakebhav' AND key='2026-11-09'").fetchone()
    assert row is None  # today's missing file is retried next tick, not filed as a holiday


def test_waits_for_the_index_once_prices_are_in(monkeypatch):
    at(monkeypatch, MON, 18, 15)
    STATE["bars_up_to"], STATE["index_up_to"] = "2026-11-09", "2026-11-06"
    assert build().startswith("Waiting for NSE: prices up to 2026-11-09, index up to 2026-11-06")
    assert STATE["steps"] == []


def test_builds_once_in_order_then_stays_up_to_date(monkeypatch):
    at(monkeypatch, MON, 18, 30)
    STATE["bars_up_to"], STATE["index_up_to"] = "2026-11-09", "2026-11-09"
    assert build().startswith("Built for 2026-11-09")
    assert STATE["steps"] == list(eb.STEPS)
    with db.tx() as c:
        assert db.get_setting(eb.SETTING, c)["day"] == "2026-11-09"
        # each step is its own run, and none of them queued follow-ups
        assert c.execute("SELECT COUNT(*) FROM job_runs WHERE status='queued'").fetchone()[0] == 0
    STATE["calls"].clear()
    at(monkeypatch, MON, 18, 45)
    assert build().startswith("Up to date: built for 2026-11-09")
    assert STATE["calls"] == [] and STATE["steps"] == list(eb.STEPS)  # nothing fetched, nothing re-run


def test_a_failing_step_does_not_stop_the_rest(monkeypatch):
    at(monkeypatch, MON, 19, 0)
    STATE["bars_up_to"], STATE["index_up_to"] = "2026-11-09", "2026-11-09"
    STATE["fail"] = {"strategies_run"}
    assert build().endswith("failed: strategies_run")
    assert STATE["steps"] == list(eb.STEPS)


def test_market_closed_on_a_past_weekday(monkeypatch):
    at(monkeypatch, date(2026, 11, 10), 8, 0)  # Tuesday morning: the target is Monday
    STATE["bars_up_to"], STATE["index_up_to"] = "2026-11-06", "2026-11-06"  # no file for Monday
    assert build() == "Market closed on 2026-11-09: nothing to build"
    assert STATE["steps"] == []
    assert build().startswith("Up to date")  # the holiday is remembered: no more fetching for it


def test_refresh_now_builds_without_fetching(monkeypatch):
    at(monkeypatch, MON, 16, 0)
    STATE["bars_up_to"], STATE["index_up_to"] = "2026-11-06", "2026-11-06"
    assert build(force=True, fetch=False).startswith("Built for")
    assert STATE["calls"] == [] and STATE["steps"] == list(eb.STEPS)
