"""Trust ladder (SPEC §22.8, N059): paper first, then small real trades, then normal sizing.

`evaluate(conn, today)` is stateless: the stage follows from the closed positions, paper and real kept
apart. It is cheap (one query for the owner's own trades, one more for the model's only once 15 paper
trades are closed), so Home calls it on every load. The stage is advice, never a lock; its one effect is
the sizing (`size_position(..., stage)`, stage 2 risks at most Rs 500 a trade) and the visibility of Buy.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from fastapi import APIRouter

from app import db, timeutil
from app.api.paper import _MODEL, _record

router = APIRouter()

PAPER_WEEKS = 6  # stage 1 -> 2: weeks since the first paper trade ...
PAPER_CLOSED = 15  # ... paper trades closed ...
PAPER_GAP = 2.0  # ... and average return at most this many points under the model's over the same dates
REAL_MONTHS = 3  # stage 2 -> 3: months since the first real trade ...
REAL_DAYS = 91  # (3 months as days)
REAL_CLOSED = 15  # ... real trades closed ...
REAL_GAP = 2.0  # ... and average return at most this many points under paper's
LAST_N = 20  # stage 3 stays while the last 20 real trades ...
HOLD_GAP = 3.0  # ... stay at most this many points under the model's
RISK_CAP_INR = 500  # stage 2: at most this much lost per trade if the stop is hit
STAGE_NAMES = {1: "Practice", 2: "Small real trades", 3: "Normal"}

_COLS = "paper, status, entry_date, exit_date, entry_price, exit_price, qty, source_strategy_id"


def _rows(c: sqlite3.Connection) -> tuple[list[dict], list[dict]]:
    """(paper, real) positions that count: paper ones only when bought from an idea (a strategy is set)."""
    if not db.has_column(c, "positions", "paper"):  # before migration 026: no paper trades yet
        return [], []
    found = [dict(r) for r in c.execute(
        f"SELECT {_COLS} FROM positions WHERE paper=0 OR source_strategy_id IS NOT NULL "
        "ORDER BY entry_date, id")]  # fmt: skip
    return [r for r in found if r["paper"]], [r for r in found if not r["paper"]]


def _closed(rows: list[dict]) -> list[dict]:
    return [r for r in rows if r["status"] == "closed" and r["exit_price"] is not None]


def _model_avg(c: sqlite3.Connection, since: str, cost: dict) -> float | None:
    theirs = [dict(r) for r in c.execute(_MODEL, (since,))]
    return _record(theirs, cost)["avg_return_pct"]


def _points(a: float | None, b: float | None) -> float | None:
    """How many points `a` is under `b` (negative: ahead of it). Being ahead is never held against you."""
    return None if a is None or b is None else round(b - a, 2)


def _pct(v: float | None) -> str:
    return "no result yet" if v is None else f"{v:+.1f}%"


def _weeks(first: str | None, today: date) -> int:
    return 0 if not first else max(0, (today - date.fromisoformat(first)).days // 7)


def _days(first: str | None, today: date) -> int:
    return 0 if not first else max(0, (today - date.fromisoformat(first)).days)


def _paper(c: sqlite3.Connection, rows: list[dict], today: date, cost: dict | None) -> dict:
    done = _closed(rows)
    first = rows[0]["entry_date"] if rows else None
    you = _record(done, cost)["avg_return_pct"] if done else None
    theirs = _model_avg(c, first, cost) if first and len(done) >= PAPER_CLOSED else None
    gap = _points(you, theirs)
    ok = bool(rows) and _weeks(first, today) >= PAPER_WEEKS and len(done) >= PAPER_CLOSED
    return {
        "since": first, "weeks": _weeks(first, today), "weeks_needed": PAPER_WEEKS, "closed": len(done),
        "closed_needed": PAPER_CLOSED, "open": len(rows) - len(done), "avg_return_pct": you,
        "model_avg_return_pct": theirs, "gap_points": gap, "gap_allowed": PAPER_GAP,
        "ok": ok and gap is not None and gap <= PAPER_GAP,
    }  # fmt: skip


def _real(rows: list[dict], paper_avg: float | None, today: date, cost: dict | None) -> dict:
    done = _closed(rows)
    first = rows[0]["entry_date"] if rows else None
    you = _record(done, cost)["avg_return_pct"] if done else None
    gap = _points(you, paper_avg)
    days = _days(first, today)
    ok = bool(rows) and days >= REAL_DAYS and len(done) >= REAL_CLOSED
    return {
        "since": first, "months": days // 30, "months_needed": REAL_MONTHS, "closed": len(done),
        "closed_needed": REAL_CLOSED, "open": len(rows) - len(done), "avg_return_pct": you,
        "paper_avg_return_pct": paper_avg, "gap_points": gap, "gap_allowed": REAL_GAP,
        "ok": ok and gap is not None and gap <= REAL_GAP,
    }  # fmt: skip


def _holding(c: sqlite3.Connection, rows: list[dict], cost: dict) -> dict:
    """The last LAST_N closed real trades against the model's trades entered over the same dates."""
    last = sorted(_closed(rows), key=lambda r: (r["exit_date"] or "", r["entry_date"]))[-LAST_N:]
    you = _record(last, cost)["avg_return_pct"]
    theirs = _model_avg(c, min(r["entry_date"] for r in last), cost)
    gap = _points(you, theirs)
    return {"n": len(last), "avg_return_pct": you, "model_avg_return_pct": theirs, "gap_points": gap,
            "gap_allowed": HOLD_GAP, "ok": gap is None or gap <= HOLD_GAP}  # fmt: skip


def _n(n: int, what: str) -> str:
    """`1 more paper trade`, `3 more paper trades`."""
    head, _, noun = what.rpartition(" ")
    return f"{n} {head} {noun}{'' if n == 1 else 's'}"


def _needs_paper(p: dict) -> list[str]:
    if not p["since"]:
        return ["Paper-buy an idea from Home or Ideas to start. A paper trade practises the whole loop with "
                "no real money."]  # fmt: skip
    out = []
    if p["weeks"] < p["weeks_needed"]:
        out.append(f"Keep practising: {p['weeks']} of {p['weeks_needed']} weeks since your first "
                   "paper trade.")
    if p["closed"] < p["closed_needed"]:
        out.append(f"Get {_n(p['closed_needed'] - p['closed'], 'more paper trade')} closed "
                   f"({p['closed']} of {p['closed_needed']}). They close by themselves at the next open "
                   "after the stop, the target or the time limit is reached.")  # fmt: skip
    elif p["gap_points"] is None:
        out.append("The model has no finished trades over your dates yet, so there is nothing to compare "
                   "your paper trades with. It fills in as the evening builds run.")  # fmt: skip
    elif p["gap_points"] > p["gap_allowed"]:
        out.append(f"Your paper trades average {_pct(p['avg_return_pct'])} against the model's "
                   f"{_pct(p['model_avg_return_pct'])} over the same dates. Follow the plans exactly "
                   f"to get within {p['gap_allowed']:g} points.")  # fmt: skip
    return out


def _needs_real(r: dict) -> list[str]:
    if not r["since"]:
        return ["Place your first real trade from an idea's Buy button. The order slip risks at most "
                f"₹{RISK_CAP_INR} on it."]  # fmt: skip
    out = []
    if r["months"] < r["months_needed"]:
        out.append(f"Keep going: {r['months']} of {r['months_needed']} months since your first real trade.")
    if r["closed"] < r["closed_needed"]:
        out.append(f"Get {_n(r['closed_needed'] - r['closed'], 'more real trade')} closed "
                   f"({r['closed']} of {r['closed_needed']}).")  # fmt: skip
    elif r["gap_points"] is not None and r["gap_points"] > r["gap_allowed"]:
        out.append(f"Your real trades average {_pct(r['avg_return_pct'])} against your paper trades' "
                   f"{_pct(r['paper_avg_return_pct'])}. Get within {r['gap_allowed']:g} points.")  # fmt: skip
    return out


def _summary(stage: int, p: dict, r: dict, drop: str | None) -> str:
    if stage == 1:
        return (f"Stage 1 of 3 · Practice: {p['closed']} of {p['closed_needed']} paper trades closed, "
                f"{p['weeks']} of {p['weeks_needed']} weeks. Next: real trades with at most "
                f"₹{RISK_CAP_INR} at risk.")  # fmt: skip
    if stage == 2:
        head = "Back at stage 2 of 3" if drop else "Stage 2 of 3"
        tail = f" {drop}" if drop else ""
        return (f"{head} · Small real trades: {r['closed']} of {r['closed_needed']} real trades closed, "
                f"{r['months']} of {r['months_needed']} months. Each risks at most ₹{RISK_CAP_INR}.{tail} "
                "Next: normal sizing.")  # fmt: skip
    return (f"Stage 3 of 3 · Normal: risk per trade follows your Settings. It stays this way while your last "
            f"{LAST_N} real trades stay within {HOLD_GAP:g} points of the model.")


def evaluate(c: sqlite3.Connection, today: date | None = None) -> dict:
    """`{stage, name, summary, progress: {paper, real, holding}, drop, next: {needs}}` (SPEC §22.8)."""
    today = today or timeutil.today()
    paper_rows, real_rows = _rows(c)
    cost = db.get_setting("cost_model", c) if paper_rows or real_rows else None
    paper = _paper(c, paper_rows, today, cost)
    real = _real(real_rows, paper["avg_return_pct"], today, cost)
    holding, drop = None, None
    stage = 1
    if paper["ok"]:
        stage = 2
        if real["ok"]:
            holding = _holding(c, real_rows, cost)
            if holding["ok"]:
                stage = 3
            else:
                drop = (f"Your last {holding['n']} real trades average {_pct(holding['avg_return_pct'])} "
                        f"against the model's {_pct(holding['model_avg_return_pct'])} over the same dates, "
                        f"more than {HOLD_GAP:g} points behind.")  # fmt: skip
    needs = _needs_paper(paper) if stage == 1 else _needs_real(real) if stage == 2 else []
    if drop:
        needs = [f"{drop} Get back within {HOLD_GAP:g} points to return to stage 3."]
    return {
        "stage": stage, "name": STAGE_NAMES[stage], "summary": _summary(stage, paper, real, drop),
        "progress": {"paper": paper, "real": real, "holding": holding},
        "drop": {"reason": drop, "from_stage": 3, "to_stage": 2} if drop else None,
        "next": {"needs": needs}, "risk_cap_inr": RISK_CAP_INR if stage == 2 else None,
    }  # fmt: skip


def current_stage(c: sqlite3.Connection) -> int:
    return evaluate(c)["stage"]


@router.get("/ladder")
def get_ladder() -> dict:
    with db.read() as c:
        return evaluate(c)
