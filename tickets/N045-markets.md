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

### Notes from the N045 implementation (Sonnet)
- **Box size** is the average daily value traded (close x volume, last 20 bars, rupees crore): `sector_snapshot` now has `traded` on every sector and member (`analytics/sectors._closes` returns it next to the closes; needs one more sector-map run to appear, until then boxes fall back to the stock count). Colour = `vs_market` for sectors; for stocks the window's return minus the market's middle stock. Windows are 1d / 1w / 1m (the 3m figure stays in the data and in the leaders board).
- **Macro:** `summaries.macro()` reads NIFTY 50, INDIA VIX, BRENT, USDINR (`frames.load_index`) and `summaries.save` writes setting `markets_macro`; `GET /api/markets/macro` (new `api/markets.py`) reads it, four empty tiles before the first build. Added to `LIGHT`, CLOUD_ROUTES.
- **Brokers:** `/research/reports` got a `sector` field (join on `classification`) and an optional `?sector=` filter; the page filters client-side on the latest 200.
- **Leaders** come from `GET /home` (`leaders`/`laggards`, vs the Nifty 500; labelled "vs Nifty"), so they share the cache with Home.
- Deleted `Sectors.tsx`, `Research.tsx` and their tests; routes `/sectors*` and `/research` are gone (no redirects). `/markets` sits in the Research sidebar group until N047 reshuffles it. Old `Sectors.test` "rank chart" coverage is gone with the page: the per-sector rank-history chart is no longer shown anywhere (the data stays in the snapshot).
- Files outside the list: `api/types.ts`, `routes.tsx`, `test_route_weight.py`, `docs/CLOUD_ROUTES.md`, `test_summaries.py`/`test_sectors.py` (tests for the above).

### Notes from the N045 review (Opus)
- Commit a440661 is self-consistent and its hunks in `routes.tsx`, `api/types.ts`, `CLOUD_ROUTES.md` and `test_route_weight.py` survive f72af2a/6223b68/4a32668. No `/sectors` or `/research` page links remain (only the `/api/sectors*` and `/api/research/reports` data routes, which Markets uses).
- Run on a copy of the local DB (network blocked): `sector_snapshot` 6.7 s, 19 sectors all with `traded` > 0, 500 members none missing; `summaries_build` 4.2 s, 501 summaries, all four macro tiles filled. `traded` reuses the frames the job already loads, so no extra cost.
- Fix: a sector with fewer than `MIN_GROUP` stocks is not in the snapshot (1 of 20 NSE sectors locally), so N040's strip link `/markets?sector=` gave a red "Unknown sector"; it now shows a "Not on the map" empty state (test added). The macro strip also shows its error instead of a skeleton forever.
- Follow-up (N047): the treemap window (1d/1w/1m) is not in the URL; the broker feed filters the latest 200 client-side (the `?sector=` API filter is unused by the page). The macro tile delta uses pos/neg colours, which reads oddly for India VIX (up = more fear).
