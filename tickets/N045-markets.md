# N045: Markets page
Feature · Depends on: N039 · Model: sonnet (review: opus)

## Goal
One **Markets** page (§19.8): sector heat map, leaders and laggards, broker reports feed and macro, replacing Sectors and Broker reports.

## Read first
SPEC §18 (N030 sector map, N031 macro), §19.4, §19.8. nse-radar: `frontend/src/pages/Sectors.tsx`, `frontend/src/pages/Research.tsx`, `backend/app/api/sectors.py`, `backend/app/api/research.py`, `backend/app/jobs/defs/sector_snapshot.py`. market-lab (reference only): `web/sector.html` (heat map layout, drill-down).

## Files and requirements
1. **Sector treemap** (`Treemap` from N035): one box per sector (and per basic industry / stock on drill-down), **sized by total market value traded or market cap** (whichever `sector_snapshot` has; add it there if missing), coloured by strength vs Nifty, window switch 1d / 1w / 1m (from `sector_snapshot`). Click → the sector's stocks as a treemap (each opens the side panel). URL `?sector=` keeps the drill-down.
2. **Leaders / laggards** (from `home_snapshot`): full list (top/bottom 15) with 1w/1m/3m columns and sector chips filter.
3. **Broker reports feed:** latest reports (stock, broker, target, upside, date) with stock opening the side panel; filter by sector.
4. **Macro strip:** NIFTY 50, India VIX, Brent, USD/INR tiles with 1m change and a sparkline (`frames.load_index` via a light route `GET /api/markets/macro` reading a precomputed setting written by `summaries_build`).
5. Delete `Sectors.tsx` and `Research.tsx` and their routes (no redirects: N047 rewrites stored links).
6. Phone: tabs Sectors · Leaders · Brokers · Macro.

## Tests
- Treemap gets sizes and values from the snapshot; heat steps from values; drill-down via URL; leaders filter; broker feed opens peek; macro tiles with missing series show "no data".
- All checks pass.

## Notes for the planner
