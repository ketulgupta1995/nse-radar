-- 2026-12-06: precomputed per-stock summary row, rebuilt nightly by `summaries_build` (N039, SPEC §19.4).
CREATE TABLE IF NOT EXISTS symbol_summary (
  symbol TEXT PRIMARY KEY, as_of TEXT NOT NULL, data TEXT NOT NULL) WITHOUT ROWID;
