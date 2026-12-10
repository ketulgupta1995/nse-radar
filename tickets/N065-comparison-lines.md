# N065: vs Nifty 500 and vs sector lines

SPEC §23.6. Depends on: N064.

Migration `028_sector_lines.sql` (schema 28; §22's migrations move to 029/030, already updated in SPEC §22 and N053/N057): `sector_lines(sector TEXT, day INTEGER, ret REAL, n INTEGER, PRIMARY KEY(sector, day))`. `sector_snapshot` (run by `evening_build`) stores each NSE sector's equal-weight mean daily return and member count from 2010 (sectors with ≥ 5 members) and upserts it; the first run back-fills. `sectors._group_of` becomes public `group_of`. Route `GET /prices/{sym}/relative?vs=nifty500|sector&interval=&start=` reads only (`index_bars` / `sector_lines` plus the stock's own frame), leaving the stock out of its own sector line: ex-stock return = (n × ret − own return) ÷ (n − 1), compounded and rebased. Chart pane under volume, rebased to 100 at the first visible bar, change at the right; Layers rows 4 and 5 switch it; "Not enough stocks in this sector" disables row 5.

Tests: equal-weight index on a 3-sector fixture, members < 5 skipped, the stock left out of its own line, W/M intervals, route never loads price frames for the whole sector (`test_sector_lines.py`, `test_prices_api.py`); pane appears with the Layers toggle and shows the change (`Chart.test.tsx`).

## Notes for the planner
- `sector_snapshot` is already the name of the sector-map job and of its evening step. The lines are built inside that job (`sector_lines.update` runs after the sector map is saved), so `evening_build.STEPS` is unchanged.
- `sector_lines` also had to go into `backend/app/schema.sql`: fresh databases get their tables from schema.sql, not from migrations (same as 025 to 027). Migration 028 is the upgrade path. test_db's table list is updated.
- Sector membership is the universe (in_universe, watchlist, open positions), the same set the sector map uses. A stock outside that set is not subtracted from its sector's line.
- When a sector has only one member with a return on a day, its ex-stock return is 0 for that day (the formula divides by n − 1).
- Layers row 5 keeps its "Not enough stocks" reason after it is switched off, so it stays disabled. The reason is only known once the row has been switched on (the query is not run before that).
- `GET /prices/{sym}/relative` is added to the LIGHT list in tests/test_route_weight.py and to docs/CLOUD_ROUTES.md (both outside the ticket's file list).
- Not checked in a browser. Headless screenshots belong to N066.
