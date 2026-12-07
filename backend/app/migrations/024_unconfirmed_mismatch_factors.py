"""Undo manual adjustments that "Apply suggested factor" made from a price-check mismatch the primary's own
prices don't back (2026-12 data audit).

A mismatch says two sources disagree before a date. The button assumed the primary missed a split; but
often the other source was the one off: Yahoo doesn't adjust for demergers or rights issues, and its
older years can sit on a pre-bonus basis. The applied factor was then the inverse of the real one, and
because a manual adjustment replaces every factor within ±2 days, it also wiped the demerger factor
(HEGAM 2026-09-07 got ×2.801 where the price stepped ×0.357; VEDL, TMPV, AARTIIND, TRENT, M&MFIN alike).

The rule is the one the check and the API now use (`adjust.step_confirms`): keep a factor only when the
primary's raw open on the ex-date over the close before steps by about that factor. A row whose step
can't be read (no bars around the date) is left alone and logged. Open mismatch rows raised before the
rule get the same treatment: their unconfirmed `suggested_factor` is cleared so the button goes away.
Rerun-safe: a second run finds nothing to change. Event factors recompute in the next `event_factors`
run (a follow-up of every bars fetch); migrations run before the sources are loaded.
"""

import json
import logging
import re
import sqlite3

from app import bardb
from app.analytics.adjust import step_confirms

log = logging.getLogger(__name__)

_NOTE = re.compile(r"^from price check #(\d+)$")


def _day(iso: str) -> int:
    return int(iso.replace("-", ""))


def _tickers(conn: sqlite3.Connection, symbol: str) -> list[str]:
    """`symbol` and its earlier tickers, newest first (bars before a rename sit under the old ticker).
    Any source's `symbol_changes` row counts: the registry isn't loaded while migrations run."""
    out = [symbol]
    while len(out) <= 10:
        row = conn.execute(
            "SELECT old_symbol FROM symbol_changes WHERE new_symbol=? ORDER BY effective_date DESC LIMIT 1",
            (out[-1],),
        ).fetchone()
        if row is None or row[0] in out:
            break
        out.append(row[0])
    return out


def _nearest(conn: sqlite3.Connection, col: str, before: bool, source: str, tickers: list[str], day: int):
    """The price in `col` on the bar nearest `day` (the last one before it, or the first on or after it),
    over every ticker of the company."""
    cmp, order = ("<", "DESC") if before else (">=", "")
    sql = (
        f"SELECT day, {col} FROM bars WHERE source_id=" + bardb.SRC_ID + " AND sym_id=" + bardb.SYM_ID
        + f" AND day {cmp} ? ORDER BY day {order} LIMIT 1"
    )  # fmt: skip
    rows = [r for t in tickers if (r := conn.execute(sql, (source, t, day)).fetchone()) is not None and r[1]]
    if not rows:
        return None
    return (max if before else min)(rows, key=lambda r: r[0])[1]


def _step(conn: sqlite3.Connection, source: str, symbol: str, ex_date: str) -> float | None:
    tickers, day = _tickers(conn, symbol), _day(ex_date)
    prev = _nearest(conn, "close_p", True, source, tickers, day)
    first = _nearest(conn, "open_p", False, source, tickers, day)
    if prev is None or first is None:
        return None
    return first / prev


def migrate(conn: sqlite3.Connection) -> None:
    removed, unread = [], []
    for symbol, ex_date, factor, note in conn.execute(
        "SELECT symbol, ex_date, factor, note FROM manual_adjustments WHERE note LIKE 'from price check #%'"
    ).fetchall():
        m = _NOTE.match(note or "")
        check = m and conn.execute(
            "SELECT kind, primary_source FROM price_checks WHERE id=?", (int(m.group(1)),)
        ).fetchone()
        if not check or check[0] != "mismatch" or not check[1]:
            continue
        step = _step(conn, check[1], symbol, ex_date)
        if step is None:
            unread.append(f"{symbol} {ex_date}")
        elif not step_confirms(step, factor):
            conn.execute("DELETE FROM manual_adjustments WHERE symbol=? AND ex_date=?", (symbol, ex_date))
            removed.append(f"{symbol} {ex_date} ×{factor} (prices stepped ×{step:.3f})")

    cleared = 0
    for check_id, symbol, primary, detail in conn.execute(
        "SELECT id, symbol, primary_source, detail FROM price_checks "
        "WHERE kind='mismatch' AND status='open' AND primary_source IS NOT NULL"
    ).fetchall():
        d = json.loads(detail) if detail else {}
        if not d.get("suggested_factor") or not d.get("ex_date"):
            continue
        step = _step(conn, primary, symbol, d["ex_date"])
        if step is None or step_confirms(step, d["suggested_factor"]):
            continue
        d["raw_step"], d["suggested_factor"] = round(step, 4), None
        conn.execute("UPDATE price_checks SET detail=? WHERE id=?", (json.dumps(d), check_id))
        cleared += 1

    if removed:
        log.info("024: removed %d unconfirmed manual adjustment(s): %s", len(removed), "; ".join(removed))
    if unread:
        log.info("024: no bars around these, left alone: %s", ", ".join(unread))
    if cleared:
        log.info("024: cleared the suggested factor of %d open mismatch check(s)", cleared)
