# N049: Ideas you skipped

SPEC §20.1. Depends on: N044.

Build the star log (schema + migration 025), log stars from `api/watchlist.py`, the pure grader `signals/skipped.py`, job `jobs/defs/skipped_track.py`, `api/skipped.py`, and the "Ideas you skipped" card on My trades (`components/trades/SkippedIdeas.tsx`).

Tests: grader cases (breakout and dip entries, gap fills, stop-first, target, time out, not reached, waiting, split scaling), star/unstar logging, bought override, API summary, the card's sentence and empty state.

## Notes for the planner
