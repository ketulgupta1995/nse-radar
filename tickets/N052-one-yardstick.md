# N052: One yardstick for judging strategies

SPEC §22.1. Depends on: N027 (equal-weight benchmark), N050.

`backtests_weekly.make_rows` forces `universe="liquid500"` on every weekly row, whatever `_setup_for` borrows. A result on `universe="current"` gets the survivorship warning (§22.1) in `metrics.warnings` and is skipped by the score (§10), the track record and anything that later reads verdicts. The result page and batch overview label the equal-weight line "Market (same stocks, same dates)".

Tests: weekly rows are liquid500 even when the borrowed setup says current; the warning appears only for current; the score ignores current rows; the label.

## Notes for the planner
- Root cause found 2026-12-10: Breakout on volume, Quality in uptrend and Tight base near highs borrowed `current` from old runs (market 25.0% vs 16.2% a year over the same dates).
