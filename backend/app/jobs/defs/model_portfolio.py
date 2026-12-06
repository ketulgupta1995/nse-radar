"""Nightly: move the paper model portfolio forward (SPEC §19.7).

The first run replays the last 12 months over the enabled strategies' buy rules; later runs continue
from the last `model_equity.day`. Switching a strategy on or off changes new entries only.
"""

import json
import logging
from datetime import timedelta
from functools import reduce

import pandas as pd

from app import db, timeutil
from app.analytics import frames, rules
from app.backtest import engine
from app.jobs.context import JobContext
from app.jobs.registry import JobDef, register
from app.signals import model, track

log = logging.getLogger(__name__)

KEY = "model_portfolio"  # internal setting: {started, levels: {"SYMBOL|entry_date": {stop, target}}}
REPLAY_DAYS = 365
WARMUP_DAYS = 500  # bars the indicators need before the first day


def _read() -> dict:
    with db.tx() as c:
        trades = [dict(r) for r in c.execute("SELECT * FROM model_trades ORDER BY id")]
        last = c.execute("SELECT day, equity FROM model_equity ORDER BY day DESC LIMIT 1").fetchone()
        rows = [dict(r) for r in c.execute("SELECT id, entry_rule, exits, enabled FROM strategies")]
        records = track.load_records(c)
        row = c.execute("SELECT value FROM settings WHERE key=?", (KEY,)).fetchone()
        return {
            "trades": trades, "last": dict(last) if last else None, "strategies": rows, "records": records,
            "state": json.loads(row["value"]) if row else {}, "cost": db.get_setting("cost_model", c),
        }  # fmt: skip


def _load(
    since: pd.Timestamp, symbols: list[str], extra: set[str], ctx: JobContext
) -> dict[str, pd.DataFrame]:
    start = (since - timedelta(days=WARMUP_DAYS)).strftime("%Y-%m-%d")
    out = {}
    for sym in sorted({*symbols, *extra}):  # outside any write transaction
        ctx.check_stop()
        f = frames.load_frame(sym, start)
        if len(f):
            out[sym] = f
    return out


def _save(result: dict, before: list[dict], state: dict, started: str) -> None:
    levels = {f"{s}|{d}": v for (s, d), v in result["levels"].items()}
    with db.tx() as c:
        for t in result["trades"][len(before) :]:  # new, possibly already sold within this run
            c.execute(
                "INSERT INTO model_trades(strategy_id, symbol, entry_date, entry_price, qty, exit_date, "
                "exit_price, exit_reason, status) VALUES (?,?,?,?,?,?,?,?,?)",
                (t["strategy_id"], t["symbol"], t["entry_date"], t["entry_price"], t["qty"],
                 t["exit_date"], t["exit_price"], t["exit_reason"], t["status"]),
            )  # fmt: skip
        for old, new in zip(before, result["trades"], strict=False):
            if old["status"] == "open" and new["status"] == "closed":
                c.execute(
                    "UPDATE model_trades SET exit_date=?, exit_price=?, exit_reason=?, status='closed' "
                    "WHERE id=?",
                    (new["exit_date"], new["exit_price"], new["exit_reason"], old["id"]),
                )
        c.executemany(
            "INSERT OR REPLACE INTO model_equity(day, equity, nifty) VALUES (?,?,?)", result["equity"]
        )
        db.set_setting(KEY, {**state, "started": started, "levels": levels}, c)


def run(ctx: JobContext) -> str | None:
    data = _read()
    today = timeutil.today()
    state = data["state"]
    started = state.get("started") or today.isoformat()
    last = data["last"]
    since = pd.Timestamp(last["day"]) if last else pd.Timestamp(today - timedelta(days=REPLAY_DAYS))
    bench = frames.load_benchmark()
    enabled = [
        {"id": s["id"], "entry_rule": json.loads(s["entry_rule"])} for s in data["strategies"] if s["enabled"]
    ]
    held = {t["symbol"] for t in data["trades"] if t["status"] == "open"}
    loaded = _load(since, frames.universe(), held, ctx)
    if not loaded or not len(bench):
        return "no prices yet"
    ctx.set_total(len(enabled) + 1)
    idx = reduce(lambda a, b: a.union(b), (f.index for f in loaded.values())).sort_values()
    if last is None:
        pos = int(idx.searchsorted(since))
        if pos >= len(idx):
            return "no prices in the last 12 months"
        prev_day, prev_equity = idx[pos], model.CAPITAL  # day one: all cash, nothing bought yet
        result_seed = [(prev_day.strftime("%Y-%m-%d"), model.CAPITAL, model._bench_at(bench, prev_day))]
    else:
        prev_day, prev_equity, result_seed = since, last["equity"], []
    fund = engine.load_fund_snapshot()
    wanted = set().union(*(rules.fund_fields(s["entry_rule"]) for s in enabled)) if enabled else set()
    fund = engine.overlay_fields(wanted, loaded, fund)
    wins = {int(k): (r.get("live") or {}).get("win_rate") for k, r in data["records"].items()}
    wins = {k: float(v) for k, v in wins.items() if v is not None}
    cands = model.find_candidates(enabled, loaded, bench, fund, idx, prev_day, wins) if enabled else {}
    ctx.item("signals", "ok", f"{sum(len(v) for v in cands.values())} buy signals")
    exits = {s["id"]: json.loads(s["exits"]) for s in data["strategies"]}
    result = model.advance(
        master=idx, prev_day=prev_day, candidates=cands, exits=exits, trades=data["trades"], frames=loaded,
        bench=bench, model=data["cost"], prev_equity=prev_equity,
    )  # fmt: skip
    result["equity"] = [*result_seed, *result["equity"]]
    _save(result, data["trades"], state, started)
    opened = len(result["trades"]) - len(data["trades"])
    pairs = zip(data["trades"], result["trades"], strict=False)
    closed = sum(1 for a, b in pairs if a["status"] != b["status"])  # held before this run, sold now
    closed += sum(1 for t in result["trades"][len(data["trades"]) :] if t["status"] == "closed")
    return f"{len(result['equity'])} days, {opened} bought, {closed} sold"


register(
    JobDef(
        name="model_portfolio",
        title="Model portfolio",
        description="Moves the paper portfolio that follows your enabled strategies forward by the new days "
        "(the first run replays the last 12 months).",
        fn=run,
        default_schedule={"kind": "manual"},
        stage=8,
    )
)
