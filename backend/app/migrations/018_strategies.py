"""N036 (SPEC §19.1): screens and swing presets become one `strategies` table.

A Python step, not SQL, because exits and styles are chosen per row. `migrate(conn)` runs inside the
transaction that `db._migrate` opens. It never needs `PRAGMA foreign_keys=OFF` (Turso refuses it): the
only table pointing at `signals` is rebuilt around it (back up `signal_outcomes`, rebuild `signals`,
recreate `signal_outcomes`), so no foreign key is ever violated.
"""

import json
import re
import sqlite3
from pathlib import Path

PRESETS = Path(__file__).resolve().parent.parent / "presets"

STYLE_BY_NAME = {
    "Quality in uptrend": "quality", "Quality trend riders": "quality",
    "Steady quality leaders": "quality", "Promoters buying, in uptrend": "quality",
    "Breadth trend riders": "trend", "Leaders in leading industries": "trend",
    "Results winners": "trend", "Breakout on volume": "breakout", "52-week high breakout": "breakout",
    "Tight base near highs": "breakout",
    "Short dip in uptrend": "dip",
}  # fmt: skip
EXIT_SET_BY_STYLE = {
    "quality": "position", "trend": "trend", "breakout": "swing", "dip": "short_dip", "custom": "swing",
}  # fmt: skip

STRATEGIES = """CREATE TABLE IF NOT EXISTS strategies (
  id INTEGER PRIMARY KEY, key TEXT NOT NULL UNIQUE, name TEXT NOT NULL UNIQUE, description TEXT,
  style TEXT NOT NULL CHECK (style IN ('quality','trend','breakout','pullback','dip','pattern','custom')),
  entry_rule TEXT NOT NULL, exits TEXT NOT NULL,
  origin TEXT NOT NULL CHECK (origin IN ('screen','swing','user','ai')),
  enabled INTEGER NOT NULL DEFAULT 1, pinned INTEGER NOT NULL DEFAULT 0, is_preset INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL)"""
STRATEGY_RESULTS = """CREATE TABLE IF NOT EXISTS strategy_results (
  strategy_id INTEGER NOT NULL REFERENCES strategies(id) ON DELETE CASCADE, symbol TEXT NOT NULL,
  as_of TEXT NOT NULL, values_json TEXT NOT NULL, first_seen TEXT NOT NULL,
  PRIMARY KEY (strategy_id, symbol))"""
SIGNALS_NEW = """CREATE TABLE signals_new (
  id INTEGER PRIMARY KEY,
  source TEXT NOT NULL CHECK (source IN ('screen','shortlist','strategy','replay')),
  strategy_id INTEGER NOT NULL DEFAULT 0, strategy_name TEXT, symbol TEXT NOT NULL, as_of TEXT NOT NULL,
  rank INTEGER, score REAL, components TEXT, reasons TEXT NOT NULL DEFAULT '[]',
  planned_entry REAL NOT NULL, atr14 REAL NOT NULL, planned_stop REAL NOT NULL, planned_target REAL NOT NULL,
  exit_config TEXT NOT NULL, rule_hash TEXT, score_weights TEXT NOT NULL, app_version TEXT NOT NULL,
  bars_as_of TEXT NOT NULL, created_at TEXT NOT NULL,
  UNIQUE (source, strategy_id, symbol, as_of))"""
SIGNAL_REST = (
    "symbol, as_of, rank, score, components, reasons, planned_entry, atr14, planned_stop, planned_target, "
    "exit_config, rule_hash, score_weights, app_version, bars_as_of, created_at"
)
SIGNAL_OUTCOMES = """CREATE TABLE signal_outcomes (
  signal_id INTEGER PRIMARY KEY REFERENCES signals(id),
  status TEXT NOT NULL CHECK (status IN ('pending','open','closed','no_data')),
  entry_date TEXT, entry_fill REAL, gap_pct REAL, stop_level REAL, target_level REAL,
  exit_date TEXT, exit_fill REAL, exit_reason TEXT, days_held INTEGER, return_pct REAL, r_multiple REAL,
  mfe_r REAL, mae_r REAL, stock_cc_pct REAL, nifty_cc_pct REAL, excess_pct REAL,
  last_bar TEXT, updated_at TEXT NOT NULL)"""
TRIGGERS = (
    "CREATE TRIGGER IF NOT EXISTS signals_no_update BEFORE UPDATE ON signals "
    "BEGIN SELECT RAISE(ABORT, 'signals is append-only'); END",
    "CREATE TRIGGER IF NOT EXISTS signals_no_delete BEFORE DELETE ON signals "
    "BEGIN SELECT RAISE(ABORT, 'signals is append-only'); END",
    "CREATE INDEX IF NOT EXISTS signals_as_of ON signals(as_of)",
)
JOB_RENAMES = (
    ("screens_run", "strategies_run"),
    ("screen_preview", "strategy_preview"),
)


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "strategy"


def _has(conn: sqlite3.Connection, table: str) -> bool:
    found = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
    return found is not None


def _exit_sets() -> dict[str, list]:
    return json.loads((PRESETS / "exit_sets.json").read_text(encoding="utf-8"))


def _backtest_exits(conn: sqlite3.Connection) -> list[dict]:
    """Configs of the non-weekly backtests, newest first (what `_setup_for` searches)."""
    rows = conn.execute(
        "SELECT config FROM backtests WHERE name IS NULL OR name NOT LIKE 'Weekly %' ORDER BY id DESC"
    ).fetchall()
    return [json.loads(r[0]) for r in rows]


def _exits_for(rule: dict, style: str, history: list[dict], sets: dict[str, list]) -> list:
    from app.jobs.defs.backtests_weekly import _same_rule

    for cfg in history:
        if cfg.get("exits") and _same_rule(cfg.get("entry_rule") or {}, rule):
            return cfg["exits"]
    return sets[EXIT_SET_BY_STYLE[style]]


def _copy_screens(conn: sqlite3.Connection) -> None:
    conn.execute(STRATEGIES)
    conn.execute(STRATEGY_RESULTS)
    if not _has(conn, "screens"):
        return
    sets, history = _exit_sets(), _backtest_exits(conn)
    keys: set[str] = set()
    for r in conn.execute("SELECT * FROM screens ORDER BY id").fetchall():
        style = STYLE_BY_NAME.get(r["name"], "custom")
        rule = json.loads(r["rule"])
        key = slug(r["name"])
        key = key if key not in keys else f"{key}-{r['id']}"
        keys.add(key)
        conn.execute(
            "INSERT OR IGNORE INTO strategies(id, key, name, description, style, entry_rule, exits, origin, "
            "enabled, pinned, is_preset, created_at, updated_at) VALUES (?,?,?,?,?,?,?,'screen',1,0,?,?,?)",
            (r["id"], key, r["name"], r["description"], style, r["rule"],
             json.dumps(_exits_for(rule, style, history, sets)), r["is_preset"], r["created_at"],
             r["updated_at"]),
        )  # fmt: skip
    if _has(conn, "screen_results"):
        conn.execute(
            "INSERT OR IGNORE INTO strategy_results(strategy_id, symbol, as_of, values_json, first_seen) "
            "SELECT screen_id, symbol, as_of, values_json, first_seen FROM screen_results"
        )
        conn.execute("DROP TABLE screen_results")
    conn.execute("DROP TABLE screens")


def _rebuild_signals(conn: sqlite3.Connection) -> None:
    """New CHECK and column names: copy every row with its id, then recreate triggers and outcomes."""
    if not _has(conn, "signals"):  # a very old database: schema.sql creates the final table
        return
    if "strategy_id" in {r[1] for r in conn.execute("PRAGMA table_info(signals)")}:
        return
    outcomes = _has(conn, "signal_outcomes")
    conn.execute("DROP TABLE IF EXISTS signal_outcomes_bak")
    if outcomes:
        conn.execute("CREATE TABLE signal_outcomes_bak AS SELECT * FROM signal_outcomes")
        conn.execute("DROP TABLE signal_outcomes")
    conn.execute("DROP TABLE IF EXISTS signals_new")
    conn.execute(SIGNALS_NEW)
    new_cols = f"id, source, strategy_id, strategy_name, {SIGNAL_REST}"
    old_cols = f"id, source, screen_id, screen_name, {SIGNAL_REST}"
    conn.execute(f"INSERT INTO signals_new({new_cols}) SELECT {old_cols} FROM signals")
    conn.execute("DROP TABLE signals")  # DROP TABLE fires no triggers
    conn.execute("ALTER TABLE signals_new RENAME TO signals")
    for stmt in TRIGGERS:
        conn.execute(stmt)
    conn.execute(SIGNAL_OUTCOMES)
    if outcomes:
        conn.execute("INSERT INTO signal_outcomes SELECT * FROM signal_outcomes_bak")
        conn.execute("DROP TABLE signal_outcomes_bak")


def _rename_references(conn: sqlite3.Connection) -> None:
    if any(r[1] == "source_screen_id" for r in conn.execute("PRAGMA table_info(positions)")):
        conn.execute("ALTER TABLE positions RENAME COLUMN source_screen_id TO source_strategy_id")
    conn.execute("UPDATE OR IGNORE settings SET key='strategy_last_runs' WHERE key='screen_last_runs'")
    conn.execute("DELETE FROM settings WHERE key='screen_last_runs'")
    for old, new in JOB_RENAMES:
        conn.execute("UPDATE OR IGNORE job_schedules SET job=? WHERE job=?", (new, old))
        conn.execute("DELETE FROM job_schedules WHERE job=?", (old,))
        conn.execute("UPDATE job_runs SET job=? WHERE job=?", (new, old))


def migrate(conn: sqlite3.Connection) -> None:
    _copy_screens(conn)
    _rebuild_signals(conn)
    _rename_references(conn)
