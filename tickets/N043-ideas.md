# N043: Ideas page and New strategy
Feature · Depends on: N040 · Model: sonnet (review: opus)

## Goal
One **Ideas** list replaces the Screener results, Swing radar and Logged ideas (Q9, Q19): every stock flagged today by enabled strategies, one row per stock, with plan and evidence inline. The Screener's rule builder becomes **New strategy** (Q9e).

## Read first
SPEC §19.1, §19.2, §19.8. nse-radar: `frontend/src/pages/Screener.tsx`, `frontend/src/pages/SwingRadar.tsx`, `frontend/src/pages/Ideas.tsx` (logged ideas), `frontend/src/components/rules/*` (RuleBuilder, GroupBox), `frontend/src/components/screens/DescribeScreen.tsx`, `backend/app/api/swing.py`, `backend/app/api/signals.py`.

## Files and requirements
1. **Backend:** `GET /api/ideas?style=&min_agree=&strategy=` → one row per symbol flagged today: `{symbol, name, agree_count, strategies:[{id,name,style}], plan (from the best-record strategy), sector, regime_fit, leaders_rank, live (combined)}` built from `strategy_results` + `symbol_summary` (light: two reads). Also include swing radar "forming" setups as `state: 'forming'` rows (from the `swing_radar` setting).
2. **`Ideas.tsx`** at `/ideas` (replaces `pages/Ideas.tsx`, `Screener.tsx` results view, `SwingRadar.tsx`): filter chips by style, "2+ strategies agree", regime fit; `DataTable` (stock, agree count, strategies chips, `PlanBar`, sector, record) with phone cards; row click opens the side panel. A "History" tab shows logged and replayed signals with outcomes (the old Logged ideas table, using `/api/signals/ideas`).
3. **New strategy** at `/strategies/new`: name, style, the existing RuleBuilder (and the "describe in words" AI helper, Q21), exit set picker (Swing / Trend / Position / Short dip / custom via the existing exit editor), **instant backtest** (submit runs a 4-year explore backtest and shows its result inline), Save (POST `/api/strategies`). "Try it now" runs `POST /api/strategies/preview` and lists matches without saving.
4. Delete `Screener.tsx`, `SwingRadar.tsx` and their routes (no redirects: N047 rewrites stored links). New alert/scanner links must use the new paths.

## Tests
- Ideas API groups per symbol and applies filters; forming rows included.
- Page: style chip filters, agree filter, row opens peek; history tab lists replayed rows labelled.
- New strategy: can't save without exits; preview lists matches; save calls POST.
- All checks pass.

## Notes for the planner
