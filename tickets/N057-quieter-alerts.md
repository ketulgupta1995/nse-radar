# N057: Quieter alerts

SPEC §22.6. Depends on: N056.

The `screen_new` scanner alerts only for watchlist or held stocks. Migration `030_quiet_screen_new.sql` marks existing unseen `screen_new` alerts seen. Alert mode comparison (N041) counts the new rule.

Tests: no alert for an unlisted stock; alert for a starred or held one; migration; the Home alert count.

## Notes for the planner
- 2026-12-10 local DB: 37 of 44 unseen alerts were `screen_new`.

## Review (2026-12-14)
- **Rule applied to `discover`** (N041 replaced `screen_new`). N041's discover alerted only for stocks *not* followed (followed ones got watchlist events); §22.6 reverses that: discovery alerts now only for watchlisted or held (real or paper) stocks, and new ideas live in the evening plan / Ideas (`plan_cards`, built from `strategy_results`, untouched). Not a duplicate of watchlist events: those cover buy level, stop/target, results, news, time stop, never "a strategy newly flagged it".
- **Fix: no echo alert.** Starring an idea from the plan or paper-buying it made the next hourly scan alert that same stock. A flag now counts only if it first appeared on a later day than the stock was listed (`modes.listed_symbols` returns `{symbol: first listed day}`; same rule in the 14-day comparison). A stock added on the day of its flag is not alerted.
- **Copy:** Settings Alerts card and mode E text, and the scanner label, no longer talk about "new stock ideas".
- **Migration 030:** one UPDATE of unseen `discover`/`screen_new` rows, idempotent, no schema change, so code before and after the drain works. 029 gap recorded in N053's notes.
