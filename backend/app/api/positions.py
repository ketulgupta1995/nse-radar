"""Positions, checklists, sizing suggestions and journal statistics (SPEC §13.1)."""

from __future__ import annotations

import json
import math
import re
import sqlite3
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app import db, timeutil
from app.analytics import adjust, calendar, frames, indicators, next_step, position_scales
from app.api import ladder
from app.signals import skipped

router = APIRouter()
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
PRESET = Path(__file__).resolve().parents[1] / "presets" / "checklist.json"


@lru_cache(maxsize=1)
def _questions() -> dict:
    return json.loads(PRESET.read_text())


def _check_date(value: str, name: str) -> str:
    try:
        if not _DATE.match(value):
            raise ValueError
        date.fromisoformat(value)
    except ValueError:
        raise HTTPException(400, f"{name}: must be a date like 2026-11-06") from None
    return value


# ---- checklist validation --------------------------------------------------------------------


def validate_answers(kind: str, answers: dict[str, Any]) -> dict[str, Any]:
    """Return cleaned answers, or raise 400 listing the missing / invalid / must-be-true ids."""
    missing: list[str] = []
    invalid: list[str] = []
    not_true: list[str] = []
    clean: dict[str, Any] = {}
    for q in _questions()[kind]:
        qid, raw = q["id"], answers.get(q["id"])
        empty = raw is None or (isinstance(raw, str) and not raw.strip())
        if q["type"] == "bool":
            if q.get("must_be_true"):
                if raw is not True:
                    not_true.append(qid)
                    continue
            elif raw is None and q["required"]:
                missing.append(qid)
                continue
        elif empty:
            if q["required"]:
                missing.append(qid)
            continue
        if raw is None:
            continue
        if q["type"] == "number":
            is_num = isinstance(raw, (int, float)) and not isinstance(raw, bool)
            if not is_num or not math.isfinite(raw) or raw <= 0:
                invalid.append(qid)
                continue
            clean[qid] = float(raw)
        elif q["type"] == "choice":
            if raw not in q["choices"]:
                invalid.append(qid)
                continue
            clean[qid] = raw
        elif q["type"] == "bool":
            clean[qid] = raw is True
        else:
            clean[qid] = str(raw).strip()
    parts = []
    if missing:
        parts.append(f"missing: {', '.join(missing)}")
    if not_true:
        parts.append(f"must be ticked: {', '.join(not_true)}")
    if invalid:
        parts.append(f"invalid: {', '.join(invalid)}")
    if parts:
        raise HTTPException(400, "; ".join(parts))
    return clean


# ---- sizing ----------------------------------------------------------------------------------


def _atr14(frame) -> float | None:
    if len(frame) < 2:
        return None
    v = indicators.compute("atr", frame, n=14).iloc[-1]
    return None if math.isnan(v) else float(v)


MAX_POSITION_PCT = 20.0  # one trade never needs more than this share of capital (SPEC §22.7)
STAGE2_RISK_CAP_INR = 500.0  # ladder stage 2: at most this much lost per trade, whatever the setting says


def size_position(
    capital: float, risk_pct: float, entry: float, stop: float | None, stage: int = 1
) -> dict:
    """Shares to buy (SPEC §22.7): capital x risk% / (entry - stop), then capped so the trade costs at
    most 20% of capital. At ladder stage 2 the money risked is also capped at Rs 500."""
    per_share = entry - stop if stop is not None and entry > stop else None
    if not per_share or entry <= 0:
        return {"qty": 0, "money_needed": 0.0, "money_at_risk": 0.0, "capped": False}
    risk_money = capital * risk_pct / 100
    if stage == 2:
        risk_money = min(risk_money, STAGE2_RISK_CAP_INR)
    by_risk = math.floor(risk_money / per_share)
    by_cap = math.floor(capital * MAX_POSITION_PCT / 100 / entry)
    qty = max(0, min(by_risk, by_cap))
    return {
        "qty": qty,
        "money_needed": round(qty * entry, 2),
        "money_at_risk": round(qty * per_share, 2),
        "capped": by_cap < by_risk,
    }


def sizing_stage(stage: int, paper: bool) -> int:
    """The stage a buy is sized at. A real buy before stage 2 is earned (the ladder is advice, so it can
    happen: "I bought" on My trades) gets stage 2's Rs 500 cap, never more than a stage-2 trade would risk.
    Paper buys size like the stage being practised for (stage 1: your own setting)."""
    return 2 if stage == 1 and not paper else stage


def suggest(
    symbol: str, entry: float | None = None, stop: float | None = None, stage: int | None = None,
    paper: bool = False,
) -> dict:
    """Sizing for a buy (real unless `paper`). `stage` is the trust-ladder stage (SPEC §22.8); left out, it
    is the owner's own."""
    symbol = symbol.upper()
    frame = frames.load_frame(symbol)
    last = float(frame["close"].iloc[-1]) if len(frame) else None
    entry = entry if entry is not None else last
    if entry is None:
        raise HTTPException(400, f"No prices for {symbol}; give an entry price")
    atr = _atr14(frame)
    with db.tx() as c:
        capital = float(db.get_setting("capital_inr", c))
        risk_pct = float(db.get_setting("risk_per_trade_pct", c))
        k = float(db.get_setting("atr_stop_multiple", c))
        upcoming = calendar.next_results(c, [symbol]).get(symbol)
        if stage is None:
            stage = ladder.current_stage(c)
    suggested_stop = round(entry - k * atr, 2) if atr is not None else None
    use_stop = stop if stop is not None else suggested_stop
    risk_share = entry - use_stop if use_stop is not None and entry > use_stop else None
    sized = size_position(capital, risk_pct, entry, use_stop, sizing_stage(stage, paper))
    target = round(entry + 2 * risk_share, 2) if risk_share else None
    return {
        "last_close": last,
        "atr14": atr,
        "suggested_stop": suggested_stop,
        "suggested_target": target,
        "risk_per_share": round(risk_share, 2) if risk_share else None,
        "qty": sized["qty"],
        "money_needed": sized["money_needed"],
        "money_at_risk": sized["money_at_risk"],
        "capped": sized["capped"],
        "capital": capital,
        "risk_pct": risk_pct,
        "stage": stage,
        "rr": round((target - entry) / risk_share, 2) if risk_share and target else None,
        "next_results": upcoming,
    }


@router.get("/positions/checklist/questions")
def checklist_questions() -> dict:
    return _questions()


@router.get("/positions/suggest")
def get_suggest(
    symbol: str, entry: float | None = None, stop: float | None = None, stage: int | None = None,
    paper: bool = False,
) -> dict:
    return suggest(symbol, entry, stop, stage, paper)


# ---- positions -------------------------------------------------------------------------------


class PositionIn(BaseModel):
    symbol: str = Field(min_length=1)
    qty: int = Field(gt=0)
    entry_date: str
    answers: dict[str, Any]
    ai_review: Any = None
    paper: bool = False  # practice trade, no money at risk (SPEC §21)


class CloseIn(BaseModel):
    exit_date: str
    answers: dict[str, Any]


class PositionPatch(BaseModel):
    stop: float | None = Field(default=None, gt=0)
    target: float | None = Field(default=None, gt=0)
    time_stop_date: str | None = None


def _review(v: Any) -> str | None:
    return None if v is None else v if isinstance(v, str) else json.dumps(v)


def _checklist_answers(c: sqlite3.Connection, rows: list[sqlite3.Row]) -> dict[int, dict]:
    """{checklist id: answers} for the entry and exit checklists of `rows`, in one query."""
    ids = sorted({i for r in rows for i in (r["entry_checklist_id"], r["exit_checklist_id"]) if i})
    if not ids:
        return {}
    marks = ",".join("?" * len(ids))
    found = c.execute(f"SELECT id, answers FROM checklists WHERE id IN ({marks})", ids).fetchall()
    return {r["id"]: json.loads(r["answers"]) for r in found}


def _initial_stop(row: sqlite3.Row, answers: dict[int, dict]) -> float | None:
    """Risk is measured against the stop chosen at entry, even if the stop was trailed later."""
    stop = answers.get(row["entry_checklist_id"] or 0, {}).get("stop")
    return float(stop) if stop else row["stop"]


def _upcoming(rows: list[tuple[dict, float | None]]) -> dict[str, dict]:
    """Next results date for the open positions among `rows`, in one query."""
    symbols = sorted({p["symbol"] for p, _ in rows if p["status"] == "open"})
    if not symbols:
        return {}
    with db.tx() as c:
        return calendar.next_results(c, symbols)


def _closes(rows: list[tuple[dict, float | None]]) -> dict[str, float | None]:
    """Latest close of every open position among `rows`: batched key seeks, no frames (SPEC §17.5)."""
    return frames.latest_closes({p["symbol"] for p, _ in rows if p["status"] == "open"})


PRICE_NOTE = (
    "A split, bonus or demerger since you bought changed this stock's price. Prices here are in today's "
    "terms, like your broker's: you paid {bought} a share, which is {now} in today's prices. After a split "
    "or bonus your broker shows more shares at a lower buy price (after a demerger, also the new company's "
    "shares); the profit here is the same money."
)


def _decorate(
    p: dict, init: float | None, upcoming: dict[str, dict] | None = None, closes: dict | None = None,
    stored: dict | None = None,
) -> dict:
    """An open position is shown in TODAY's prices, like the broker and the chart: the latest close is the
    real price, and after a split, bonus or demerger since the buy the stored entry, stop and target (buy
    day's prices) are multiplied by the nightly scale (`position_scales`; `stored` = its parsed row).
    `bought_price` keeps what was paid and `price_note` explains. Profit uses the stored quantity with the
    buy day's prices (the same rupees as the broker's doubled shares at half the price). Closed positions
    are left in the buy day's prices (their exit price is stored that way)."""
    today = timeutil.today()
    closed = p["status"] == "closed"
    stored = stored or {}
    scale = 1.0 if closed else stored.get("scales", {}).get(p["id"], 1.0)
    last = p["exit_price"] if closed else (closes or {}).get(p["symbol"])
    bought, qty = p["entry_price"], p["qty"]
    entry, stop, target, init = (_today(v, scale) for v in (bought, p["stop"], p["target"], init))
    risk = None
    if init is not None and entry > init:
        risk = entry - init
    end = date.fromisoformat(p["exit_date"]) if closed and p["exit_date"] else today
    p.update(
        paper=bool(p.get("paper")),
        entry_price=entry,
        stop=stop,
        target=target,
        bought_price=bought,
        price_scale=scale,
        price_note=None if scale == 1.0 else PRICE_NOTE.format(bought=_inr(bought), now=_inr(entry)),
        price_check=None if closed else stored.get("jumps", {}).get(p["id"]),
        last_close=last,
        pnl_inr=round((last / scale - bought) * qty, 2) if last is not None else None,
        pnl_pct=round((last / entry - 1) * 100, 2) if last is not None else None,
        r_multiple=round((last - entry) / risk, 2) if last is not None and risk else None,
        to_stop_pct=round((last / stop - 1) * 100, 2) if last is not None and stop and not closed else None,
        to_target_pct=round((target / last - 1) * 100, 2) if last and target and not closed else None,
        days_held=(end - date.fromisoformat(p["entry_date"])).days,
        days_to_time_stop=(date.fromisoformat(p["time_stop_date"]) - today).days
        if p["time_stop_date"] and not closed
        else None,
        next_results=(upcoming or {}).get(p["symbol"]) if not closed else None,
    )
    return p


_inr = next_step.inr


def _today(v: float | None, scale: float) -> float | None:
    """A stored buy-day price in today's prices (unchanged at scale 1)."""
    return v if v is None or scale == 1.0 else round(v * scale, 2)


def _scale_now(c: sqlite3.Connection, row: sqlite3.Row) -> float:
    """The position's scale worked out now (a write: one stock, so the few queries are fine), so a price the
    owner types in today's prices (as My trades shows them) is stored in the buy day's."""
    return adjust.entry_scale(row["symbol"], row["entry_date"], c)


def _fetch(where: str, args: tuple = (), order: str = "id") -> list[tuple[dict, float | None]]:
    """Rows plus each one's entry stop. Read in one short transaction; price frames are loaded after it."""
    with db.tx() as c:
        rows = c.execute(f"SELECT * FROM positions WHERE {where} ORDER BY {order}", args).fetchall()
        answers = _checklist_answers(c, rows)
    return [(dict(r), _initial_stop(r, answers)) for r in rows]


def _view(pid: int) -> dict:
    found = _fetch("id=?", (pid,))
    if not found:
        raise HTTPException(404, f"No position {pid}")
    return _decorate(*found[0], _upcoming(found), _closes(found), position_scales.load())


def _get(c: sqlite3.Connection, pid: int) -> sqlite3.Row:
    row = c.execute("SELECT * FROM positions WHERE id=?", (pid,)).fetchone()
    if row is None:
        raise HTTPException(404, f"No position {pid}")
    return row


@router.post("/positions")
def create_position(body: PositionIn) -> dict:
    _check_date(body.entry_date, "entry_date")
    answers = validate_answers("entry", body.answers)
    symbol = body.symbol.strip().upper()
    now = timeutil.now().isoformat()
    weeks = answers["time_stop_weeks"]
    time_stop = (date.fromisoformat(body.entry_date) + timedelta(days=round(weeks * 7))).isoformat()
    with db.tx() as c:
        cur = c.execute(
            "INSERT INTO checklists(kind, symbol, answers, ai_review, created_at) VALUES ('entry',?,?,?,?)",
            (symbol, json.dumps(answers), _review(body.ai_review), now),
        )
        pid = _insert(c, {
            "symbol": symbol, "qty": body.qty, "entry_date": body.entry_date,
            "entry_price": answers["entry_price"], "stop": answers["stop"], "target": answers["target"],
            "time_stop_date": time_stop, "entry_checklist_id": cur.lastrowid, "created_at": now,
        }, body.paper)  # fmt: skip
    return _view(pid)


class QuickBuy(BaseModel):
    symbol: str = Field(min_length=1)
    qty: int | None = Field(default=None, gt=0)
    entry_price: float | None = Field(default=None, gt=0)
    entry_date: str | None = None
    stop: float | None = Field(default=None, gt=0)  # the idea card's plan, when it is not on the watchlist
    target: float | None = Field(default=None, gt=0)
    strategy_id: int | None = None  # the idea card's strategy, when the stock is not on the watchlist
    paper: bool = False  # practice trade, no money at risk (SPEC §21)


def held_kinds(c: sqlite3.Connection) -> dict[str, str]:
    """Open positions by symbol: "real", or "paper" when every open position in it is a practice one.
    Idea cards use it to say "You hold this" instead of offering a second buy."""
    paper = "paper" if db.has_column(c, "positions", "paper") else "0"
    sql = f"SELECT symbol, MIN({paper}) AS paper FROM positions WHERE status='open' GROUP BY symbol"
    rows = c.execute(sql)
    return {r["symbol"]: "paper" if r["paper"] else "real" for r in rows}


def _insert(c: sqlite3.Connection, cols: dict[str, Any], paper: bool) -> int:
    """Insert one position; `paper` is written only once migration 026 has added the column."""
    if db.has_column(c, "positions", "paper"):
        cols = {**cols, "paper": int(paper)}
    elif paper:
        raise HTTPException(409, "Paper trades work after tonight's database update; try again tomorrow")
    sql = f"INSERT INTO positions({', '.join(cols)}) VALUES ({','.join('?' * len(cols))})"
    return c.execute(sql, tuple(cols.values())).lastrowid


@router.post("/positions/quick")
def quick_buy(body: QuickBuy) -> dict:
    """"I bought" (SPEC §19.6): gaps are filled from the watchlist plan and `suggest()`; no checklist."""
    symbol = body.symbol.strip().upper()
    entry_date = timeutil.today().isoformat()
    if body.entry_date:
        entry_date = _check_date(body.entry_date, "entry_date")
    with db.tx() as c:
        plan = c.execute(
            "SELECT strategy_id, plan_entry, plan_stop, plan_target FROM watchlist WHERE symbol=?", (symbol,)
        ).fetchone()
        known = c.execute("SELECT 1 FROM symbols WHERE symbol=?", (symbol,)).fetchone() is not None
    s0 = suggest(symbol, body.entry_price, paper=body.paper)  # 400: neither a price nor an entry price
    if s0["last_close"] is None and not known:
        raise HTTPException(400, f"Unknown symbol {symbol}")
    entry = body.entry_price if body.entry_price is not None else s0["last_close"]
    # the plan's levels only where they still make sense for the price actually paid
    p_stop, p_target = (plan["plan_stop"], plan["plan_target"]) if plan else (None, None)
    p_stop = body.stop if body.stop is not None else p_stop
    p_target = body.target if body.target is not None else p_target
    stop = p_stop if p_stop is not None and p_stop < entry else None
    target = p_target if p_target is not None and p_target > entry else None
    s = suggest(symbol, entry, stop, s0["stage"], body.paper) if stop is not None else s0
    stop = stop if stop is not None else s["suggested_stop"]
    target = target if target is not None else s["suggested_target"]
    qty = body.qty or s["qty"]
    if not qty and entry > s["capital"] * MAX_POSITION_PCT / 100:
        raise HTTPException(400, (
            f"One share of {symbol} costs more than 20% of your capital (Settings), so no quantity fits. "
            "Log it from \"I bought\" with a number of shares if you still want it"))  # fmt: skip
    if not qty:
        raise HTTPException(400, f"Could not work out how many shares to log for {symbol}; enter a quantity")
    strategy_id = plan["strategy_id"] if plan and plan["strategy_id"] is not None else body.strategy_id
    now = timeutil.now().isoformat()
    with db.tx() as c:
        weeks = float(db.get_setting("default_time_stop_weeks", c))
        time_stop = (date.fromisoformat(entry_date) + timedelta(days=round(weeks * 7))).isoformat()
        pid = _insert(c, {
            "symbol": symbol, "qty": qty, "entry_date": entry_date, "entry_price": round(entry, 2),
            "stop": stop, "target": target, "time_stop_date": time_stop,
            "source_strategy_id": strategy_id, "created_at": now,
        }, body.paper)  # fmt: skip
        if body.paper:  # a paper buy is a decision to act: the star log says "bought" at once
            skipped.log_bought(c, symbol, entry, stop, target, strategy_id)
    return _view(pid)


class Notes(BaseModel):
    thesis: str | None = None
    wrong_if: str | None = None
    catalyst: str | None = None
    source: str | None = None
    emotion: str | None = None


@router.post("/positions/{pid}/notes")
def add_notes(pid: int, body: Notes) -> dict:
    """Optional entry notes ("Add notes") for a position logged with "I bought", merged into its checklist."""
    given = {k: v.strip() for k, v in body.model_dump().items() if v and v.strip()}
    if not given:
        raise HTTPException(400, "Write at least one note")
    with db.tx() as c:
        row = _get(c, pid)
        if row["entry_checklist_id"]:
            cid = row["entry_checklist_id"]
            old = c.execute("SELECT answers FROM checklists WHERE id=?", (cid,)).fetchone()
            merged = {**json.loads(old["answers"]), **given}
            c.execute("UPDATE checklists SET answers=? WHERE id=?", (json.dumps(merged), cid))
        else:
            cur = c.execute(
                "INSERT INTO checklists(kind, symbol, answers, created_at) VALUES ('entry',?,?,?)",
                (row["symbol"], json.dumps(given), timeutil.now().isoformat()),
            )
            c.execute("UPDATE positions SET entry_checklist_id=? WHERE id=?", (cur.lastrowid, pid))
    return _view(pid)


@router.get("/positions")
def list_positions(status: str = "open") -> list[dict]:
    return list_with_scales(status, None)


def list_with_scales(status: str, stored: dict | None) -> list[dict]:
    """The positions route's list. `stored` = the parsed `position_scales` row when the caller already read
    it (Home does, in its one settings query); None reads that one settings row (open positions only)."""
    if status not in ("open", "closed"):
        raise HTTPException(400, "status must be open or closed")
    order = "entry_date DESC, id DESC" if status == "open" else "exit_date DESC, id DESC"
    found = _fetch("status=?", (status,), order)
    upcoming, closes = _upcoming(found), _closes(found)
    if stored is None:
        stored = position_scales.load() if status == "open" and found else {}
    return [_decorate(p, init, upcoming, closes, stored) for p, init in found]


@router.post("/positions/{pid}/close")
def close_position(pid: int, body: CloseIn) -> dict:
    _check_date(body.exit_date, "exit_date")
    answers = validate_answers("exit", body.answers)
    with db.tx() as c:
        row = _get(c, pid)
        if row["status"] != "open":
            raise HTTPException(400, f"Position {pid} is already closed")
        if body.exit_date < row["entry_date"]:
            raise HTTPException(400, "exit_date: is before the entry date")
        # the exit price is typed in today's prices (the broker's); the position is stored in the buy day's
        exit_price = round(answers["exit_price"] / _scale_now(c, row), 4)
        cur = c.execute(
            "INSERT INTO checklists(kind, symbol, answers, created_at) VALUES ('exit',?,?,?)",
            (row["symbol"], json.dumps(answers), timeutil.now().isoformat()),
        )
        c.execute(
            "UPDATE positions SET status='closed', exit_date=?, exit_price=?, exit_reason=?, "
            "exit_checklist_id=? WHERE id=?",
            (body.exit_date, exit_price, answers["exit_reason"], cur.lastrowid, pid),
        )
    return _view(pid)


@router.put("/positions/{pid}")
def update_position(pid: int, body: PositionPatch) -> dict:
    changes = {k: v for k, v in body.model_dump().items() if v is not None}
    if "time_stop_date" in changes:
        _check_date(changes["time_stop_date"], "time_stop_date")
    with db.tx() as c:
        row = _get(c, pid)
        if row["status"] != "open":
            raise HTTPException(400, f"Position {pid} is closed")
        if changes.keys() & {"stop", "target"}:  # typed in today's prices, as My trades shows them
            scale = _scale_now(c, row)
            changes = {k: round(v / scale, 4) if k in ("stop", "target") else v for k, v in changes.items()}
        if changes:
            sets = ", ".join(f"{k}=?" for k in changes)
            c.execute(f"UPDATE positions SET {sets} WHERE id=?", (*changes.values(), pid))
    return _view(pid)


@router.get("/positions/{pid}/checklists")
def position_checklists(pid: int) -> list[dict]:
    with db.tx() as c:
        row = _get(c, pid)
        ids = [i for i in (row["entry_checklist_id"], row["exit_checklist_id"]) if i]
        out = []
        for cid in ids:
            r = c.execute("SELECT * FROM checklists WHERE id=?", (cid,)).fetchone()
            out.append({**dict(r), "answers": json.loads(r["answers"])})
        return out


# ---- journal ---------------------------------------------------------------------------------


def _group(rows: list[dict], key: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for name in sorted({r[key] for r in rows if r[key]}):
        sub = [r for r in rows if r[key] == name]
        rs = [r["r"] for r in sub if r["r"] is not None]
        out[name] = {
            "n": len(sub),
            "win_rate": round(sum(r["win"] for r in sub) / len(sub) * 100, 1),
            "avg_r": round(sum(rs) / len(rs), 2) if rs else None,
        }
    return out


@router.get("/journal/stats")
def journal_stats(paper: bool = False) -> dict:
    """Closed real trades, or with `paper=true` closed paper trades: the two are never mixed (SPEC §21)."""
    with db.tx() as c:
        if db.has_column(c, "positions", "paper"):
            sql = "SELECT * FROM positions WHERE status='closed' AND paper=?"
            rows = c.execute(sql, (int(paper),)).fetchall()
        else:
            rows = [] if paper else c.execute("SELECT * FROM positions WHERE status='closed'").fetchall()
        answers = _checklist_answers(c, rows)
        recs = []
        for p in rows:
            init = _initial_stop(p, answers)
            risk = p["entry_price"] - init if init is not None and p["entry_price"] > init else None
            ret = (p["exit_price"] / p["entry_price"] - 1) * 100
            entry_ans = answers.get(p["entry_checklist_id"] or 0, {})
            exit_ans = answers.get(p["exit_checklist_id"] or 0, {})
            recs.append({
                "win": p["exit_price"] > p["entry_price"], "ret": ret,
                "r": (p["exit_price"] - p["entry_price"]) / risk if risk else None,
                "reason": p["exit_reason"], "emotion": entry_ans.get("emotion"),
                "thesis": exit_ans.get("thesis_right"),
            })  # fmt: skip
    n = len(recs)
    wins = [r["ret"] for r in recs if r["win"]]
    losses = [r["ret"] for r in recs if not r["win"]]
    rs = [r["r"] for r in recs if r["r"] is not None]
    thesis = [r["thesis"] for r in recs if r["thesis"]]

    def avg(xs: list[float]) -> float | None:
        return round(sum(xs) / len(xs), 2) if xs else None

    return {
        "closed": n,
        "win_rate": round(len(wins) / n * 100, 1) if n else None,
        "avg_r": avg(rs),
        "avg_win_pct": avg(wins),
        "avg_loss_pct": avg(losses),
        "thesis_right_pct": round(thesis.count("yes") / len(thesis) * 100, 1) if thesis else None,
        "by_exit_reason": _group(recs, "reason"),
        "by_emotion": _group(recs, "emotion"),
    }
