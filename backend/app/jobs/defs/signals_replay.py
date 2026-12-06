"""Replay the swing strategies' signals from 2026-11-09 (SPEC §19.2). Manual and safe to repeat."""

import logging

from app.jobs.context import JobContext
from app.jobs.registry import JobDef, register
from app.signals import outcome, replay, track

log = logging.getLogger(__name__)


def run(ctx: JobContext) -> str | None:
    res = replay.replay(ctx)
    counts = outcome.update_outcomes(ctx)
    track.save_records()
    return (
        f"replayed {res['strategies']} strategies, {res['inserted']} new signals; "
        f"open {counts['open']}, closed {counts['closed']}"
    )


register(
    JobDef(
        name="signals_replay",
        title="Replay swing signals",
        description="Works out the signals the swing strategies would have logged since 2026-11-09, so "
        "every strategy has the same live record. Safe to run again: nothing is logged twice.",
        fn=run,
        default_schedule={"kind": "manual"},
        stage=7,
    )
)
