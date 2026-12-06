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
