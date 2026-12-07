# N048: Pre-deploy check on a local Turso, then deploy
Ops · Depends on: N047 · Model: Opus + owner

## Goal
Prove the redesigned app works through the real libsql driver on the owner's full data before deploying (§19.9), then deploy once.

## Read first
SPEC §17 (all), §19.9. nse-radar: `backend/app/dbdriver.py`, `backend/app/jobs/drain.py`, `.github/workflows/drain.yml`, `docs/CLOUD_SETUP.md`, `docs/CLOUD_ROUTES.md`, `vercel.json`.

## Work (interactive)
1. Copy `data/stock.db` (restored Dec 2 backup + Dec 2–4 catch-up, schema 17) to a scratch file and serve it with **`turso dev --db-file <copy>`** (`~/.turso/turso`).
2. Point the backend at it (`TURSO_DATABASE_URL=http://127.0.0.1:8080`, `STOCK_RUNTIME=actions` for the drain, then `local`/`vercel`-like for the API) and run: migrations 018–022 through the drain, `strategies_run`, `signals_replay`, `signals_track`, `backtests_weekly` (one window is enough), `summaries_build`, `alerts_scan`, `model_portfolio`.
3. Smoke-test every route in `CLOUD_ROUTES.md` against it (script `scripts/smoke_routes.py`, status 200 and shape checks), plus the frontend build served by the local API: open each of the six pages and the side panel at desktop and 400 px widths; check counts against the plain-SQLite run (same rows).
4. Record results in the ticket. Fix anything found in a follow-up commit before step 5.
5. **Deploy:** tag `pre-redesign` on the current production commit, push main; Vercel deploys; trigger a drain to apply the migrations on Turso; open the app on the phone. No rollback plan (owner decision): phone issues are fixed after deploy; the local copy is the safety net (Turso can be re-seeded from it with `scripts/make_seed.py`).

## Notes for the planner

### Pre-deploy check results (2026-12-07, Opus)
Ran on `turso dev` (sqld) serving a copy of `data/stock.db.pre-n036` (schema 17, Dec 2 backup + Dec 2–4 catch-up), through the real libsql driver.
- `turso dev` does not serve replica sync (`failed to pull db export: 404`), so the drain ran with `STOCK_RUNTIME=actions` and **no** `STOCK_REPLICA_PATH` (every statement remote). The embedded-replica path is the one production already runs daily.
- Migrations 018–024 in 3 s. Counts equal a plain-SQLite migration of the same file: strategies 34 (11 screen + 23 swing), strategy_results 166, signals 1,559, alerts 132, job_runs 750; `screens` gone; `signals_no_update`/`signals_no_delete` present. `signal_outcomes` 0 after 019 (by design, rebuilt by `signals_track`).
- Jobs: `signals_replay` (23 ok) → `strategies_run` (34 ok) → `signals_track` → `alerts_scan` (13 scanners, 5 alerts) → `model_portfolio` (246 days, 187 bought, 177 sold) → `summaries_build` (501, market trending up). Afterwards signals: replay 1,678, screen 1,540, strategy 172, shortlist 20; outcomes 3,410.
- `backtests_weekly`: first run 62/68 failed with Hrana `STREAM_EXPIRED` because, without a replica, `parallel.worker_count` spawns 3 processes on remote connections. With `backtest_workers=1` (what a replica forces in production) 68/68 done in 6 min.
- `scripts/smoke_routes.py` (new) in vercel mode: every GET route in `LIGHT` returns 200 (slowest `/api/cloud/status` 1 s, rest < 220 ms). Skipped for lack of rows in the copy: position checklists, backtest batch + walk-forward, sector detail (classification empty locally), AI request detail.
- Not checked by eye: the six pages at desktop/400 px (owner checks on the phone after deploy).
