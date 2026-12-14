# N053: Strategy search on the laptop

SPEC §22.2. Depends on: N052.

New `backend/app/backtest/search.py`: `space(strategy) -> list[Knob]`, `sample(space, n, seed)`, `neighbours(config, space)`, `training_score(metrics)`. New `scripts/strategy_search.py` (the three stages, workers, resumable jsonl, `--dry-run`, `--strategy`, `--remote`, `--summary`, `--list`, `--delete`), reusing `backtest.parallel` / `backtest.batch` so configs sharing signals share a worker. `scripts/grid_search.py` is deleted. Migration `029_strategy_search.py`: tables `strategy_search` and `strategy_verdicts` (§22.2, §22.3), via `db.has_column`/table checks so Vercel serves before the drain migrates.

First step of the ticket: time 20 configs on the training period with the default workers and write the measured speed and the resulting per-strategy budget into §22.2 and `--dry-run` output.

Tests: the space for a known rule (thresholds, period ladder, exit groups, portfolio knobs); the sample is deterministic and keeps the current settings; neighbours change exactly one knob one step; no run ever simulates a bar on or after `holdout_start`; resume skips finished configs; the summary row shape; `--dry-run` runs nothing.

## Notes for the planner
- The first full search is run by the owner on the laptop (Opus + owner), after review. It needs a local price store current to the latest trading day.
- **Migration number (from the N057 review, 2026-12-14):** N057 shipped `030_quiet_screen_new.sql` and `SCHEMA_VERSION = 30` while 029 was still unbuilt. `db._migrate` only runs files numbered above the DB's stored version, so a `029_*` added now would be skipped on every DB already at 30 (prod after its next drain, the local DB). Number this migration 031 (or the next free number) and set `SCHEMA_VERSION` to match; do not use 029.
