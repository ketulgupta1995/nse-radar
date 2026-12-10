-- SPEC §22.9: one evening build (job evening_build, every 15 minutes) fetches the day's NSE prices and
-- index as soon as they are out, then runs these steps once, in order. Their own clock times go.
-- The evening_build schedule row itself is created by scheduler.ensure_schedules().
UPDATE job_schedules SET kind='manual', interval_min=NULL, at_time=NULL, weekday=NULL, weekdays_only=0,
  next_run_at=NULL
WHERE job IN ('bars.nse_bhav.daily', 'index.nse_archives', 'strategies_run', 'sector_snapshot',
  'swing_radar', 'skipped_track', 'summaries_build')
