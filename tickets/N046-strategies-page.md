# N046: Strategies page and model portfolio
Feature · Depends on: N037, N043 · Model: sonnet (review: opus)

## Goal
A **Strategies** page lists every strategy with its track record and on/off/pin switches, holds New strategy, backtests and batches, and shows the ₹10L **model portfolio** that follows the enabled strategies (Q12, Q22, §19.7).

## Read first
SPEC §19.2, §19.7, §12. nse-radar: `frontend/src/pages/Backtests.tsx`, `BatchList.tsx`, `BatchOverview.tsx`, `TrackRecord.tsx`, `backend/app/backtest/engine.py`, `backend/app/backtest/costs.py`, `backend/app/backtest/exits.py`.

## Files and requirements
1. **`Strategies.tsx`** at `/strategies`: cards or table (style, `TrackRecord`, enabled switch, pin, last signal date), filter by style, sort by live win rate / backtest excess; row → `/strategies/:id` showing description, rule in words, exits, track record, its signals (N037 route), its weekly backtests and a "Backtest again" button. Sub-tabs: **All strategies** · **Backtests** (the existing list, form and result pages moved under `/strategies/backtests...`) · **Batches** · **Model portfolio**.
2. **Model portfolio backend** (§19.7): migration 022 for `model_trades` and `model_equity`; job `model_portfolio` (nightly, after `signals_track`): first run replays 12 months with the backtest engine over the enabled strategies' signals (equal size, max 10, ranked by agree count then live win rate, strategy exits, §12.1 costs), later runs advance from the last `model_equity.day`. Enabling or disabling a strategy affects new entries only. Routes `GET /api/model/summary` (equity vs Nifty series, open positions, stats) and `GET /api/model/trades?cursor=` (light).
3. **Model portfolio tab:** equity curve vs Nifty (lightweight-charts line series), stats tiles (return, vs Nifty, max drawdown, win rate, trades), open positions with `PlanBar`, closed trades table. Rows before the deploy date are labelled "replayed".
4. Delete `TrackRecord.tsx` and the old `/backtests...`, `/track-record` routes (no redirects: N047 rewrites stored links).

## Tests
- Model job: equal sizing, max 10, ranking order, exits per strategy, costs applied, incremental run continues from the last day, disabling stops new entries only.
- Page: switches PATCH; track record rendered; tabs route correctly; model tab renders a fixture.
- All checks pass.

## Notes for the planner
