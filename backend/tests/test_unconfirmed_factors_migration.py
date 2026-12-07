"""Migration 024: manual factors applied from a mismatch the primary's own prices don't back are removed."""

import dataclasses
import importlib.util
import json
from pathlib import Path

import pandas as pd

from app import db
from app.sources.base import Bar
from app.sources.store import save_bars


def _migration():
    path = next(Path(db.MIGRATIONS_DIR).glob("024_*.py"))
    spec = importlib.util.spec_from_file_location("m024", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _check(c, check_id, symbol, detail, status="fixed", day="2025-01-01"):
    c.execute(
        "INSERT INTO price_checks(id, symbol, date, kind, primary_source, other_source, detail, created_at, "
        "status) VALUES (?, ?, ?, 'mismatch', 'raw', 'adj', ?, '2026-01-01T00:00:00', ?)",
        (check_id, symbol, day, json.dumps(detail), status),
    )


def _steps(symbol, days, after):
    return [Bar(symbol, d, *([100.0 if i < 10 else after] * 4), 1) for i, d in enumerate(days)]


def test_removes_unconfirmed_keeps_confirmed_and_clears_open_rows(client):
    days = [d.date().isoformat() for d in pd.bdate_range("2026-01-01", periods=20)]
    ex = days[10]
    with db.tx() as c:
        # DEMR: a demerger, price steps ×0.36; the button stored the inverse ×2.8
        save_bars("raw", _steps("DEMR", days, 36.0), c)
        # SPLT: a real split the primary missed, ×0.5 stored: right
        save_bars("raw", _steps("SPLT", days, 50.0), c)
        # FLAT: no step at all (the other source's older data sat on another basis)
        save_bars("raw", _steps("FLAT", days, 100.0), c)
        # RENM (was OLDN until after the ex-date): the demerger step sits under the old ticker
        old_bars = _steps("OLDN", days, 36.0)
        save_bars("raw", old_bars[:15], c)
        save_bars("raw", [dataclasses.replace(b, symbol="RENM") for b in old_bars[15:]], c)
        c.execute(
            "INSERT INTO symbol_changes(source, old_symbol, new_symbol, effective_date) "
            "VALUES ('x', 'OLDN', 'RENM', ?)",
            (days[15],),
        )
        stored = [("DEMR", 2.8), ("SPLT", 0.5), ("FLAT", 1.5), ("NOBARS", 2.0), ("RENM", 2.8)]
        for i, (sym, f) in enumerate(stored, start=1):
            _check(c, i, sym, {"suggested_factor": f, "ex_date": ex})
            c.execute(
                "INSERT INTO manual_adjustments(symbol, ex_date, factor, note) VALUES (?, ?, ?, ?)",
                (sym, ex, f, f"from price check #{i}"),
            )
        c.execute(
            "INSERT INTO manual_adjustments(symbol, ex_date, factor, note) VALUES "
            "('FLAT', '2020-01-01', 0.2, 'data audit')"
        )
        _check(c, 10, "FLAT", {"suggested_factor": 1.5, "ex_date": ex, "ratio": 0.7}, "open", "2025-06-01")
        _check(c, 11, "SPLT", {"suggested_factor": 0.5, "ex_date": ex, "ratio": 2.0}, "open", "2025-06-01")

    for _ in range(2):  # rerun-safe
        with db.tx() as c:
            _migration().migrate(c)

    with db.tx() as c:
        left = {(r[0], r[1]) for r in c.execute("SELECT symbol, ex_date FROM manual_adjustments")}
        rows = c.execute("SELECT id, detail FROM price_checks WHERE id>=10").fetchall()
    open_rows = {r[0]: json.loads(r[1]) for r in rows}
    assert left == {("SPLT", ex), ("NOBARS", ex), ("FLAT", "2020-01-01")}
    assert open_rows[10]["suggested_factor"] is None and open_rows[10]["raw_step"] == 1.0
    assert open_rows[11]["suggested_factor"] == 0.5 and "raw_step" not in open_rows[11]
