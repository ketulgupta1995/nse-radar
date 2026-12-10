# N057: Quieter alerts

SPEC §22.6. Depends on: N056.

The `screen_new` scanner alerts only for watchlist or held stocks. Migration `030_quiet_screen_new.sql` marks existing unseen `screen_new` alerts seen. Alert mode comparison (N041) counts the new rule.

Tests: no alert for an unlisted stock; alert for a starred or held one; migration; the Home alert count.

## Notes for the planner
- 2026-12-10 local DB: 37 of 44 unseen alerts were `screen_new`.
