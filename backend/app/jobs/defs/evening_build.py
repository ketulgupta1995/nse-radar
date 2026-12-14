"""The evening build (SPEC §22.9): fetch the day's prices as soon as NSE publishes them, then run every
evening step once, in order, so Home's plan is ready as early as possible.

Scheduled every 15 minutes. Each run is cheap until there is work to do:
1. Already built for the target trading day -> "up to date" (no fetch at all).
2. Fetch the day's files from the primary price and index sources (their "refresh" jobs, run inline).
3. Not there yet -> "waiting for NSE" (the next tick tries again; a missing file for *today* is never
   recorded as a holiday, see `sources.jobs.run_source_job`).
4. There -> run STEPS inline, once, and remember the day. Steps run without their follow-ups, so the
   strategy run, track record and model portfolio happen exactly once an evening.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, time, timedelta

from app import bardb, db, timeutil
from app.jobs import registry, runner
from app.jobs.context import JobContext
from app.jobs.registry import JobDef, register

SETTING = "evening_build"  # {"day", "at", "minutes", "failed": [step names], "closed_day"?}
CUTOFF = time(17, 30)  # NSE files for the day are not expected before this (IST)
INDEX_NAME = "NIFTY 500"
PRICE_CAPABILITIES = ("bars", "index")
STEPS = (
    "event_factors",
    "position_scales",  # right after the day's prices and factors: Home reads it next to the new closes
    "price_checks",
    "fundamentals_merge",
    "strategies_run",
    "signals_track",
    "model_portfolio",
    "sector_snapshot",
    "swing_radar",
    "summaries_build",
    "skipped_track",
    "paper_close",
    "alerts_scan",
)


def target_day(now: datetime) -> date:
    """The trading day the build should cover: today from CUTOFF on a weekday, else the last weekday."""
    d = now.date()
    if d.weekday() < 5 and now.timetz().replace(tzinfo=None) >= CUTOFF:
        return d
    d -= timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def _primary(capability: str):
    from app.sources import registry as sources  # lazy: the sources package registers adapters

    found = sources.ordered(capability)
    return found[0] if found else None


def price_jobs(capability: str) -> list[str]:
    """The "refresh" jobs of the first source the app reads for this capability (bars or index)."""
    src = _primary(capability)
    if src is None:
        return []
    return [
        j.name
        for j in registry.all_jobs()
        if j.refresh and j.group == f"source:{src.name}" and j.name.startswith(f"{capability}.{src.name}")
    ]


def _bars_last(conn: sqlite3.Connection, source: str) -> str | None:
    row = conn.execute(
        "SELECT MAX((SELECT MAX(b.day) FROM bars b WHERE b.source_id = s.id AND b.sym_id = y.id)) "
        "FROM bar_sources s, bar_symbols y WHERE s.name = ?",
        (source,),
    ).fetchone()
    return bardb.iso(row[0]) if row and row[0] else None


def _index_last(conn: sqlite3.Connection, source: str) -> str | None:
    row = conn.execute(
        "SELECT MAX(date) FROM index_bars WHERE source=? AND index_name=?", (source, INDEX_NAME)
    ).fetchone()
    return row[0] if row else None


def _closed(conn: sqlite3.Connection, source: str, day: str) -> bool:
    """The primary bars source found no file for `day` and recorded it (a past day): market closed."""
    row = conn.execute(
        "SELECT status FROM source_fetch WHERE source=? AND capability='bars' AND key=?", (source, day)
    ).fetchone()
    return bool(row) and row["status"] == "not_found"


def _built() -> dict:
    try:
        return db.get_setting(SETTING) or {}
    except KeyError:
        return {}


def _run_all(ctx: JobContext, jobs: list[str]) -> list[str]:
    """Run each job inline; returns the ones that did not finish."""
    failed = []
    for job in jobs:
        ctx.check_stop()
        status, message = runner.run_inline(job)
        ctx.item(job, "ok" if status == "done" else "failed", message)
        if status != "done":
            failed.append(job)
    return failed


def run(ctx: JobContext) -> str | None:
    now = timeutil.now()
    day = target_day(now).isoformat()
    force = bool(ctx.params.get("force"))
    fetch = ctx.params.get("fetch", True)  # "Refresh now" queues the price jobs itself, ahead of the build
    built = _built()
    if not force and max(built.get("day", ""), built.get("closed_day", "")) >= day:
        return f"Up to date: built for {built.get('day')} at {built.get('at', '')[11:16]}"

    bars_src, index_src = _primary("bars"), _primary("index")
    bar_jobs, index_jobs = (price_jobs("bars"), price_jobs("index")) if fetch else ([], [])
    ctx.set_total(len(bar_jobs) + len(index_jobs) + len(STEPS))
    _run_all(ctx, bar_jobs)  # one small request per run while NSE has not published
    with db.tx() as c:
        bars_last = _bars_last(c, bars_src.name) if bars_src else None
        closed = bool(bars_src) and _closed(c, bars_src.name, day)
    if closed and not force:
        db.set_setting(SETTING, {**built, "closed_day": day})  # the last real build stays on Home
        return f"Market closed on {day}: nothing to build"
    if not force and (bars_last or "") < day:
        return f"Waiting for NSE: prices up to {bars_last} (need {day})"

    _run_all(ctx, index_jobs)  # only once the prices are in: the index files are many small requests
    with db.tx() as c:
        index_last = _index_last(c, index_src.name) if index_src else None
    if not force and (index_last or "") < day:
        return f"Waiting for NSE: prices up to {bars_last}, index up to {index_last} (need {day})"

    failed = _run_all(ctx, list(STEPS))
    minutes = round((timeutil.now() - now).total_seconds() / 60, 1)
    built_day = min(bars_last or day, index_last or day) if force else day
    db.set_setting(SETTING, {"day": built_day, "at": timeutil.now_iso(), "minutes": minutes,
                             "failed": failed})  # fmt: skip
    tail = f"; failed: {', '.join(failed)}" if failed else ""
    return f"Built for {built_day} in {minutes} min{tail}"


register(
    JobDef(
        name="evening_build",
        title="Evening build",
        description="Every 15 minutes: once NSE has published the day's prices, runs the price checks, "
        "strategies, track record, model portfolio, sectors and Home's plan, once, in order.",
        fn=run,
        default_schedule={"kind": "interval", "interval_min": 15},
        stage=7,
    )
)
