"""Sector snapshot job: sector strength, rank history, themes and members (SPEC §18, N030)."""

from app import db
from app.analytics import frames, sector_lines, sectors
from app.jobs.context import JobContext
from app.jobs.registry import JobDef, register

KEY = "sector_snapshot"


def run(ctx: JobContext) -> str | None:
    result = sectors.snapshot(frames.universe(), ctx)
    ctx.check_stop()
    db.set_setting(KEY, result)
    lines = sector_lines.update(frames.universe(), ctx)  # comparison lines (SPEC §23.6, N065)
    return f"{len(result['sectors'])} sectors, {len(result['themes'])} themes, {lines} sector line days"


register(
    JobDef(
        name="sector_snapshot",
        title="Sector map",
        description="Ranks NSE sectors against the market and finds the themes that are leading.",
        fn=run,
        default_schedule={"kind": "manual"},  # run by evening_build (SPEC §22.9)
        stage=7,
    )
)
