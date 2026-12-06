"""Strategies API (SPEC §19.1): buy rule + sell plan + style, replacing screens and swing presets."""

import json
import re
import sqlite3

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, ValidationError

from app import db, timeutil
from app.analytics import rules, score, strategies
from app.api import signals as signals_api
from app.backtest.engine import BacktestConfig
from app.jobs import runner
from app.signals import track

router = APIRouter()

STYLES = ("quality", "trend", "breakout", "pullback", "dip", "pattern", "custom")


class StrategyIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str | None = None
    style: str
    entry_rule: dict
    exits: list[dict] | None = None  # required, checked by `_check` so a missing list is a 400


class PatchIn(BaseModel):
    enabled: bool | None = None
    pinned: bool | None = None


class PreviewIn(BaseModel):
    entry_rule: dict


def _describe(rule: dict) -> str:
    try:
        return rules.describe(rules.validate_rule(rule))
    except rules.RuleError as e:
        return f"(invalid rule: {e})"


def _strategy(
    row: sqlite3.Row,
    last_run: str | None = None,
    count: int = 0,
    record: dict | None = None,
    last_signal: str | None = None,
) -> dict:
    rule = json.loads(row["entry_rule"])
    return {
        "id": row["id"],
        "key": row["key"],
        "name": row["name"],
        "description": row["description"],
        "style": row["style"],
        "origin": row["origin"],
        "enabled": bool(row["enabled"]),
        "pinned": bool(row["pinned"]),
        "is_preset": bool(row["is_preset"]),
        "entry_rule": rule,
        "exits": json.loads(row["exits"]),
        "describe": _describe(rule),  # the rule in words
        "last_run_as_of": last_run,  # "as of" date of the latest run
        "count": count,  # stocks matching in the latest run
        "last_signal": last_signal,  # newest logged or replayed signal day
        "record": record,  # §19.2 {live, bt12, bt4y, wf}, precomputed by the jobs; None before the first run
    }


def _get(c: sqlite3.Connection, strategy_id: int) -> sqlite3.Row:
    row = c.execute("SELECT * FROM strategies WHERE id=?", (strategy_id,)).fetchone()
    if row is None:
        raise HTTPException(404, f"no strategy {strategy_id}")
    return row


def _latest(*dates: str | None) -> str | None:
    return max((d for d in dates if d), default=None)


def _full(c: sqlite3.Connection, strategy_id: int) -> dict:
    row = _get(c, strategy_id)
    last, n = c.execute(
        "SELECT MAX(as_of), COUNT(*) FROM strategy_results WHERE strategy_id=?", (strategy_id,)
    ).fetchone()
    record = track.load_records(c).get(str(strategy_id))
    sig = _last_signals(c, strategy_id).get(strategy_id)
    return _strategy(row, _latest(last, strategies.last_runs(c).get(str(strategy_id))), n, record, sig)


def _last_signals(c: sqlite3.Connection, strategy_id: int | None = None) -> dict[int, str]:
    """{strategy id: newest signal day} in one grouped read of the `signals_strategy` index."""
    where, args = "source IN ('screen','strategy','replay')", []
    if strategy_id is not None:
        where += " AND strategy_id=?"
        args.append(strategy_id)
    return {
        r["strategy_id"]: r["last"]
        for r in c.execute(
            f"SELECT strategy_id, MAX(as_of) AS last FROM signals WHERE {where} GROUP BY strategy_id", args
        )
    }


def _check(body: StrategyIn) -> list[dict]:
    """Validates the body like a backtest config; returns the exits with every parameter filled in."""
    if body.style not in STYLES:
        raise HTTPException(400, f"style must be one of {', '.join(STYLES)}")
    if not body.exits:
        raise HTTPException(400, "A strategy needs at least one exit (its sell plan).")
    try:
        cfg = BacktestConfig(entry_rule=body.entry_rule, exits=body.exits)
    except (ValidationError, TypeError, rules.RuleError) as e:
        raise HTTPException(400, str(e)) from None
    return cfg.exits


@router.get("/strategies")
def list_strategies() -> list[dict]:
    with db.tx() as c:
        stats = {
            r["strategy_id"]: (r["last"], r["n"])
            for r in c.execute(
                "SELECT strategy_id, MAX(as_of) AS last, COUNT(*) AS n FROM strategy_results "
                "GROUP BY strategy_id"
            )
        }
        rows = c.execute("SELECT * FROM strategies ORDER BY is_preset DESC, id").fetchall()
        ran = strategies.last_runs(c)
        records = track.load_records(c)
        signals_last = _last_signals(c)
    out = []
    for r in rows:
        last, n = stats.get(r["id"], (None, 0))
        out.append(
            _strategy(
                r,
                _latest(last, ran.get(str(r["id"]))),
                n,
                records.get(str(r["id"])),
                signals_last.get(r["id"]),
            )
        )
    return out


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "strategy"


@router.post("/strategies")
def create_strategy(body: StrategyIn) -> dict:
    exits = _check(body)
    now = timeutil.now_iso()
    name = body.name.strip()
    with db.tx() as c:
        key = _slug(name)
        if c.execute("SELECT 1 FROM strategies WHERE key=?", (key,)).fetchone():
            key = f"{key}-{timeutil.now().strftime('%H%M%S%f')}"
        try:
            cur = c.execute(
                "INSERT INTO strategies(key, name, description, style, entry_rule, exits, origin, "
                "created_at, updated_at) VALUES (?,?,?,?,?,?,'user',?,?)",
                (key, name, body.description, body.style, json.dumps(body.entry_rule), json.dumps(exits),
                 now, now),
            )  # fmt: skip
        except sqlite3.IntegrityError:
            raise HTTPException(400, f"a strategy named '{name}' already exists") from None
        return _full(c, cur.lastrowid)


@router.post("/strategies/preview")
def preview_strategy(body: PreviewIn) -> dict:
    """A scan loads a frame per universe stock, so it runs as the `strategy_preview` job (SPEC §17.5).
    Returns {run_id}; the matches are that run's `ok` items (key = symbol, detail = values JSON)."""
    try:
        rules.validate_rule(body.entry_rule)
    except rules.RuleError as e:  # with its JSON path
        raise HTTPException(400, str(e)) from None
    return {"run_id": runner.enqueue("strategy_preview", params={"rule": body.entry_rule}, trigger="manual")}


@router.put("/strategies/{strategy_id}")
def update_strategy(strategy_id: int, body: StrategyIn) -> dict:
    exits = _check(body)
    with db.tx() as c:
        _get(c, strategy_id)
        try:
            c.execute(
                "UPDATE strategies SET name=?, description=?, style=?, entry_rule=?, exits=?, updated_at=? "
                "WHERE id=?",
                (body.name.strip(), body.description, body.style, json.dumps(body.entry_rule),
                 json.dumps(exits), timeutil.now_iso(), strategy_id),
            )  # fmt: skip
        except sqlite3.IntegrityError:
            raise HTTPException(400, f"a strategy named '{body.name}' already exists") from None
        return _full(c, strategy_id)


@router.patch("/strategies/{strategy_id}")
def patch_strategy(strategy_id: int, body: PatchIn) -> dict:
    changes = {k: int(v) for k, v in (("enabled", body.enabled), ("pinned", body.pinned)) if v is not None}
    with db.tx() as c:
        _get(c, strategy_id)
        if changes:
            sets = ", ".join(f"{k}=?" for k in changes)
            c.execute(
                f"UPDATE strategies SET {sets}, updated_at=? WHERE id=?",
                (*changes.values(), timeutil.now_iso(), strategy_id),
            )
        return _full(c, strategy_id)


@router.delete("/strategies/{strategy_id}")
def delete_strategy(strategy_id: int) -> dict:
    with db.tx() as c:
        if _get(c, strategy_id)["is_preset"]:
            raise HTTPException(400, "Built-in strategies can't be deleted, only switched off.")
        c.execute("DELETE FROM strategies WHERE id=?", (strategy_id,))
    return {"ok": True}


@router.post("/strategies/{strategy_id}/run")
def run_strategy_now(strategy_id: int) -> dict:
    with db.tx() as c:
        _get(c, strategy_id)
    return {
        "run_id": runner.enqueue("strategies_run", params={"strategy_ids": [strategy_id]}, trigger="manual")
    }


@router.get("/strategies/{strategy_id}/signals")
def strategy_signals(
    strategy_id: int, limit: int = Query(50, ge=1, le=200), cursor: str | None = None
) -> dict:
    """The strategy's logged and replayed signals with outcomes, newest first. `cursor` is the
    `next_cursor` of the previous page ("<as_of>|<id>"); null when there is no more."""
    after = _cursor(cursor)
    where, args = "g.strategy_id = ? AND g.source IN ('screen','strategy','replay')", [strategy_id]
    if after:
        where += " AND (g.as_of < ? OR (g.as_of = ? AND g.id < ?))"
        args += [after[0], after[0], after[1]]
    cols = ", ".join(f"o.{k} AS o_{k}" for k in signals_api.OUTCOME_COLS)
    with db.read() as c:
        _get(c, strategy_id)
        rows = c.execute(
            f"SELECT g.*, s.name AS name, {cols} FROM signals g "
            "LEFT JOIN signal_outcomes o ON o.signal_id = g.id LEFT JOIN symbols s ON s.symbol = g.symbol "
            f"WHERE {where} ORDER BY g.as_of DESC, g.id DESC LIMIT ?",
            [*args, limit + 1],
        ).fetchall()
    page = [dict(r) for r in rows[:limit]]
    out = [signals_api._row(r) for r in page]
    signals_api._add_prices(out)
    nxt = f"{page[-1]['as_of']}|{page[-1]['id']}" if len(rows) > limit else None
    return {"rows": out, "next_cursor": nxt}


def _cursor(raw: str | None) -> tuple[str, int] | None:
    if not raw:
        return None
    try:
        as_of, sid = raw.split("|")
        return as_of, int(sid)
    except ValueError:
        raise HTTPException(400, "bad cursor") from None


@router.get("/strategies/{strategy_id}/results")
def strategy_results(strategy_id: int) -> list[dict]:
    with db.tx() as c:
        _get(c, strategy_id)
        rows = c.execute(
            "SELECT r.symbol, s.name, r.values_json, r.first_seen FROM strategy_results r "
            "LEFT JOIN symbols s ON s.symbol = r.symbol WHERE r.strategy_id=? ORDER BY r.symbol",
            (strategy_id,),
        ).fetchall()
    ranked = {c["symbol"]: c for c in score.score_candidates()} if rows else {}
    return [
        {
            "symbol": r["symbol"],
            "name": r["name"],
            "values": json.loads(r["values_json"]),
            "first_seen": r["first_seen"],
            "score": ranked[r["symbol"]]["score"] if r["symbol"] in ranked else None,
            "reasons": ranked[r["symbol"]]["reasons"] if r["symbol"] in ranked else None,
        }
        for r in rows
    ]
