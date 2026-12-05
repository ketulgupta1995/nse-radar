# N028: Walk-forward rotation over a batch
Feature · Depends on: N027 · Model: sonnet

## Goal
For a finished batch (for example the 23 swing presets), answer: "if each month I had switched to the few strategies that did best over the previous 6 months, how would I have done?" Only past data decides each month's pick.

## Read first
SPEC §18, §12 (batches). market-lab (reference only): `lab/adaptive.py` (`monthly`, `rotate`), `lab/analyze.py` (`score`: the in-sample/out-of-sample idea). nse-radar: `backend/app/backtest/batch.py`, `backend/app/jobs/defs/backtest_batch.py`, `backend/app/api/backtests.py`, the batch view in `frontend/src/pages/Backtests.tsx`.

## Files and requirements
1. **`backend/app/backtest/walkforward.py`** (new): `rotate(results: dict[name, trades], look: int = 6, top: int = 3, min_trades: int = 10) -> dict`. Build each config's monthly returns from its trades' pnl_pct by exit month (the mean per month, as market-lab does). For each month m, rank configs on months m−look … m−1 (sum of monthly means, at least `min_trades` trades in the window), take the top `top`, and record month m's mean of their results. Returns `{"months": [{"month": "YYYY-MM", "picked": [names], "ret_pct"}], "cagr_pct", "win_months_pct", "vs_best_single": {"name", "cagr_pct"}, "vs_average": cagr_pct}`.
2. **`GET /api/backtests/batch/{run_id}/walk-forward?look=6&top=3`** (new module `backend/app/api/walkforward.py`): reads the batch's stored backtests (one query, trades JSON) and runs `rotate`. It must stay light: no frames. Add it to `LIGHT`, with a fixture batch.
3. **Frontend:** a "Walk-forward" panel on the batch view (or the place where batch results are grouped). It has look/top inputs, a monthly table (month, picked, return), and summary numbers with `<Explain>`. Explain plainly that this tests whether "switching to what's working" beats sticking with one strategy. Add the §18 disclaimer.

## Tests
- Backend: a hand-built 3-config case where the right config is picked each month; it never uses month m's own data; too few trades means it's skipped.
- Frontend: the panel renders and changing look refetches.
- All checks pass.

## Notes for the planner
