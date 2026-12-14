"""Evening step: close paper trades that hit their stop, target or time limit (SPEC §22.8, N059)."""

from app.jobs.context import JobContext
from app.jobs.registry import JobDef, register
from app.signals import paper_close


def run(ctx: JobContext) -> str | None:
    counts = paper_close.close_due()
    if not counts:
        return "no paper trade to close"
    return ", ".join(f"{n} {k}" for k, n in sorted(counts.items()))  # counts only: the log is public


register(
    JobDef(
        name="paper_close",
        title="Close paper trades",
        description="Paper trades close themselves: when one closes at or below its stop, at or above its "
        "target or past its time limit, it is closed at the next trading day's open. Real trades are never "
        "touched.",
        fn=run,
        default_schedule={"kind": "manual"},  # run by evening_build (SPEC §22.9)
        stage=8,
    )
)
