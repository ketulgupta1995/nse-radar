"""Nightly: grade the starred ideas that can still change (SPEC §20.1)."""

from app.jobs.context import JobContext
from app.jobs.registry import JobDef, register
from app.signals import skipped


def run(ctx: JobContext) -> str | None:
    counts = skipped.update_all(ctx)
    if not counts:
        return "nothing to grade"
    return ", ".join(f"{n} {k}" for k, n in sorted(counts.items()))  # counts only: the log is public


register(
    JobDef(
        name="skipped_track",
        title="Grade skipped ideas",
        description="Checks what happened to the stocks you starred: did they reach your buy price, then the "
        "target or the stop? Stocks you bought are left out.",
        fn=run,
        default_schedule={"kind": "daily", "at_time": "21:45", "weekdays_only": 1},
        stage=8,
    )
)
