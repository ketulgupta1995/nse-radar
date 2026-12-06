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
