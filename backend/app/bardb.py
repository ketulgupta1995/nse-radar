"""How the `bars` table is stored (SPEC §4): small integer ids, integer days, prices in paise.

`bars(source_id, sym_id, day, open_p, high_p, low_p, close_p, volume, value, trades)`:
- `source_id` -> `bar_sources(id, name)`, `sym_id` -> `bar_symbols(id, symbol)`;
- `day` is YYYYMMDD as an INTEGER (2026-11-13 -> 20261113);
- prices are paise (46.55 -> 4655): an INTEGER when whole (every NSE price), else the exact float x100
  (adjusted sources), `volume` an INTEGER, `value` INTEGER rupees.
There is no secondary index: every lookup is a primary-key seek (see LAST_DAY_SQL for "newest day").
Together this keeps the database ~70% smaller (migrations 011/012). The rest of the app keeps using
source names, symbols, "YYYY-MM-DD" strings and float prices: convert at the SQL boundary with these helpers.
Never compare `day` with a text date: SQLite orders every INTEGER before every TEXT, silently.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable

# Use inside SQL wherever a source name is bound: "... WHERE source_id=" + SRC_ID, then pass the name.
SRC_ID = "(SELECT id FROM bar_sources WHERE name=?)"
# Same for a symbol: "... AND sym_id=" + SYM_ID, then pass the symbol.
SYM_ID = "(SELECT id FROM bar_symbols WHERE symbol=?)"
# 'YYYY-MM' of `day` in SQL (monthly grouping).
MONTH_SQL = "printf('%04d-%02d', day / 10000, day / 100 % 100)"
# The columns `price_store.rows_to_frame` expects, as floats in rupees. n/100.0 is correctly rounded,
# so a price stored from 46.55 reads back as exactly the float 46.55.
OHLCV_SQL = (
    "day, open_p / 100.0, high_p / 100.0, low_p / 100.0, close_p / 100.0, CAST(volume AS REAL)"
)
# Traded value in rupees: the stored value, else close x volume.
TRADED_SQL = "COALESCE(value, close_p * volume / 100.0)"
# Newest day over every source and symbol: one primary-key seek per (source, symbol), no index needed.
LAST_DAY_SQL = (
    "SELECT MAX((SELECT MAX(b.day) FROM bars b WHERE b.source_id = s.id AND b.sym_id = y.id)) "
    "FROM bar_sources s, bar_symbols y"
)


# Internal setting {"at": iso time, "rows": {source: bar count}}: written by the housekeeping job, read
# by `/api/sources/coverage` on Vercel, where counting every bar is too heavy (SPEC §17.5).
COVERAGE_KEY = "bars_coverage"
# Per source: symbols with bars, first and last day, row count. Scans every bar: jobs only.
COVERAGE_SQL = (
    "SELECT s.name source, COUNT(DISTINCT b.sym_id) symbols, MIN(b.day) first_date, "
    "MAX(b.day) last_date, COUNT(*) rows FROM bars b JOIN bar_sources s ON s.id = b.source_id "
    "GROUP BY b.source_id"
)
# Internal setting {source: newest bar day (int)}. Every bars save raises it (`bump_last_day`, a write
# with no read, so it stays in a replica's lazy transaction) and housekeeping recomputes it exactly. Vercel
# reads this one row instead of a key seek per (source, symbol): ~9K rows read per call (Turso bills rows).
LAST_DAY_KEY = "bars_last_day"


def bump_last_day(source: str, day: int, conn: sqlite3.Connection) -> None:
    """Raise `source`'s newest day in the LAST_DAY_KEY setting to at least `day` (never lowers it)."""
    path = '$."' + source.replace('"', "") + '"'
    conn.execute(
        "INSERT INTO settings(key, value) VALUES (?, json_object(?, ?)) ON CONFLICT(key) DO UPDATE SET "
        "value = json_set(value, ?, MAX(COALESCE(json_extract(value, ?), 0), ?))",
        (LAST_DAY_KEY, source, day, path, path, day),
    )


def cached_last_days(conn: sqlite3.Connection) -> dict[str, int] | None:
    """{source: newest day} from the LAST_DAY_KEY setting; None until a bars save or housekeeping wrote
    it."""
    row = conn.execute("SELECT value FROM settings WHERE key=?", (LAST_DAY_KEY,)).fetchone()
    return {k: int(v) for k, v in json.loads(row[0]).items()} if row else None


def cached_coverage(conn: sqlite3.Connection) -> dict[str, dict] | None:
    """{source: {symbols, first_date, last_date (ints)}} from housekeeping, the last day kept current by
    LAST_DAY_KEY. None until housekeeping has stored it."""
    row = conn.execute("SELECT value FROM settings WHERE key=?", (COVERAGE_KEY,)).fetchone()
    stored = json.loads(row[0]).get("sources") if row else None
    if stored is None:
        return None
    last = cached_last_days(conn) or {}
    return {
        s: {**v, "last_date": max(v["last_date"] or 0, last.get(s, 0)) or None} for s, v in stored.items()
    }


# The same without the row count, from two key seeks per (source, symbol): light enough for a request.
COVERAGE_LIGHT_SQL = (
    "SELECT name source, COUNT(lo) symbols, MIN(lo) first_date, MAX(hi) last_date FROM ("
    "SELECT s.id, s.name, (SELECT MIN(b.day) FROM bars b WHERE b.source_id = s.id AND b.sym_id = y.id) lo, "
    "(SELECT MAX(b.day) FROM bars b WHERE b.source_id = s.id AND b.sym_id = y.id) hi "
    "FROM bar_sources s, bar_symbols y) WHERE lo IS NOT NULL GROUP BY id"
)


def heal_coverage(conn: sqlite3.Connection) -> dict[str, dict]:
    """`cached_coverage` for when housekeeping hasn't stored it yet (a fresh DB, or a snapshot written before
    it had `sources`): compute it ONCE from key seeks (~30K rows) and store it, with the newest days, so the
    next request on any Vercel instance reads one row instead of repeating the seeks every cache TTL.
    Housekeeping later overwrites both with exact numbers. Vercel only."""
    from app import db  # lazy: db imports this module

    rows = [dict(r) for r in conn.execute(COVERAGE_LIGHT_SQL)]
    sources = {
        r["source"]: {"symbols": r["symbols"], "first_date": r["first_date"], "last_date": r["last_date"]}
        for r in rows
    }
    row = conn.execute("SELECT value FROM settings WHERE key=?", (COVERAGE_KEY,)).fetchone()
    stored = json.loads(row[0]) if row else {}
    db.set_setting(COVERAGE_KEY, {"at": stored.get("at"), "rows": stored.get("rows", {}), "sources": sources})
    last = cached_last_days(conn) or {}
    for s, v in sources.items():
        if v["last_date"]:
            last[s] = max(last.get(s, 0), int(v["last_date"]))
    db.set_setting(LAST_DAY_KEY, last)
    return sources


def last_days(conn: sqlite3.Connection) -> dict[str, int]:
    """{source: newest day}: the LAST_DAY_KEY row, healed by `heal_coverage` when missing. Vercel only."""
    cached = cached_last_days(conn)
    if cached:
        return cached
    return {s: int(v["last_date"]) for s, v in heal_coverage(conn).items() if v["last_date"]}


def snapshot_stale(conn: sqlite3.Connection) -> bool:
    """True when a housekeeping snapshot Vercel relies on is missing or in an old shape."""
    row = conn.execute("SELECT value FROM settings WHERE key=?", (COVERAGE_KEY,)).fetchone()
    if row is None or "sources" not in json.loads(row[0]):
        return True
    return cached_last_days(conn) is None


def day(iso: str) -> int:
    """'2026-11-13' -> 20261113."""
    return int(iso[0:4] + iso[5:7] + iso[8:10])


def iso(d: int | None) -> str | None:
    """20261113 -> '2026-11-13' (None stays None)."""
    if d is None:
        return None
    s = str(int(d))
    return f"{s[0:4]}-{s[4:6]}-{s[6:8]}"


def paise(price: float | None) -> int | float | None:
    """46.55 -> 4655 (None stays None). A price that isn't whole paise (an adjusted source's 317.6253)
    stays exact as the float 31762.53: the INTEGER column keeps it as REAL, so nothing is rounded away."""
    if price is None:
        return None
    r = round(price * 100)
    return r if r / 100 == price else price * 100  # whole only when it reads back as the very same float


def whole(x: float | None) -> int | None:
    """Volume / rupee value as an integer (None stays None)."""
    return None if x is None else round(x)


def ensure_source(name: str, conn: sqlite3.Connection) -> None:
    """Give `name` a source id if it has none yet (call before inserting its bars).

    Reads first and writes only for a new source: on the Actions replica a read after a held write
    sends the whole transaction to Turso statement by statement (docs/CLOUD_SPIKE.md, "First drain")."""
    if conn.execute("SELECT 1 FROM bar_sources WHERE name=?", (name,)).fetchone() is None:
        conn.execute("INSERT OR IGNORE INTO bar_sources(name) VALUES (?)", (name,))


def _known_ids(syms: list[str], conn: sqlite3.Connection) -> dict[str, int]:
    out: dict[str, int] = {}
    for i in range(0, len(syms), 500):
        part = syms[i : i + 500]
        q = f"SELECT symbol, id FROM bar_symbols WHERE symbol IN ({','.join('?' * len(part))})"
        out.update({r[0]: r[1] for r in conn.execute(q, part)})
    return out


def symbol_ids(symbols: Iterable[str], conn: sqlite3.Connection) -> dict[str, int]:
    """{symbol: sym_id}, giving new symbols an id (call before inserting their bars).

    Known symbols are read without writing anything (see `ensure_source`); only new ones are inserted."""
    syms = sorted(set(symbols))
    out = _known_ids(syms, conn)
    new = [s for s in syms if s not in out]
    if new:
        conn.executemany("INSERT OR IGNORE INTO bar_symbols(symbol) VALUES (?)", [(s,) for s in new])
        out.update(_known_ids(new, conn))
    return out
