# N029: NSE four-level classification
Feature · Depends on: — · Model: sonnet

## Goal
Store NSE's own four-level classification for every universe stock, macro → sector → industry → basic industry, plus the stock's P/E, its sector's P/E and its 52-week high/low, refreshed weekly. N030 (sector map) and N032 (research note) build on it.

## Read first
SPEC §18, §3 (sources), §4, `docs/ADDING_A_SOURCE.md`. market-lab (reference only): `sx/universe.py` (`quote`, `build_classification`: the shape of NSE's `api/quote-equity` JSON: `industryInfo.{macro,sector,industry,basicIndustry}`, `metadata.pdSymbolPe`, `metadata.pdSectorPe`, `priceInfo.weekHighLow.{min,max}`). nse-radar: `backend/app/sources/base.py` (`Capability`, `CapabilitySpec`), `backend/app/sources/adapters/nse_api.py`, `backend/app/sources/jobs.py` (the capability dispatch), `backend/app/sources/store.py`, `backend/app/db.py` (`SCHEMA_VERSION`, migrations), `backend/app/schema.sql`, `backend/app/api/symbols.py`.

## Files and requirements
1. **Schema (allowed here):** a new table in `schema.sql` plus migration `016_classification.sql`, and bump `SCHEMA_VERSION` to 16:
   `classification(symbol TEXT PRIMARY KEY, macro TEXT, sector TEXT, industry TEXT, basic_industry TEXT, pe REAL, sector_pe REAL, high52 REAL, low52 REAL, source TEXT NOT NULL, fetched_at TEXT NOT NULL) WITHOUT ROWID`.
2. **New capability `classification`** (`by_symbol`): add it to the `Capability` literal, add a `Classification` dataclass in `base.py` and a `BaseSource.classification(symbol)` method, a dispatch line in `sources/jobs.py`, and a saver in `store.py` (upsert, `executemany`). Implement it in `nse_api.py` using its existing NSE session/HTTP code: GET `https://www.nseindia.com/api/quote-equity?symbol=<SYM>`. JobVariant: weekly, Sunday 11:00, `max_items=WHOLE_UNIVERSE`, `min_age_hours=144`. Add the parse function at module level and test it with a fixture.
3. **Fixture:** `backend/tests/fixtures/nse_quote_equity.json`, a realistic hand-written sample of the response (the fields above plus a few unrelated keys). No network.
4. **`GET /api/symbols/{sym}`** also returns `"classification": {...} | null` (one extra PK read). Show the four levels as small chips in the Stock page header (laptop and phone), with an `<Explain>`: "NSE's own grouping: from the broad economy area down to the exact business."
5. `frames.py` gets `classification_map() -> dict[symbol, dict]` (one query, cached like `industry_of`, cleared by `invalidate()`), for N030/N032.

## Tests
- Parser on the fixture; the saver upserts; the migration on an old-version DB; the symbols route includes it and stays light; the source registry lists the new capability.
- Frontend: chips render, and nothing breaks when it's null.
- All checks pass.

## Notes for the planner
