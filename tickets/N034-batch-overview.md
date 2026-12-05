# N034: Batch overview page
Feature · Depends on: N024, N027, N028 · Model: sonnet

## Goal
A batch (several backtests started together, for example "Run all 23 swing strategies") gets its own page: every config side by side, sortable, with the walk-forward panel. A list page shows all batches.

## Read first
SPEC §12 (batches, §12.6 training vs test period), §17.5, §18. nse-radar: `backend/app/api/backtests.py` (`create_batch`, `list_backtests`, `_brief`, `_load`), `backend/app/api/walkforward.py`, the `backtests` and `job_runs` tables in `backend/app/schema.sql`, `backend/app/jobs/defs/backtest_batch.py`, `backend/app/jobs/defs/backtests_weekly.py`, `frontend/src/pages/Backtests.tsx`, `frontend/src/components/backtests/WalkForwardPanel.tsx`, `frontend/src/components/backtests/SwingPresets.tsx`, `frontend/src/components/backtests/MetricCards.tsx`.

## Facts
- A batch is identified by `backtests.run_id`: every row inserted by `POST /backtests/batch` shares the run id of its `backtest_batch` job. Single backtests also have a `run_id` (their `backtest` job), so a batch is a `run_id` whose `job_runs.job` is `backtest_batch` (check whether `backtests_weekly` makes batches too and include them if so). Only `kind='explore'` rows belong to the batch; `final` runs point back via `parent_id`.
- There is no stored batch name. Use the longest common prefix of the rows' names (trimmed of " #N" and trailing punctuation), else "Batch of N backtests".

## Files and requirements
1. **`GET /api/backtests/batches`** (new module `backend/app/api/batches.py`) returns batches newest first: `[{"run_id", "name", "created_at", "total", "done", "failed", "running", "best": {"id", "name", "cagr", "excess"} | null}]`. "best" is the done row with the highest training-period `cagr` (`metrics.is.cagr`, the same figure the list shows). Use one or two queries in total, not one per batch. Add it to `LIGHT` and `docs/CLOUD_ROUTES.md`.
2. **`GET /api/backtests/batch/{run_id}`** returns `{"run_id", "name", "created_at", "status_counts", "rows": [...]}`. Each row is `{"id", "name", "status", "cagr", "excess", "ew_cagr", "max_drawdown", "volatility", "trades", "win_rate", "avg_hold_days"?, "final_id": int|null}` from the training-period metric set (check `metrics.py` for the exact names, and include whatever MetricCards already shows). It is one query plus at most one for `final` children, and never reads `equity` or `trades` JSON. 404 when the run_id has no explore rows. Add it to `LIGHT` (with a seeded fixture batch) and to `CLOUD_ROUTES.md`. Check for a route clash with `/backtests/batch/{run_id}/walk-forward` (N028) and `/backtests/{backtest_id:int}`.
3. **Frontend pages:**
   - `/backtests/batches` (nav: false; reached from a "Batches" button on the Backtests page header) is a `DataTable` of batches (name, date, progress `done/total`, best config and its yearly return) with links.
   - `/backtests/batch/:runId` (nav: false) shows the header (name, date, progress; while any row is queued or running it polls every 10 s, like other job waits), then a sortable `DataTable` of the configs with `<Explain>` on every metric column (reuse the Explain texts MetricCards uses), each row linking to `/backtests/:id`. Best value per column gets a subtle highlight (a neutral token, not pos/neg). Below it sits the **walk-forward panel**, moved here from the single-backtest result page (remove it there; on a result page that belongs to a batch, show a link "Part of batch: <name>" instead). The §18 disclaimer goes at the bottom.
   - Phone layouts: cards per row (`meta.phone`).
4. **After "Run all 23"** (SwingPresets) and after any batch submit in BacktestForm, navigate to `/backtests/batch/{run_id}` instead of wherever it goes today.
5. Types go in `types.ts`; API calls only through `client.ts`.

## Tests
- Backend: batch list groups correctly (2 batches + 1 single backtest → 2 batches), best-row choice, name prefix rule, detail rows, 404, both routes light.
- Frontend: list renders and links; detail sorts by a column; walk-forward panel is on the batch page and gone from the result page; "Run all 23" navigates to the batch page; phone cards.
- All checks pass.

## Notes for the planner
- Done. `backtests_weekly` rows never get a `run_id` (only `POST /backtests/batch` sets it), so weekly checks are not batches. Both routes require `job_runs.job='backtest_batch'`, so a single backtest's run id gives 404 on the detail route.
- `running` in the list counts only `status='running'` rows; queued rows count only in `total`.
