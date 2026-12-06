# N039: Precomputed stock summaries, regime and home snapshot
Feature · Depends on: N037, N038 · Model: sonnet (review: opus)

## Goal
One nightly job computes everything the summary strip, side panel and Home need (§19.4, §19.5), so every page reads one row instead of fanning out to 7 endpoints.

## Read first
SPEC §19.4, §19.5, §17.5, §18 (sector snapshot N030, research note N032). nse-radar: `backend/app/jobs/defs/sector_snapshot.py`, `backend/app/api/sectors.py`, `backend/app/api/dashboard.py`, `backend/app/api/symbols.py`, `backend/app/api/research.py`, `backend/app/analytics/frames.py` (`load_breadth`, `load_index`), `backend/app/alerts/scanners/regime.py`, `backend/app/alerts/scanners/results_due.py`. market-lab (reference only): `lab/regime.py`.

## Files and requirements
1. **Migration 020:** `symbol_summary(symbol TEXT PRIMARY KEY, as_of TEXT NOT NULL, data TEXT NOT NULL)`.
2. **Job `summaries_build`** (stage after `strategies_run`, `signals_track`, `sector_snapshot`; daily in the evening schedule): builds `data` per §19.4 for the universe + watchlist + positions; writes with one `executemany`. Also computes the regime (§19.5) and writes setting `home_snapshot` (§19.4). Reuse existing helpers (sector ranks from `sector_snapshot`, broker averages from `research_reports`, next results like `results_due`). Leaders/laggards: relative strength vs NIFTY 500 over 5, 21 and 63 sessions, top/bottom 15 for 1m with the other windows alongside, each tagged with its sector.
3. **Routes:**
   - `GET /api/symbols/{sym}/summary` → the row's `data` + `{unseen_alerts, watch:{stage, plan, starred} | null, position | null}` (stage per §19.6; until N044 adds plan columns, stage is `watching` for watchlisted symbols). 404 for an unknown symbol; `{data: null}` before the first build.
   - `GET /api/home` → `home_snapshot` + `{watchlist_stages: counts, unseen_alerts}`.
   Both in `LIGHT` and `CLOUD_ROUTES.md`.
4. `regime_fit` in each summary: true when any firing strategy's style is in `regime.suits`.

## Tests
- Fixture universe of 6 symbols: summary fields (strategies firing with plans, sector rank, broker upside, next results), leaders order, regime labels for the four cases (trending up / choppy / falling / high fear flag).
- Routes are light (one-row reads) and return null data before the first build.
- All checks pass.

## Notes for the planner
