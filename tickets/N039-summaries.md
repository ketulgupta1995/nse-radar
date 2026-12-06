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

### Notes from the N039 implementation (Sonnet)
- **Started while N038 was still `todo`** (owner approved; its live NSE run is pending). Local data was enough: classification, NIFTY 50 / INDIA VIX series.
- **Code:** `analytics/summaries.py` (build, regime, home snapshot, `stages`), job `summaries_build` (stage 8, daily 21:50 weekdays; no followup wiring, it is scheduled on its own), `api/summaries.py` (both routes), migration `020_symbol_summary.sql` (also in `schema.sql`, `SCHEMA_VERSION` 20; `symbol_summary` is `WITHOUT ROWID`). `test_db`/`test_classification` version checks and the table list were updated. Untested on libsql (N048).
- **Route shape (the ticket text was ambiguous):** `GET /api/symbols/{sym}/summary` returns `{symbol, as_of, data, unseen_alerts, watch, position}` with `data` null before the first build (the row's `data` is nested, not merged). `watch` is `{stage, plan: null, starred: false}` or null; `position` is `{id, qty, entry_date, entry_price, stop, target}` or null. `GET /api/home` returns the snapshot (an empty one with `at: null` before the first build) plus `watchlist_stages` `{watching, ready, bought, sold}` and `unseen_alerts`.
- **Stage:** `summaries.stages` gives `bought` (open position), `sold` (closed in the last 30 days), else `watching`. `ready` and the plan columns/starred wait for N044 (it should extend `stages`, and fill `watch.plan`/`starred`).
- **Regime:** reads NIFTY 50 (falls back to the Nifty 500 benchmark if none stored), 200-day average of the last 200 bars, efficiency ratio over 20 bars, last INDIA VIX, breadth from `load_breadth(200)`. A "falling" Nifty wins over "choppy". Fields: `{nifty_vs_200dma_pct, trendiness, vix, breadth_pct, label, suits, high_fear}`; `high_fear` is the flag bool (VIX >= 20). With no Nifty data `label` is null and `suits` empty, so `regime_fit` is false.
- **Choices where the spec is open:** plan = the strategy's own ATR stop/target on the last close (global settings as fallback; `rr` = reward / risk); `live` comes from the precomputed `strategy_records` (n, win_rate; zeros before the first record run); broker = reports with a target in the last 180 days (Buy and Sell both count); sector `rank`/`rs_1m`/`of` use the 1-month figures of `sector_snapshot`; `leaders_rank` ranks every summarised stock by 21-session relative strength vs the Nifty 500 (percentage points). Only enabled strategies count.
- **Home snapshot:** `plan` = up to 10 flagged symbols, watchlisted first, then most strategies, then regime fit; `changed_overnight` = followed (watchlist/open position) stocks whose firing strategies changed since the previous build, else a move of 3% or more (empty on the first build); `sectors` = `{name, rank, rs_1m}` by 1-month rank; `leaders`/`laggards` = 15 each with `rs_5/rs_21/rs_63`, change and sector. An `as_of` key was added next to `at`.
- **Cost:** one frame per universe symbol (about 500) plus the breadth frames (shared cache); like the sector job it runs only in the worker. `symbol_summary` is deleted and rewritten each night, so symbols that left the universe disappear.
- `summaries` imports `signals.log._atr_k` (private helper) to read ATR exits the same way logged signals do.

### Notes from the N039 review (Opus)
- **Verdict: pass.** Contracts match §19.4/§19.5. The summary route nests the row (`{symbol, as_of, data, ...live}`) rather than merging `data`; §19.4 says "that row plus the live parts", so the nested shape stands (N040 reads `data.*`). The extra `as_of` in `home_snapshot` is additive and kept.
- **Fixed:** the regime fell back to the Nifty 500 only when no NIFTY 50 was stored; a short NIFTY 50 series (under 200 bars) gave `label: null`. It now falls back whenever NIFTY 50 is too short for the 200-day average (test added). Migration 020 got the trailing `;` like the others.
- **Checked on a copy of the local DB (offline, sockets blocked):** migrations 19 → 20, re-run safe, fresh schema == migrated (only comment text differs); `summaries_build` 501 rows in ~5–8 s, `as_of` 2026-12-04, regime trending up (Nifty +7.1% vs 200-day, trendiness 0.36, VIX 15.1, breadth 48%); 337 strategy plans, all stop < entry < target; 500 on the leaders board, none stale.
- **For N042:** `home_snapshot.plan` is symbols only (per §19.4) but the cards need agree count, plan, sector and regime fit. Either `/api/home` adds the ≤10 plan rows from `symbol_summary` (10 PK reads, still light) or Home calls the summary route per card. Decide in N042.
- **For N042/N044:** `changed_overnight` compares with the previous build, whatever its date. A second build on the same evening (manual re-run) replaces Friday-vs-Thursday changes with run-vs-run changes. If that matters, keep a per-date baseline (e.g. the previous `as_of`'s strategy ids) in the snapshot.
- `summaries_build` has no trigger from `strategies_run`/`sector_snapshot`; it relies on the 21:50 slot. If bars arrive late and `strategies_run` slips past 21:50, the summaries read the previous day's matches until the next night. Consider making it a followup of `sector_snapshot`/`signals_track` (N048 schedule review).
- `signals.log._atr_k` is imported from outside its module; renaming it to `atr_k` belongs in a ticket that touches `signals/log.py`.
