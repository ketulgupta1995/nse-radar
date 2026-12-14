"""Evening step: work out each open position's price scale after splits, bonuses and demergers, and flag
unexplained one-day jumps (see `analytics/position_scales.py`), so Home, My trades and the alerts compare
stops and targets in one scale and never say "sell" because of a split the app has not loaded yet."""

from app import db
from app.analytics import position_scales
from app.jobs.context import JobContext
from app.jobs.registry import JobDef, register


def run(ctx: JobContext) -> str | None:
    with db.read() as c:  # frames open their own connections: no write transaction held while they load
        row = position_scales.compute(c)
    db.set_setting(position_scales.KEY, row)
    # counts only: the log is public
    return (f"{len(row['scales'])} open positions with a split or bonus since the buy; "
            f"{len(row['jumps'])} with an unexplained price jump to check")  # fmt: skip


register(
    JobDef(
        name="position_scales",
        title="Position price scales",
        description="After a split, bonus or demerger, works out how far each open position's buy price, "
        "stop and target are from today's prices, so they are shown and compared in today's prices. Also "
        "flags a sudden price jump no split explains yet, so the app asks you to check instead of saying "
        "sell.",
        fn=run,
        default_schedule={"kind": "manual"},  # run by evening_build (SPEC §22.9)
        stage=8,
    )
)
