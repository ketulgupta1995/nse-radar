"""Migration 018 (N036): screens + swing presets become strategies, on a fixture DB at v17."""

import json
import sqlite3

import pytest

from app import db

OLD_DDL = """
DROP TABLE strategy_results; DROP TABLE strategies; DROP TABLE signal_outcomes; DROP TABLE signals;
CREATE TABLE screens (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, description TEXT, rule TEXT NOT NULL,
  is_preset INTEGER NOT NULL DEFAULT 0, created_by TEXT NOT NULL DEFAULT 'user'
    CHECK (created_by IN ('preset','user','ai')),
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE screen_results (
  screen_id INTEGER NOT NULL REFERENCES screens(id) ON DELETE CASCADE, symbol TEXT NOT NULL,
  as_of TEXT NOT NULL, values_json TEXT NOT NULL, first_seen TEXT NOT NULL, PRIMARY KEY (screen_id, symbol));
CREATE TABLE signals (
  id INTEGER PRIMARY KEY, source TEXT NOT NULL CHECK (source IN ('screen','shortlist')),
  screen_id INTEGER NOT NULL DEFAULT 0, screen_name TEXT, symbol TEXT NOT NULL, as_of TEXT NOT NULL,
  rank INTEGER, score REAL, components TEXT, reasons TEXT NOT NULL DEFAULT '[]',
  planned_entry REAL NOT NULL, atr14 REAL NOT NULL, planned_stop REAL NOT NULL, planned_target REAL NOT NULL,
  exit_config TEXT NOT NULL, rule_hash TEXT, score_weights TEXT NOT NULL, app_version TEXT NOT NULL,
  bars_as_of TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE (source, screen_id, symbol, as_of));
CREATE INDEX signals_as_of ON signals(as_of);
CREATE TRIGGER signals_no_update BEFORE UPDATE ON signals
  BEGIN SELECT RAISE(ABORT, 'signals is append-only'); END;
CREATE TRIGGER signals_no_delete BEFORE DELETE ON signals
  BEGIN SELECT RAISE(ABORT, 'signals is append-only'); END;
CREATE TABLE signal_outcomes (
  signal_id INTEGER PRIMARY KEY REFERENCES signals(id),
  status TEXT NOT NULL CHECK (status IN ('pending','open','closed','no_data')),
  entry_date TEXT, entry_fill REAL, gap_pct REAL, stop_level REAL, target_level REAL,
  exit_date TEXT, exit_fill REAL, exit_reason TEXT, days_held INTEGER, return_pct REAL, r_multiple REAL,
  mfe_r REAL, mae_r REAL, stock_cc_pct REAL, nifty_cc_pct REAL, excess_pct REAL,
  last_bar TEXT, updated_at TEXT NOT NULL);
ALTER TABLE positions RENAME COLUMN source_strategy_id TO source_screen_id;
"""

QUALITY = next(
    p
    for p in json.loads((db.PRESETS_DIR / "strategies.json").read_text())
    if p["name"] == "Quality in uptrend"
)
DIP = next(
    p
    for p in json.loads((db.PRESETS_DIR / "strategies.json").read_text())
    if p["name"] == "Short dip in uptrend"
)
USER_RULE = {"all": [{"left": {"ind": "close"}, "op": ">", "right": {"value": 123}}]}
OTHER_RULE = {"all": [{"left": {"ind": "close"}, "op": ">", "right": {"value": 456}}]}
OWN_EXITS = [{"type": "stop_atr", "params": {"k": 1.5}}, {"type": "time_stop", "params": {"days": 15}}]
WEEKLY_EXITS = [{"type": "stop_atr", "params": {"k": 9}}, {"type": "time_stop", "params": {"days": 5}}]


def _v17_db() -> None:
    """A fresh DB turned back into the v17 shape, with data in every table the migration touches."""
    db.init_db()
    conn = db.connect()
    conn.execute("DELETE FROM job_schedules")
    conn.executescript(OLD_DDL)
    conn.execute("INSERT INTO settings(key, value) VALUES ('screen_last_runs', '{\"3\": \"2026-12-01\"}')")
    conn.execute("INSERT INTO job_schedules(job, kind) VALUES ('screens_run', 'daily')")
    conn.execute(
        "INSERT INTO job_runs(job, trigger, status, queued_at) VALUES ('screens_run','manual','done','x')"
    )
    screens = [
        (3, "Quality in uptrend", QUALITY["entry_rule"], 1, "preset"),
        (15, "Short dip in uptrend", DIP["entry_rule"], 1, "preset"),
        (20, "My Own: screen!", USER_RULE, 0, "user"),
        (21, "Other", OTHER_RULE, 0, "ai"),
    ]
    for sid, name, rule, preset, by in screens:
        conn.execute(
            "INSERT INTO screens VALUES (?,?,?,?,?,?,'2026-11-01T00:00:00','2026-11-02T00:00:00')",
            (sid, name, f"about {name}", json.dumps(rule), preset, by),
        )
    conn.executemany(
        "INSERT INTO screen_results VALUES (?,?,?,?,?)",
        [
            (3, "AAA", "2026-12-01", '{"Close": 1}', "2026-11-20"),
            (20, "BBB", "2026-12-01", "{}", "2026-12-01"),
        ],
    )
    cfg = lambda rule, exits, name: (  # noqa: E731
        name,
        json.dumps({"entry_rule": rule, "exits": exits, "max_positions": 7}),
        "done",
        "x",
    )
    conn.executemany(
        "INSERT INTO backtests(name, config, status, created_at) VALUES (?,?,?,?)",
        [
            cfg(USER_RULE, WEEKLY_EXITS, "Weekly 12m: My Own"),  # weekly rows never lend their exits
            cfg(USER_RULE, [{"type": "time_stop", "params": {"days": 99}}], "older"),
            cfg(USER_RULE, OWN_EXITS, "newest explicit"),
            cfg(OTHER_RULE, WEEKLY_EXITS, "Weekly 4y: Other"),
        ],
    )
    for i, (src, sid, sym) in enumerate(
        [("screen", 3, "AAA"), ("shortlist", 0, "CCC"), ("screen", 20, "BBB")], 1
    ):
        conn.execute(
            "INSERT INTO signals(id, source, screen_id, screen_name, symbol, as_of, rank, score, reasons, "
            "planned_entry, atr14, planned_stop, planned_target, exit_config, rule_hash, score_weights, "
            "app_version, bars_as_of, created_at) "
            "VALUES (?,?,?,?,?,'2026-12-01',?,55.5,'[\"r\"]',100,2,96,108,'{}','h','{}','v',"
            "'2026-12-01','t')",
            (i * 10, src, sid, f"name{sid}", sym, None if src == "screen" else 1),
        )
        conn.execute(
            "INSERT INTO signal_outcomes(signal_id, status, return_pct, r_multiple, updated_at) "
            "VALUES (?, 'closed', ?, 1.5, 'u')",
            (i * 10, i * 1.1),
        )
    conn.execute("INSERT INTO positions(symbol, qty, entry_date, entry_price, source_screen_id, created_at) "
                 "VALUES ('AAA', 5, '2026-11-25', 100, 3, 'x')")  # fmt: skip
    conn.execute("PRAGMA user_version=17")
    conn.close()


@pytest.fixture
def migrated():
    _v17_db()
    db.init_db()
    with db.tx() as c:
        yield c


def test_screens_become_strategies_keeping_ids(migrated):
    c = migrated
    rows = {r["id"]: r for r in c.execute("SELECT * FROM strategies WHERE origin='screen'")}
    assert set(rows) == {3, 15, 20, 21} | {r["id"] for r in rows.values() if r["is_preset"] and r["id"] > 21}
    q = rows[3]
    assert (q["key"], q["name"], q["style"], q["is_preset"], q["enabled"], q["pinned"]) == (
        "quality-in-uptrend",
        "Quality in uptrend",
        "quality",
        1,
        1,
        0,
    )
    assert q["description"] == "about Quality in uptrend" and q["created_at"] == "2026-11-01T00:00:00"
    assert json.loads(q["entry_rule"]) == QUALITY["entry_rule"]
    assert rows[15]["style"] == "dip" and rows[20]["style"] == "custom" and rows[20]["key"] == "my-own-screen"
    assert not rows[20]["is_preset"]
    assert not c.execute("SELECT 1 FROM sqlite_master WHERE name IN ('screens','screen_results')").fetchone()


def test_exits_from_the_matching_backtest_else_from_the_style(migrated):
    rows = {r["id"]: json.loads(r["exits"]) for r in migrated.execute("SELECT id, exits FROM strategies")}
    sets = json.loads((db.PRESETS_DIR / "exit_sets.json").read_text())
    assert rows[20] == OWN_EXITS  # newest non-weekly backtest with an equal rule
    assert rows[21] == sets["swing"]  # only a weekly one matches: custom style, swing set
    assert rows[3] == sets["position"]  # quality -> Position set
    assert rows[15] == sets["short_dip"]  # dip -> Short-dip set


def test_results_signals_outcomes_and_positions_are_kept(migrated):
    c = migrated
    got = [tuple(r) for r in c.execute("SELECT strategy_id, symbol, as_of, values_json, first_seen "
                                       "FROM strategy_results ORDER BY strategy_id")]  # fmt: skip
    assert got == [
        (3, "AAA", "2026-12-01", '{"Close": 1}', "2026-11-20"),
        (20, "BBB", "2026-12-01", "{}", "2026-12-01"),
    ]
    sig = [dict(r) for r in c.execute("SELECT * FROM signals ORDER BY id")]
    assert [(s["id"], s["source"], s["strategy_id"], s["strategy_name"], s["symbol"]) for s in sig] == [
        (10, "screen", 3, "name3", "AAA"),
        (20, "shortlist", 0, "name0", "CCC"),
        (30, "screen", 20, "name20", "BBB"),
    ]
    assert sig[0]["rule_hash"] == "h" and sig[0]["score"] == 55.5 and sig[1]["rank"] == 1
    q = "SELECT signal_id, status, return_pct, r_multiple FROM signal_outcomes ORDER BY signal_id"
    out = [tuple(r) for r in c.execute(q)]
    assert out == [(10, "closed", pytest.approx(1.1), 1.5), (20, "closed", pytest.approx(2.2), 1.5),
                   (30, "closed", pytest.approx(3.3), 1.5)]  # fmt: skip
    assert c.execute("SELECT source_strategy_id FROM positions").fetchone()[0] == 3
    assert "source_screen_id" not in {r[1] for r in c.execute("PRAGMA table_info(positions)")}


def test_signals_stay_append_only_and_accept_new_sources(migrated):
    c = migrated
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("UPDATE signals SET symbol='Z' WHERE id=10")
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("DELETE FROM signals WHERE id=10")
    for source in ("strategy", "replay"):
        c.execute(
            "INSERT INTO signals(source, strategy_id, symbol, as_of, planned_entry, atr14, planned_stop, "
            "planned_target, exit_config, score_weights, app_version, bars_as_of, created_at) "
            "VALUES (?,3,'ZZZ','2026-12-02',1,1,1,1,'{}','{}','v','x','x')",
            (source,),
        )
    with pytest.raises(sqlite3.IntegrityError):
        c.execute(
            "INSERT INTO signals(source, strategy_id, symbol, as_of, planned_entry, atr14, planned_stop, "
            "planned_target, exit_config, score_weights, app_version, bars_as_of, created_at) "
            "VALUES ('bogus',3,'ZZZ','2026-12-02',1,1,1,1,'{}','{}','v','x','x')"
        )
    assert c.execute(
        "SELECT 1 FROM sqlite_master WHERE type='trigger' AND name='signals_no_delete'"
    ).fetchone()
    assert c.execute("SELECT 1 FROM sqlite_master WHERE type='index' AND name='signals_as_of'").fetchone()


def test_settings_and_job_names_are_renamed(migrated):
    c = migrated
    keys = {r[0] for r in c.execute("SELECT key FROM settings")}
    assert "strategy_last_runs" in keys and "screen_last_runs" not in keys
    assert db.get_setting("strategy_last_runs", c) == {"3": "2026-12-01"}
    assert [r[0] for r in c.execute("SELECT job FROM job_schedules WHERE job LIKE '%run%'")] == [
        "strategies_run"
    ]
    assert c.execute("SELECT job FROM job_runs").fetchone()[0] == "strategies_run"


def test_swing_presets_seeded(migrated):
    c = migrated
    assert c.execute("SELECT COUNT(*) FROM strategies WHERE origin='swing'").fetchone()[0] == 23
    assert c.execute("SELECT COUNT(*) FROM strategies").fetchone()[0] == 4 + 9 + 23  # + 9 missing presets


def test_second_start_changes_nothing():
    _v17_db()
    db.init_db()
    with db.read() as c:
        before = [tuple(r) for r in c.execute("SELECT * FROM strategies ORDER BY id")]
        signals = c.execute("SELECT COUNT(*) FROM signals").fetchone()[0]
    db.init_db()
    with db.read() as c:
        assert [tuple(r) for r in c.execute("SELECT * FROM strategies ORDER BY id")] == before
        assert c.execute("SELECT COUNT(*) FROM signals").fetchone()[0] == signals == 3


def test_fresh_db_seeds_34_and_seeding_is_idempotent():
    db.init_db()
    db.init_db()
    with db.tx() as c:
        assert c.execute("SELECT COUNT(*) FROM strategies").fetchone()[0] == 34
        assert c.execute("SELECT COUNT(*) FROM strategies WHERE is_preset=1").fetchone()[0] == 34
        assert c.execute("SELECT COUNT(*) FROM strategies WHERE enabled=1").fetchone()[0] == 34
        c.execute("UPDATE strategies SET enabled=0, pinned=1 WHERE key='breakout20'")
    db.init_db()  # an owner's switch survives a restart
    with db.tx() as c:
        row = c.execute("SELECT enabled, pinned FROM strategies WHERE key='breakout20'").fetchone()
    assert (row["enabled"], row["pinned"]) == (0, 1)
