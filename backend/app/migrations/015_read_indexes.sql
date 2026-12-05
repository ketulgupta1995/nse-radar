-- 2026-12-05: indexes for the queries Vercel polls, so Turso reads a few index rows, not whole tables.
CREATE INDEX IF NOT EXISTS job_runs_status ON job_runs(status, id);
CREATE INDEX IF NOT EXISTS job_runs_job_status ON job_runs(job, status, id);
CREATE INDEX IF NOT EXISTS alerts_created ON alerts(created_at);
CREATE INDEX IF NOT EXISTS alerts_unseen ON alerts(created_at) WHERE seen_at IS NULL;
CREATE INDEX IF NOT EXISTS announcements_ts ON announcements(ts);
CREATE INDEX IF NOT EXISTS news_items_ts ON news_items(ts);
CREATE INDEX IF NOT EXISTS source_fetch_recent ON source_fetch(source, fetched_at, status);
