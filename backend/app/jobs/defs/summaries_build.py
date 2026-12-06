"""Nightly: precompute every stock's summary row, the market regime and the Home snapshot (SPEC §19.4)."""

from app import db
from app.analytics import frames, summaries
from app.jobs.context import JobContext
from app.jobs.registry import JobDef, register


def run(ctx: JobContext) -> str | None:
    with db.tx() as c:
        rows = c.execute(
            "SELECT symbol FROM watchlist UNION SELECT symbol FROM positions WHERE status='open'"
        ).fetchall()
    followed = {r["symbol"] for r in rows}
    symbols = frames.universe()
    ctx.set_total(len(symbols))
    result = summaries.build(symbols, frames.symbol_names(), ctx)
    ctx.check_stop()
    n = summaries.save(result, followed)
    label = result["regime"]["label"] or "no regime reading"
    return f"{n} summaries, market: {label}"


register(
    JobDef(
        name="summaries_build",
        title="Build stock summaries",
        description="Works out each stock's one-line summary, the market mood and the Home page snapshot, "
        "so pages read one row.",
        fn=run,
        default_schedule={"kind": "daily", "at_time": "21:50", "weekdays_only": 1},
        stage=8,
    )
)
