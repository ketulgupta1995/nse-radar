# N036: One strategy system: table, migration and API
Feature · Depends on: N035 · Model: sonnet (review: opus)

## Goal
Merge screens and swing presets into one `strategies` table (§19.1), migrate every reference, and serve it through `/api/strategies`. After this ticket the backend has no separate screen or swing-preset concept; the existing pages keep working through the new API until N043/N046 replace them.

## Read first
SPEC §19.1, §10, §12.2, §16, §4 (migrations). nse-radar: `backend/app/schema.sql`, `backend/app/db.py` (`_migrate`, `SCHEMA_VERSION`, migrations folder), `backend/app/presets/screens.json`, `backend/app/presets/swing_strategies.json`, `backend/app/backtest/swing_presets.py`, `backend/app/api/screens.py`, `backend/app/api/swing_presets.py`, `backend/app/api/backtests.py` (`/screens/{id}/backtest`), `backend/app/jobs/defs/screens_run.py`, `backend/app/jobs/defs/swing_radar.py`, `backend/app/jobs/defs/backtests_weekly.py` (`_setup_for`), `backend/app/signals/*`, `backend/app/alerts/scanners/screens.py`, `screen_left.py`, `frontend/src/lib/backtests.ts` (`EXIT_SETS`).

## Facts
- `screens(id, name UNIQUE, description, rule, is_preset, created_by, created_at, updated_at)`: 11 rows on the live DB, ids 2,3,5,7,8,9,10,11,13,14,15. `screen_results` PK `(screen_id, symbol)`.
- `signals` is **append-only** (triggers `signals_no_update`, `signals_no_delete`); `source IN ('screen','shortlist')`, `screen_id` has no FK. 1,559 rows live. Changing the CHECK needs a table rebuild: create the new table, copy, drop the old one, recreate the triggers (DROP TABLE isn't blocked by the delete trigger). Check that Turso accepts the rebuild in one migration (§17.11: DDL caveats).
- Swing presets: 23 entries in `presets/swing_strategies.json` with fields `key, name, description, entry_rule, exits`.
- Live schema is v17; this is migration **018**.

## Files and requirements
1. **Migration 018** (`backend/app/migrations/018_strategies.sql` or the repo's pattern): create `strategies` (§19.1 DDL); copy screens keeping ids (`origin='screen'`, `key` = slug of name, `style` from a mapping in the migration's Python step: see 3); rebuild `screen_results` → `strategy_results`, `signals` (columns `strategy_id`, `strategy_name`, source CHECK gains `'strategy','replay'`, triggers recreated), `positions.source_screen_id` → `source_strategy_id`; drop `screens`. Settings keys mentioning screens (`screen_last_runs`) are renamed (`strategy_last_runs`).
2. **Seeding** (`db.init_db`): swing presets from the JSON become rows with `origin='swing'`, `is_preset=1`, insert-or-ignore by `key`. `presets/screens.json` becomes `presets/strategies.json` holding the 11 screen presets **with** `style` and `exits`; `swing_strategies.json` gains `style`. Remove the screen-preset seeding.
3. **Exits for the migrated screens:** newest non-weekly backtest with an equal `entry_rule` (reuse `_setup_for`'s comparison) → its `exits`; else the style's set from new `backend/app/presets/exit_sets.json` (`swing`, `trend`, `position`, `short_dip`, copied from `EXIT_SETS`). Style mapping for the 11 presets: Quality in uptrend, Quality trend riders, Steady quality leaders, Promoters buying in uptrend → quality; Breadth trend riders, Leaders in leading industries, Results winners → trend; Breakout on volume, 52-week high breakout, Tight base near highs → breakout; Short dip in uptrend → dip. A user-made screen gets `custom` + the swing set.
4. **API** (new `backend/app/api/strategies.py`; delete `api/screens.py` routes for screens and `api/swing_presets.py`, keep `/indicators`, `/rules/ops`, `/rules/describe`, `/shortlist`, `/score/components` by moving them to a module that fits):
   - `GET /api/strategies` → `[{id, key, name, description, style, origin, enabled, pinned, is_preset, entry_rule, exits}]` (track record fields come in N037)
   - `POST /api/strategies` `{name, description?, style, entry_rule, exits}` (exits required, non-empty, validated like backtests) · `PUT /api/strategies/{id}` · `DELETE /api/strategies/{id}` (presets can't be deleted, only disabled)
   - `PATCH /api/strategies/{id}` `{enabled?, pinned?}`
   - `POST /api/strategies/preview` `{entry_rule}` → `{run_id}` (the old screen preview job, renamed)
   - `POST /api/strategies/{id}/run` · `GET /api/strategies/{id}/results` · `POST /api/strategies/{id}/backtest` (as the screen routes did)
   Add every route to `LIGHT` / `docs/CLOUD_ROUTES.md`.
5. **Jobs and scanners:** `screens_run` → `strategies_run` (runs enabled strategies); `swing_radar` reads strategies with `origin='swing'`; `backtests_weekly` covers every enabled strategy (both windows); `signals` logging writes `source='strategy'` with `strategy_id`, plans from the strategy's exits (§19.1 "Plans"). Alert scanners `screens`/`screen_left` follow the rename (their output is replaced in N041).
6. **Frontend:** only what's needed to keep current pages working: switch API calls to `/strategies...`, rename types (`Screen` → `Strategy`). No new UI.

## Tests
- Migration on a fixture DB at v17 with screens, results, signals, positions and a backtest: ids kept, signals intact and still append-only (update/delete raise), exits chosen from the backtest when one matches and from the style otherwise, `screens` gone.
- Seeding is idempotent; 34 strategies on a fresh DB.
- API: create without exits → 400; preset delete → 400; patch enabled.
- `strategies_run` skips disabled strategies; weekly backtests cover enabled ones.
- All checks pass.

## Notes for the planner

### Notes from the N036 implementation (Sonnet)
- **Migration is Python.** `migrations/018_strategies.py` (`migrate(conn)`), because exits and styles are chosen per row. `db._migrate` now also runs `NNN_*.py` files, each in its own transaction. It never needs `PRAGMA foreign_keys=OFF` (Turso refuses it): `signal_outcomes` is backed up and dropped, `signals` is rebuilt, `signal_outcomes` is recreated and refilled. Tested on plain SQLite only; **N048 must run it on `turso dev`** (DROP/RENAME of `signals`, `ALTER TABLE positions RENAME COLUMN`).
- The migration also renames the job rows `screens_run` -> `strategies_run` and `screen_preview` -> `strategy_preview` (`job_schedules`, `job_runs`), so the owner's schedule edits survive. The retired-preset deletion in `init_db` is gone (the live DB already lacks them).
- **API extras.** `GET/POST/PUT/PATCH /api/strategies` also return `describe`, `last_run_as_of`, `count` so the old Screener page keeps working until N043. `PUT` takes the POST body (exits required). The Screener lists only `origin != 'swing'`; the swing ones show on Swing radar / Backtests as before.
- **Cost.** `strategies_run` now scans 34 rules (11 screens + 23 swing), each loading a frame per universe symbol: about 3x the old nightly scan. Their matches also feed the shortlist candidates, the dashboard "new in screens" box and the `screen_new` alerts (one alert per strategy per day). N037/N039/N041 should share frames across rules and replace those alerts.
- **Alerts.** Scanner modules renamed (`scanners/strategies.py`, `strategy_left.py`) but the alert kinds and dedupe keys (`screen_new`, `screen_left`) are unchanged so stored alerts and dedupe history stay valid; N041 replaces them.
- **Signals.** Old rows keep `source='screen'`; new ones are `'strategy'`. The signals API treats both as the strategy kind, and its JSON is renamed (`strategy_id`, `strategy_name`, group key `strategy:{id}`, kind `strategy`, query param `strategy_id`, `source=strategy` matches both). `exit_config` now stores the strategy's own exits, including `rule_exit`; `signals/outcome.py` logs a warning for `rule_exit` and ignores it until N037 simulates outcomes with the full exit engine. Plan levels use the strategy's `stop_atr` / `target_atr` k, else the global settings.
- **Disabled strategies** (`enabled=0`) are skipped by `strategies_run` (unless asked for by id), signal logging, the shortlist candidates, the alert scanner and weekly backtests. Migrated screens get `origin='screen'`; strategies made through the API get `origin='user'`.
- **Single source of exit sets.** `presets/exit_sets.json` is a copy; the frontend `EXIT_SETS` is still its own copy (the ticket said "copied"). Folding them into one is left for a later ticket.
- **Frontend.** Swing-preset reads in `Stock.tsx`, `SwingRadar.tsx` and `SwingPresets.tsx` still use `api.get` (only the URL changed to `/strategies`, filtered to `origin === "swing"`), not `useApi`: they are old code, and converting them would have meant wrapping five more test files.
- Removed: `/api/backtests/swing-presets`, `backtest/swing_presets.py` (its checks moved into `tests/test_swing_presets.py`), `api/screens.py` (now `api/strategies.py`, plus `api/rules.py` and `api/shortlist.py` for the routes that stay).

### Notes from the N036 review (Opus)
- Migration 018 checked on a copy of `data/stock.db` (v17 → v18): screens 11 → strategies 34 (11 `screen` with ids 2–15 kept + 23 `swing`), screen_results 166 → strategy_results 166, signals 1,559 and signal_outcomes 1,559 byte-identical (hashed), job rows and `strategy_last_runs` carried over, `foreign_key_check` and `integrity_check` clean, triggers still block UPDATE/DELETE. A rerun is a no-op, a failure inside `migrate()` rolls back to a clean v17, and a fresh DB's `sqlite_master` equals the migrated one (apart from the older `backtests.kind` default and `schema_meta`, both pre-existing). Still untested on libsql: N048.
- The local app (uvicorn on :8600) was started before this commit; its next restart runs 018 on `data/stock.db`.
- **Deploy-day flood (N037/N041):** the first `strategies_run` after deploy sees every match of the 23 new swing strategies as `first_seen = today`, so they are all logged as `source='strategy'` signals and raise up to 23 `screen_new` alerts. The N037 replay (`source='replay'`) is a different UNIQUE key, so it can log the same stock/day again; the replay should stop before the deploy day or skip keys already logged as `strategy`. Likewise a `screen` row and a `strategy` row for the same stock/day can both exist if the old and new code log on the same day.
- `migrations/018_strategies.py` imports `app.jobs.defs.backtests_weekly._same_rule`; if that function changes, the migration changes with it. Inline it if anyone touches either.
- If a user-made screen's slug or name ever equals a swing preset's key or name, seeding silently skips that preset (none on the live data).
- "Quality in uptrend" gets the exits of its matching backtest on the live DB (2×ATR stop, 4×ATR target, 40 days) but the Position set on a fresh DB (`strategies.json`); this follows the Q9a rule, but the two installs differ for that one preset.
- `backtests_weekly` now queues 68 backtests a week (34 strategies × 2 windows) instead of 22.
- SPEC still names `screens_run` in §6 (job table), §3 follow-ups and §19.4 (`summaries_build` runs "after `screens_run`"): read it as `strategies_run`.
- Review fixes: `scripts/data_status.py`, `scripts/grid_search.py` (read `strategies`, not `screens`) and two stale comments.
