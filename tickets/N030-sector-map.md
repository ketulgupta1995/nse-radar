# N030: Sector map
Feature · Depends on: N029 · Model: sonnet

## Goal
A "Sectors" page shows which NSE sectors are beating the market today, this week, this month and over 3 months; how each sector's rank has moved over the last 10 weeks; the "themes" (basic industries with 5+ stocks beating the market); and a drill-down into any sector's stocks. It's end-of-day data, computed by a job.

## Read first
SPEC §18, §6, §17.5. market-lab (reference only): `app.py` (`ranks_now`, `rank_history`, `themes`, `sector_view`, `stock_row`, `horizon`), `sx/universe.py` (`sector_series`). nse-radar: `backend/app/analytics/frames.py` (`load_frame`, `load_benchmark`, `classification_map` from N029, `industry_of`), `backend/app/analytics/score.py` (`save_prices` pattern), `backend/app/jobs/defs/screens_run.py`, `frontend/src/routes.tsx`.

## Files and requirements
1. **`backend/app/analytics/sectors.py`** (new): `snapshot(symbols, ctx=None) -> dict`. It loads each frame once (last ~300 bars). Grouping is `classification.sector` (N029), falling back to `symbols.industry` when it's missing; a group needs at least 3 stocks. For each sector: the median return of its stocks over 1/5/21/63 days, the same for the whole universe ("market"), `vs_market` for each horizon, rank among sectors for each horizon, breadth (% of its stocks above their 50-day average), the stock count, and `rank_history` (rank by the trailing 21-day median at the end of each of the last 10 weeks, like market-lab's `rank_history`). Themes: basic industries (N029) with 5+ stocks whose median 1-day return beats the market's: `{name, sector, n, beat, pct}`, top 8. Members: per sector, its stocks as `{symbol, name, ret1, ret5, ret21, ret63, rs63, above50: bool, pe}`, so the drill-down needs no frames. Returns `{"at", "as_of", "market": {...}, "sectors": [...], "themes": [...], "members": {sector: [...]}}`.
2. **Job `sector_snapshot`** (`backend/app/jobs/defs/sector_snapshot.py`): daily at 21:40 on weekdays, stage 7. It stores the result in setting `sector_snapshot` and honours `check_stop`.
3. **Routes** (new module `backend/app/api/sectors.py`), each reading the one setting row: `GET /api/sectors?range=d1|w1|m1|m3` returns the sectors sorted by that horizon plus market and themes; `GET /api/sectors/{name}` returns one sector plus its members. 404 for an unknown name. Both go in `LIGHT`.
4. **Page `frontend/src/pages/Sectors.tsx`**, route `/sectors`, label "Sectors", group Research, icon `LayoutGrid`. It has a range toggle (Today / 1W / 1M / 3M), a horizontal bar list of sectors' `vs_market` (pos/neg colour = price direction, allowed) with rank and breadth, and a themes strip. Clicking a sector opens `/sectors/:name` (same file, nav: false): a rank-history sparkline (lightweight-charts line, mocked in tests) and a members `DataTable` (links to /stock). Phone layouts. `<Explain>` on vs-market, rank, breadth and themes. Show the "as of" date.

## Tests
- Backend: synthetic universe of 3 sectors × 4 stocks with known returns → correct medians, ranks, breadth, themes, and the fallback to `symbols.industry`; the job stores the setting; routes are light.
- Frontend: range toggle re-sorts; drill-down renders members.
- All checks pass.

## Notes for the planner
