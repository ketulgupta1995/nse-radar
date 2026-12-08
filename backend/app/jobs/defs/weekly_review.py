"""Sunday: the weekly review (SPEC §20.2) into setting `weekly_review`, plus one alert linking to it."""

from app import db, timeutil
from app.jobs.context import JobContext
from app.jobs.registry import JobDef, register
from app.signals import review


def run(ctx: JobContext) -> str | None:
    today = timeutil.today()
    conn = db.connect()  # read outside any write transaction
    try:
        result = review.build(conn, today, timeutil.now_iso())
    finally:
        conn.close()
    with db.tx() as c:
        db.set_setting(review.KEY, result, c)
        db.insert_alert(
            "weekly_review", review.message(result), dedupe_key=f"weekly_review:{today.isoformat()}",
            link="/review", severity="info", conn=c,
        )  # fmt: skip
    off = sum(1 for s in result["strategies"] if s["verdict"] == "turn_off")
    return (
        f"review of {len(result['strategies'])} strategies, {off} to turn off"  # no stocks or money (§17.8)
    )


register(
    JobDef(
        name="weekly_review",
        title="Weekly review",
        description="Every Sunday: how each strategy is doing live and which to turn off, what the alerts "
        "led to, the ideas you skipped and your own trades. Sent as one alert.",
        fn=run,
        default_schedule={"kind": "weekly", "weekday": 6, "at_time": "10:00"},
        stage=8,
    )
)
