"""Laptop relay (N038, SPEC §17.3): run one source's capabilities from a home IP, write only what changed.

NSE refuses cloud IPs, so the cloud keeps that source switched off and the owner's laptop runs this instead
(`scripts/nse_relay.py`). Each key is fetched once, then written to every target database (Turso and the
local `data/stock.db`): only rows a target doesn't already have, or has with different values, are
written, in batches (`executemany`, §17.11). Which keys are due follows the source's own job settings
(scope, `min_age_hours`, `max_items`), judged on the first target's `source_fetch` rows.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from app import config, db, timeutil
from app.sources import jobs, registry, store
from app.sources.base import CapabilitySpec, Classification, JobVariant, NotFound, SourceRefused

log = logging.getLogger(__name__)

SETTING = "relay_runs"  # {source: {"at", "capabilities": {cap: counts}, "error"}}; internal, not in /settings
BATCH = 50  # keys per write batch


@dataclass
class Target:
    name: str  # "turso" | "local": shown in logs only
    connect: Callable[[], sqlite3.Connection]


@dataclass
class _Done:
    key: str
    status: str  # "ok" | "not_found" | "failed"
    records: list = field(default_factory=list)
    error: str | None = None


def _variant(spec: CapabilitySpec) -> JobVariant:
    """The variant that covers the whole universe (announcements has a watchlist one too)."""
    return next((v for v in spec.jobs if v.scope == "universe"), spec.jobs[0])


def due_keys(
    source: str, spec: CapabilitySpec, conn: sqlite3.Connection, *, force: bool, limit: int | None
) -> list[str]:
    v = _variant(spec)
    fetched = {} if force else jobs._fetched(conn, source, spec.capability)
    now = timeutil.now()
    if spec.mode == "whole":
        return jobs.select_symbol_keys(["all"], fetched, now, v.min_age_hours, 1, None)
    symbols = jobs._scope_symbols(conn, "universe")
    return jobs.select_symbol_keys(symbols, fetched, now, v.min_age_hours, limit or v.max_items, None)


# ---- what each target already has (read once per capability, narrow columns) ----


def _have(capability: str, source: str, conn: sqlite3.Connection) -> object:
    today = timeutil.today().isoformat()
    if capability == "classification":
        return {
            r[0]: tuple(r[1:])
            for r in conn.execute(
                "SELECT symbol, macro, sector, industry, basic_industry, pe, sector_pe, high52, low52 "
                "FROM classification"
            )
        }
    if capability == "quarters":
        return {
            (r[0], r[1], int(r[2])): r[3] is None
            for r in conn.execute(
                "SELECT symbol, period_end, consolidated, parse_error FROM quarters WHERE source=?", (source,)
            )
        }
    if capability == "announcements":
        since = (timeutil.today() - timedelta(days=jobs.ANNOUNCEMENT_MAX_LOOKBACK_DAYS + 1)).isoformat()
        return {
            (r[0], r[1], r[2])
            for r in conn.execute("SELECT symbol, ts, headline FROM announcements WHERE ts>=?", (since,))
        }
    if capability == "actions":
        return {
            (r[0], r[1], r[2], r[3], r[4])
            for r in conn.execute(
                "SELECT symbol, ex_date, subject, kind, factor FROM corp_actions WHERE source=?", (source,)
            )
        }
    if capability == "events":
        return {
            (r[0], r[1], r[2], r[3])
            for r in conn.execute(
                "SELECT symbol, date, purpose, description FROM events WHERE source=? AND date>=?",
                (source, today),
            )
        }
    raise ValueError(f"relay does not handle {capability}")


def _class_tuple(c: Classification) -> tuple:
    return (c.macro, c.sector, c.industry, c.basic_industry, c.pe, c.sector_pe, c.high52, c.low52)


def new_rows(capability: str, records: list, have: object) -> list:
    """The records a target lacks or holds with different values. Updates `have` so a key seen twice in
    one run is written once."""
    if capability == "classification":
        assert isinstance(have, dict)
        out = [c for c in records if have.get(c.symbol.upper()) != _class_tuple(c)]
        have.update({c.symbol.upper(): _class_tuple(c) for c in out})
        return out
    if capability == "quarters":
        assert isinstance(have, dict)
        out = []
        for q in records:
            k = (q.symbol, q.period_end, int(q.consolidated))
            if have.get(k) or (q.parse_error and k in have):  # a good row, or the same failure again
                continue
            out.append(q)
            have[k] = q.parse_error is None
        return out
    if capability == "announcements":
        assert isinstance(have, set)
        out = [a for a in records if (a.symbol, a.ts, a.headline) not in have]
        have.update((a.symbol, a.ts, a.headline) for a in out)
        return out
    if capability == "actions":
        assert isinstance(have, set)
        out = [a for a in records if (a.symbol, a.ex_date, a.subject, a.kind, a.factor) not in have]
        have.update((a.symbol, a.ex_date, a.subject, a.kind, a.factor) for a in out)
        return out
    if capability == "events":  # save_events replaces the future calendar: all or nothing
        assert isinstance(have, set)
        today = timeutil.today().isoformat()
        fresh = {(e.symbol, e.date, e.purpose, e.description) for e in records if e.date >= today}
        if fresh == have:
            return []
        have.clear()
        have.update(fresh)
        return list(records)
    raise ValueError(f"relay does not handle {capability}")


# ---- fetching ----


def _fetch_one(src, capability: str, key: str, known: set[str], last_ok: datetime | None, days: int) -> list:
    if capability == "classification":
        return [src.classification(key)]
    if capability == "quarters":
        return src.quarters(key, known)
    if capability == "announcements":
        return src.announcements(key, jobs.announcement_since(last_ok, timeutil.today(), days))
    if capability == "actions":
        return src.actions(key)
    if capability == "events":
        return src.events()
    raise ValueError(f"relay does not handle {capability}")


def _known_periods(source: str, targets: list[Target]) -> dict[str, set[str]]:
    """Periods every target already has (parsed OK): only the rest are fetched, so both end up full."""
    out: dict[str, set[str]] | None = None
    for t in targets:
        with db.tx(t.connect) as c:
            mine: dict[str, set[str]] = {}
            for r in c.execute(
                "SELECT symbol, period_end FROM quarters WHERE source=? AND parse_error IS NULL", (source,)
            ):
                mine.setdefault(r[0], set()).add(r[1])
        out = mine if out is None else {s: p & mine.get(s, set()) for s, p in out.items()}
    return out or {}


# ---- writing ----


def _write(source: str, capability: str, done: list[_Done], target: Target, have: dict) -> int:
    """One transaction per batch per target: the changed rows in one save, then the fetch bookkeeping."""
    now = timeutil.now_iso()
    with db.tx(target.connect) as c:
        if capability not in have:
            have[capability] = _have(capability, source, c)
        rows = new_rows(capability, [r for d in done for r in d.records], have[capability])
        if rows:
            store.save(capability, source, rows, key="relay", conn=c)
        c.executemany(
            "INSERT OR REPLACE INTO source_fetch(source, capability, key, status, fetched_at, rows, error) "
            "VALUES (?,?,?,?,?,?,?)",
            [(source, capability, d.key, d.status, now, len(d.records), d.error) for d in done],
        )
        if any(d.status == "ok" for d in done):
            c.execute("UPDATE source_state SET last_ok_at=? WHERE source=?", (now, source))
    return len(rows)


def _flush(
    source: str, capability: str, done: list[_Done], targets: list[Target], haves: dict, counts: dict
) -> None:
    if not done:
        return
    for t in targets:
        n = _write(source, capability, done, t, haves[t.name])
        counts.setdefault("written", {}).setdefault(t.name, 0)
        counts["written"][t.name] += n
    done.clear()


def run_capability(
    source: str,
    capability: str,
    targets: list[Target],
    haves: dict,
    *,
    force: bool = False,
    limit: int | None = None,
) -> dict:
    """Fetch every due key once and write the changes to each target. Raises SourceRefused if the site
    refuses us (what was fetched before that is still written)."""
    src = registry.get(source)
    spec = registry.spec(source, capability)
    assert spec is not None
    with db.tx(targets[0].connect) as c:
        keys = due_keys(source, spec, c, force=force, limit=limit)
        fetched = jobs._fetched(c, source, capability) if capability == "announcements" else {}
    known = _known_periods(source, targets) if capability == "quarters" else {}
    days = int(_variant(spec).params.get("days", 7))
    counts: dict = {
        "keys": len(keys),
        "ok": 0,
        "not_found": 0,
        "failed": 0,
        "written": {t.name: 0 for t in targets},
    }
    done: list[_Done] = []
    try:
        for key in keys:
            status, at = fetched.get(key, (None, None))
            last_ok = datetime.fromisoformat(at) if status == "ok" and at else None
            try:
                records = _fetch_one(src, capability, key, known.get(key, set()), last_ok, days)
                done.append(_Done(key, "ok", list(records)))
            except NotFound as e:
                done.append(_Done(key, "not_found", error=str(e)[:500] or None))
            except SourceRefused:
                raise
            except Exception as e:  # one key fails, the run goes on
                log.warning("%s %s %s failed: %s", source, capability, key, type(e).__name__)
                done.append(_Done(key, "failed", error=f"{type(e).__name__}: {e}"[:500]))
            counts[done[-1].status] += 1
            if len(done) >= BATCH:
                _flush(source, capability, done, targets, haves, counts)
    finally:
        _flush(source, capability, done, targets, haves, counts)
    return counts


def run(
    source: str,
    capabilities: Iterable[str],
    targets: list[Target],
    *,
    force: bool = False,
    limit: int | None = None,
) -> dict:
    """Run each capability in turn, then record the run on every target (Settings → Sources shows it)."""
    summary: dict = {"at": timeutil.now_iso(), "capabilities": {}, "error": None}
    haves: dict = {t.name: {} for t in targets}
    try:
        for cap in capabilities:
            log.info("%s: %s", source, cap)
            summary["capabilities"][cap] = run_capability(
                source, cap, targets, haves, force=force, limit=limit
            )
    except SourceRefused as e:
        summary["error"] = f"refused: {e}"[:300]
        log.error("%s refused the relay: %s", source, e)
    finally:
        record_run(source, summary, targets)
    return summary


def record_run(source: str, summary: dict, targets: list[Target]) -> None:
    for t in targets:
        with db.tx(t.connect) as c:
            try:
                runs = db.get_setting(SETTING, c)
            except KeyError:
                runs = {}
            runs[source] = summary
            db.set_setting(SETTING, runs, c)


def last_run(source: str, conn: sqlite3.Connection) -> dict | None:
    try:
        runs = db.get_setting(SETTING, conn)
    except KeyError:
        return None
    return runs.get(source) if isinstance(runs, dict) else None


# ---- one-off seed: classification from market-lab's file ----


def load_market_lab(path: Path) -> list[tuple[Classification, str]]:
    """market-lab's `data/classification.json` ({symbol: {macro, sector, industry, basic, pe, ...,
    fetched}}) -> (Classification, fetched_at ISO). Entries with no level at all are skipped."""
    out = []
    for sym, v in json.loads(path.read_text()).items():
        if not isinstance(v, dict):
            continue
        c = Classification(
            symbol=str(sym).upper(),
            macro=v.get("macro") or None,
            sector=v.get("sector") or None,
            industry=v.get("industry") or None,
            basic_industry=v.get("basic") or None,
            pe=v.get("pe"),
            sector_pe=v.get("sector_pe"),
            high52=v.get("high52"),
            low52=v.get("low52"),
        )
        if not any((c.macro, c.sector, c.industry, c.basic_industry)):
            continue
        at = datetime.fromtimestamp(float(v.get("fetched") or 0), tz=config.TZ).isoformat(timespec="seconds")
        out.append((c, at))
    return out


def seed_classification(source: str, items: list[tuple[Classification, str]], targets: list[Target]) -> dict:
    """Write the changed rows; `source_fetch` gets the file's own fetch time, so the weekly relay refreshes
    them on its normal schedule instead of at once."""
    written = {}
    for t in targets:
        with db.tx(t.connect) as c:
            universe = {r[0] for r in c.execute("SELECT symbol FROM symbols")}
            mine = [(cl, at) for cl, at in items if cl.symbol in universe]
            rows = new_rows("classification", [cl for cl, _ in mine], _have("classification", source, c))
            if rows:
                store.save("classification", source, rows, key="seed", conn=c)
            c.executemany(
                "INSERT OR IGNORE INTO source_fetch(source, capability, key, status, fetched_at, rows, "
                "error) VALUES (?,?,?,?,?,?,?)",
                [(source, "classification", cl.symbol, "ok", at, 1, None) for cl, at in mine],
            )
            written[t.name] = len(rows)
    return written
