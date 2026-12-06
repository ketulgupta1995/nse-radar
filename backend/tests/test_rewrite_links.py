"""Migration 023 (N047): stored links to old pages point at their new page; unknown ones stay."""

import importlib.util
import sqlite3
from pathlib import Path

import pytest

from app import db


def _migration():
    path = next(Path(db.MIGRATIONS_DIR).glob("023_*.py"))
    spec = importlib.util.spec_from_file_location("m023", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


CASES = [
    ("/screener", "/ideas"),
    ("/screener?screen=2", "/ideas"),
    ("/swing-radar", "/ideas"),
    ("/watchlist", "/trades"),
    ("/positions", "/trades"),
    ("/positions/7", "/trades"),
    ("/journal", "/trades"),
    ("/sectors", "/markets"),
    ("/sectors/Financial%20Services", "/markets?sector=Financial%20Services"),
    ("/sectors/Oil & Gas", "/markets?sector=Oil%20%26%20Gas"),
    ("/research", "/markets"),
    ("/backtests", "/strategies/backtests"),
    ("/backtests/12", "/strategies/backtests/12"),
    ("/backtests/new?screen=3", "/strategies/backtests/new?strategy=3"),
    ("/backtests/batches", "/strategies/backtests/batches"),
    ("/track-record", "/strategies"),
    ("/jobs", "/settings?tab=jobs"),
    ("/sources", "/settings?tab=sources"),
    # already right: left alone
    ("/", "/"),
    ("/ideas", "/ideas"),  # no alert ever linked to the old Logged ideas page; keeping it makes reruns safe
    ("/ideas?view=history", "/ideas?view=history"),
    ("/?peek=TCS", "/?peek=TCS"),
    ("/stock/TCS", "/stock/TCS"),
    ("/trades", "/trades"),
    ("/ideas?strategy=3", "/ideas?strategy=3"),
    ("/markets?sector=IT", "/markets?sector=IT"),
    ("/strategies/backtests/12", "/strategies/backtests/12"),
    ("/settings?tab=jobs", "/settings?tab=jobs"),
    ("/alerts", "/alerts"),
    # unknown: left alone
    ("/something-else", None),
]


@pytest.mark.parametrize(("old", "new"), CASES)
def test_rewrite(old, new):
    assert _migration().rewrite(old) == new


def test_migrate_rewrites_rows_and_leaves_unknown():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE alerts (id INTEGER PRIMARY KEY, link TEXT)")
    links = [old for old, _ in CASES] + [None]
    conn.executemany("INSERT INTO alerts(link) VALUES (?)", [(link,) for link in links])
    _migration().migrate(conn)
    got = [r[0] for r in conn.execute("SELECT link FROM alerts ORDER BY id")]
    want = [old if new is None else new for old, new in CASES] + [None]
    assert got == want


@pytest.mark.parametrize(("old", "new"), [c for c in CASES if c[1] is not None])
def test_rewrite_is_idempotent(old, new):
    assert _migration().rewrite(new) == new


def test_migrate_twice_changes_nothing_more():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE alerts (id INTEGER PRIMARY KEY, link TEXT)")
    conn.executemany("INSERT INTO alerts(link) VALUES (?)", [(old,) for old, _ in CASES])
    m = _migration()
    m.migrate(conn)
    once = conn.execute("SELECT link FROM alerts ORDER BY id").fetchall()
    m.migrate(conn)
    assert conn.execute("SELECT link FROM alerts ORDER BY id").fetchall() == once


def test_data_stale_alert_links_to_the_jobs_tab():
    from app.alerts.scanners import data_stale

    assert "/settings?tab=jobs" in Path(data_stale.__file__).read_text()
