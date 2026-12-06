-- 2026-12-06: the paper "model portfolio" that follows the enabled strategies (N046, SPEC §19.7).
CREATE TABLE IF NOT EXISTS model_trades (
  id INTEGER PRIMARY KEY, strategy_id INTEGER NOT NULL, symbol TEXT NOT NULL,
  entry_date TEXT NOT NULL, entry_price REAL NOT NULL, qty INTEGER NOT NULL,
  exit_date TEXT, exit_price REAL, exit_reason TEXT,
  status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','closed')));
CREATE INDEX IF NOT EXISTS model_trades_status ON model_trades(status, exit_date);
CREATE TABLE IF NOT EXISTS model_equity (
  day TEXT PRIMARY KEY, equity REAL NOT NULL, nifty REAL) WITHOUT ROWID;
