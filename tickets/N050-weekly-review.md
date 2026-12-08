# N050: Weekly review

SPEC §20.2. Depends on: N049.

Build `signals/review.py`, job `jobs/defs/weekly_review.py` (setting + alert), `api/review.py`, page `pages/Review.tsx` at `/review` (not in the menu) and a link to it from My trades.

Tests: verdict rules, alert outcomes from discovery alerts, the job writes one alert per Sunday, the page renders verdicts and turns a strategy off.

## Notes for the planner
- Home's alert cards showed messages as plain text, so a stock-less alert with a link (the weekly review) had nothing to click. `pages/Home.tsx` now renders such a message as a link; stock alerts are unchanged.
