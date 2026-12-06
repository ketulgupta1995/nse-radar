"""N044 (SPEC §19.6): the watchlist carries a trade plan, so it can become the My trades board.

- New columns `strategy_id`, `plan_entry`, `plan_stop`, `plan_target`, `starred`.
- Existing rows get the plan of their best firing strategy from `symbol_summary` (highest live win rate,
  then lowest id), if the stock has one. Rows without a firing strategy stay planless (stage `watching`).
"""

import json
import sqlite3

COLUMNS = (
    ("strategy_id", "INTEGER"),
    ("plan_entry", "REAL"),
    ("plan_stop", "REAL"),
    ("plan_target", "REAL"),
    ("starred", "INTEGER NOT NULL DEFAULT 0"),
)


def _has_table(conn: sqlite3.Connection, name: str) -> bool:
    found = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()
    return found is not None


def best_plan(strategies: list[dict]) -> dict | None:
    """The firing strategy with a plan and the best live win rate (ties: lowest id)."""
    usable = [s for s in strategies if (s.get("plan") or {}).get("entry") is not None]
    if not usable:
        return None
    return min(usable, key=lambda s: (-((s.get("live") or {}).get("win_rate") or -1), s["id"]))


def migrate(conn: sqlite3.Connection) -> None:
    have = {r[1] for r in conn.execute("PRAGMA table_info(watchlist)")}
    for name, decl in COLUMNS:
        if name not in have:
            conn.execute(f"ALTER TABLE watchlist ADD COLUMN {name} {decl}")
    if not _has_table(conn, "symbol_summary"):
        return
    for (symbol,) in conn.execute("SELECT symbol FROM watchlist WHERE plan_entry IS NULL").fetchall():
        row = conn.execute("SELECT data FROM symbol_summary WHERE symbol=?", (symbol,)).fetchone()
        best = best_plan(json.loads(row[0]).get("strategies", [])) if row else None
        if best is None:
            continue
        p = best["plan"]
        conn.execute(
            "UPDATE watchlist SET strategy_id=?, plan_entry=?, plan_stop=?, plan_target=? WHERE symbol=?",
            (best["id"], p["entry"], p["stop"], p["target"], symbol),
        )
