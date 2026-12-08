"""N049 (SPEC §20.1): the star log, so a starred stock that was never bought can be graded later.

Stocks starred before this migration have no star date; they are logged as starred today (IST),
with no reference close (the grader then uses the frame's own close on that day).
"""

import sqlite3

from app import timeutil

DDL = """CREATE TABLE IF NOT EXISTS star_log (
  id INTEGER PRIMARY KEY, symbol TEXT NOT NULL, strategy_id INTEGER,
  starred_at TEXT NOT NULL, ref_date TEXT NOT NULL, ref_close REAL,
  plan_entry REAL, plan_stop REAL, plan_target REAL, unstarred_at TEXT,
  outcome TEXT NOT NULL DEFAULT 'pending' CHECK (outcome IN
    ('pending','waiting','not_reached','open','target','stop','timed_out','bought','no_plan','no_data')),
  entry_date TEXT, entry_fill REAL, exit_date TEXT, exit_price REAL,
  return_pct REAL, last_bar TEXT, updated_at TEXT,
  UNIQUE (symbol, ref_date))"""


def migrate(conn: sqlite3.Connection) -> None:
    conn.execute(DDL)
    now = timeutil.now_iso()
    conn.execute(
        "INSERT OR IGNORE INTO star_log(symbol, strategy_id, starred_at, ref_date, plan_entry, plan_stop, "
        "plan_target, updated_at) SELECT symbol, strategy_id, ?, ?, plan_entry, plan_stop, plan_target, ? "
        "FROM watchlist WHERE starred=1",
        (now, timeutil.today().isoformat(), now),
    )
