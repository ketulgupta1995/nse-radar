# N054: Verdicts and switching strategies on evidence

SPEC §22.3. Depends on: N053.

New job `strategy_verdicts` (`jobs/defs/strategy_verdicts.py`): for each strategy with a `strategy_search` row, choose the winner by robust score, create its §12.6 final test, and when it finishes write `strategy_verdicts` with the six checks, verdict and reason. `backtest/verdicts.py`: `checks(...)`, `deflated_sharpe(sharpe, n_trials, n_obs, skew, kurt)`. Settings for every threshold in the §22.3 table (Settings → Strategies). API: `GET /strategies/verdicts`, `POST /strategies/{id}/apply-search`, `POST /strategies/verdicts/switch` (on = pass, off = the rest). UI: a Verdicts tab in `StrategyShell`.

Tests: each check passes and fails at its boundary; deflated Sharpe against a worked example from the paper; the robust-score winner is not the lone peak in a fixture; one final per strategy per search run; apply changes the rule and restarts the live record; switch is confirmed and changes only `enabled`.
