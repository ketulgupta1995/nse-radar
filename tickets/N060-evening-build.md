# N060: Evening build: ideas ready soon after NSE publishes

SPEC §22.9. Depends on: —. Built inline by Opus on 2026-12-10 at the owner's request (urgent, ahead of N052).

New `jobs/defs/evening_build.py` and `runner.run_inline`; today's missing by-date file is "not published yet"; single follow-up chain; migration `027_evening_build.sql` (schema 27) moves the old clock times to manual; "Refresh now" queues a forced build; `GET /home` `data.plan_built` and the Home line; Vercel crons at 12 and 13 UTC on weekdays.

Tests: `test_evening_build.py` (target day, waiting for prices and for the index, builds once in order, up to date, failing step, market closed, refresh without fetch), today's 404 retried (`test_source_jobs.py`), refresh queues the build (`test_jobs_api.py`), `plan_built` on Home (`test_dashboard.py`, `Home.test.tsx`).

## Notes for the planner
- NSE's real publish time is unknown: the app never tried before 20:18. The first evenings' `evening_build` runs ("Waiting for NSE" messages) show it.
- Optional owner step for exact timing: an external scheduler calling `/api/cloud/tick` (see §22.9).
