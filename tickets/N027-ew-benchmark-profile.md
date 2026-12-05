# N027: Equal-weight benchmark and "where it worked"
Feature · Depends on: — · Model: sonnet

## Goal
Every backtest result shows (a) a second benchmark line, the **equal-weight universe** (the average stock, not just the index), and (b) a **"Where it worked"** breakdown of its trades by the kind of stock and market they were taken in.

## Read first
SPEC §18, §12 (especially the result shape and metrics), §17.3. market-lab (reference only): `lab/swing_an.py` (`ew_index`, `table`), `lab/swing_live.py` (`stock_profile`), `lab/swing_pf.py` (`bench`). nse-radar: `backend/app/backtest/engine.py` (`run_backtest`, `_add_bench`, `_Data`), `backend/app/backtest/metrics.py`, `backend/app/jobs/defs/backtest.py`, `frontend/src/components/backtests/EquityChart.tsx`, `MetricCards.tsx`, `TradesTable.tsx`, `frontend/src/pages/Backtests.tsx`.

## Files and requirements
1. **Equal-weight line:** in `engine.py`, from the frames already loaded (no new DB reads), compute the equal-weight index: the mean of each day's stock returns over the eligible universe, with daily returns clipped to ±35% (market-lab's rule), compounded from `initial_capital`. Store it as `"ew"` on each equity point next to `"bench"`. Old stored backtests without `ew` still load. Add `ew_cagr` to the metric set in `metrics.py`.
2. **`backend/app/backtest/profile.py`** (new): `profile(trades, frames, bench, industries) -> dict` buckets every trade by its state **at entry**: trend (close vs the 200-day average: above / below), volatility (ATR% tercile: low / mid / high), relative strength over 63 days (tercile), market (benchmark above or below its 200-day average), price band (<₹100, 100–500, 500–2000, >2000), and industry (top 10 by count). For each bucket: `{"n", "win_rate", "avg_pct", "total_pnl"}`. The backtest job stores it in the result as `"profile"` (in the stored JSON next to `metrics`; no schema change: check how the result is stored and use the same place).
3. **Frontend:** `EquityChart` draws the `ew` line (muted colour, legend "Average stock"). A new "Where it worked" tab on the backtest page shows one small table per bucket group, with `<Explain>` text that tells the owner to trust buckets with many trades over ones with only a few. Add the §18 disclaimer.

## Tests
- Backend: the EW line on a 3-stock synthetic universe matches a hand calculation; clipping works; profile buckets add up to the trade count; an old result without `ew`/`profile` still serialises.
- Frontend: the line and tab render; the tab is hidden when `profile` is missing.
- All checks pass.

## Notes for the planner
