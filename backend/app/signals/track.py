"""Track record per strategy (SPEC §19.2): live signals, weekly backtests, walk-forward gate."""

from __future__ import annotations

import json
import logging
import math
import re

from app import db, timeutil
from app.backtest import walkforward
from app.signals import report_card

log = logging.getLogger(__name__)

RECORDS_KEY = "strategy_records"  # internal setting: {at, records: {strategy_id: {live, bt12, bt4y, wf}}}
LIVE_SOURCES = ("screen", "strategy")  # 'screen' = rows logged before N036
WF_LOOK = 6  # months a strategy is ranked on (N028's default)
WF_MIN_TRADES = 10  # trades needed inside those months to be ranked at all (N028's default)
_WEEKLY = re.compile(r"^Weekly (12m|4y): ")


def _live(rows: list, ids: list[int]) -> dict[int, dict]:
    out = {i: {"n": 0, "wins": 0, "win_rate": None, "avg_r": None, "replayed_n": 0} for i in ids}
    for r in rows:
        rec = out[r["sid"]]
        if r["replayed"]:
            rec["replayed_n"] = r["n"]
            continue
        rec["n"], rec["wins"] = r["n"], r["wins"]
        rec["win_rate"] = round(r["wins"] / r["n"] * 100, 2) if r["n"] else None
        rec["avg_r"] = round(r["avg_r"], 2) if r["avg_r"] is not None else None
    return out


def _backtest(metrics_json: str | None) -> dict | None:
    """{cagr, excess, win_rate, trades} from a weekly row (its window is the in-sample part)."""
    m = json.loads(metrics_json or "{}")
    m = m.get("all") or m.get("is")
    if not m:
        return None
    return {"cagr": m.get("cagr"), "excess": m.get("excess"), "win_rate": m.get("win_rate"),
            "trades": m.get("trades") or 0}  # fmt: skip


def _months_before(run_day: str) -> str:
    """The latest complete calendar month as of `run_day` (YYYY-MM-DD): the month before its month."""
    y, m = int(run_day[:4]), int(run_day[5:7])
    return f"{y - 1:04d}-12" if m == 1 else f"{y:04d}-{m - 1:02d}"


def _wf(peers: dict[int, list[dict]], run_day: str) -> dict[int, dict]:
    """The walk-forward gate (N028 logic) for every strategy that has a weekly 4-year backtest.

    Rule: take the latest complete month M (the calendar month before the run day). Rank the strategies
    that have a 4-year backtest by the sum of their monthly mean trade return (pnl_pct, by exit month)
    over the WF_LOOK (6) months before M, so nothing from M or later is used. A strategy is ranked only
    if it closed at least WF_MIN_TRADES (10) trades in those months. With at least two ranked strategies,
    `passes` is true when the strategy is ranked and sits in the top half: rank <= ceil(ranked / 2),
    ties broken by strategy id. Otherwise false. `months` = months of history before M in its backtest
    (first trade month up to M, exclusive); `as_of` = M.
    """
    month = _months_before(run_day)
    per = {sid: walkforward._monthly(trades) for sid, trades in peers.items()}
    window = walkforward._span(_shift(month, -WF_LOOK), _shift(month, -1))
    scored = []
    for sid, (mean, cnt) in per.items():
        if sum(cnt.get(m, 0) for m in window) >= WF_MIN_TRADES:
            scored.append((-sum(mean.get(m, 0.0) for m in window), sid))
    scored.sort()
    cutoff = math.ceil(len(scored) / 2) if len(scored) >= 2 else 0
    top = {sid for _, sid in scored[:cutoff]}
    out = {}
    for sid, (mean, _) in per.items():
        first = min(mean, default=None)
        span = walkforward._span(first, _shift(month, -1)) if first and first < month else []
        out[sid] = {"passes": sid in top, "months": len(span), "as_of": month}
    return out


def _shift(month: str, by: int) -> str:
    y, m = int(month[:4]), int(month[5:7]) - 1 + by
    return f"{y + m // 12:04d}-{m % 12 + 1:02d}"


def track_record(conn, strategy_ids: list[int]) -> dict[int, dict]:
    """§19.2 `{live, bt12, bt4y, wf}` for each id, from three queries.

    1. live: closed outcomes of this strategy's signals. `n`/`wins`/`win_rate`/`avg_r` use logged rows
       (`source` screen or strategy); `source='replay'` rows are counted only in `replayed_n`.
       `win_rate` is in percent points; a win is `return_pct > 0`.
    2. backtests: the newest finished weekly 12-month and 4-year row of every strategy (metrics only).
    3. the trades of the newest 4-year row of every strategy, for the walk-forward gate `wf` (see `_wf`;
       it needs the other strategies' trades to rank against, so all of them are read).
    """
    ids = sorted(set(strategy_ids))
    if not ids:
        return {}
    marks = ",".join("?" * len(ids))
    live_rows = conn.execute(
        "SELECT g.strategy_id AS sid, (g.source = 'replay') AS replayed, COUNT(*) AS n, "
        "SUM(CASE WHEN o.return_pct > 0 THEN 1 ELSE 0 END) AS wins, AVG(o.r_multiple) AS avg_r "
        "FROM signals g JOIN signal_outcomes o ON o.signal_id = g.id "
        "WHERE o.status = 'closed' AND g.source IN ('screen','strategy','replay') "
        f"AND g.strategy_id IN ({marks}) "
        "GROUP BY g.strategy_id, (g.source = 'replay')",
        ids,
    ).fetchall()
    bt_rows = conn.execute(
        "SELECT id, strategy_id, name, metrics, created_at FROM backtests "
        "WHERE kind='explore' AND status='done' AND strategy_id IS NOT NULL AND name LIKE 'Weekly %' "
        "ORDER BY id"
    ).fetchall()
    newest: dict[tuple[int, str], dict] = {}
    for r in bt_rows:  # ascending id: the last one wins
        m = _WEEKLY.match(r["name"] or "")
        if m:
            newest[(r["strategy_id"], m[1])] = dict(r)
    four = {sid: row for (sid, w), row in newest.items() if w == "4y"}
    peers: dict[int, list[dict]] = {}
    if four:
        keys = sorted(r["id"] for r in four.values())
        trade_rows = conn.execute(
            f"SELECT id, trades FROM backtests WHERE id IN ({','.join('?' * len(keys))})", keys
        ).fetchall()
        by_id = {r["id"]: json.loads(r["trades"] or "[]") for r in trade_rows}
        peers = {sid: by_id.get(row["id"], []) for sid, row in four.items()}
    run_day = max((r["created_at"][:10] for r in four.values()), default=timeutil.today().isoformat())
    wf = _wf(peers, run_day) if peers else {}

    live = _live(live_rows, ids)
    return {
        sid: {
            "live": live[sid],
            "bt12": _backtest(newest[(sid, "12m")]["metrics"]) if (sid, "12m") in newest else None,
            "bt4y": _backtest(four[sid]["metrics"]) if sid in four else None,
            "wf": wf.get(sid) or {"passes": False, "months": 0, "as_of": None},
        }
        for sid in ids
    }


def save_records() -> int:
    """Precompute every strategy's record into the `strategy_records` setting; returns how many."""
    with db.tx() as c:
        ids = [r["id"] for r in c.execute("SELECT id FROM strategies")]
        records = track_record(c, ids)
        db.set_setting(RECORDS_KEY, {"at": timeutil.now_iso(), "records": records}, c)
        report_card.save(c, ids)  # the report cards (N055) refresh with the records
    return len(records)


def load_records(conn) -> dict[str, dict]:
    """The precomputed records keyed by strategy id (as text); empty before the first run."""
    row = db.fetchone_if_table(conn, "SELECT value FROM settings WHERE key=?", (RECORDS_KEY,))
    return json.loads(row["value"]).get("records", {}) if row else {}
