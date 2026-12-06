"""N037 (SPEC §19.2): backtests carry their strategy id; outcomes are recomputed with strategy exits.

- `backtests.strategy_id` (filled by `backtests_weekly`); old weekly rows are matched by name once.
- `signals_strategy` index for the per-strategy signal list.
- `signal_outcomes` is emptied: it is freely recomputed, and the next `signals_track` run rebuilds every
  row with the strategy's own exits (`rule_exit` included).
"""

import re
import sqlite3

WEEKLY = re.compile(r"^Weekly (?:12m|4y): (.+)$")


def _has(conn: sqlite3.Connection, table: str) -> bool:
    found = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
    return found is not None


def migrate(conn: sqlite3.Connection) -> None:
    if not any(r[1] == "strategy_id" for r in conn.execute("PRAGMA table_info(backtests)")):
        conn.execute("ALTER TABLE backtests ADD COLUMN strategy_id INTEGER")
    ids = {r[0]: r[1] for r in conn.execute("SELECT name, id FROM strategies")}
    for bid, name in conn.execute("SELECT id, name FROM backtests WHERE name LIKE 'Weekly %'").fetchall():
        m = WEEKLY.match(name or "")
        if m and m[1] in ids:
            conn.execute("UPDATE backtests SET strategy_id=? WHERE id=?", (ids[m[1]], bid))
    conn.execute("CREATE INDEX IF NOT EXISTS backtests_strategy ON backtests(strategy_id)")
    if _has(conn, "signals"):  # a very old database gets both from schema.sql
        conn.execute("CREATE INDEX IF NOT EXISTS signals_strategy ON signals(strategy_id, as_of)")
    if _has(conn, "signal_outcomes"):
        conn.execute("DELETE FROM signal_outcomes")
