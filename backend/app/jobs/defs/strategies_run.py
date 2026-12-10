"""Run every strategy's buy rule over the universe (SPEC §10, §19.1, §22).

Switched-off strategies run too, so their live record keeps growing and they can earn their way back;
what the owner sees (Home, Ideas, alerts, shortlist) filters on `enabled` where it reads the results."""

from app import db
from app.analytics import score, strategies
from app.jobs.context import JobContext
from app.jobs.registry import JobDef, register


def _selected(params: dict) -> list[tuple[int, str]]:
    """Every strategy, switched on or off; or the named ones."""
    with db.tx() as c:
        rows = c.execute("SELECT id, name FROM strategies ORDER BY id").fetchall()
    if params.get("strategy_ids"):
        ids = {int(i) for i in params["strategy_ids"]}
        return [(r["id"], r["name"]) for r in rows if r["id"] in ids]
    if params.get("keys"):  # retry: failed item keys are strategy names
        names = set(params["keys"])
        return [(r["id"], r["name"]) for r in rows if r["name"] in names]
    return [(r["id"], r["name"]) for r in rows]


def run(ctx: JobContext) -> str | None:
    chosen = _selected(ctx.params)
    ctx.set_total(len(chosen))
    total = 0
    for strategy_id, name in chosen:
        ctx.check_stop()
        try:
            n = len(strategies.run_strategy(strategy_id, ctx))
        except Exception as e:  # one bad strategy never fails the run
            ctx.item(name, "failed", f"{type(e).__name__}: {e}")
            continue
        total += n
        ctx.item(name, "ok", f"{n} matches")
    ctx.check_stop()
    score.save_prices()  # the shortlist on Vercel reads these (SPEC §17.5)
    return f"{len(chosen)} strategies, {total} matches"


register(
    JobDef(
        name="strategies_run",
        title="Run strategies",
        description="Runs every strategy's buy rule (switched off ones too, to keep their live record) "
        "over the whole universe on the latest prices.",
        fn=run,
        default_schedule={"kind": "daily", "at_time": "21:30", "weekdays_only": 1},
        stage=7,
        followups=("signals_track",),
    )
)
