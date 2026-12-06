# N037: Track record per strategy and swing signal replay
Feature · Depends on: N036 · Model: sonnet (review: opus)

## Goal
Every strategy carries the §19.2 track record (live, 12-month and 4-year backtest, walk-forward gate), and the 23 swing strategies get their signals replayed from 2026-11-09 so they have a live record too.

## Read first
SPEC §19.2, §16 (signal log, outcomes), §12.3, N028 (`backend/app/api/walkforward.py`, `backend/app/backtest/walkforward.py`). nse-radar: `backend/app/signals/*`, `backend/app/jobs/defs/signals_track.py`, `backend/app/jobs/defs/backtests_weekly.py`, `backend/app/backtest/exits.py`, `backend/app/api/signals.py`.

## Facts
- `signal_outcomes` today simulate a fixed ATR stop/target/time stop from settings for every signal. §19.1 says they use the strategy's own exits.
- Weekly backtest rows are named `Weekly 12m: <name>` / `Weekly 4y: <name>`, `kind='explore'`, metrics JSON in `backtests.metrics`. After N036 they should carry the strategy id. Add `backtests.strategy_id INTEGER` in this ticket's migration (019) and fill it in `backtests_weekly`; match old rows by name once.
- Live signals start 2026-11-09 (`signal_days`).

## Files and requirements
1. **Outcomes by strategy exits:** `signals_track` simulates each open signal with its strategy's `exits` through `backtest/exits.py` (same intraday order and costs as the backtester). Shortlist signals keep the global ATR plan. Recompute all outcomes once (they're "freely recomputed").
2. **Replay job** `signals_replay` (manual, idempotent): for each swing strategy, evaluate the entry rule on every bar date in `signal_days` from 2026-11-09, and insert the signals it would have logged with `source='replay'` (same columns as live ones; `app_version` = `replay`). Skip a (strategy, symbol, as_of) that already exists. Run it once from the migration's post-step or document a one-time "Run now" in the ticket notes.
3. **Track record:** `backend/app/signals/track.py` `track_record(conn, strategy_ids) -> dict[int, dict]` returns §19.2 `{live, bt12, bt4y, wf}` from at most 3 queries. `wf.passes`: the walk-forward logic (N028) applied per strategy over its weekly 4-year backtest's monthly results: did it rank in the top half using only earlier months, in the latest complete month. Document the exact rule in the docstring.
4. Precompute: `backtests_weekly` and `signals_track` write setting `strategy_records = {at, records: {id: {...}}}` at their end; `GET /api/strategies` merges it in (no per-request computation).
5. `GET /api/strategies/{id}/signals?limit=&cursor=` → that strategy's logged and replayed signals with outcomes (paged; light).

## Tests
- Outcome uses the strategy's exits (a trailing-exit strategy and a fixed-target one give different exits on the same bars).
- Replay inserts the expected signals for a fixture rule over 3 days and is idempotent; replayed rows are counted in `replayed_n`, not `n`.
- `track_record` fields from fixture backtests; `wf.passes` true/false cases.
- All checks pass.

## Notes for the planner
