-- N057 (SPEC §22.6): discovery alerts ('discover', and the old 'screen_new' kind) are now only for
-- watchlisted or held stocks. Alerts already sent for other stocks are marked seen so Home's count drops.
-- Idempotent: only unseen rows change. Version 029 is reserved for N053 (strategy_search) and is not built yet.
UPDATE alerts SET seen_at=strftime('%Y-%m-%dT%H:%M:%S', 'now', '+5 hours', '+30 minutes') || '+05:30'
WHERE seen_at IS NULL AND kind IN ('discover', 'screen_new')
