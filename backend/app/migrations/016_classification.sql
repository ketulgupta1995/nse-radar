-- 2026-12-05: NSE four-level classification per stock (N029).
CREATE TABLE IF NOT EXISTS classification (
  symbol TEXT PRIMARY KEY, macro TEXT, sector TEXT, industry TEXT, basic_industry TEXT,
  pe REAL, sector_pe REAL, high52 REAL, low52 REAL,
  source TEXT NOT NULL, fetched_at TEXT NOT NULL) WITHOUT ROWID;
