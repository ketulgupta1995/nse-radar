# N041: Alert modes, per-stock alerts and mode comparison
Feature · Depends on: N039 · Model: sonnet (review: opus)

## Goal
Replace "stock X is new on screen Y" alerts with one alert per stock per day, filtered by an **alert mode** the owner picks in Settings (A–E plus `combined`), keep watchlist events on in every mode, and show what each mode would have sent over the last 14 days (§19.3).

## Read first
SPEC §19.3, §13.2. nse-radar: `backend/app/alerts/*` (base, scanners: `screens.py`, `screen_left.py`, `positions.py`, `results_due.py`, `announcements.py`, `catalyst.py`, `trend_exit.py`, `regime.py`), `backend/app/jobs/defs/alerts_scan.py`, `backend/app/api/alerts.py`, `backend/app/api/settings.py`, `frontend/src/pages/Settings.tsx`, `frontend/src/pages/Alerts.tsx`.

## Facts
- Live DB: 132 alerts, 96 of them `screen_new`. Kinds today: announcement, catalyst, market_regime, screen_new, job_refused (+ position kinds).
- `alerts.dedupe_key` is UNIQUE; scanners produce drafts and the base inserts them.

## Files and requirements
1. **Setting `alert_mode`** (default `combined`) in `DEFAULT_SETTINGS`, validated to the six values in §19.3; shown on the Settings page.
2. **Scanner `discover`** (replaces `screens.py` and `screen_left.py`, delete those): reads today's `strategy_results` of enabled strategies, the track records (`strategy_records`) and `symbol_summary`, groups by symbol, applies the selected mode, and writes one alert per qualifying symbol: kind `discover`, dedupe `discover:{symbol}:{as_of}`, message "TRENT: 3 strategies (Quality trend riders, 20-day breakout, Pocket pivot) · Retail leading · 2% from entry", link `?peek=TRENT` on `/`. Watchlisted symbols are excluded here (they get watchlist events). Implement each mode as a small pure function `select(mode, candidates) -> list[symbol]` so the comparison reuses it.
3. **Watchlist events, every mode** (scanner `watchlist_events`, merging what `positions.py`/`results_due.py`/`announcements.py` do for watchlisted and held symbols): reached buy level (stage turns `ready`, needs N044's plan columns; until then skip quietly), near stop (≤ 2% above stop), stop/target hit, results within 3 days, material announcement, time stop. Keep existing kinds where they already exist; just make sure they never depend on `alert_mode`.
4. **Comparison:** at the end of `alerts_scan`, replay the last 14 days: for each day and mode, run `select()` on that day's candidates (from `signals` + outcomes), then aggregate `{alerts, stocks, avg_return_pct, hit_target_pct}` per mode → setting `alert_mode_compare` (§19.3). Light read for the page.
5. **Settings UI:** an "Alerts" card: radio list of the six modes with a one-line plain description each, the comparison table (mode, alerts sent, stocks, average move after, % that hit target, with `<Explain>`), and a note that watchlist alerts are always on. Saving switches mode for the next scan.
6. `/alerts` history page stays reachable from the bell icon; its kind filter lists the new kinds.

## Tests
- Each mode's `select()` on a fixture candidate set (including the `combined` gate + cap and pinned strategies passing gates).
- Discover writes one alert per symbol, never for watchlisted symbols; dedupe holds across two scans.
- Watchlist events fire in `watchlist` mode (E) too.
- Comparison numbers from fixture signals/outcomes.
- Settings: changing mode PUTs `alert_mode`; table renders.
- All checks pass.

## Notes for the planner

### Notes from the N041 implementation (Sonnet)
- **Code.** `alerts/modes.py` (pure `select(mode, candidates)`, `Candidate`, `build`), `alerts/compare.py` (14-day replay, setting `alert_mode_compare`, run at the end of `alerts_scan`), scanners `discover.py` and `watchlist_events.py` (kind `buy_level`). `strategies.py` / `strategy_left.py` are deleted, so the `screen_new` and `screen_left` kinds are gone (old stored alerts keep those kinds and still show in `/alerts`; the Type filter lists only live kinds). New light route `GET /api/alerts/modes` -> `{mode, compare}` (in test_route_weight and CLOUD_ROUTES). Setting `alert_mode` validated in `api/settings.py`. No migration.
- **Candidates.** A stock qualifies when at least one enabled strategy has `first_seen == as_of` (the latest `strategy_results.as_of`); the strategies listed and counted are all enabled strategies flagging it at that `as_of`. This stops a stock re-alerting every day it stays flagged, and bounds the deploy-day flood: the 23 swing strategies all count as new on day one, but `combined`/`top5` cap it at 5 and `walkforward`/`backtest` gate it; `agreement` can still send many on that one day. The comparison groups a day's signals by stock, so its agree count is "strategies that signalled that day", slightly different from the live count.
- **Score** (C/combined): `agree*2 + sector_score + win_rate`, sector_score = (of - rank + 1)/of from the summary's 1-month sector rank (0 if unknown), win_rate = mean live win rate of the flagging strategies as 0..1 (0 when none has live results). Ties break by symbol. "Top third" = rank <= ceil(of/3). The comparison reads today's `symbol_summary` sector ranks, not the ranks of each past day.
- **Message.** "sector leading" is shown when the stock's sector is in the top third, else just the sector name. "N% from entry" compares the last close to the strategy's plan entry; N039's plan entry IS the last close, so it normally reads "at entry". It becomes meaningful only if plans get a different entry later.
- **Watchlist events.** Not physically merged: `positions` (near stop, stop/target hit, time stop), `results_due` and `announcements` already ignore the mode and keep their kinds. Changed thresholds to the ticket's: near stop 3% -> 2% (`NEAR_PCT`), results due 7 -> 3 days (`RESULTS_DUE_DAYS`). SPEC §13.2's table still says 3% / 7 days. `buy_level` returns nothing until `watchlist` has `strategy_id`, `plan_entry`, `plan_stop` (N044); stage rule follows §19.6 (within 1% or past it by strategy style, above the stop), dedupe `buy_level:{sym}:{plan_entry}`. Held symbols are skipped. N044 should reuse `watchlist_events.reached` for its `stages`.
- **Comparison** uses signals of enabled strategies (sources screen/strategy/replay) from the last 14 calendar days; `avg_return_pct` = mean over alerts with an open/closed outcome of the mean `return_pct` of that stock-day's signals (open trades at unrealised); `hit_target_pct` = share of those alerts with a closed signal that exited on `target`. Mode `watchlist` gives zeros and nulls. Replay rows from the N037 replay count, so the table has data on day one.
- **Frontend.** `components/settings/AlertModesCard.tsx` (radio list, table with `<Explain>`), used from `Settings.tsx`; it uses `useApi`, so Settings tests now wrap in a `QueryClientProvider`. `Settings` type got `alert_mode`, plus `AlertMode`/`AlertModes` types. Files outside the ticket's list that changed: `api/types.ts`, `SystemPhone.test.tsx`, `test_route_weight.py`, `docs/CLOUD_ROUTES.md`, `test_alerts.py`/`test_alerts_phase13.py` (removed `screen_new`/`screen_left` tests, adjusted stop-near test to 2%), `alerts_scan.py` description, `db.py` (default setting).
- Home alert cards (N042) can read `discover` alerts: `symbol`, link `/?peek=SYM`, message as in the ticket.
