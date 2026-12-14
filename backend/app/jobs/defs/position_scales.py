"""Evening step: work out each open position's price scale after splits and bonuses (see
`analytics/position_scales.py`), so Home and My trades compare stops and targets in the buy day's prices."""

from app import db
from app.analytics import position_scales
from app.jobs.context import JobContext
from app.jobs.registry import JobDef, register


def run(ctx: JobContext) -> str | None:
    with db.tx() as c:
        scales = position_scales.compute(c)
        db.set_setting(position_scales.KEY, scales, c)
    return f"{len(scales)} open positions with a split or bonus since the buy"  # a count only: public log


register(
    JobDef(
        name="position_scales",
        title="Position price scales",
        description="After a split, bonus or demerger, works out how far each open position's prices are "
        "from today's adjusted prices, so stops, targets and profit are compared in the prices you paid.",
        fn=run,
        default_schedule={"kind": "manual"},  # run by evening_build (SPEC §22.9)
        stage=8,
    )
)
