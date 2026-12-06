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

### Notes from the N037 implementation (Sonnet)
- **Outcomes.** `compute_outcome` now runs `rule_exit` (rule evaluated on the stock's own frame and the benchmark only: no fundamentals or cross-stock ranks, so a rule using those never fires; a failing rule logs a warning). Signals logged as `strategy`/`replay`/`shortlist` keep their frozen `exit_config` (the strategy's exits at log time). Old `source='screen'` rows froze the global ATR plan, so `update_outcomes` judges them by their strategy's *current* exits (`outcome._with_exits`). "Recompute all outcomes once" = migration 019 empties `signal_outcomes`; the next `signals_track` (or `signals_replay`) run rebuilds every row. Until then outcomes are missing (read as pending).
- **Migration 019** (`019_track_record.py`, `SCHEMA_VERSION` 19): `backtests.strategy_id`, matched once by name for old `Weekly ...: <name>` rows; indexes `backtests_strategy` and `signals_strategy(strategy_id, as_of)` (also in `schema.sql`); `DELETE FROM signal_outcomes`. Like 018 it is untested on libsql (N048). `tests/test_strategies_migration.py` now expects empty outcomes after the full chain.
- **Replay** (`signals/replay.py`, job `signals_replay`, manual). The migration does not run it (it loads every frame). **One-time step after deploy: Run now `signals_replay`** (it also recomputes outcomes and the records). It only replays enabled `origin='swing'` strategies on `signal_days` from 2026-11-09, using the engine's `_Signals` (same rank/fundamental handling as the backtester, fundamentals = current snapshot). A signal = rule true on that bar and false on the bar before (the live `first_seen` meaning). No double-logging with live: each strategy stops before its first live (`screen`/`strategy`) signal date, and any (strategy, symbol, day) already in the log is skipped. Because live logging on deploy day will flood every current match of the 23 swing strategies as `source='strategy'`, run the replay BEFORE the first `strategies_run` after deploy if you want replay days after deploy day to exist; if run after, replay stops at the deploy day (that is intended).
- **Track record.** `signals/track.py`: `track_record` (3 queries: live aggregate, all weekly backtest metrics, trades of the newest 4-year rows of ALL strategies, because the gate ranks a strategy against the others). Weekly rows store metrics under `is` (not `all`), so `bt12`/`bt4y` read `all` else `is`. `wf` rule is in the `_wf` docstring (6-month look-back before the latest complete calendar month, at least 10 trades, top half of at least two ranked strategies); `months` = months of history before that month. A strategy with no 4-year backtest gets `{passes: false, months: 0, as_of: null}`; no backtest gives `bt12`/`bt4y` = `null`. `win_rate` is in percent points. It uses `walkforward._monthly/_span` (private helpers of N028).
- **Precompute.** Internal setting `strategy_records = {at, records: {id: {live, bt12, bt4y, wf}}}`, written by `signals_track`, `backtests_weekly` and `signals_replay`. `GET /api/strategies` returns it per strategy as `record` (null before the first run); the `at` time is not exposed (N046 may want a `record_at`). The frontend `Strategy` type was not touched (not in this ticket's files).
- **API.** `GET /api/strategies/{id}/signals?limit=50&cursor=` -> `{rows, next_cursor}`, rows shaped like `/api/signals` rows, newest first, cursor `"<as_of>|<id>"`. Added to `tests/test_route_weight.py` LIGHT and `docs/CLOUD_ROUTES.md` (route row and `strategy_records` snapshot row), as that test demands.
- Not done / for later: the `signal_days` rows only exist for days the logger ran, so replay skips days the app was off. The weekly-records job runs `save_records` after every weekly backtest finish; if a backtest row fails, that strategy's `bt*` is just the older/absent value.
