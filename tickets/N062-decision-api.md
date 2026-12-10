# N062: The decision: verdict, plan, holding and past ideas

SPEC §23.2. Depends on: N061.

New light route `GET /symbols/{sym}/decision` (`api/decision.py`, logic in `analytics/decision.py` so it is testable without HTTP). The plan comes from the strategy's logged idea in `signals` (`source='strategy'`, switched-on strategy, outcome pending/open or closed in the last 5 trading days), **not** from `symbol_summary` (that plan is recomputed from each evening's close). Leading strategy by live record (`signals/track.py`, live rows only), `?strategy=ID` override, `also` list. Verdicts as in the §23.2 table; holding mode from open positions (real and paper), with `exit_signal` checked by the backtest's own exit code at the last close. Past ideas: live only, switched-on only, with outcome, how it ended, days held and `excess_pct`; summary line numbers. Settings `verdict_zone_atr` 0.5 and `verdict_extended_atr` 1.5 in `DEFAULT_SETTINGS` and Settings → Strategies. Types in `frontend/src/api/types.ts` (`Decision`, `PastIdea`).

Tests (`test_decision.py`): each verdict at its boundary (x = 0.5 and 1.5 exactly, halfway to target, below stop, past max hold, closed by stop within 5 days, flagged today); `none` when only a switched-off strategy or only a replay/shortlist signal exists; leading strategy by record, ties, `?strategy=` override; every holding state; past ideas exclude replay, screen, shortlist and switched-off strategies; summary counts; unknown symbol → 404.

## Notes for the planner
- **Blocker for Settings save:** `backend/app/api/settings.py` `Simple` has no validator for `verdict_zone_atr` / `verdict_extended_atr`, so `PUT /api/settings` with them raises KeyError (500). Add two lines there (e.g. `Annotated[float, Field(ge=0, le=5)]` and `Annotated[float, Field(ge=0.5, le=10)]`). That file was outside this ticket's list, so I did not touch it.
- `docs/CLOUD_ROUTES.md` has no row for `/api/symbols/{sym}/decision`. I added the route to the `LIGHT` list in `backend/tests/test_route_weight.py` (required by the test), but not the doc.
- Fixture objects in `frontend/src/__tests__/Settings.test.tsx` and `SystemPhone.test.tsx` gained the two new keys (needed for `tsc`).
- `tickets/README.md` status for N062 left as `todo` (not in this ticket's file list).
- Live record: computed in `analytics/decision.py` (`_records`) from `source='strategy'` closed rows only, because `track.track_record` has no `avg_excess_pct` and also counts `screen`/`replay`.
- No trading-day helper exists in `analytics/calendar.py`; trading days are counted from the stock's own bar index.
- Exit check reuses `signals/outcome._exit_defs` / `_rule_signals` and the `rule_exit` check (no fundamentals or cross-stock ranks, as the outcome logger does).
- Interpretations: `past` includes pending/open ideas too (so `closed` and `beat` are counts within it); a target-closed idea within 5 days falls through to the price verdicts; `?strategy=` naming a non-candidate is ignored; `risk_inr` is the loss on the `exit_config` notional.
