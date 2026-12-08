"""Watchlist endpoints: the Watching and Ready columns of My trades (SPEC §13.1, §19.6)."""

import json

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app import bardb, db, timeutil
from app.analytics import frames, summaries
from app.signals import skipped

router = APIRouter()


class Plan(BaseModel):
    entry: float = Field(gt=0)
    stop: float = Field(gt=0)
    target: float = Field(gt=0)


class WatchAdd(BaseModel):
    symbol: str = Field(min_length=1)
    strategy_id: int | None = None
    plan: Plan | None = None
    note: str | None = None


class WatchPatch(BaseModel):
    plan: Plan | None = None
    starred: bool | None = None
    note: str | None = None


def _check_plan(p: Plan) -> None:
    if not p.stop < p.entry < p.target:
        raise HTTPException(400, "plan: the stop must be below the entry and the entry below the target")


def _plan_view(r) -> dict | None:
    if r["plan_entry"] is None or r["plan_stop"] is None or r["plan_target"] is None:
        return None
    return {"entry": r["plan_entry"], "stop": r["plan_stop"], "target": r["plan_target"]}


def _levels(plan: dict | None) -> tuple:
    return (plan["entry"], plan["stop"], plan["target"]) if plan else (None, None, None)


@router.get("/watchlist")
def list_watchlist() -> list[dict]:
    with db.tx() as c:
        rows = c.execute(
            "SELECT w.symbol, s.name, w.added_at, w.note, w.strategy_id, w.plan_entry, w.plan_stop, "
            "w.plan_target, w.starred, st.name AS strategy_name, st.style AS strategy_style "
            "FROM watchlist w LEFT JOIN symbols s ON s.symbol = w.symbol "
            "LEFT JOIN strategies st ON st.id = w.strategy_id ORDER BY w.added_at, w.symbol"
        ).fetchall()
        symbols = [r["symbol"] for r in rows]
        # batched key seeks, not one frame per stock (SPEC §17.5)
        last = frames.latest_closes(symbols, c)
        stage = summaries.stages(c, symbols, last)
    added = frames.closes_on({r["symbol"]: r["added_at"][:10] for r in rows})
    return [
        {
            "symbol": r["symbol"], "name": r["name"], "added_at": r["added_at"], "note": r["note"],
            "last_close": last.get(r["symbol"]), "added_close": added.get(r["symbol"]),
            "strategy_id": r["strategy_id"], "strategy_name": r["strategy_name"],
            "strategy_style": r["strategy_style"], "plan": _plan_view(r),
            "starred": bool(r["starred"]), "stage": stage[r["symbol"]],
        }
        for r in rows
    ]


@router.post("/watchlist")
def add(body: WatchAdd) -> dict:
    sym = body.symbol.strip().upper()
    if body.plan:
        _check_plan(body.plan)
    with db.tx() as c:
        known = c.execute("SELECT 1 FROM symbols WHERE symbol=?", (sym,)).fetchone()
        has_bars = c.execute(
            "SELECT 1 FROM bar_sources s WHERE EXISTS (SELECT 1 FROM bars b WHERE b.source_id=s.id "
            "AND b.sym_id=" + bardb.SYM_ID + ")",
            (sym,),
        ).fetchone()
        if not known and not has_bars:
            raise HTTPException(400, f"Unknown symbol {sym}")
        plan = body.plan.model_dump() if body.plan else None
        if plan is None and body.strategy_id is not None:  # copy the strategy's plan for this stock
            row = db.fetchone_if_table(c, "SELECT data FROM symbol_summary WHERE symbol=?", (sym,))
            plan = summaries.plan_from_summary(json.loads(row["data"]), body.strategy_id) if row else None
        c.execute(
            "INSERT INTO watchlist(symbol, added_at, note, strategy_id, plan_entry, plan_stop, plan_target) "
            "VALUES (?,?,?,?,?,?,?) ON CONFLICT(symbol) DO UPDATE SET note=COALESCE(excluded.note, note), "
            "strategy_id=COALESCE(excluded.strategy_id, strategy_id), "
            "plan_entry=COALESCE(excluded.plan_entry, plan_entry), "
            "plan_stop=COALESCE(excluded.plan_stop, plan_stop), "
            "plan_target=COALESCE(excluded.plan_target, plan_target)",
            (sym, timeutil.now().isoformat(), body.note, body.strategy_id, *_levels(plan)),
        )
    frames.invalidate()
    return {"symbol": sym, "note": body.note, "plan": plan}


@router.patch("/watchlist/{symbol}")
def patch(symbol: str, body: WatchPatch) -> dict:
    sym = symbol.upper()
    if body.plan:
        _check_plan(body.plan)
    with db.tx() as c:
        if c.execute("SELECT 1 FROM watchlist WHERE symbol=?", (sym,)).fetchone() is None:
            raise HTTPException(404, f"{sym} is not on your list")
        if body.plan:
            c.execute(
                "UPDATE watchlist SET plan_entry=?, plan_stop=?, plan_target=? WHERE symbol=?",
                (body.plan.entry, body.plan.stop, body.plan.target, sym),
            )
        was = c.execute("SELECT starred FROM watchlist WHERE symbol=?", (sym,)).fetchone()["starred"]
        if body.plan:
            skipped.refresh_plan(c, sym)
        if body.starred is not None:
            c.execute("UPDATE watchlist SET starred=? WHERE symbol=?", (int(body.starred), sym))
            if body.starred and not was:  # SPEC §20.1: every star is logged, after the plan above
                skipped.log_star(c, sym)
            elif not body.starred and was:
                skipped.log_unstar(c, sym)
        if body.note is not None:
            c.execute("UPDATE watchlist SET note=? WHERE symbol=?", (body.note or None, sym))
        row = c.execute(
            "SELECT note, plan_entry, plan_stop, plan_target, starred FROM watchlist WHERE symbol=?", (sym,)
        ).fetchone()
    frames.invalidate()
    return {"symbol": sym, "note": row["note"], "plan": _plan_view(row), "starred": bool(row["starred"])}


@router.delete("/watchlist/{symbol}")
def remove(symbol: str) -> dict:
    with db.tx() as c:
        if c.execute("SELECT 1 FROM watchlist WHERE symbol=? AND starred=1", (symbol.upper(),)).fetchone():
            skipped.log_unstar(c, symbol.upper())
        c.execute("DELETE FROM watchlist WHERE symbol=?", (symbol.upper(),))
    frames.invalidate()
    return {"ok": True}
