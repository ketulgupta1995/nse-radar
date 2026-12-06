"""Replay the swing strategies' entry rules over the days the signal log ran (SPEC §19.2, Q23).

Live logging began on 2026-11-09, but the 23 swing strategies were added later. So that every strategy
starts equal, their buy rules are evaluated again on each logged bar date from then on and the signals
they would have logged are inserted with `source='replay'`. Prices are today's adjusted prices and the
fundamentals are the current snapshot, so a replay is close to, not identical to, what a live run saw.
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import timedelta
from functools import reduce
from types import SimpleNamespace

import numpy as np
import pandas as pd

from app import db, timeutil
from app.analytics import frames, rules, score
from app.backtest import engine
from app.signals import log as siglog

log = logging.getLogger(__name__)

REPLAY_START = "2026-11-09"  # the day screen logging began
SOURCE = "replay"


def _read(start: str) -> tuple[list[str], list[dict], dict[int, str], set[tuple], dict, str]:
    with db.tx() as c:
        days = [
            r[0]
            for r in c.execute("SELECT as_of FROM signal_days WHERE as_of >= ? ORDER BY as_of", (start,))
        ]
        strategies = [
            dict(r)
            for r in c.execute(
                "SELECT id, name, entry_rule, exits FROM strategies "
                "WHERE origin='swing' AND enabled=1 ORDER BY id"
            )
        ]
        live_first = {
            r["strategy_id"]: r["first"]
            for r in c.execute(
                "SELECT strategy_id, MIN(as_of) AS first FROM signals "
                "WHERE source IN ('screen','strategy') GROUP BY strategy_id"
            )
        }
        taken = {
            (r["strategy_id"], r["symbol"], r["as_of"])
            for r in c.execute(
                "SELECT strategy_id, symbol, as_of FROM signals WHERE as_of >= ? "
                "AND source IN ('screen','strategy','replay')",
                (start,),
            )
        }
        cfg = siglog.exit_config(c)
        weights = db.get_setting("score_weights", c)
    return days, strategies, live_first, taken, cfg, json.dumps(weights)


def _new_matches(rule: dict, data: SimpleNamespace, idx: pd.DatetimeIndex) -> np.ndarray:
    """(bars x symbols) bool: the rule is true on this bar and was not true on the bar before."""
    sig = engine._Signals(
        SimpleNamespace(entry_rule=rule, exits=[]),
        data.frames, data.bench, data.fund, None, data.symbols, idx,
    )  # fmt: skip
    return sig.entry[1:] & ~sig.entry[:-1]


def _candidates(new: np.ndarray, data: SimpleNamespace, idx, days: set[str], before: str | None):
    """(symbol, as_of) pairs for the days to replay: a logged day, earlier than the first live signal."""
    for k in range(1, len(idx)):
        day = idx[k].strftime("%Y-%m-%d")
        if day not in days or (before is not None and day >= before):
            continue
        for j in np.flatnonzero(new[k - 1]):
            yield data.symbols[j], day


def replay(ctx=None) -> dict:
    """Insert the signals the swing strategies would have logged. Idempotent: a (strategy, symbol, day)
    already in the log (replayed or live) is skipped, and replay stops before the first live signal of
    any swing strategy (the day they went live together), so it never fills a day the live run covered,
    even for a strategy that had no new match that day. Returns {strategies, inserted}."""
    days, strategies, live_first, taken, cfg, weights = _read(REPLAY_START)
    before = min((live_first[s["id"]] for s in strategies if s["id"] in live_first), default=None)
    if not days or not strategies:
        return {"strategies": 0, "inserted": 0}
    today = timeutil.today()
    start = (today - timedelta(days=siglog.HISTORY_DAYS)).isoformat()
    bench = frames.load_benchmark()
    loaded: dict[str, pd.DataFrame] = {}
    for sym in frames.universe():  # outside any write transaction
        if ctx:
            ctx.check_stop()
        f = frames.load_frame(sym, start)
        if len(f):
            loaded[sym] = f
    if not loaded:
        return {"strategies": 0, "inserted": 0}
    fund = engine.load_fund_snapshot()
    wanted = set().union(*(rules.fund_fields(json.loads(s["entry_rule"])) for s in strategies))
    fund = engine.overlay_fields(wanted, loaded, fund)
    dates = reduce(lambda a, b: a.union(b), (f.index for f in loaded.values())).sort_values()
    first = int(dates.searchsorted(pd.Timestamp(days[0])))
    idx = dates[max(first - 1, 0) :]  # one bar before the first day, to tell "new" from "still true"
    data = SimpleNamespace(frames=loaded, bench=bench, fund=fund, symbols=sorted(loaded))
    fallback = (cfg["exits"][0]["params"]["k"], cfg["exits"][1]["params"]["k"])
    common = {
        "weights": weights, "version": SOURCE, "bars_as_of": frames.last_trading_date() or today.isoformat(),
        "created_at": timeutil.now_iso(),
    }  # fmt: skip

    rows: list[tuple] = []
    done = 0
    for s in strategies:
        if ctx:
            ctx.check_stop()
        try:
            rule = json.loads(s["entry_rule"])
            new = _new_matches(rule, data, idx)
            own = siglog.exit_config(exits=json.loads(s["exits"]))
            rule_hash = hashlib.sha1(score.canonical(rule).encode()).hexdigest()
            for sym, day in _candidates(new, data, idx, set(days), before):
                if (s["id"], sym, day) in taken:
                    continue
                lv = siglog._price_levels(loaded[sym], bench, day)
                if lv is None:
                    continue
                taken.add((s["id"], sym, day))
                rows.append(siglog._row(SOURCE, s["id"], s["name"], sym, day, None, None, lv, own, fallback,
                                        common, rule_hash))  # fmt: skip
            done += 1
            if ctx:
                ctx.item(s["name"], "ok", "replayed")
        except Exception as e:  # one bad rule never stops the others
            log.exception("replay failed for strategy %s", s["id"])
            if ctx:
                ctx.item(s["name"], "failed", f"{type(e).__name__}: {e}")
    if rows:
        with db.tx() as c:
            c.executemany(siglog.INSERT, rows)
    return {"strategies": done, "inserted": len(rows)}
