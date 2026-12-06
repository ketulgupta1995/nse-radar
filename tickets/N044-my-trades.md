# N044: My trades pipeline and "I bought"
Feature · Depends on: N040 · Model: sonnet (review: opus)

## Goal
Watchlist, Portfolio and Journal become one **My trades** board, Watching → Ready → Bought → Sold (Q7d, §19.6), and logging a buy takes 10 seconds (Q7f).

## Read first
SPEC §19.6, §13.1. nse-radar: `frontend/src/pages/Watchlist.tsx`, `Portfolio.tsx`, `Journal.tsx`, `frontend/src/components/positions/*`, `frontend/src/components/checklist/*`, `backend/app/api/watchlist.py`, `backend/app/api/positions.py` (`suggest`), `backend/app/jobs/defs/summaries_build.py` (N039).

## Files and requirements
1. **Migration 021:** `watchlist` gains `strategy_id INTEGER`, `plan_entry REAL`, `plan_stop REAL`, `plan_target REAL`, `starred INTEGER NOT NULL DEFAULT 0`. Existing 12 rows get a plan from their best firing strategy in `symbol_summary` if any, else stay planless (stage `watching`).
2. **API:** `POST /api/watchlist {symbol, strategy_id?, plan?: {entry, stop, target}, note?}` copies the plan from the strategy when given; `PATCH /api/watchlist/{symbol} {plan?, starred?, note?}`; `GET /api/watchlist` returns each row with `stage` (§19.6) and last close. `POST /api/positions/quick {symbol, qty?, entry_price?, entry_date?}` fills gaps from the watchlist plan and `suggest()`; creates the position with no checklist. `GET /api/positions` unchanged.
3. **Stage** logic in one backend function used by the watchlist route, `symbol_summary`, Home and the `watchlist_events` scanner (N041: turn on the "reached buy level" event now).
4. **`MyTrades.tsx`** at `/trades`: four columns (stack on phone with a stage switcher), cards with `PlanBar`, distance to entry, P&L for Bought, result and R for Sold; star toggle; **I bought** on Ready/Watching cards opens a small dialog (price, qty, date prefilled; Save); "Add notes" opens the existing entry checklist, optional. Sold cards open the exit checklist / journal notes. Journal stats (win rate, average R, by exit reason) as a collapsible strip at the bottom.
5. Turn on **I bought** in `SummaryStrip` (N040).
6. Delete `Watchlist.tsx`, `Portfolio.tsx`, `Journal.tsx` and their routes (no redirects: N047 rewrites stored links). Scanner links for positions point to `/trades`.

## Tests
- Stage rules: breakout vs pullback direction, within 1%, below stop, open and recently closed positions.
- Quick buy fills from plan; works with only a symbol; no checklist created.
- Board renders four stages; dialog saves; phone stage switcher.
- All checks pass.

## Notes for the planner

### Notes from the N044 implementation (Sonnet)
- **Migration 021** (`021_my_trades.py`, SCHEMA_VERSION 21) adds the five `watchlist` columns and backfills the plan of each row's best firing strategy in `symbol_summary` (highest live win rate, then lowest id). `schema.sql` mirrors the columns for fresh databases (the migration alone does not run on a new file).
- **Stage rule** lives in `analytics/summaries.py` (`stages(conn, symbols, closes=None)` and `reached`); precedence bought, sold (30 days), ready, watching. The watchlist route, `/symbols/{sym}/summary` (its `watch` now carries the real plan and star), `/api/home` and the `buy_level` scanner (`watchlist_events` now imports `reached`) all use it. The buy-level scanner is switched on (no more column check).
- **API:** `GET /watchlist` rows gain `strategy_id/strategy_name/strategy_style/plan/starred/stage`; `POST /watchlist` takes `strategy_id` (plan copied from that stock's `symbol_summary` row) or `plan`; `PATCH /watchlist/{sym}`; `POST /positions/quick` (fills price from the last close, stop/target from the plan else `suggest()`, qty from `suggest()`, time stop from `default_time_stop_weeks`; no checklist).
- **Deviation:** the ticket says "Add notes" opens the existing entry checklist, but that form creates a new position (`POST /positions`), so it cannot attach to a position already logged. Added `POST /positions/{id}/notes {thesis?, wrong_if?, catalyst?, source?, emotion?}` (merges into / creates the entry checklist, no required fields) and a small `NotesDialog`. The full `EntryChecklist` component is now unused by any page (still tested); N047 can delete it or the "Challenge me" AI button goes with it.
- **Alert links** for position alerts (`positions`, `trend_exit`) now point to `/trades`; old stored alerts still say `/positions`, which now hits the catch-all (N047 rewrites stored links).
- **Left for others:** `Dashboard.tsx` still has `<Link to="/positions">Go to Portfolio</Link>` (N042's file, replaced by Home). Phone tab bar now has three tabs (Home, Screener, My trades); tab 4 is free for N047's six-page nav. `SummaryStrip` "Add to My trades" copies the plan of the first firing strategy; "I bought" is shown whenever the stock is not held.
- `docs/CLOUD_ROUTES.md` got a row for the new write routes; Journal "by feeling" table and the year filter/trade list were dropped (only win rate, average R, average win/loss and by exit reason are in the strip, per the ticket).

### Notes from the N044 review (Opus)
- **Backfill never ran on the real DB:** the restored `data/stock.db` is at schema 19, so 020 creates `symbol_summary` empty and 021 had nothing to copy (all 12 rows stayed planless). Added `summaries.backfill_plans_once` (called from `save()`, guarded by the internal setting `watchlist_plans_backfilled`): the first `summaries_build` after deploy does the same backfill. On a temp copy: 12 rows, 0 plans after migrating, 9 after the first build (all stop < entry < target), flag stops a second run.
- **Quick buy:** the plan's stop/target are used only when they are below/above the price actually paid (else `suggest()`), so a buy below the plan stop no longer stores a stop above the entry; an unknown symbol with an entry price is refused (400) instead of creating an orphan position; one `suggest()` call when the plan has no usable stop.
- **Ready right after a plan is copied:** the summary plan's entry is that day's close, so every backfilled / strategy-copied plan starts `ready` (9 of 12 on the copy) and the first `buy_level` scan drafts 9 alerts at once. Expected by the rule, but N047 or the planner may want a "new plan" grace (or rely on N041's flood guard).
- **R for quick-buy positions** uses the position's current stop (no entry checklist holds the initial one), so editing the stop changes R. Consider storing the initial stop when "Add notes" first creates the checklist, or a column.
- `SummaryStrip` reads `strategies[0]?.plan.stop` and `s.plan.stop` (N040) although the backend's `plan` is null when ATR is missing (short history); `SummaryStrategy.plan` should be nullable. Not changed here.
- The `/positions/{id}/notes` deviation is sound (the entry checklist form creates a position, so it cannot attach notes to an existing one).
