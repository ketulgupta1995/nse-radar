-- 2026-12-05: indexes so batch pages and the research note read a few index rows, not whole tables.
-- backtests: `kind`/`parent_id` sit after the big equity/trades columns, so a scan on them reads every
-- row's overflow pages; run_id/parent_id lookups now go straight to the batch's rows.
CREATE INDEX IF NOT EXISTS backtests_run ON backtests(run_id);
CREATE INDEX IF NOT EXISTS backtests_parent ON backtests(parent_id, kind);
-- explore count on the backtest page:
CREATE INDEX IF NOT EXISTS backtests_kind ON backtests(kind, id);
CREATE INDEX IF NOT EXISTS classification_basic ON classification(basic_industry);
CREATE INDEX IF NOT EXISTS classification_sector ON classification(sector);
-- job run polls (Screener, backtests, screen editor): read only the failed items, not every item of the run:
CREATE INDEX IF NOT EXISTS job_items_failed ON job_items(run_id, key) WHERE status='failed';
