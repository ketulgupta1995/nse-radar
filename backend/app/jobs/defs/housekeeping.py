from datetime import timedelta

from app import bardb, db, timeutil
from app.jobs.context import JobContext
from app.jobs.registry import JobDef, register

KEEP_DAYS = 90


def run(ctx: JobContext) -> str | None:
    cutoff = (timeutil.now() - timedelta(days=KEEP_DAYS)).isoformat(timespec="seconds")
    with db.tx() as c:
        runs = c.execute(
            "DELETE FROM job_runs WHERE finished_at IS NOT NULL AND finished_at < ?", (cutoff,)
        ).rowcount
        fetch = c.execute(
            "DELETE FROM source_fetch WHERE status='failed' AND fetched_at < ?", (cutoff,)
        ).rowcount
        alerts = c.execute(
            "DELETE FROM alerts WHERE seen_at IS NOT NULL AND seen_at < ?", (cutoff,)
        ).rowcount
    ctx.item("cleanup", "ok", f"{runs} runs, {fetch} failed fetches, {alerts} alerts")
    _save_bar_counts()
    _save_data_counts()
    ctx.item("bar_counts", "ok")
    return f"deleted {runs} runs, {alerts} alerts, {fetch} failed fetch records"


def _save_bar_counts() -> None:
    """Per-source bar rows, symbols and first/last day for Vercel, which can't scan bars itself
    (SPEC §17.5); also resets the newest-day setting to the exact value."""
    with db.read() as c:
        rows = [dict(r) for r in c.execute(bardb.COVERAGE_SQL)]
    counts = {r["source"]: r["rows"] for r in rows}
    sources = {
        r["source"]: {"symbols": r["symbols"], "first_date": r["first_date"], "last_date": r["last_date"]}
        for r in rows
    }
    db.set_setting(bardb.COVERAGE_KEY, {"at": timeutil.now_iso(), "rows": counts, "sources": sources})
    db.set_setting(bardb.LAST_DAY_KEY, {r["source"]: r["last_date"] for r in rows if r["last_date"]})


def _save_data_counts() -> None:
    """The slow /data/health counts, for Vercel to read as one row (SPEC §17.5)."""
    from app.api import data  # lazy: the API module is only needed here

    with db.read() as c:
        counts = data.slow_counts(c)
    db.set_setting(data.COUNTS_KEY, counts)


register(
    JobDef(
        name="housekeeping",
        title="Housekeeping",
        description="Deletes job history, old failed-fetch records and seen alerts older than 90 days, "
        "and counts the price rows per source for Settings, Sources tab.",
        fn=run,
        default_schedule={"kind": "daily", "at_time": "03:00"},
        stage=9,
    )
)
