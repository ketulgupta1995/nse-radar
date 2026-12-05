# N032: Research note (no Wikipedia)
Feature · Depends on: N029, N030, N031 · Model: sonnet

## Goal
A "Note" tab on every stock page: a one-page plain-language note covering what kind of business this is (from an industry explainer, **never Wikipedia**), how results are moving, its finances, valuation against peers and its sector, sector strength, which parts of the economy move it and how they're doing, a strengths/weaknesses list built from the numbers, and a score out of 100.

## Read first
SPEC §18, §9 (fundamentals), §17.5. market-lab (reference only): `lab/research.py` (`build`: the sections, the 0–10 sub-scores, weights, grade, SWOT rules; **skip `wiki()` entirely**), `lab/industries.py` (explainers per basic industry and `FACTOR_NAMES`). nse-radar: `backend/app/analytics/fundamentals.py` (`FIELDS`, `QUARTER_FIELDS`), `backend/app/api/fundamentals.py`, `backend/app/analytics/frames.py` (`classification_map`, `load_index`), the `sector_snapshot` setting (N030), `frontend/src/pages/Stock.tsx`, `frontend/src/components/stock/`.

## Files and requirements
1. **`backend/app/presets/industries.json`** (new): port market-lab's `industries.py` data, keyed by NSE basic industry: `{"<basic industry>": {"what": "...", "earns": "...", "factors": {"oil": -1, "rates": 1, ...}}}`, plus `"_factors": FACTOR_NAMES`. A missing basic industry falls back to a generic sentence about its sector.
2. **`backend/app/analytics/research_note.py`** (new): `build(sym, conn) -> dict`, which reads only: the merged `fundamentals` row, the last 8 `quarters` rows, the `classification` row, peers (same basic industry, otherwise the same sector; ≤ 8 peers' fundamentals in **one** query), the `sector_snapshot` setting (this sector's rank and vs_market), one stock frame (for trend and returns), and `frames.load_index` for INDIA VIX, BRENT and USDINR (3-month change). Sections: `business`, `results` (revenue/profit trend, YoY), `finances` (ROE, debt to equity …), `valuation` (P/E vs sector P/E vs peers' median), `peers` (table rows), `sector` (rank, vs market), `economy` (each factor: name, direction for this industry, the factor's recent move where there's a series for it, a plain verdict), `technical` (above or below the 50/200-day average, 63-day RS), `scores` (0–10 each: growth, profitability, balance sheet, valuation, sector, economy, technical), `weights`, `total` (0–100), `grade` (A–E), `swot` {Strengths, Weaknesses} (rule-based sentences from the numbers, as market-lab does), `missing` (a list of what had no data). Never invent text: every sentence comes from a template filled with a number.
3. **`GET /api/research-note/{sym}`** (new module `backend/app/api/research_note.py`); keep the total statement count under the `LIGHT` budget. Add it to `LIGHT`.
4. **Frontend `components/stock/ResearchNote.tsx`**: a "Note" tab on laptop (right-hand tabs) and on phone. Score dial (the number plus grade), the section cards, a sub-score bar list with `<Explain>` per score, peer `DataTable`, strengths/weaknesses lists, "what we had no data for", and the §18 disclaimer. Types go in `types.ts`.

## Tests
- Backend: a fixture stock with fundamentals/quarters/classification/peers/snapshot/index series → sections filled, score in 0–100, a known SWOT line appears; a stock with nothing → `missing` filled and no crash; route is light. No network, no Wikipedia anywhere (`grep -ri wikipedia backend/app` is empty).
- Frontend: tab renders sections; missing data shows the empty state.
- All checks pass.

## Notes for the planner
