"""Swing radar job: today's triggered and forming swing setups (SPEC §18, N025)."""

from app import db
from app.analytics import frames, swing_radar
from app.jobs.context import JobContext
from app.jobs.registry import JobDef, register

KEY = "swing_radar"


def run(ctx: JobContext) -> str | None:
    symbols = frames.universe()
    result = swing_radar.scan(symbols, ctx)
    ctx.check_stop()
    db.set_setting(KEY, result)
    n = sum(1 for r in result["rows"] if r["state"] == "triggered")
    return f"{n} triggered, {len(result['rows']) - n} forming"


register(
    JobDef(
        name="swing_radar",
        title="Swing radar",
        description="Checks every stock against the swing strategies at the latest close.",
        fn=run,
        default_schedule={"kind": "daily", "at_time": "21:45", "weekdays_only": 1},
        stage=7,
    )
)
