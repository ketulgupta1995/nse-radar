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
