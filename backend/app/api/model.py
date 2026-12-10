"""Model portfolio API (SPEC §19.7): the paper portfolio that follows the enabled strategies."""

import json

from fastapi import APIRouter, HTTPException, Query

from app import db
from app.analytics import frames
from app.jobs import runner
from app.signals import model

router = APIRouter()
KEY = "model_portfolio"  # internal setting written by the job: {started, levels}
# Jobs that write the model portfolio (evening_build runs model_portfolio inline)
WRITERS = ("model_portfolio", "evening_build")


def _drawdown(values: list[float]) -> float | None:
    peak, worst = None, 0.0
    for v in values:
        peak = v if peak is None else max(peak, v)
        worst = min(worst, (v / peak - 1) * 100)
    return round(worst, 2) if values else None


def _trade(t: dict, started: str | None, cost: dict) -> dict:
    out = {
        "id": t["id"], "strategy_id": t["strategy_id"], "strategy_name": t["strategy_name"],
        "symbol": t["symbol"], "name": t["name"], "entry_date": t["entry_date"],
        "entry_price": round(t["entry_price"], 2), "qty": t["qty"],
        "replayed": bool(started and t["entry_date"] < started),
    }  # fmt: skip
    if t["status"] == "closed":
        out |= {
            "exit_date": t["exit_date"], "exit_price": round(t["exit_price"], 2),
            "exit_reason": t["exit_reason"], "pnl_inr": round(model.pnl(t, cost), 2),
            "return_pct": model.net_return_pct(t, cost),
        }  # fmt: skip
    return out


_SELECT = (
    "SELECT m.*, s.name AS strategy_name, y.name AS name FROM model_trades m "
    "LEFT JOIN strategies s ON s.id = m.strategy_id LEFT JOIN symbols y ON y.symbol = m.symbol "
)


@router.get("/model/summary")
def summary() -> dict:
    """Equity against the Nifty (both start at the capital), open positions and the headline numbers.
    Reads only what the nightly `model_portfolio` job wrote, plus the open stocks' latest closes."""
    with db.read() as c:
        eq = [dict(r) for r in c.execute("SELECT day, equity, nifty FROM model_equity ORDER BY day")]
        open_rows = [
            dict(r) for r in c.execute(_SELECT + "WHERE m.status='open' ORDER BY m.entry_date, m.id")
        ]
        closed = [dict(r) for r in c.execute(_SELECT + "WHERE m.status='closed'")]
        row = c.execute("SELECT value FROM settings WHERE key=?", (KEY,)).fetchone()
        cost = db.get_setting("cost_model", c)
    state = json.loads(row["value"]) if row else {}
    started = state.get("started")
    levels = state.get("levels", {})
    base = next((r["nifty"] for r in eq if r["nifty"]), None)
    series = [
        {
            "day": r["day"], "equity": round(r["equity"], 2),
            "nifty": round(model.CAPITAL * r["nifty"] / base, 2) if base and r["nifty"] else None,
        }
        for r in eq
    ]  # fmt: skip
    last = frames.latest_closes({t["symbol"] for t in open_rows}) if open_rows else {}
    opened = []
    for t in open_rows:
        lv = levels.get(f"{t['symbol']}|{t['entry_date']}", {})
        price = last.get(t["symbol"])
        if price is not None:  # after a split the job's scale keeps the price per share bought
            price = round(price * lv.get("scale", 1.0), 2)
        item = _trade(t, started, cost)
        item |= {
            "current_price": price, "stop": lv.get("stop"), "target": lv.get("target"),
            "return_pct": round((price / t["entry_price"] - 1) * 100, 2) if price else None,
        }  # fmt: skip
        opened.append(item)
    start, now = (eq[0]["equity"], eq[-1]["equity"]) if eq else (model.CAPITAL, model.CAPITAL)
    nifty_ret = (
        round((series[-1]["nifty"] / series[0]["nifty"] - 1) * 100, 2)
        if series and series[0]["nifty"] and series[-1]["nifty"] else None
    )  # fmt: skip
    ret = round((now / start - 1) * 100, 2)
    wins = sum(1 for t in closed if model.pnl(t, cost) > 0)
    return {
        "capital": model.CAPITAL, "started": started, "as_of": eq[-1]["day"] if eq else None,
        "equity": series, "open": opened,
        "stats": {
            "value": round(now, 2), "return_pct": ret, "nifty_return_pct": nifty_ret,
            "vs_nifty_pct": round(ret - nifty_ret, 2) if nifty_ret is not None else None,
            "max_drawdown_pct": _drawdown([r["equity"] for r in eq]),
            "win_rate": round(wins / len(closed) * 100, 1) if closed else None,
            "trades": len(closed), "open_n": len(open_rows),
        },
    }  # fmt: skip


@router.get("/model/trades")
def trades(limit: int = Query(50, ge=1, le=200), cursor: str | None = None) -> dict:
    """Closed trades, newest exit first, paged by `cursor` ("<exit_date>|<id>")."""
    where, args = "m.status='closed'", []
    if cursor:
        try:
            day, tid = cursor.split("|")
            args = [day, day, int(tid)]
        except ValueError:
            raise HTTPException(400, "bad cursor") from None
        where += " AND (m.exit_date < ? OR (m.exit_date = ? AND m.id < ?))"
    with db.read() as c:
        rows = [
            dict(r)
            for r in c.execute(
                _SELECT + f"WHERE {where} ORDER BY m.exit_date DESC, m.id DESC LIMIT ?", [*args, limit + 1]
            )
        ]
        srow = c.execute("SELECT value FROM settings WHERE key=?", (KEY,)).fetchone()
        cost = db.get_setting("cost_model", c)
    started = json.loads(srow["value"]).get("started") if srow else None
    page = rows[:limit]
    nxt = f"{page[-1]['exit_date']}|{page[-1]['id']}" if len(rows) > limit else None
    return {"rows": [_trade(t, started, cost) for t in page], "next_cursor": nxt}


@router.post("/model/reset")
def reset() -> dict:
    """Start over: forget every paper trade and day, then queue `model_portfolio`, whose first run replays
    the last 12 months over the strategies switched on now. Refused while a job is writing the portfolio."""
    marks = ",".join("?" for _ in WRITERS)
    with db.tx() as c:
        busy = c.execute(
            f"SELECT 1 FROM job_runs WHERE status='running' AND job IN ({marks}) LIMIT 1", WRITERS
        ).fetchone()
        if busy:
            raise HTTPException(409, "The portfolio is being updated right now. Try again in a few minutes.")
        c.execute("DELETE FROM model_trades")
        c.execute("DELETE FROM model_equity")
        c.execute("DELETE FROM settings WHERE key=?", (KEY,))
    return {"run_id": runner.enqueue("model_portfolio", trigger="manual")}
